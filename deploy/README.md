# 系统启动与部署

本仓库和五个配套服务仓库放在同级目录，入口为 recommender-systems/recsys。支持 macOS / Linux；本机命令需要 Python 3.9+，当前不支持 Windows 原生进程管理。

首次使用请参阅[使用指南](../docs/usage.md)，其中包含样例验证和 MovieLens 1M 导入的完整步骤。

## 本机轻量版

准备 JDK 11/17、Maven、CMake 3.20+、C++17 编译器、gRPC / Protobuf / nlohmann-json、Node 22 与 npm、Redis 7（redis-server、redis-cli）。依赖安装见各服务 README。脚本不自动安装系统依赖。

在 recommender-systems 目录运行：

```sh
./recsys local prepare
./recsys local up
./recsys local status
./recsys local check
./recsys local logs
./recsys local down
```

首次 up 若没有预测服务产物会自动 prepare。修改源码后显式 prepare 重新构建。浏览器打开 http://127.0.0.1:5173。

启动 Redis → 导入特征、热门榜及 snippet → feature-server / prediction-server → rs-engine → reader，最后用 u_1 进行非空、无降级推荐检查。仅使用 Redis 热门召回，仍然执行真实模型排序；不启动 ES / Milvus。

默认端口为 Redis 6379、Feature 9090、Prediction 50051、Engine 8080、Reader 5173。可用 RECSYS_REDIS_PORT、RECSYS_FEATURE_PORT、RECSYS_PREDICTION_PORT、RECSYS_ENGINE_PORT、RECSYS_READER_PORT 覆盖端口；up 和 check 使用同一组环境变量。占用任一端口时，在启动前报错，不停止其他服务。日志、进程记录、Redis 持久化数据及样例副本放在被忽略的 .runtime/。down 只停止记录的匹配进程组，保留数据；启动失败自动停止本次服务。不要在服务运行时删除 .runtime/。

prepare 从 sample-data 复制数据，不下载 MovieLens、不训练模型。当前模式限定匹配的样例模型 v1，不支持直接替换真实数据路径。每次 up 重导入这份样例，供开发联调使用；不连接现有 Redis。

## 单机 Docker 完整版

需要 Docker Engine / Docker Desktop 和 Compose V2；本机无须安装 Java、Node、Redis 或 C++ 构建依赖。

```sh
./recsys docker check    # 校验 Compose 配置
./recsys docker up       # 自动构建缺失镜像、启动并等待推荐验收
./recsys docker status
./recsys docker logs
./recsys docker down
```

首次构建需要下载构建依赖和基础镜像。`up` 复用已有镜像；修改源码后先运行 `./recsys docker prepare` 显式重建，再执行 `up`。可用 `RECSYS_PROJECT` 指定独立 Compose 项目名及数据卷命名空间。宿主机端口可用 `RECSYS_REDIS_PORT`、`RECSYS_FEATURE_PORT`、`RECSYS_PREDICTION_PORT`、`RECSYS_ENGINE_PORT`、`RECSYS_READER_PORT`、`RECSYS_ES_PORT`、`RECSYS_MILVUS_PORT` 覆盖；容器内部地址与端口不变。所有管理命令需使用同一组环境变量。例如代理占用 9090 时，设置 `export RECSYS_FEATURE_PORT=19090`。默认端口只绑定回环地址，页面同样为 http://127.0.0.1:5173。包含 Redis、ES、Milvus（含 etcd、MinIO）、初始化任务和四个应用服务。三路召回均开启。reader 使用 Nginx 提供静态页面及 /api 代理。

初始化任务等待存储服务可用，导入匹配样例；Redis 和向量写入可重复执行，ES Bulk 响应会检查 errors。任务成功后才启动 feature-server 和 engine。初始化完成后把数据指纹写入 Redis。初始化任务再次运行时，若样例指纹、ES 文档数量和 Milvus collection 均匹配，则跳过导入；后端缺失时重新初始化。down 保留所有命名卷，重新 up 时也会复用相同数据。修改导入契约时需升级 init.py 中的指纹版本；更换完整数据快照应使用新索引、collection 和数据版本，不依赖 upsert 清理旧实体。不要把此初始化任务用于生产数据目录。

所有镜像版本可在 compose.yaml 检查；可通过 REDIS_IMAGE、ES_IMAGE、ETCD_IMAGE、MINIO_IMAGE、MILVUS_IMAGE 指定环境已验证的版本或镜像地址。更换版本后需要重新验收，不保证任意版本兼容。默认使用已联调验证的 Elasticsearch 8.19.1 与 Milvus 2.6.17 standalone 拓扑，参考其官方 Compose 文档：https://blog.milvus.io/docs/v2.6.x/install_standalone-docker-compose.md 。Apple Silicon 上能否原生运行完整存储镜像取决于对应镜像的架构支持；本机轻量版不受此限制。当前部署不提供集群高可用、TLS 或自动备份。

## 多机器 Docker

控制机安装 Ansible，目标机预装 Docker 与 Compose V2，部署用户具备 Docker 权限，并预先创建其可写的 /opt/recsyscraft 目录。各机器使用可互访的私网地址，SSH 登录由使用者配置。

```sh
cd deploy
cp inventory.example.ini inventory.ini
# 编辑 storage / compute / app 的地址和 ansible_user
../recsys cluster check
../recsys cluster up
../recsys cluster status
../recsys cluster logs
../recsys cluster down
```

每个角色当前限定一台机器，可在同一台机器合并角色。storage 放 Redis / ES / Milvus，compute 放 Feature / Prediction，app 放 Engine / Reader。控制机打包同级仓库源码（排除 Git、构建目录及本地数据），分发后在目标机构建镜像。初始化、计算服务、应用依次启动，最后检查推荐与页面。

私网需允许 storage 的 6379/9200/19530、compute 的 9090/50051、app 的 8080；用户通过 app:5173 访问 reader。配置在目标机 deploy/.env，不使用跨主机的 Compose 服务名。部署为可信私网教学环境，禁止直接暴露无鉴权存储端口到公网。

维护时在各节点 /opt/recsyscraft/recommender-systems/deploy 下执行 docker compose ps / logs / down。down 保留该节点数据卷。此版本通过源码构建分发，不提供镜像仓库推送、滚动发布或多副本调度。

## 验证范围

单机 Docker 的 `up` 检查推荐响应非空、状态为 `SUCCESS`，并等待 Reader 页面可访问。三路召回、32 维特征、已评分过滤、limit、调试字段和 Reader 代理可按[联调清单](../docs/online-integration-tasklist.md)进一步验收。多机器配置尚未经过跨主机运行验收。CI 的轻量隔离测试见 tests/test_launcher.py。首次使用完整部署时，应确认 debug 中存在三路召回事件且 ranking.fallback=false。
