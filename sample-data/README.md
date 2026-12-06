# sample-data

recsyscraft 最小可运行示例数据。10 个用户、50 部电影、418 条评分，规模小到一眼能看懂，偏好拉得足够开，用来验证"换用户 → 推荐结果明显不同"。

## 文件

| 文件 | 行数 | 说明 |
| --- | --- | --- |
| `users.jsonl` | 10 | 用户元数据（age_bucket / gender / occupation / persona） |
| `movies.jsonl` | 50 | 电影元数据（title / year / genres） |
| `ratings.jsonl` | 418 | 评分记录（ts / user_id / movie_id / rating 0.5–5.0） |

## Persona 设计

每个用户有明确偏好，评分由脚本按 persona 生成：

| user | persona | 偏好 genre | 排斥 genre |
| --- | --- | --- | --- |
| u_1 | scifi_action | Sci-Fi / Action / Adventure | Romance / Comedy |
| u_2 | romance_comedy | Romance / Comedy / Drama | Sci-Fi / Action |
| u_3 | drama_crime | Crime / Drama / Mystery / Thriller | Animation / Musical |
| u_4 | classic_drama | Drama / War | Sci-Fi / Horror |
| u_5 | scifi_action | 同 u_1（18 岁版本） | 同 u_1 |
| u_6 | war_history | War / Action / Drama | Animation / Romance |
| u_7 | animation_fantasy | Animation / Fantasy / Children / Adventure | Horror / Crime |
| u_8 | scifi_thriller | Sci-Fi / Thriller / Mystery / Crime | Romance / Musical |
| u_9 | classic_musical | Musical / Romance / Drama | Sci-Fi / Action |
| u_10 | romance_comedy | 同 u_2（18 岁版本） | 同 u_2 |

## 验证偏好（按 genre 平均分）

```
u_1: Sci-Fi=4.30, Action=4.35, Adventure=4.45 | Romance=1.57, Comedy=1.83
u_2: Romance=4.36, Comedy=4.50              | Sci-Fi=1.75, Action=1.75
u_9: Romance=4.22, Drama=4.19               | Sci-Fi=2.19
```

这些统计描述评分偏好。验证推荐时还要核对完整历史过滤、候选数量和所选策略。

## 重新生成

在仓库根目录执行以下命令，按 persona 规则重新生成评分。更新后按[离线工具指南](../tools/README.md)重新生成派生特征和模型。

```bash
python3 tools/generate_sample_ratings.py
```


## 切到真实数据

离线流程可使用转换成同一基础 schema 的 MovieLens-1M：

```bash
python3 tools/prepare_movielens.py --out-dir data/movielens-1m
```

它会下载 MovieLens-1M 并转成同样的 `users.jsonl / movies.jsonl / ratings.jsonl`，下载数据保存在独立的 data/movielens-1m 目录，不覆盖仓库中的合成样例。
