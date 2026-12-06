# tools

离线数据处理脚本。示例命令在仓库根目录执行。数据生成、聚合和训练通过 `--data-dir` 指定输入目录，MovieLens 下载通过 `--out-dir` 指定输出目录。

## 依赖

| 脚本 | 依赖 |
| --- | --- |
| `generate_sample_ratings.py` | 标准库，无 |
| `build_user_profile.py` | 标准库，无 |
| `build_movie_stats.py` | 标准库，无 |
| `build_movie_snippets.py` | 标准库，无 |
| `build_embeddings.py` | 标准库，无 |
| `prepare_movielens.py` | 标准库，无（urllib 下载） |
| `train_rank.py` | **lightgbm、numpy、scikit-learn**（见下方安装命令） |

安装训练依赖（仅 train_rank.py 需要）：

```bash
pip install lightgbm numpy scikit-learn
```

## 脚本列表

| 脚本 | 输入 | 输出 | 说明 |
| --- | --- | --- | --- |
| `generate_sample_ratings.py` | users.jsonl, movies.jsonl | ratings.jsonl | 按 persona 生成示例评分（仅 sample-data 用） |
| `build_user_profile.py` | users.jsonl, movies.jsonl, ratings.jsonl | users_profile.jsonl | 聚合用户特征（genre_pref / top_genres / fav_eras / recent_ids） |
| `build_movie_stats.py` | movies.jsonl, ratings.jsonl | movie_stats.jsonl | 聚合电影统计（count / avg / stddev / popularity） |
| `build_movie_snippets.py` | movies.jsonl | movie_snippets.jsonl | 生成展示 snippet（title / year / genres / tmdb_id / imdb_id），供在线链路最后组装返回 |
| `build_embeddings.py` | movies.jsonl, movie_stats.jsonl | movie_vectors.jsonl | 生成离线示例用的 64 维电影投影向量 |
| `prepare_movielens.py` | 网络下载 ml-1m.zip + links.csv | users/movies/ratings.jsonl | 下载 MovieLens-1M 并转成相同 schema，movies 额外补 tmdb_id / imdb_id（取自 CSV 版 links.csv，可空） |
| `train_rank.py` | users_profile, movie_stats, ratings | model.txt, feature_names.json | LightGBM 二分类，P[rating >= 4] |

## 一键跑通 sample-data 离线流程

```bash
cd recommender-systems
python3 tools/generate_sample_ratings.py --data-dir sample-data
python3 tools/build_user_profile.py     --data-dir sample-data
python3 tools/build_movie_stats.py      --data-dir sample-data
python3 tools/build_movie_snippets.py   --data-dir sample-data
python3 tools/build_embeddings.py       --data-dir sample-data
```

跑完后 `sample-data/` 下会有：

```
users.jsonl            # 原始用户
movies.jsonl           # 原始电影
ratings.jsonl          # 原始评分
users_profile.jsonl    # → 灌入 Redis (Feature Server user)
movie_stats.jsonl     # → 灌入 Redis (Feature Server movie) + Redis popular zset
movie_snippets.jsonl  # → 灌入 Redis (展示 snippet hash，在线最后组装返回)
movie_vectors.jsonl   # 可选离线投影示例
```

Feature Server 导入画像和电影统计。Feeder 用电影统计和 snippet 导入热门榜、展示字段及召回索引。在线 Milvus 导入器从电影统计直接计算 27 维向量。

## 切到真实数据（MovieLens-1M）

```bash
# 1. 下载并转 schema（~6 MB zip，输出到 data/movielens-1m/）
#    同时会从 ml-25m.zip 用 HTTP Range 只取 links.csv（约 1.3 MB），
#    给 movies.jsonl 补 tmdb_id / imdb_id 两列；--links none 可跳过
python3 tools/prepare_movielens.py --out-dir data/movielens-1m

# 2. 跑同样的聚合脚本
python3 tools/build_user_profile.py   --data-dir data/movielens-1m
python3 tools/build_movie_stats.py     --data-dir data/movielens-1m
python3 tools/build_movie_snippets.py  --data-dir data/movielens-1m
python3 tools/build_embeddings.py      --data-dir data/movielens-1m

# 3. 训练 GBDT 模型（需要 pip install lightgbm numpy scikit-learn）
python3 tools/train_rank.py            --data-dir data/movielens-1m
```

训练输出：

- `model.txt`：LightGBM 原生模型文件，C++ prediction-server 直接加载；
- `feature_names.json`：特征列顺序（32 列），用于在线 Feature Mapping。

## 设计约定

- **确定性**：所有随机种子固定（投影矩阵 seed=20250101，评分 seed=42），同样的输入产出同样的输出，便于测试对比。
- **Schema 对齐**：特征字段及在线使用方式见[特征说明](../docs/Features.md)。模型列顺序以随模型导出的文件为准。
- **无第三方依赖**：除训练脚本外，数据准备脚本只用 Python 标准库；`train_rank.py` 是唯一需要 lightgbm 的脚本。
