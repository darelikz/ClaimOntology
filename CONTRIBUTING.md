# Contributing

感谢关注 ClaimOntology。欢迎 Issue 与 Pull Request。

## 开发环境

```bash
python3 -m pip install -e '.[dev,web]'
PYTHONPATH=src python -m pytest tests/ -q
```

- 测试不依赖 `download/` 原始文件（缺失时自动 skip）；
- 不要提交 `.env`、真实密钥或任何真实客户/患者数据；
- 合成数据与评测口径的修改请同步更新 `DATA_CARD.md` 与 `docs/reports/`；
- 规则/条款相关改动请保留来源页码、坐标与 SHA-256 证据链；
- 提交前请跑完整测试并说明变更范围。

## 报告问题

请提供可复现步骤、期望/实际结果，以及（如适用）相关命令行与最小样例。安全问题请按 `SECURITY.md` 私下联系。
