# 贡献指南

使用 Python 3.11 或以上。在临时数据副本上运行脚本，避免无意覆盖已提交的样例：

```sh
cp -R sample-data /tmp/recsyscraft-sample
python3 tools/generate_sample_ratings.py --data-dir /tmp/recsyscraft-sample
python3 tools/build_user_profile.py --data-dir /tmp/recsyscraft-sample
python3 tools/build_movie_stats.py --data-dir /tmp/recsyscraft-sample
python3 tools/build_movie_snippets.py --data-dir /tmp/recsyscraft-sample
python3 tools/build_embeddings.py --data-dir /tmp/recsyscraft-sample
```

训练依赖及步骤见 [tools/README.md](tools/README.md)。Python 格式使用 Black。
提交数据 schema 或模型变更时，同时更新特征契约和下游服务说明；不要提交下载的 MovieLens 数据、真实用户数据或本地凭据。
Issue 和 Pull Request 请包含复现命令、预期结果及验证记录。
