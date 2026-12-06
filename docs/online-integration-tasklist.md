# 多服务联调检查清单

各仓库按同级目录放置。详细配置与启动命令见 [rs-engine 在线链路说明](https://github.com/recsyscraft/rs-engine/blob/HEAD/docs/p8-movielens-online.md)、[Feeder](https://github.com/recsyscraft/feeder/blob/HEAD/README.md) 和各服务 README。

## 数据与服务

- [ ] 使用 tools 准备离线数据，确认模型与 feature_names.json 同版本，输入为 32 维。
- [ ] 导入 Redis 特征、热门榜及展示 snippet；导入器使用独立测试数据库和键空间。
- [ ] 启动 Feature Server，检查用户及电影批量查询、缺失实体状态和版本白名单。
- [ ] 启动 Prediction Server，检查模型元数据、特征顺序和预测结果。
- [ ] 按需导入 Elasticsearch 标签索引和 Milvus 内容向量，并检查索引、collection 及向量维度。
- [ ] 启动 rs-engine online 配置，核对各服务地址、超时、特征及模型版本。
- [ ] 启动 reader，通过同源代理访问 rs-engine。

## 推荐链路验收

- [ ] 已评分电影不出现在推荐结果中；不足 limit 时不补已评分电影。
- [ ] 不同用户的结果与画像、模型输入一致。
- [ ] 多源召回去重后保留全部召回来源及各源分数。
- [ ] 模型预测成功时，debug 返回模型版本及实际特征输入。
- [ ] 特征或推理失败时，响应明确标记降级，热度分不冒充模型预测。
- [ ] 首次请求与热请求分别记录状态和耗时，避免把启动期间的降级结果当作模型基线。
- [ ] reader 在 DEBUG_DISABLED 时去掉参数重试一次，仍能显示推荐列表。

## 环境验证

- 通过[统一启动入口](../deploy/README.md)运行对应模式的启动检查。
- 冷请求连接初始化与 deadline 配置验证。
- 每个环境独立维护地址、端口和凭据，不在公共文档记录个人机器及登录配置。
