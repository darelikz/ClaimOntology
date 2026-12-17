<p align="center">
  <img src="logo.svg" alt="ClaimOntology logo" width="72" height="72">
</p>

<h1 align="center">ClaimOntology</h1>

<p align="center">证据优先的健康险核赔核验底座 —— 确定性、可追溯、可复算。</p>

[English](README.md) · [快速上手](docs/QUICKSTART.md) · [架构](docs/ARCHITECTURE.md) · [演示视频](docs/DEMO.md) · [验证证据](docs/EVIDENCE.md) · [路线图](docs/ROADMAP.md) · [CSDN 博客](https://blog.csdn.net/dare_kz/article/details/172566810)

**合成数据演示与研究工程，不是生产系统。** 不包含真实患者/客户数据，不构成真实保险理赔决定、生产核赔引擎或法律/保险意见。

ClaimOntology 把保险条款 PDF 变成**可验证、可追溯、可复算**的规则，再用确定性理算与本体语义层，为每一笔合成案件生成可审计的底稿。


> Python 包名与 CLI 命令仍为 `claimguard`；早期演示视频与截图中仍显示应用内旧名 ClaimGuard。

**条款 PDF → 确定性解析与证据锚点 → 人工复核基线 → 认证规则发布 → 合成案件核验 → 可追溯底稿 → 独立评测**

核心主张：**大模型可以辅助抽取，但金额只由 `Decimal` 确定性计算；每条规则、每个数字都能追回到原文页码、坐标与 SHA-256。**

## 观看演示视频

**产品与链路概览（2:09，中文口播 + 逐字一致的中文字幕）：** 条款规则、认证发布、四步确定性理算、可追溯底稿、本体、评测、只读 API/MCP。


https://github.com/user-attachments/assets/ac828d10-fff0-4e09-8af9-481f99c0f303

[下载概览 MP4](docs/media/claimguard-overview.zh-CN.mp4) · [字幕 SRT](docs/media/claimguard-overview.zh-CN.srt)

**审核员操作演示（2:20，真实浏览器录屏）：** 切换风控角色、打开待复核案件的底稿、填写并保存“退回补充材料”审计决定、查看已赔付案件底稿、真实条款基线、知识库检索、语义血缘与评测指标。


https://github.com/user-attachments/assets/d4725b52-5363-442d-baf2-b056f582dcda

[下载审核员操作 MP4](docs/media/claimguard-auditor.zh-CN.mp4) · [字幕 SRT](docs/media/claimguard-auditor.zh-CN.srt)

两段视频均只使用合成数据；口播为合成 TTS 语音，字幕与口播逐字一致。制作说明见 [docs/media/README.md](docs/media/README.md) 与 [docs/DEMO.md](docs/DEMO.md)。

![ClaimOntology 工作台——切换到审核角色后的运营看板](docs/media/workbench-dashboard.png)

## 已实现的能力

| 能力 | 说明 |
|---|---|
| 条款解析与基线 | 某安 e生保（2023）条款 6 类规则人工基线，锚点回读 PDF 坐标；认证发布产物含 TBOX/ABOX/SHACL/RuleSpec + SHA-256 |
| 确定性理算 | 等待期、医院范围、免赔额、赔付比例（含 60% 医保罚则）、年度限额、责任免除；`PENDING_*` 人工复核优先，不自动拒赔 |
| 医学数据进入判断 | ICD-10 国家临床版 2.0（34,708 条）编码有效性校验、疾病层级回溯（`A00.000→A00→A`）、中保协 58 款特药适应症匹配、ICD 共同类目既往症复核 |
| 规则知识库 | 中保协示范条款 128 条、国家医保目录 3,929 条（含限定支付范围 310 条）、商保创新药 28 条、ICD-10 34,708 条，共 38,855 条 |
| 认证规则桥接 | `CLAIMGUARD_RULE_SOURCE=demo\|certified` 双口径；底稿携带认证发布 ID 与逐条 `rule_refs`（页码、原文 SHA-256） |
| 评测 | 某安认证参数口径 22 案人工确认金标准（22/22 status、22/22 amount、误报 0）；摘要见 `docs/reports/evaluation-certified.json` |
| Web 工作台 | FastAPI + SQLite：13 个页面，报案、理算、人工审计、知识库、语义血缘、角色门禁、操作日志、案件流程 |
| 只读对外接口 | `serve-readonly`（仅 GET、无角色头）+ `mcp-serve`（stdio 只读工具，5 个） |
| 模型对照 | 同一 prompt 下比较本地模型（`ornith-1.5:9b` 6/6 类、`gemma4:e2b-mlx` 1/6 类、`tev1:4b` 不适用）；结果见 `docs/reports/model-comparison.json` |
| 测试 | 公开源码（无原始 PDF/XLS）：82 passed, 40 skipped, 0 failed；本地完整环境 122 passed |

日期、命令与边界见 [EVIDENCE.md](docs/EVIDENCE.md)。

## 架构

![ClaimOntology 架构图](docs/media/architecture.png)

- **规则层**：条款解析与证据锚点 → 人工基线 → 不可变认证发布（TBOX/ABOX/SHACL/RuleSpec）→ `certified_release` 桥接为确定性 `Contract` 参数。
- **理算层**：按固定顺序做门禁（材料 → ICD-10 编码有效性 → 保单有效期 → 等待期 → 医院范围 → 告知/既往症 → 特药适应症），通过后执行四步十进制理算。
- **本体与溯源**：逐案 ABOX（`cg:` 命名空间，诊断→疾病 ICD 层级链）、SHACL 门禁、PROV-O 示例链；`src/reason.py` 提供 HermiT 反证法演示。
- **双规则来源**：`demo`（默认自编演示合同）与 `certified`（某安 e生保认证发布包）；底稿记录 `rule_source` 与 `rule_refs`。

详见 [ARCHITECTURE.md](docs/ARCHITECTURE.md) · [ontology-and-verification.md](docs/ontology-and-verification.md)。

## 快速开始

需要 Python ≥ 3.10。

```bash
python3 -m pip install -e '.[dev,web]'

# 测试（新克隆无 download/ 原始文件时相关测试自动 skip）
PYTHONPATH=src python -m pytest tests/ -q

# Web 工作台（读写 + 本地角色门禁）
claimguard serve --port 8000

# 只读 API（仅 GET，无角色头；适合对外演示）
claimguard serve-readonly --port 8001

# 只读 MCP server（stdio JSON-RPC：query_knowledge / get_release / list_certified_releases / get_evaluation_summary / get_run）
claimguard mcp-serve
```

使用某安认证规则：`CLAIMGUARD_RULE_SOURCE=certified claimguard serve --port 8000`。

原始条款 PDF、ICD-10 xls、医保目录 PDF 体积大且为第三方公开文件，**不随仓库分发**（见 [docs/data-sources.md](docs/data-sources.md)）；放入本地 `download/` 后可重建基线与认证发布。默认演示与评测需要的认证数据集与发布包已随仓库提交（`data/pingan_demo`、`data/real-releases`）。

含审核员操作流程的完整步骤见 [docs/QUICKSTART.md](docs/QUICKSTART.md)。

## 仓库结构

```text
claimguard/
├── src/claimguard/      # 核心包：adjudicator / semantic / knowledge / 目录解析 / webapp / readonly_api / mcp_server
├── src/{reason,validate,query}.py   # HermiT 反证法、SHACL 门禁、SPARQL 时态/溯源演示
├── ontology/            # tbox.ttl / abox.ttl / abox_dirty.ttl / shapes.ttl / prov.ttl
├── data/
│   ├── pingan_demo/     # 某安认证参数口径 22 个合成案件 + 人工确认复核表
│   └── real-releases/   # 认证发布包 real-terms-3a7c3845e2b1
├── docs/
│   ├── QUICKSTART.md / ARCHITECTURE.md / DEMO.md / EVIDENCE.md / ROADMAP.md
│   ├── TESTING.md / data-sources.md / ontology-and-verification.md
│   ├── examples/        # 认证案件底稿与 ABOX 示例
│   ├── reports/         # 评测摘要与模型对比
│   └── media/           # 演示视频 + SRT、工作台截图、架构图
├── sample_data/         # 6 份可上传的合成 PDF 样例
├── tests/               # pytest 回归
└── web/                 # Web 工作台前端
```

## 文档导航

- [快速上手](docs/QUICKSTART.md) · [架构](docs/ARCHITECTURE.md) · [演示视频](docs/DEMO.md) · [验证证据](docs/EVIDENCE.md) · [路线图](docs/ROADMAP.md) · [测试](docs/TESTING.md)
- [数据来源与使用说明](docs/data-sources.md) · [数据卡](DATA_CARD.md) · [第三方声明](THIRD_PARTY_NOTICES.md)
- [本体与核验过程说明](docs/ontology-and-verification.md)
- [认证口径评测摘要](docs/reports/evaluation-certified.json) · [模型对比结果](docs/reports/model-comparison.json)

## 数据与边界声明

- **全部案件、患者、机构、费用、审计说明与评审签署均为项目自编合成内容**；`审核员1` 是演示用虚拟审核人，不是独立人工复核。
- 合成案件评测 ≠ 真实保险理赔准确率。
- 已知限制：① 年度限额仅按一般医疗 200 万参与理算，特定疾病 200 万分项与保证续保 800 万总限额未建模；② 医院范围排除机构（疗养院/护理院/康复机构等）未映射到理算器；③ 模型对比为单文档单次结果。
- 本项目不是生产理赔系统：无生产 SSO/RBAC、无 EDI/医保结算对接、无生产 OCR；Phase 5（Postgres + AgentScope）在当前单公司演示中明确推迟。

## License

代码以 [Apache-2.0](LICENSE) 发布。第三方公开文件与原始数据不在本仓库内，其使用受各自来源条款约束，详见 [docs/data-sources.md](docs/data-sources.md) 与 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
