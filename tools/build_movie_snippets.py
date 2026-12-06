#!/usr/bin/env python3
"""Build presentation snippets from movies.jsonl.

Reads:
  {data_dir}/movies.jsonl

Writes:
  {data_dir}/movie_snippets.jsonl

A snippet is the *display* payload of one movie, keyed by movie_id:

  {"movie_id": "m_1", "snippet": {"title": "Toy Story", "year": 1995,
                                  "genres": ["Animation"], "tmdb_id": 862,
                                  "imdb_id": "tt0114709"}}

It is deliberately separate from movie_stats.jsonl / movie_vectors.jsonl: those
feed ranking (Redis features, ES, Milvus) and stay free of display-only fields.
Adding a new field to the API response means editing this snippet - the
recommendation chain is untouched. Nothing here is an image: only external IDs,
so the repository stays free of copyrighted posters.
"""

import argparse
import json
import os
import sys

# Display fields carried by a snippet. Everything else (features, scores) stays in
# movie_stats.jsonl; keep this list the single place to extend the response payload.
SNIPPET_FIELDS = ("title", "year", "genres", "tmdb_id", "imdb_id")


def load_movies(path: str):
    movies = []
    with open(path, encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as e:
                sys.exit(f"{path}:{lineno}: invalid JSON: {e}")
            movie_id = row.get("movie_id")
            if not isinstance(movie_id, str) or not movie_id.strip():
                sys.exit(f"{path}:{lineno}: missing movie_id")
            movies.append(row)
    return movies


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default="sample-data")
    ap.add_argument(
        "--out",
        default="",
        help="output path (default: {data_dir}/movie_snippets.jsonl)",
    )
    args = ap.parse_args()

    movies = load_movies(os.path.join(args.data_dir, "movies.jsonl"))
    out_path = args.out or os.path.join(args.data_dir, "movie_snippets.jsonl")

    seen = set()
    written = 0
    with open(out_path, "w", encoding="utf-8") as f:
        for row in movies:
            movie_id = row["movie_id"]
            if movie_id in seen:
                sys.exit(f"duplicate movie_id: {movie_id}")
            seen.add(movie_id)

            snippet = {}
            for name in SNIPPET_FIELDS:
                # Keep a stable key order and an explicit null instead of dropping the key,
                # so consumers can tell "unknown" from "absent".
                snippet[name] = row.get(name)

            f.write(
                json.dumps(
                    {"movie_id": movie_id, "snippet": snippet}, ensure_ascii=False
                )
                + "\n"
            )
            written += 1

    with_tmdb = sum(1 for r in movies if r.get("tmdb_id"))
    print(f"Wrote {written} movie snippets -> {out_path}")
    print(f"Snippets with tmdb_id: {with_tmdb}/{written}")


if __name__ == "__main__":
    main()
