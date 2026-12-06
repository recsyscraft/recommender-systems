#!/usr/bin/env python3
"""Build 64-dim movie vectors for Milvus.

Sample-data / MovieLens-1M fallback (no Tag Genome):
    input = genre one-hot (19) + decade bucket (9) + avg_rating (1) = 29 dims
    projection -> 64 dims (fixed random matrix, reproducible)

MovieLens-25M path (future): replace this with Tag Genome PCA to 64 dims.

Reads:
  {data_dir}/movies.jsonl
  {data_dir}/movie_stats.jsonl

Writes:
  {data_dir}/movie_vectors.jsonl
"""

import argparse
import json
import os
import random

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
DECADES = [1930, 1940, 1950, 1960, 1970, 1980, 1990, 2000, 2010]

VEC_DIM = 64
SEED = 20250101


def decade_bucket(year: int) -> int:
    d = (year // 10) * 10
    if d < DECADES[0]:
        return 0
    if d > DECADES[-1]:
        return len(DECADES) - 1
    return DECADES.index(d)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default="sample-data")
    args = ap.parse_args()

    with open(os.path.join(args.data_dir, "movies.jsonl")) as f:
        movies = {json.loads(l)["movie_id"]: json.loads(l) for l in f if l.strip()}
    with open(os.path.join(args.data_dir, "movie_stats.jsonl")) as f:
        stats = {json.loads(l)["movie_id"]: json.loads(l) for l in f if l.strip()}

    in_dim = len(GENRES) + len(DECADES) + 1
    rng = random.Random(SEED)
    proj = [[rng.gauss(0, 1) for _ in range(in_dim)] for _ in range(VEC_DIM)]

    out_path = os.path.join(args.data_dir, "movie_vectors.jsonl")
    n_written = 0
    with open(out_path, "w") as f:
        for mid, meta in movies.items():
            s = stats.get(mid, {})
            # Build input vector.
            v = [0.0] * in_dim
            for g in meta["genres"]:
                if g in GENRES:
                    v[GENRES.index(g)] = 1.0
            v[len(GENRES) + decade_bucket(meta["year"])] = 1.0
            # avg_rating normalized to [0,1]; default 0.6 if no stats (cold movie).
            avg = s.get("avg_rating", 3.0)
            v[-1] = round(avg / 5.0, 4)

            # Project.
            vec = [
                round(sum(v[i] * proj[d][i] for i in range(in_dim)), 4)
                for d in range(VEC_DIM)
            ]

            f.write(json.dumps({"movie_id": mid, "vector": vec}) + "\n")
            n_written += 1

    print(f"Wrote {n_written} movie vectors (dim={VEC_DIM}) -> {out_path}")


if __name__ == "__main__":
    main()
