# 第三方与数据来源

项目代码采用 MIT（见 LICENSE），该许可证不替代外部数据和依赖的使用条件。

sample-data 的用户 persona 与评分为合成教学数据。模型由配套训练脚本生成；电影标题、年份、类型及外部 ID 是展示元数据，不包含海报、影片或实际用户评分。复制这些资产到其他仓库时应保留来源及项目许可证。

tools/prepare_movielens.py 按需下载 GroupLens MovieLens 数据；下载结果位于被忽略的 data/，不随本仓库分发。使用和再分发前须阅读下载包中的原始许可及使用条件，不能仅依据本项目 MIT 许可证。

训练依赖 LightGBM、NumPy、scikit-learn，分别遵循其自身许可证。向量由电影属性的固定随机投影生成，当前不包含 Tag Genome 数据。
