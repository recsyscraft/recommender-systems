# Features

本文档列出 recsyscraft 推荐系统用到的全部特征，分三类：

1. **User Feature**：离线聚合后写入 Redis（Feature Server）；
2. **Movie Feature**：离线聚合后写入 Redis（Feature Server）；
3. **Cross Feature**：RS Engine 的 Feature Processor 在线计算，不落盘。

最终这三类特征拼成 **32 维向量**喂给 C++ Prediction Server 的 GBDT 模型。列顺序由 `feature_names.json` 定义，和 `tools/train_rank.py` 严格一致。

---

## 1. User Feature（离线聚合 → Redis）

来源：`users_profile.jsonl`，由 `tools/build_user_profile.py` 生成。
Redis key：`uf:{user_id}`，hash 结构。

| 字段 | 类型 | 生成方式 | 用途 |
| --- | --- | --- | --- |
| `user_id` | string | 来自 users.jsonl | 主键 |
| `age_bucket` | int | 来自 users.jsonl（MovieLens: 1/18/25/35/45/50/56） | demographic 特征 |
| `gender` | string | 来自 users.jsonl（M/F） | demographic 特征 |
| `occupation` | string | 来自 users.jsonl（programmer / lawyer / student…） | demographic 特征 |
| `rated_count` | int | 该用户历史评分数 | 用户活跃度 |
| `avg_rating` | float | 该用户历史平均分（0.5–5.0） | 用户打分倾向（苛刻 vs 宽松） |
| `top_genres` | list[string] | 高分（>=4）电影的 genres 按出现次数取 top 3 | ES 召回查询、cross 特征 |
| `genre_pref` | map[genre → float] | 18 类偏好权重，正总权重归一化后保留四位小数 | 核心兴趣特征 |
| `genre_vec` | list[float64] (64) | `genre_pref` 经固定随机投影矩阵映射到 64 维 | 离线示例 |
| `fav_eras` | list[string] | 高分电影的发行年代分布 top3（如 ["1990s","2000s"]） | 年代匹配 cross 特征 |
| `recent_rated_movie_ids` | list[string] | 最近 20 条评分，按时间倒序 | 画像中的近期行为摘要 |

### 1.1 genre_pref 怎么算

对每个用户，遍历他所有评分的电影：

```
weight(genre g) = Σ_{user rated movie m with g ∈ m.genres} (rating(m) - 3.0)
```

- `rating=5` → +2 加权，`rating=4` → +1，`rating=3` → 0，`rating=1` → -2；
- 负权 clipped 到 0（不喜欢的 genre 偏好就是 0，不出现负分）；
- 正总权重归一化并保留四位小数，零总权重保留全零。

### 1.2 画像中的投影向量

`genre_vec` 是 18 维 `genre_pref` 经固定高斯随机矩阵投影得到的 64 维离线字段。在线 Milvus 查询使用 `genre_pref` 和 `fav_eras` 重新编码为 27 维。

## 2. Movie Feature（离线聚合 → Redis）

来源：`movie_stats.jsonl`，由 `tools/build_movie_stats.py` 生成。
Redis key：`mf:{movie_id}`，hash 结构。

| 字段 | 类型 | 生成方式 | 用途 |
| --- | --- | --- | --- |
| `movie_id` | string | 主键 | 主键 |
| `title` | string | 来自 movies.jsonl | 展示 |
| `year` | int | 来自 movies.jsonl | 年代特征 |
| `genres` | list[string] | 来自 movies.jsonl | ES 召回、cross 特征 |
| `rating_count` | int | 全库评分数（热度） | popularity、模型特征 |
| `avg_rating` | float | 全库平均分（0.5–5.0） | 口碑、模型特征 |
| `rating_stddev` | float | 评分离散度 | 口碑一致性（高分但分化大 vs 众口一致） |
| `popularity_score` | float | `0.7 × count/max_count + 0.3 × avg_rating/5`，归一到 [0,1] | 热门召回和降级排序 |

### 2.1 Milvus 在线向量

