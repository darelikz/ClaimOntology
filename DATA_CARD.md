# Data Card — ClaimOntology 合成演示数据

## 数据集概览

| 数据集 | 路径 | 规模 | 说明 |
|---|---|---:|---|
| 某安认证参数口径案件 | `data/pingan_demo/` | 22 案 | 20 案 + 医保罚则 0.6 案、annual_limit binding 案；金标准已由虚拟审核人“审核员1”确认；`review/review_sheet.csv` 记录确认过程；`input/` 与 `gold/` 隔离 |
| 认证规则发布包 | `data/real-releases/real-terms-3a7c3845e2b1/` | 6 条规则 | 某安 e生保（2023）6 类规则，含 `TBOX/ABOX/SHACL/RuleSpec` 产物与 SHA-256 |
| 评测摘要 | `docs/reports/evaluation-certified.json` | 22 案摘要 | 只作回归展示；`accuracy_reporting_allowed: true` 仅指内部合成回归，不代表真实理赔准确率 |
| 模型对照 | `docs/reports/model-comparison.json` | 1 文档 × 2 可用模型 | 单文档单次运行；`tev1:4b` 为 decision 模型，不适用同 Schema 抽取 |

仓库**不包含**：真实患者/客户数据、原始条款 PDF/xls、医保目录 PDF、`download/` 原始文件、`data/catalog/` 行业产品目录（均被 `.gitignore` 排除）；也未包含通用 demo 数据集与内部工作文档。

## 数据来源

- 合成案件：`claimguard generate-pingan-demo` 确定性生成（seed 可复现），费用与机构均为项目自编演示值，不代表真实市场价格。
- 真实条款规则基线：基于公开披露的保险条款 PDF 解析；原文与页码/坐标锚点在本地 `download/` 保留，不随仓库分发。详见 `docs/data-sources.md`。
- 医学术语/目录：ICD-10 国家临床版 2.0、国家医保药品目录（2026）、中保协示范条款与特药清单——仅本地解析使用，不随仓库分发；解析产物在运行时进入本地 SQLite 知识库。

## 隐私与合成性声明

- 所有案件、患者、医院与费用均为程序生成的合成数据，不含任何真实客户/患者信息。
- `审核员1` 为演示用虚拟审核人；该确认不构成独立人工复核。
- `data/pingan_demo/MANIFEST` 与 `gold_standard.json` 中记录的 `notes` 明确登记了已知缺口：年度限额分项口径与医院排除机构未建模。

## 已知限制

1. 年度限额按一般医疗 200 万元参与理算；特定疾病 200 万元分项与保证续保期间 800 万元总限额未参与理算。
2. 医院范围的特需部/VIP/国际部由 `department == 普通部` 逻辑覆盖；疗养院、护理院、康复机构等排除机构未映射到理算器。
3. 模型对比为单文档、单次运行结果（`ornith-1.5:9b` 覆盖 6/6 类，`gemma4:e2b-mlx` 1/6 类），不等同生产准确率。
4. 评测是内部合成回归（demo 与 certified 双口径），不是真实保险理赔准确率；独立人工复核未完成。

## 许可

本仓库内自编合成数据与代码以 [Apache-2.0](LICENSE) 发布。第三方公开文件的来源与使用边界见 [docs/data-sources.md](docs/data-sources.md)。
