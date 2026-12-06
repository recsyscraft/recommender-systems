# RecSysCraft 使用指南

先用自带样例验证本机的推荐链路，再下载 MovieLens 1M、生成特征和模型，最后用 Docker 跑 Redis 热门、Elasticsearch 标签、Milvus 向量三路召回。以下命令适用于 macOS 和 Linux，克隆完成后的命令均在 `recommender-systems` 根目录执行。

## 1. 克隆仓库

将六个仓库放在同一个父目录下，保留默认目录名。启动脚本和 Docker 构建会按相对路径查找其他仓库。

```bash
mkdir -p recsyscraft
cd recsyscraft
for repo in recommender-systems feature-server feeder prediction-server reader rs-engine; do
  git clone "https://github.com/recsyscraft/${repo}.git"
done
cd recommender-systems
```

| 仓库 | 职责 |
| --- | --- |
| `recommender-systems` | 启动脚本、部署配置、样例数据和离线处理工具 |
| `feature-server` | 导入 Redis 特征，提供用户和电影特征的 gRPC 查询 |
| `feeder` | 写入 Redis 热门榜和展示数据，构建 Elasticsearch 索引和 Milvus collection |
| `prediction-server` | 加载 LightGBM 模型，提供批量打分 |
| `rs-engine` | 编排召回、特征获取、排序和重排，提供推荐 API |
| `reader` | 用网页展示推荐结果、用户画像和候选诊断 |

## 2. 手工安装依赖

- **共用工具**：Git、Python 3.11 或以上、curl。构建和首次下载需要网络。
- **本机轻量版**：JDK 11 或 17、Maven、CMake 3.20 或以上、支持 C++17 的编译器及构建工具、gRPC、Protobuf 及其代码生成工具、nlohmann-json、Node.js 22 与 npm、Redis 7 的 `redis-server` 和 `redis-cli`。Feature Server 和 RS Engine 自带 Maven Wrapper，Feeder 的本机构建仍需要 `mvn`。
- **Docker 版**：Docker Desktop 或 Docker Engine，以及 Docker Compose V2。Java、Node、C++ 和存储服务由容器镜像提供。宿主机仍需要 Python 下载数据和训练模型。
- **训练模型**：在第 4 节的 Python 虚拟环境中安装 LightGBM、NumPy 和 scikit-learn。运行仓库自带的样例模型可以跳过这一步。