Feeder 从 `movie_stats.jsonl` 生成 27 维电影向量，前 18 维编码电影类型，后 9 维编码年代。RS Engine 用同样的坐标和年代权重从用户画像构造查询向量。详细规则见 [Milvus 导入说明](https://github.com/recsyscraft/feeder/blob/HEAD/milvus/README.md)。`build_embeddings.py` 生成的 64 维 `movie_vectors.jsonl` 是独立离线示例产物。

## 3. Cross Feature（在线计算，不落盘）

由 RS Engine 的 Feature Processor 在拿到 `user features` + `movie features` 后实时计算。这五个特征依赖用户和候选电影，在线链路只为召回候选计算。

| 字段 | 类型 | 计算方式 | 业务含义 |
| --- | --- | --- | --- |
| `genre_match_count` | int | `len(user.top_genres ∩ movie.genres)` | 命中了几个用户主偏好 genre |
| `genre_match_ratio` | float | `genre_match_count / len(movie.genres)` | 归一化命中比例 |
| `user_genre_pref_sum` | float | `Σ user.genre_pref[g] for g ∈ movie.genres` | 该电影匹配用户兴趣的总强度 |
| `user_avg_vs_movie_avg` | float | `user.avg_rating - movie.avg_rating` | 用户打分习惯 vs 电影口碑（苛刻用户给普通电影打分 vs 宽松用户） |
| `era_match` | 0/1 | `1 if decade(movie.year) ∈ user.fav_eras else 0` | 年代是否匹配 |

> **为什么不物化**：cross feature 数量 = 用户数 × 电影数，sample-data 是 10×50=500 条还好，MovieLens-1M 是 6040×3706≈2200 万条，全量预计算会增加存储和刷新成本。

---

## 4. 最终 32 维 GBDT 输入向量

列顺序严格按 `feature_names.json`（由 `tools/train_rank.py` 导出）：

| # | 特征名 | 类别 | 来源 |
| --- | --- | --- | --- |
| 0 | `age_bucket` | user | users_profile |
| 1 | `gender_m` | user | users_profile（M=1, F=0） |
| 2 | `user_rated_count` | user | users_profile |
| 3 | `user_avg_rating` | user | users_profile |
| 4–21 | `pref_{Genre}`（18 维） | user | users_profile.genre_pref，按 GENRES 固定顺序展开 |
| 22 | `movie_year` | movie | movie_stats |
| 23 | `movie_rating_count` | movie | movie_stats |
| 24 | `movie_avg_rating` | movie | movie_stats |
| 25 | `movie_stddev` | movie | movie_stats |
| 26 | `movie_popularity` | movie | movie_stats.popularity_score |
| 27 | `genre_match_count` | cross | Feature Processor |
| 28 | `genre_match_ratio` | cross | Feature Processor |
| 29 | `user_genre_pref_sum` | cross | Feature Processor |
| 30 | `user_avg_vs_movie_avg` | cross | Feature Processor |
| 31 | `era_match` | cross | Feature Processor |

特征维度为 4 + 18 + 5 + 5 = 32，实际顺序以导出的 `feature_names.json` 为准。

### 4.1 在线拼装流程

RS Engine 对每个候选 movie：

```
1. 通过 Feature Server gRPC 获取用户画像和批量电影特征，服务端从 Redis Hash 读取字段。
2. Feature Processor:
   - 算 5 维 cross features
3. 拼成 32 维向量，按 feature_names.json 顺序
4. 批量发给 prediction-server，读取 high_rating_probability
```

---

## 5. 召回阶段特征 vs 排序阶段特征

| 阶段 | 用什么 | 为什么不用更多 |
| --- | --- | --- |
| **Recall** | 27 维用户查询向量、`user.top_genres` 和 Redis 热门榜 | 召回要快、要粗，先缩小候选集，再计算交叉特征 |
| **Rank** | 完整 32 维 + GBDT | 对召回后的有限候选进行模型打分 |
| **Rerank** | 已选结果的 genre 计数 | 按类型重复次数施加软惩罚 |
