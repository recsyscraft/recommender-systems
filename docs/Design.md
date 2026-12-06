# recsyscraft Design

本文档定义 recsyscraft 开源推荐系统的**业务场景、数据、模型与特征设计**。目标不是做出推荐效果 SOTA，而是让读者跑通一次完整的在线推荐链路，并看懂每个模块为什么这么拆。

---

## 1. 场景：MovieLens 电影推荐器

给定一个用户，从电影库里召回 → 排序 → 重排出 top 20 部用户没看过、但可能喜欢的电影。

系统提供内存演示、本机热门召回版、单机 Docker 三路召回版。使用仓库自带的小样例可直接启动。离线脚本也可下载 MovieLens-1M 并生成同样结构的输入数据。

```http
GET /recommend?uid=u_1&limit=20
```

正常响应包含 `code`、`message`、`data`、`meta`。候选不足时返回实际数量。调试数据需要服务端开启 debug 并传入 `debug=true`。

## 2. 数据

### 2.1 两层数据

| 层 | 规模 | 来源 | 用途 |
| --- | --- | --- | --- |
| sample-data | 10 用户 / 50 电影 / 418 条合成评分 | 仓库手写 `sample-data/` | Quick Start、教学演示、结果可预期 |
| MovieLens-1M | 6,040 用户 / 3,883 部目录电影 / 1,000,209 条评分 | GroupLens 公开下载 | 真实数据规模、可复现论文实验 |

两层共用同一套 jsonl schema（§2.2–2.4），Feeder 不感知数据来源。

### 2.2 users.jsonl

```json
{
  "user_id": "u_1",
  "age_bucket": 25,
  "gender": "M",
  "occupation": "technician"
}
```

- MovieLens-1M 原始字段：`UserID::Gender::Age::Occupation::Zip-code`。
- `age_bucket` 是 MovieLens 预分桶：1 / 18 / 25 / 35 / 45 / 50 / 56。
- `occupation` 取值 0–20，映射成字符串（teacher / engineer / student / lawyer…）。
- sample-data 里手工挑 10 个不同性别、年龄、职业的"典型用户"。

### 2.3 movies.jsonl

```json
{
  "movie_id": "m_260",
  "title": "Star Wars: Episode IV - A New Hope (1977)",
  "year": 1977,
  "genres": ["Action", "Adventure", "Sci-Fi"],
  "tmdb_id": 11,
  "imdb_id": "tt0076759"
}
```

- `genres` 取自 源数据的电影类型，排序列采用固定的 18 类词表。
- 一部电影可挂多个 genre。
- `tmdb_id` / `imdb_id` 是可空字段，来自 MovieLens CSV 版的 `links.csv`（具体覆盖率随来源数据变化）。只存 ID，**不存海报图片，也不缓存 poster_path**：展示端拿 tmdb_id 自己去取图，避免把有版权的海报或第三方 API 数据落进仓库。
- sample-data 里选 50 部经典电影，覆盖主要 genre。

### 2.4 ratings.jsonl

```json
{"ts": 964982703, "user_id": "u_1", "movie_id": "m_1196", "rating": 5.0}
```

- `rating` ∈ {0.5, 1.0, 1.5, …, 5.0}。
- 排序模型 label：**`rating >= 4.0` 为正样本（1），`rating <= 2.0` 为负样本（0）；`2.5–3.5` 忽略**。
- 召回阶段用完整评分历史排除已评分电影。

### 2.5 movie_snippets.jsonl

```json
{"movie_id": "m_1", "snippet": {"title": "Toy Story", "year": 1995,
                                "genres": ["Animation", "Children's", "Comedy"],
                                "tmdb_id": 862, "imdb_id": "tt0114709"}}
```

- `snippet` 是**展示字段**的唯一来源，与召回和排序特征分开存储。
- 存储形态：Redis 单个 HASH，`field = movie_id`，`value = snippet 的紧凑 JSON`。在线链路末尾的 `snippet_assembly` 节点按最终 movie_id 一次 HMGET 取回并覆盖候选字段。
- **扩展方式**：返回结果要加字段，只改这份数据和 `rsengine.output-fields` 白名单；召回、特征、ES、Milvus、模型都不用动。
- 只有外部 ID，没有图片；`tmdb_id` 缺失时展示端降级到占位卡。

