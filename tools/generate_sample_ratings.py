#!/usr/bin/env python3
"""Generate sample ratings based on persona preferences.

Reads users.jsonl and movies.jsonl, writes ratings.jsonl.
Each user's ratings are biased toward their persona's liked genres,
and biased away from disliked genres, with ~15% random missing.

Usage:
    python3 tools/generate_sample_ratings.py [--data-dir sample-data]
"""

import argparse
import datetime
import json
import os
import random
from collections import defaultdict

# Fixed genre preference per persona.
# (liked genres, disliked genres)
PERSONA = {
    "scifi_action": (
        {"Sci-Fi", "Action", "Adventure", "Thriller"},
        {"Romance", "Musical", "Children"},
    ),
    "romance_comedy": ({"Romance", "Comedy", "Drama"}, {"Horror", "War", "Sci-Fi"}),
    "drama_crime": (
        {"Crime", "Drama", "Mystery", "Thriller"},
        {"Animation", "Children", "Musical"},
    ),
    "classic_drama": ({"Drama", "War"}, {"Sci-Fi", "Horror", "Action"}),
    "war_history": ({"War", "Action", "Drama"}, {"Animation", "Children", "Romance"}),
    "animation_fantasy": (
        {"Animation", "Fantasy", "Children", "Adventure"},
        {"Horror", "Crime"},
    ),
    "scifi_thriller": (
        {"Sci-Fi", "Thriller", "Mystery", "Crime"},
        {"Romance", "Musical"},
    ),
    "classic_musical": (
        {"Musical", "Romance", "Drama"},
        {"Sci-Fi", "Horror", "Action"},
    ),
}

# Time window: 2024-06-01 .. 2025-09-01
T0 = int(datetime.datetime(2024, 6, 1).timestamp())
T1 = int(datetime.datetime(2025, 9, 1).timestamp())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default="sample-data")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    random.seed(args.seed)

    with open(os.path.join(args.data_dir, "users.jsonl")) as f:
        users = [json.loads(l) for l in f if l.strip()]
    with open(os.path.join(args.data_dir, "movies.jsonl")) as f:
        movies = [json.loads(l) for l in f if l.strip()]

    rows = []
    for u in users:
        liked, disliked = PERSONA[u["persona"]]
        for m in movies:
            if random.random() < 0.15:  # ~15% missing
                continue
            genres = set(m["genres"])
            if genres & liked:
                score = random.choice([4.0, 4.0, 4.5, 4.5, 5.0, 3.5])
            elif genres & disliked:
                score = random.choice([1.0, 1.5, 2.0, 2.0, 2.5, 3.0])
            else:
                score = random.choice([2.5, 3.0, 3.0, 3.5])
            rows.append(
                {
                    "ts": random.randint(T0, T1),
                    "user_id": u["user_id"],
                    "movie_id": m["movie_id"],
                    "rating": score,
                }
            )

    rows.sort(key=lambda r: r["ts"])

    out = os.path.join(args.data_dir, "ratings.jsonl")
    with open(out, "w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    print(f"Wrote {len(rows)} ratings -> {out}")


if __name__ == "__main__":
    main()
