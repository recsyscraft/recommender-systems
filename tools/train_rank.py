#!/usr/bin/env python3
"""Train a GBDT ranking model (P[rating >= 4]) and export model.txt.

Reads:
  {data_dir}/users_profile.jsonl
  {data_dir}/movie_stats.jsonl
  {data_dir}/ratings.jsonl

Writes:
  {data_dir}/model.txt        (LightGBM native model, loaded by prediction-server)
  {data_dir}/feature_names.json  (column order, used by Feature Mapping)

Usage:
    python3 tools/train_rank.py --data-dir sample-data
    python3 tools/train_rank.py --data-dir data/movielens-1m

Dependencies:
    pip install lightgbm numpy scikit-learn
"""

import argparse
import json
import os
import random
from collections import defaultdict

import numpy as np
import lightgbm as lgb
from sklearn.metrics import roc_auc_score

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
HIGH_RATING = 4.0
LOW_RATING = 2.0
NEG_PER_POS = 4  # negative sampling ratio


def decade_of(year):
    return (year // 10) * 10 if year else None


def build_feature_row(up, ms):
    """One (user, movie) -> feature vector + feature_names order."""
    # --- user side ---
    genre_pref = up["genre_pref"]
    user_vec = [
        up["age_bucket"],
        1.0 if up["gender"] == "M" else 0.0,
        up["rated_count"],
        up["avg_rating"],
    ]
    user_vec += [genre_pref[g] for g in GENRES]

    # --- movie side ---
    movie_vec = [
        ms["year"] or 0,
        ms["rating_count"],
        ms["avg_rating"],
        ms["rating_stddev"],
        ms["popularity_score"],
    ]

    # --- cross side (online Feature Processor would compute these) ---
    user_top = set(up["top_genres"])
    movie_genres = set(ms["genres"])
    genre_match_count = len(user_top & movie_genres)
    genre_match_ratio = (genre_match_count / len(movie_genres)) if movie_genres else 0.0
    user_genre_pref_sum = sum(genre_pref.get(g, 0.0) for g in movie_genres)
    user_avg_vs_movie_avg = up["avg_rating"] - ms["avg_rating"]

    user_fav_decades = {int(e.replace("s", "")) for e in up.get("fav_eras", [])}
    era_match = 1.0 if decade_of(ms["year"]) in user_fav_decades else 0.0

    cross_vec = [
        genre_match_count,
        genre_match_ratio,
        user_genre_pref_sum,
        user_avg_vs_movie_avg,
        era_match,
    ]

    return user_vec + movie_vec + cross_vec


FEATURE_NAMES = (
    ["age_bucket", "gender_m", "user_rated_count", "user_avg_rating"]
    + [f"pref_{g}" for g in GENRES]
    + [
        "movie_year",
        "movie_rating_count",
        "movie_avg_rating",
        "movie_stddev",
        "movie_popularity",
    ]
    + [
        "genre_match_count",
        "genre_match_ratio",
        "user_genre_pref_sum",
        "user_avg_vs_movie_avg",
        "era_match",
    ]
)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default="sample-data")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument(
        "--output", default=None, help="output dir for model.txt; default = --data-dir"
    )
    args = ap.parse_args()

    random.seed(args.seed)
    np.random.seed(args.seed)

    with open(os.path.join(args.data_dir, "users_profile.jsonl")) as f:
        users = {json.loads(l)["user_id"]: json.loads(l) for l in f if l.strip()}
    with open(os.path.join(args.data_dir, "movie_stats.jsonl")) as f:
        movies = {json.loads(l)["movie_id"]: json.loads(l) for l in f if l.strip()}
    with open(os.path.join(args.data_dir, "ratings.jsonl")) as f:
        ratings = [json.loads(l) for l in f if l.strip()]

    # Build labeled samples from existing ratings.
    # Positive: rating >= HIGH_RATING
    # Negative: rating <= LOW_RATING
    #   Plus: random unseen movies per positive user (implicit negative).
    X, y = [], []

    all_movie_ids = list(movies.keys())
    seen_by_user = defaultdict(set)

    for r in ratings:
        uid, mid, rating = r["user_id"], r["movie_id"], r["rating"]
        if uid not in users or mid not in movies:
            continue
        seen_by_user[uid].add(mid)
        if rating >= HIGH_RATING:
            label = 1
        elif rating <= LOW_RATING:
            label = 0
        else:
            continue
        X.append(build_feature_row(users[uid], movies[mid]))
        y.append(label)

    # Implicit negative sampling: for each user, pick unseen movies as negatives.
    # Cap to keep dataset size reasonable.
    print(
        f"Seed samples from ratings: {len(X)} " f"(pos={sum(y)}, neg={len(y)-sum(y)})"
    )

    extra_neg = 0
    for uid in users:
        seen = seen_by_user[uid]
        unseen = [m for m in all_movie_ids if m not in seen]
        if not unseen:
            continue
        n_sample = min(NEG_PER_POS, len(unseen))
        for mid in random.sample(unseen, n_sample):
            X.append(build_feature_row(users[uid], movies[mid]))
            y.append(0)
            extra_neg += 1
    print(f"Added {extra_neg} implicit negatives (unseen movies). Total: {len(X)}")

    X = np.asarray(X, dtype=np.float32)
    y = np.asarray(y, dtype=np.int32)

    # Time-based split: ratings were already sorted by ts; but after negative
    # sampling we lost the per-row ts. Use a simple random 80/20 split for the
    # demo; for serious experiments, split by user's last-rated timestamp.
    n = len(X)
    idx = np.arange(n)
    np.random.shuffle(idx)
    split = int(n * 0.8)
    tr_idx, te_idx = idx[:split], idx[split:]

    lgb_train = lgb.Dataset(X[tr_idx], y[tr_idx], feature_name=FEATURE_NAMES)
    lgb_test = lgb.Dataset(
        X[te_idx], y[te_idx], feature_name=FEATURE_NAMES, reference=lgb_train
    )

    params = {
        "objective": "binary",
        "metric": "auc",
        "learning_rate": 0.1,
        "num_leaves": 31,
        "verbose": -1,
    }
    model = lgb.train(
        params,
        lgb_train,
        num_boost_round=200,
        valid_sets=[lgb_train, lgb_test],
        valid_names=["train", "test"],
        callbacks=[lgb.early_stopping(20), lgb.log_evaluation(20)],
    )

    # Evaluation.
    te_pred = model.predict(X[te_idx])
    te_true = y[te_idx]
    auc = roc_auc_score(te_true, te_pred) if len(set(te_true)) > 1 else float("nan")
    print(f"\nTest AUC: {auc:.4f}")

    out_dir = args.output or args.data_dir
    model_path = os.path.join(out_dir, "model.txt")
    model.save_model(model_path)
    feat_path = os.path.join(out_dir, "feature_names.json")
    with open(feat_path, "w") as f:
        json.dump(
            {"feature_names": FEATURE_NAMES, "num_features": len(FEATURE_NAMES)},
            f,
            indent=2,
        )

    print(f"\nSaved model -> {model_path}")
    print(f"Saved feature schema -> {feat_path}")


if __name__ == "__main__":
    main()
