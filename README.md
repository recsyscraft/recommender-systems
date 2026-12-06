# RecSysCraft

推荐系统工程教学项目，包含独立内存 demo 和多服务在线链路。


## 场景

**电影推荐器（基于 MovieLens）**：给定一个用户，从电影库里召回、排序、重排，返回最多 20 部未评分电影。

两层数据：仓库自带手写小数据（~10 用户 / ~50 电影）做 Quick Start；同时提供脚本一键下载 [MovieLens-1M](https://grouplens.org/datasets/movielens/) 转成相同 schema，作为真实规模档。

详细设计见 [docs/Design.md](./docs/Design.md)，特征说明见 [docs/Features.md](./docs/Features.md)：

- 业务场景与数据 schema（users / movies / ratings）
- 三路召回：Redis 热门 / Elasticsearch genres 倒排 / Milvus 内容向量（共享的 27 维类型及年代编码）
- 特征体系：user feature（离线聚合）、movie feature（离线聚合）和 cross feature（在线计算）
- 排序模型：GBDT（LightGBM 导出，C++ Prediction Server 加载，预留 ONNX Runtime 替换点）
- 数据准备脚本：`prepare_movielens.py`、特征聚合、展示字段生成和模型训练

## 模块

| 模块 | 语言 | 职责 |
| --- | --- | --- |
| [rs-engine](https://github.com/recsyscraft/rs-engine) | Java | 主控流程：Traffic Splitter、Recall Manager、Feature Fetch、Rank、Rerank |
| [prediction-server](https://github.com/recsyscraft/prediction-server) | C++ | GBDT 打分引擎，预留 ONNX Runtime 替换点 |
| [feature-server](https://github.com/recsyscraft/feature-server) | Java | user / movie feature 存取（Redis 封装），窄接口 |
| [feeder](https://github.com/recsyscraft/feeder) | Java | 把离线 jsonl 数据灌入 Redis / ES / Milvus 的 CLI |
| [reader](https://github.com/recsyscraft/reader) | TypeScript / React | 推荐结果、用户画像与逐条 debug 信息可视化 |

多服务目标的外部依赖：**Redis、Elasticsearch、Milvus**。独立内存 demo 无需这些服务。

第一次运行可按[使用指南](docs/USAGE.md)完成克隆、依赖安装、样例验证和 MovieLens 1M 三路召回。

## 当前可运行：单服务电影 demo

rs-engine 已提供内存电影教学示例（10 用户、50 电影、418 条合成评分），先过滤完整已评分历史，再召回与确定性排序。
在 rs-engine 仓库运行：

```bash
./mvnw verify
java -jar target/rs-engine-1.0-SNAPSHOT.jar --spring.profiles.active=demo
curl 'http://localhost:8080/recommend?uid=u_1&limit=3&debug=true&exp=movie_personalized'
curl 'http://localhost:8080/recommend?uid=u_1&scene=movies_multi&limit=3&debug=true&exp=multi_control'
```

Windows 构建使用 `mvnw.cmd verify`。接口统一 uid，普通响应为 code/message/data/meta。调试字段需 `debug=true`，且引擎需启用 debug。
候选不足如实少返回，例如 u_1 已评分 43 部，limit=20 时返回 7 部；不补已评分影片。
RecallManager 已提供并行多源、超时、去重、配额与熔断扩展点，`movies_multi` 示例使用内存源。
HTTP 请求使用 `uid`；离线数据中的用户标识字段为 `user_id`，导入与服务适配层负责映射。

## 多服务运行

将本仓库和表中的五个服务仓库放在同级目录，在本仓库执行：

```bash
./recsys local prepare
./recsys local up
# 或启动含三路召回的单机容器版
./recsys docker up
```

本机轻量版使用 Redis 热门召回，容器版增加 Elasticsearch 标签召回和 Milvus 向量召回。两种模式都调用 Feature Server 取特征、调用 Prediction Server 打分。页面默认位于 <http://127.0.0.1:5173>。依赖、验收、日志、停止和多机器配置见[部署指南](deploy/README.md)。

## 贡献与许可

开发与验证见 [CONTRIBUTING.md](CONTRIBUTING.md)。代码采用 [MIT](LICENSE)，样例及下载数据的来源说明见 [THIRD_PARTY.md](THIRD_PARTY.md)。