C++ 依赖的安装命令见 [Prediction Server 快速启动](https://github.com/recsyscraft/prediction-server/blob/HEAD/README.md#快速启动)。端口、日志目录和平台限制见[部署指南](../deploy/README.md)。

## 3. 构建样例并启动本机轻量版

`sample-data/` 已包含 10 个用户、50 部电影、合成评分、派生特征和配套的 `v1` 模型。可以直接运行。首次学习离线流程时，可先用脚本重新生成样例评分、画像、电影统计和展示字段：

```bash
python3 tools/generate_sample_ratings.py --data-dir sample-data
python3 tools/build_user_profile.py --data-dir sample-data
python3 tools/build_movie_stats.py --data-dir sample-data
python3 tools/build_movie_snippets.py --data-dir sample-data
```

上述命令写入仓库内的样例文件。使用原始样例和默认参数即可配合随附模型运行。如果更改评分、数据或特征定义，应重新训练模型并保持模型和特征列清单配套。

```bash
./recsys local prepare
./recsys local up
./recsys local check
curl -fsS 'http://127.0.0.1:8080/recommend?uid=u_1&limit=3&debug=true' | python3 -m json.tool
```

`prepare` 构建应用并复制样例到 `.runtime/data/`。首次 `up` 缺少 Prediction Server 产物时也会自动准备。服务起来后打开 <http://127.0.0.1:5173>，用默认的 `u_1` 查询。可在响应中检查 `code=OK`、`meta.status=SUCCESS`、非空的 `data.items` 和候选的 `debug.ranking.fallback=false`。这个模式使用 Redis 热门召回，并调用真实模型打分。

如果默认端口被占用，先按部署指南设置相应的 `RECSYS_*_PORT`。用 `./recsys local logs` 查看失败原因。验证完用 `./recsys local down` 停止本机服务，为下文的容器释放端口。

## 4. 下载 MovieLens 1M，生成特征并训练模型

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install lightgbm numpy scikit-learn

DATA_DIR=data/movielens-1m
python tools/prepare_movielens.py --out-dir "$DATA_DIR"
python tools/build_user_profile.py --data-dir "$DATA_DIR"
python tools/build_movie_stats.py --data-dir "$DATA_DIR"
python tools/build_movie_snippets.py --data-dir "$DATA_DIR"
python tools/train_rank.py --data-dir "$DATA_DIR"
```

下载脚本把 MovieLens 1M 转成 `users.jsonl`、`movies.jsonl` 和 `ratings.jsonl`。若要跳过外部电影 ID 映射，可给下载命令加 `--links none`，Reader 会在没有海报 ID 时显示占位图。下载数据保存在 Git 忽略的 `data/` 目录，使用条件见[数据来源说明](../THIRD_PARTY.md)。

| 输出 | 在线用途 |
| --- | --- |
| `ratings.jsonl` | 引擎加载完整评分历史，过滤用户已经评分的电影 |
| `users_profile.jsonl` | Redis 用户特征，包含 Elasticsearch 标签查询和 Milvus 向量查询所需的偏好 |
| `movie_stats.jsonl` | Redis 电影特征及热门榜、Elasticsearch 标签文档、Milvus 电影向量的输入 |
| `movie_snippets.jsonl` | Redis 展示字段，推荐结果组装时读取 |
| `model.txt`、`feature_names.json` | Prediction Server 加载的模型和 32 维输入列清单 |

Milvus 导入器直接从 `movie_stats.jsonl` 生成在线使用的 27 维向量。其他离线工具和可选的 64 维示例见[工具说明](../tools/README.md)。

## 5. 用 Docker 验证三路召回

### 先用样例验证容器环境

```bash
./recsys docker check
./recsys docker up
./recsys docker status
./recsys docker down
```

默认 Docker 配置使用 `sample-data/` 和自带的 `v1` 模型，开启 Redis、Elasticsearch 和 Milvus 三路召回。`docker check` 检查 Compose 配置，`docker up` 等待推荐 API 和 Reader 可访问。首次构建会拉取多个镜像，Apple Silicon 上的镜像架构说明见[部署指南](../deploy/README.md#单机-docker-完整版)。

### 用独立 Compose 项目加载 MovieLens 1M

为训练产物创建模型清单，再增加一份本地 Compose 配置。它让初始化容器和引擎读取同一份 MovieLens 数据，也让 Prediction Server 使用刚训练的模型。两个文件都放在 Git 忽略的目录中。

```bash
cat > data/movielens-1m/models.json <<'JSON'
{
  "models": [{
    "name": "movie_gbdt",
    "version": "ml1m-v1",
    "backend": "gbdt",
    "default": true,
    "artifact": "model.txt",
    "schema": "feature_names.json"
  }]
}
JSON

cat > data/compose.ml1m.yaml <<'YAML'
services:
  init:
    volumes:
      - ../data/movielens-1m:/data:ro
  prediction:
    entrypoint: ["/app/prediction_server", "/data/models.json", "0.0.0.0:50051"]
    volumes:
      - ../data/movielens-1m:/data:ro
  engine:
    environment:
      MODEL_VERSION: ml1m-v1
    volumes:
      - ../data/movielens-1m:/data:ro
YAML
```

Compose 根据第一份文件所在的 `deploy/` 解析挂载路径。同一个容器目标路径 `/data` 上，覆盖文件中的 MovieLens 目录替换引擎原有的样例目录。Prediction Server 以容器内非 root 用户运行，宿主机上的模型、清单和特征列文件需要允许该容器用户读取。

```bash
ml1m_compose() {
  docker compose -p recsyscraft-ml1m \
    -f deploy/compose.yaml -f data/compose.ml1m.yaml "$@"
}

ml1m_compose config --quiet
ml1m_compose up -d --build
ml1m_compose ps -a
ml1m_compose logs -f init
```

`init` 等待存储就绪，导入 Redis 特征、热门榜及展示字段，把电影标签导入 Elasticsearch，再写入 Milvus 向量。首次导入完成时会输出 `Sample imports completed`，随后正常退出。若相同数据已导入，也可能提示跳过。使用不同的 Compose 项目名可将这套数据卷与样例版隔离。退出日志查看可按 Ctrl-C，服务会继续运行。

### 验收与停止

```bash
curl -fsS 'http://127.0.0.1:8080/health'
curl -fsS 'http://127.0.0.1:8080/recommend?uid=u_1&limit=10&debug=true' | python3 -m json.tool
```

等待 `/health` 返回 `READY`，再检查推荐响应：

- `code` 为 `OK`，`meta.status` 为 `SUCCESS`，候选数大于零且不超过 `limit`。
- 顶层 `debug.recall_events` 可查看三路召回的运行情况。某个用户在一路中的命中数可以为零，最终候选还会经过过滤和去重。
- 电影的 `debug.ranking` 中，确认 `fallback=false`，`features` 含 32 个实际输入列。
- 打开 <http://127.0.0.1:5173> 查询 `u_1`，检查 Reader 能经同源代理显示结果。

若 API 未就绪，执行 `ml1m_compose logs --tail=100 init feature prediction engine`，先查看导入任务和模型加载结果。运行 `ml1m_compose down` 停止这套容器。命名卷会保留，导入另一份完整数据快照时请使用新的 Compose 项目名，并确保宿主端口不冲突。

继续阅读[部署指南](../deploy/README.md)、[特征说明](Features.md)和[联调检查清单](online-integration-tasklist.md)。