---

## 3. 整体链路

离线脚本从用户、电影和评分数据生成用户画像、电影统计、展示 snippet、排序模型和特征列清单。Feature Server 的导入工具把画像和电影统计写入 Redis。Feeder 的 Redis 工具写入热门榜和展示 snippet，ES 和 Milvus 导入工具均以电影统计为输入。

在线链路先读取用户画像并召回候选。RS Engine 批量请求电影特征、计算交叉特征并调用 Prediction Server。引擎截取排序结果、重排，再从 Redis 组装最终展示字段。

## 4. 多路召回

RS Engine online 链路上限为 1000 个合并候选，完整 Docker 部署启用三路：

| 来源 | 输入及契约 |
| --- | --- |
| Redis 热门召回 | 读取以 `popularity_score` 为分数的全局 ZSET，键由 `POPULARITY_KEY` 指定 |
| Elasticsearch 标签召回 | 按用户 `top_genres` 匹配电影 `tags`，默认最多 200 条。缺少偏好标签时跳过。见 [索引导入](https://github.com/recsyscraft/feeder/blob/HEAD/es/README.md) |
| Milvus 向量召回 | 按共享的 27 维类型及年代编码做余弦检索，默认最多 200 条。用户没有有效坐标时跳过。见 [向量契约](https://github.com/recsyscraft/feeder/blob/HEAD/milvus/README.md) |

合并时保留候选的来源信息，使用完整评分历史过滤已评分电影。

## 5. 特征体系

Feature Server 以 gRPC 提供批量查询。Redis 的 v1 用户和电影 Hash 分别采用 `uf:{uid}` 和 `mf:{movie_id}`。RS Engine 复用画像并在线计算 5 个交叉特征，按模型列清单拼接 32 维输入。字段和顺序详见[特征说明](Features.md)。

## 6. 排序模型

`tools/train_rank.py` 训练 LightGBM 二分类模型。评分至少 4 为正样本，评分不高于 2 为负样本，中间评分不参与训练。脚本为每个有画像的用户最多采样 4 部未评分电影作为额外负样本，随后随机划分 80% 训练集和 20% 验证集。该切分与 AUC 用于教学。

Prediction Server 从 manifest 加载原生模型 `model.txt` 和列顺序 `feature_names.json`。RS Engine 通过 gRPC 发送批量特征，读取 `high_rating_probability`。样例已包含可运行制品。

## 7. 重排

在线排序最多保留 200 个候选。重排按已选电影的类型出现次数施加软惩罚，再按请求 limit 返回。该惩罚调整顺序，保留原模型分。展示字段在重排后按电影 ID 查询。

## 8. 脚本与工具

| 脚本 | 作用 |
| --- | --- |
| `tools/prepare_movielens.py` | 下载 MovieLens-1M，解压、转换成 `users.jsonl / movies.jsonl / ratings.jsonl` |
| `tools/build_user_profile.py` | 从 ratings 聚合 user feature，输出 `users_profile.jsonl` |
| `tools/build_movie_stats.py` | 从 ratings 聚合 movie stats，输出 `movie_stats.jsonl` |
| `tools/build_embeddings.py` | 生成独立离线示例使用的 64 维投影向量 |
| `tools/build_movie_snippets.py` | 从电影元数据生成展示 snippet |
| `tools/train_rank.py` | LightGBM 训练 + 导出 `model.txt` |
| `sample-data/` | 仓库自带的 10 用户 / 50 电影 / 418 条合成评分，已跑通上述脚本 |

---

## 9. 验证

按[部署指南](../deploy/README.md)启动，并用[联调检查清单](online-integration-tasklist.md)核对召回、特征、排序、降级和 Reader 代理。MovieLens-1M 的离线准备和模型训练见[工具说明](../tools/README.md)。
