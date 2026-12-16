# 数据来源与使用说明

整理日期：2026-12-15（纯净公开版）

## 1. 仓库内数据（全部为合成 / 自编产物）

本仓库只包含**生成后的演示数据**，不含任何真实客户、患者或保单信息：

| 路径 | 内容 | 生成方式 |
|---|---|---|
| `data/pingan_demo/` | 某安 e生保认证参数口径 22 案（20 案 + 医保罚则 0.6 案 + annual_limit binding 案），含 `input/`、`gold/gold_standard.json` 与 `review/review_sheet.csv` | `claimguard generate-pingan-demo`，后用参考理算器生成候选并经虚拟审核人“审核员1”确认 |
| `data/real-releases/real-terms-3a7c3845e2b1/` | 某安 e生保（2023）6 条认证规则发布包（TBOX/ABOX/SHACL/RuleSpec，含原文页码与 SHA-256） | `claimguard publish-reviewed-rules --document pingan` |
| `sample_data/pdf_claims/` | 6 份可上传的合成理赔 PDF 样例 | 项目自编 |
| `docs/reports/` | 认证口径评测摘要与模型对比结果（内部合成回归，不代表生产准确率） | `claimguard evaluate-cases` / `compare-models` |

所有案件、金额、机构与审核签署均为项目自编合成内容；`审核员1` 是演示用虚拟审核人，不是独立人工复核。

## 2. 可选本地原始文件（不随仓库分发）

以下原始文件受各自来源条款约束，**不提交到仓库**；如需重跑完整解析/基线流程，请自行放入本地 `download/`：

| 本地文件（`download/`） | 官方来源 | 用途 |
|---|---|---|
| `平安健康_平安e生保互联网长期医疗保险（费率可调）条款_2023.pdf` | [公司披露入口](https://health.pingan.com/P/pubInfoDisclosure?menuName=public_information_disclosure&tagId=9799832789158199573&menuId=8070450532247959101&secondMenuId=17870283321406128404)、[PDF](https://iobs-download-jkx-sz.pingan.com.cn/download/pah-ows-dmz-prd/56b6a34ca286485e9e5b9be1bee4021d) | 某安主线条款解析、人工基线、认证发布 |
| `中保协_一般商业医疗保险（短期）示范条款_2026.pdf` | [中保协下载页](https://www.iachina.cn/art/2026/11/10/art_94_109389.html) | 产品知识库（128 条示范条款条目） |
| `中保协_一般商业医疗保险（长期）示范条款_2026.pdf` | [中保协下载页](https://www.iachina.cn/art/2026/11/10/art_94_109391.html) | 同上 |
| `中保协_商业健康保险药品保障推荐清单（第一版）_2026.pdf` | 短期条款下载页附件 | 58 款特药通用名/商品名/适应症（`drug_catalog.py`） |
| `国家基本医疗保险生育保险和工伤保险药品目录（2026年）.pdf`、`商业健康保险创新药品目录（2026年）.pdf` | 国家医保局 医保发〔2026〕29号（2026-11-14 发布，2027-01-01 执行），经[海口市医保局转载页](https://ybj.haikou.gov.cn/hksybj/zcwj/202612/a20d3c192a634b58bd5bab0d14cf9448/)下载 | 医保目录 3,929 条（含限定支付范围）与商保创新药 28 条 |
| `疾病分类与代码国家临床版2.0.xls` | 国家卫健委《疾病分类与代码国家临床版 2.0》，经[福建省卫健委转载页附件](https://wjw.fujian.gov.cn/jggk/csxx/yzc/gzdt_33135/202106/P020210603544738447753.xls)下载 | ICD-10 34,708 条（编码校验、层级回溯） |

> 公开可下载不等于允许任意再分发。原始 PDF/XLS 仅保存在本地，仓库只保留解析脚本与合成数据；对外发布衍生数据前请另查授权要求。原始文件缺失时，相关测试自动 skip，演示核心链路不受影响。

## 3. 解析与核对命令

```bash
claimguard prepare-baselines --download-dir download --output build/baselines
claimguard publish-reviewed-rules --document pingan --output build/real-releases
CLAIMGUARD_RULE_SOURCE=certified claimguard evaluate-cases --dataset data/pingan_demo --output build/pingan-evaluation
```

`download/` 下原始文件仅在本地使用；详见 `README.md` 的数据边界声明与 `DATA_CARD.md`。
