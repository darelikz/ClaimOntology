# 快速上手（QUICKSTART）

更新：2026-12-16。本地合成数据演示，不包含真实客户数据，不构成真实保险理赔决定。

## 1. 安装与测试

要求 Python ≥ 3.10。

```bash
python3 -m pip install -e '.[dev,web]'

# 新克隆仓库没有 download/ 原始文件时，相关测试会自动 skip
PYTHONPATH=src python -m pytest tests/ -q
```

本仓库当前公开源码：**82 passed, 40 skipped**（在带 `download/` 原始文件的本地完整环境为 122 passed）。

## 2. 启动 Web 工作台

```bash
claimguard serve --port 8000
```

打开 <http://127.0.0.1:8000>。默认角色是「管理员」；左下角可切换本地演示角色：

| 角色 | 可见页面 | 可执行动作 |
| --- | --- | --- |
| 管理员 | 全部 | 全部操作、知识维护、规则发布 |
| 风控（审核人员） | 全部 | 人工审计、知识维护 |
| 理赔 | 新建核赔、案件、审计、语义、评测等 | 新建核赔、人工审计 |
| 客户 | 新建核赔、案件、查询演示 | 报案登记 |

角色切换只是本地演示权限门禁（`X-ClaimOntology-Role` 请求头或 `CLAIMGUARD_ROLE` 环境变量），**不是生产 SSO/RBAC**。

### 数据来源开关

```bash
# 默认：自编演示合同 demo-2025.1
claimguard serve --port 8000

# 某安 e生保（2023）认证参数口径
CLAIMGUARD_RULE_SOURCE=certified claimguard serve --port 8000
```

认证口径使用 `data/real-releases/real-terms-3a7c3845e2b1/`（随仓库提交，含 6 条经“审核员1”确认的规则与 SHA-256）。

## 3. 审核员操作流程（与演示视频一致）

1. 打开工作台，左下角把角色切到 **风控**，查看 **运营看板**：累计案件、待人工审计、状态分布。
2. 进入 **人工审计**：队列显示 `CG_8714152B1A62`（`PENDING_PREEXISTING_REVIEW`，理由为与投保前糖尿病共享 ICD 类目 E11.900）。
3. 点击 **审计** 打开核赔底稿：可查看复核原因、逐步理算、`real-terms-3a7c3845e2b1` 规则版本与 SHACL 校验结果。
4. 填写审计人（如“审核员1”）、选择审计动作（如“退回补充材料”）、填写审计说明，点击 **保存审计决定**；审计历史追加记录，不覆盖原系统核验结果。
5. 进入 **案件与结果**，打开 `CG_535132E80EF3` 的底稿：四步确定性理算（剔除除外 → 免赔额 → 赔付比例 → 年度限额）。
6. **条款与规则 → 真实条款人工基线**：6 条某安 e生保规则（等待期、医院范围、免赔额、赔付比例、年度限额、责任免除）。
7. **知识库** 搜索「戈谢病」：命中 ICD-10 编码、商保创新药与医保目录条目。
8. **语义追溯**：选择案件，查看发布包 → 规则 → 案件 ABOX 的血缘图。
9. **运行与评测**：人工基线完成度与内部合成回归摘要。

> 首次打开知识库会惰性解析并入库大量目录（数秒到十几秒），之后更快。

## 4. 只读接口与 MCP

```bash
claimguard serve-readonly --port 8001   # 仅 GET、无需角色头
claimguard mcp-serve                    # stdio JSON-RPC 只读 MCP，5 个工具
```

只读端点：`/api/health`、`/api/release`、`/api/rules`、`/api/certified-releases`（含 `/{release_id}`）、`/api/knowledge`（含 `/categories`）、`/api/claims`、`/api/runs/{run_id}`、`/api/evaluation`。

MCP 工具：`query_knowledge`、`get_release`、`list_certified_releases`、`get_evaluation_summary`、`get_run`。

## 5. 可选：原始数据与重建

原始条款 PDF、ICD-10 xls、医保目录 PDF 不随仓库分发（见 [data-sources](data-sources.md)）。放入本地 `download/` 后可重建：

```bash
claimguard prepare-baselines --download-dir download --output build/baselines
claimguard publish-reviewed-rules --document pingan --output build/real-releases

claimguard generate-pingan-demo --output data/pingan_demo --count 20 --seed 42
CLAIMGUARD_RULE_SOURCE=certified claimguard evaluate-cases --dataset data/pingan_demo --output build/pingan-evaluation
```

## 6. 离线本体演示脚本

```bash
python src/validate.py   # SHACL：干净 ABOX 通过，脏数据拦截 5 类违规
python src/query.py      # SPARQL：按事故时点选适用条款；PROV-O 溯源
python src/reason.py     # HermiT 反证法（需要可选依赖 owlready2 与 Java）
```
