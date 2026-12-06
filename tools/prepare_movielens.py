#!/usr/bin/env python3
"""Download MovieLens-1M and convert to recsyscraft jsonl schema.

Downloads https://files.grouplens.org/datasets/movielens/ml-1m.zip,
extracts users/movies/ratings .dat files, and writes:
  {out_dir}/users.jsonl
  {out_dir}/movies.jsonl
  {out_dir}/ratings.jsonl

movies.jsonl 额外补 tmdb_id / imdb_id 两列（links.csv 里本来就有的外部 ID），
供 reader 这类展示端拼海报 URL 用。只存 ID、不存图片和 poster_path。
ml-1m 自身没有 links.csv，所以从 CSV 版数据集里取：MovieLens 的 movieId 跨版本
统一编号，可以直接 join。

Schema 与 sample-data/ 一致（多出的两列是可空的增量字段），下游工具
(build_user_profile.py 等) 不受影响。

Usage:
    python3 tools/prepare_movielens.py [--out-dir data/movielens-1m] [--keep-raw]
                                       [--links 25m|small|none]
"""

import argparse
import io
import json
import os
import re
import struct
import sys
import urllib.request
import zipfile
import zlib

URL = "https://files.grouplens.org/datasets/movielens/ml-1m.zip"

# links.csv 只存在于 CSV 版数据集（ml-latest-small / ml-25m）里。
# ml-25m 覆盖 ml-1m 约 99% 的 movieId，ml-latest-small 只有约 76%，所以默认前者。
LINKS_ZIP_URL = "https://files.grouplens.org/datasets/movielens/ml-25m.zip"
LINKS_FALLBACK_ZIP_URL = (
    "https://files.grouplens.org/datasets/movielens/ml-latest-small.zip"
)

# MovieLens-1M occupation id -> string
OCCUPATIONS = {
    0: "other",
    1: "academic/educator",
    2: "artist",
    3: "clerical/admin",
    4: "college/grad student",
    5: "customer service",
    6: "doctor/health care",
    7: "executive/managerial",
    8: "farmer",
    9: "homemaker",
    10: "K-12 student",
    11: "lawyer",
    12: "programmer",
    13: "retired",
    14: "sales/marketing",
    15: "scientist",
    16: "self-employed",
    17: "technician/engineer",
    18: "tradesman/craftsman",
    19: "unemployed",
    20: "writer",
}

# MovieLens year-bucket -> keep the raw int (1, 18, 25, 35, 45, 50, 56).

TITLE_YEAR_RE = re.compile(r"^(.*)\s*\((\d{4})\)\s*$")


def download_zip(url: str) -> bytes:
    print(f"Downloading {url} ...", file=sys.stderr)
    with urllib.request.urlopen(url, timeout=60) as resp:
        return resp.read()


