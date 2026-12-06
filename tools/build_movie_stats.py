#!/usr/bin/env python3
"""Aggregate movie statistics from movies.jsonl + ratings.jsonl.

Reads:
  {data_dir}/movies.jsonl
  {data_dir}/ratings.jsonl

Writes:
  {data_dir}/movie_stats.jsonl

Schema matches Design.md §5.2:
  movie_id, title, year, genres,
  rating_count, avg_rating, rating_stddev, popularity_score
"""

import argparse
import json
import math
import os
from collections import defaultdict


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default="sample-data")
    args = ap.parse_args()

    with open(os.path.join(args.data_dir, "movies.jsonl")) as f:
        movies = {json.loads(l)["movie_id"]: json.loads(l) for l in f if l.strip()}
    with open(os.path.join(args.data_dir, "ratings.jsonl")) as f:
        ratings = [json.loads(l) for l in f if l.strip()]

    scores_by_movie = defaultdict(list)
    for r in ratings:
        scores_by_movie[r["movie_id"]].append(r["rating"])

    rating_counts = {mid: len(s) for mid, s in scores_by_movie.items()}
    max_count = max(rating_counts.values()) if rating_counts else 1

    out_path = os.path.join(args.data_dir, "movie_stats.jsonl")
    n_written = 0
    with open(out_path, "w") as f:
        for mid, meta in movies.items():
            scores = scores_by_movie.get(mid, [])
            count = len(scores)
            avg = sum(scores) / count if count else 0.0
            if count > 1:
                var = sum((s - avg) ** 2 for s in scores) / (count - 1)
                stddev = math.sqrt(var)
            else:
                stddev = 0.0

            # popularity: simple normalized rating_count, blended with avg_rating.
            # 0..1, used as a soft boost in rerank, not as a hard signal.
            popularity_score = round(0.7 * (count / max_count) + 0.3 * (avg / 5.0), 4)

            stats = {
                "movie_id": mid,
                "title": meta["title"],
                "year": meta["year"],
                "genres": meta["genres"],
                "rating_count": count,
                "avg_rating": round(avg, 3),
                "rating_stddev": round(stddev, 3),
                "popularity_score": popularity_score,
            }
            f.write(json.dumps(stats, ensure_ascii=False) + "\n")
            n_written += 1

    print(f"Wrote {n_written} movie stats -> {out_path}")


if __name__ == "__main__":
    main()
