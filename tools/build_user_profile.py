#!/usr/bin/env python3
"""Aggregate user features from users/movies/ratings jsonl.

Reads:
  {data_dir}/users.jsonl
  {data_dir}/movies.jsonl
  {data_dir}/ratings.jsonl

Writes:
  {data_dir}/users_profile.jsonl

Schema matches Design.md §5.1:
  user_id, age_bucket, gender, occupation,
  rated_count, avg_rating, top_genres, genre_pref, genre_vec,
  fav_eras, recent_rated_movie_ids
"""

import argparse
import json
import os
import random
from collections import defaultdict

# Fixed genre vocabulary (MovieLens's 19 genres + "(no genres listed)" placeholder).
GENRES = [
    "Action",
    "Adventure",
    "Animation",
    "Children",
    "Comedy",
    "Crime",
    "Documentary",
    "Drama",
    "Fantasy",
    "Film-Noir",
    "Horror",
    "Musical",
    "Mystery",
    "Romance",
    "Sci-Fi",
    "Thriller",
    "War",
    "Western",
]

VEC_DIM = 64
RECENT_LIMIT = 20
TOP_GENRE_LIMIT = 3
HIGH_RATING_THRESHOLD = 4.0  # "liked"


def decade_of(year: int) -> str:
    return f"{(year // 10) * 10}s"


def build_projection_matrix(
    seed: int = 20250101, in_dim: int = len(GENRES), out_dim: int = VEC_DIM
):
    """Fixed random projection matrix so user vectors are reproducible across runs."""
    rng = random.Random(seed)
    return [[rng.gauss(0, 1) for _ in range(in_dim)] for _ in range(out_dim)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default="sample-data")
    args = ap.parse_args()

    with open(os.path.join(args.data_dir, "users.jsonl")) as f:
        users = {json.loads(l)["user_id"]: json.loads(l) for l in f if l.strip()}
    with open(os.path.join(args.data_dir, "movies.jsonl")) as f:
        movies = {json.loads(l)["movie_id"]: json.loads(l) for l in f if l.strip()}
    with open(os.path.join(args.data_dir, "ratings.jsonl")) as f:
        ratings = [json.loads(l) for l in f if l.strip()]

    proj = build_projection_matrix()

    # Group ratings by user, sorted by time.
    by_user = defaultdict(list)
    for r in ratings:
        by_user[r["user_id"]].append(r)
    for uid in by_user:
        by_user[uid].sort(key=lambda r: r["ts"])

    out_path = os.path.join(args.data_dir, "users_profile.jsonl")
    n_written = 0
    with open(out_path, "w") as f:
        for uid, meta in users.items():
            ur = by_user.get(uid, [])
            rated_count = len(ur)
            if rated_count == 0:
                continue

            avg_rating = sum(r["rating"] for r in ur) / rated_count

            # genre preference: weight = rating - 3 (so 5 -> +2, 1 -> -2, neutral -> 0)
            genre_weight = defaultdict(float)
            high_genre_count = defaultdict(float)
            decade_count = defaultdict(float)
            for r in ur:
                m = movies[r["movie_id"]]
                w = r["rating"] - 3.0
                for g in m["genres"]:
                    genre_weight[g] += w
                    if r["rating"] >= HIGH_RATING_THRESHOLD:
                        high_genre_count[g] += 1.0
                if r["rating"] >= HIGH_RATING_THRESHOLD:
                    decade_count[decade_of(m["year"])] += 1.0

            # Normalize genre_pref to a probability distribution over GENRES.
            genre_pref = {g: 0.0 for g in GENRES}
            for g, w in genre_weight.items():
                if g in genre_pref:
                    genre_pref[g] = max(0.0, w)  # clip negative to 0
            total = sum(genre_pref.values())
            if total > 0:
                genre_pref = {g: round(v / total, 4) for g, v in genre_pref.items()}

            # top genres by high_rating_count
            top_genres = sorted(high_genre_count.items(), key=lambda x: -x[1])[
                :TOP_GENRE_LIMIT
            ]
            top_genres = [g for g, _ in top_genres]

            # genre_vec: 20-dim pref -> 64-dim projection
            pref_vec = [genre_pref[g] for g in GENRES]
            genre_vec = [
                round(sum(pref_vec[i] * proj[d][i] for i in range(len(GENRES))), 4)
                for d in range(VEC_DIM)
            ]

            # favorite eras (decades with high-rated movies)
            fav_eras = [
                d for d, _ in sorted(decade_count.items(), key=lambda x: -x[1])[:3]
            ]

            # recent rated movie ids (time-descending)
            recent_ids = [r["movie_id"] for r in ur[-RECENT_LIMIT:][::-1]]

            profile = {
                "user_id": uid,
                "age_bucket": meta["age_bucket"],
                "gender": meta["gender"],
                "occupation": meta["occupation"],
                "rated_count": rated_count,
                "avg_rating": round(avg_rating, 3),
                "top_genres": top_genres,
                "genre_pref": genre_pref,
                "genre_vec": genre_vec,
                "fav_eras": fav_eras,
                "recent_rated_movie_ids": recent_ids,
            }
            f.write(json.dumps(profile, ensure_ascii=False) + "\n")
            n_written += 1

    print(f"Wrote {n_written} user profiles -> {out_path}")


if __name__ == "__main__":
    main()