def http_range_get(url: str, start: int, end=None, timeout=120) -> bytes:
    """Fetch url[start:] or url[start:end] (end inclusive) via HTTP Range.

    start < 0 且 end 为 None 时表示从文件末尾取 |start| 字节（bytes=-N）。
    """
    if end is not None:
        span = f"{start}-{end}"
    elif start < 0:
        span = str(start)  # bytes=-65536, 后缀区间
    else:
        span = f"{start}-"  # bytes=<start>-
    req = urllib.request.Request(
        url,
        headers={
            "Range": f"bytes={span}",
            "User-Agent": "recsyscraft/prepare_movielens",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        if resp.status != 206:
            raise RuntimeError(f"server ignored Range: status {resp.status}")
        return resp.read()


def read_zip_member_remotely(url: str, suffix: str) -> bytes:
    """Fetch one member out of a remote zip without downloading the whole archive.

    ml-25m.zip 有 250 MB，而 links.csv 只有约 586 KB。这里按 zip 格式走一遍
    EOCD → central directory → local header，只把目标成员的压缩数据拉下来。
    远端不支持 Range 或命中 zip64 时抛异常，由调用方降级。
    """
    tail = http_range_get(url, -(64 * 1024))
    eocd = tail.rfind(b"PK\x05\x06")
    if eocd < 0:
        raise RuntimeError("EOCD signature not found")
    cd_size, cd_off = struct.unpack("<II", tail[eocd + 12 : eocd + 20])
    if cd_size == 0xFFFFFFFF or cd_off == 0xFFFFFFFF:
        raise RuntimeError("zip64 archive, unsupported")

    cd = http_range_get(url, cd_off, cd_off + cd_size - 1)
    entry, p = None, 0
    while p + 4 <= len(cd) and cd[p : p + 4] == b"PK\x01\x02":
        method = struct.unpack("<H", cd[p + 10 : p + 12])[0]
        csize = struct.unpack("<I", cd[p + 20 : p + 24])[0]
        nlen, xlen, clen = struct.unpack("<HHH", cd[p + 28 : p + 34])
        local_off = struct.unpack("<I", cd[p + 42 : p + 46])[0]
        name = cd[p + 46 : p + 46 + nlen].decode("utf-8", "replace")
        if name.endswith(suffix):
            entry = (name, local_off, csize, method)
        p += 46 + nlen + xlen + clen
    if entry is None:
        raise RuntimeError(f"no member matching *{suffix} in {url}")

    name, local_off, csize, method = entry
    local = http_range_get(url, local_off, local_off + 29)
    nlen, xlen = struct.unpack("<HH", local[26:30])
    data_off = local_off + 30 + nlen + xlen
    blob = http_range_get(url, data_off, data_off + csize - 1)
    if method == 0:
        return blob
    if method == 8:
        return zlib.decompress(blob, -15)
    raise RuntimeError(f"unsupported compression method {method} in {name}")


def read_zip_member_locally(url: str, suffix: str) -> bytes:
    """Fallback: download the whole zip and read the member normally."""
    with zipfile.ZipFile(io.BytesIO(download_zip(url))) as z:
        name = next(n for n in z.namelist() if n.endswith(suffix))
        return z.read(name)


def parse_links(raw: bytes) -> dict:
    """links.csv -> {movieId: (imdb_id, tmdb_id)}; 缺失的 ID 记为 None.

    imdbId 在 links.csv 里是 7 位纯数字，补成 IMDb 的 tt 前缀形式。
    """
    out = {}
    for line in raw.decode("utf-8").splitlines()[1:]:
        parts = line.strip().split(",")
        if len(parts) < 3:
            continue
        mid, imdb, tmdb = parts[0], parts[1], parts[2]
        if not mid.isdigit():
            continue
        out[int(mid)] = (
            f"tt{imdb}" if imdb else None,
            int(tmdb) if tmdb.isdigit() else None,
        )
    return out


def fetch_links(source: str) -> dict:
    """source: 25m | small | none"""
    if source == "none":
        print(
            "Skipping links.csv (--links none), tmdb_id/imdb_id will be null",
            file=sys.stderr,
        )
        return {}

    if source == "small":
        print(
            f"Downloading {LINKS_FALLBACK_ZIP_URL} (need links.csv only) ...",
            file=sys.stderr,
        )
        return parse_links(read_zip_member_locally(LINKS_FALLBACK_ZIP_URL, "links.csv"))

    # 25m 优先走 Range，只拉几百 KB；失败再退小包，实在不行就留空。
    try:
        print(
            f"Fetching links.csv from {LINKS_ZIP_URL} via HTTP Range ...",
            file=sys.stderr,
        )
        raw = read_zip_member_remotely(LINKS_ZIP_URL, "links.csv")
        print(
            f"  got {len(raw) / 1024:.0f} KB without downloading the 250 MB zip",
            file=sys.stderr,
        )
        return parse_links(raw)
    except Exception as e:
        print(
            f"WARNING: ranged read from ml-25m failed ({e}); "
            f"falling back to ml-latest-small (coverage ~76%)",
            file=sys.stderr,
        )
    try:
        return parse_links(read_zip_member_locally(LINKS_FALLBACK_ZIP_URL, "links.csv"))
    except Exception as e:
        print(
            f"WARNING: links.csv unavailable ({e}); tmdb_id/imdb_id stay null",
            file=sys.stderr,
        )
        return {}


def parse_title(title: str):
    """'Toy Story (1995)' -> ('Toy Story', 1995); no year -> (title, None)."""
    m = TITLE_YEAR_RE.match(title.strip())
    if m:
        return m.group(1).strip(), int(m.group(2))
    return title.strip(), None


def write_jsonl(path: str, rows):
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default="data/movielens-1m")
    ap.add_argument(
        "--keep-raw",
        action="store_true",
        help="keep the extracted .dat files for inspection",
    )
    ap.add_argument(
        "--links",
        choices=["25m", "small", "none"],
        default="25m",
        help="where to get tmdb_id/imdb_id from: 25m = ml-25m.zip "
        "via ranged HTTP read (default, ~99%% coverage), "
        "small = ml-latest-small.zip (~76%%), none = leave null",
    )
    args = ap.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)

    links = fetch_links(args.links)

    blob = download_zip(URL)
    with zipfile.ZipFile(io.BytesIO(blob)) as z:

        def read(name):
            with z.open(f"ml-1m/{name}") as f:
                return f.read().decode("latin-1").splitlines()

        users_rows = read("users.dat")
        movies_rows = read("movies.dat")
        ratings_rows = read("ratings.dat")

        if args.keep_raw:
            for name, lines in [
                ("users.dat", users_rows),
                ("movies.dat", movies_rows),
                ("ratings.dat", ratings_rows),
            ]:
                with open(os.path.join(args.out_dir, name), "w", encoding="utf-8") as f:
                    f.write("\n".join(lines))

    # users: UserID::Gender::Age::Occupation::Zip-code
    users_out = []
    for line in users_rows:
        parts = line.split("::")
        uid, gender, age, occ, _zip = parts
        users_out.append(
            {
                "user_id": f"u_{uid}",
                "age_bucket": int(age),
                "gender": gender,
                "occupation": OCCUPATIONS.get(int(occ), "other"),
            }
        )

    # movies: MovieID::Title::Genres
    movies_out = []
    for line in movies_rows:
        parts = line.split("::")
        mid, title, genres = parts
        name, year = parse_title(title)
        imdb_id, tmdb_id = links.get(int(mid), (None, None))
        movies_out.append(
            {
                "movie_id": f"m_{mid}",
                "title": name,
                "year": year,
                "genres": genres.split("|") if genres != "(no genres listed)" else [],
                "tmdb_id": tmdb_id,
                "imdb_id": imdb_id,
            }
        )

    # ratings: UserID::MovieID::Rating::Timestamp
    ratings_out = []
    for line in ratings_rows:
        parts = line.split("::")
        uid, mid, rating, ts = parts
        ratings_out.append(
            {
                "ts": int(ts),
                "user_id": f"u_{uid}",
                "movie_id": f"m_{mid}",
                "rating": float(rating),
            }
        )
    ratings_out.sort(key=lambda r: r["ts"])

    write_jsonl(os.path.join(args.out_dir, "users.jsonl"), users_out)
    write_jsonl(os.path.join(args.out_dir, "movies.jsonl"), movies_out)
    write_jsonl(os.path.join(args.out_dir, "ratings.jsonl"), ratings_out)

    print(f"users:   {len(users_out)} -> {os.path.join(args.out_dir, 'users.jsonl')}")
    print(f"movies:  {len(movies_out)} -> {os.path.join(args.out_dir, 'movies.jsonl')}")
    print(
        f"ratings: {len(ratings_out)} -> {os.path.join(args.out_dir, 'ratings.jsonl')}"
    )

    tmdb_n = sum(1 for m in movies_out if m["tmdb_id"])
    imdb_n = sum(1 for m in movies_out if m["imdb_id"])
    if links:
        pct = tmdb_n / max(len(movies_out), 1) * 100
        print(
            f"links:   tmdb_id {tmdb_n}/{len(movies_out)} ({pct:.1f}%), "
            f"imdb_id {imdb_n}/{len(movies_out)}"
        )
        if tmdb_n < len(movies_out):
            print(
                f"         {len(movies_out) - tmdb_n} 部没有 tmdb_id（老片/冷门片），"
                f"展示端需要走占位图降级"
            )
    print("\nNext steps:")
    print(f"  python3 tools/build_user_profile.py --data-dir {args.out_dir}")
    print(f"  python3 tools/build_movie_stats.py   --data-dir {args.out_dir}")
    print(f"  python3 tools/build_embeddings.py    --data-dir {args.out_dir}")


if __name__ == "__main__":
    main()
