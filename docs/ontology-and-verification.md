# 本体与核验过程说明

这份文档解释仓库里的“本体资产”是什么、一次核验如何从案件得到可追溯底稿，以及如何在本机跑起来。

## 1. 仓库中的本体资产

### 1.1 演示本体 `ontology/`（手工维护，W3C Turtle）

| 文件 | 作用 |
|---|---|
| `ontology/tbox.ttl` | 模式层：44 个类、28 个对象属性、22 个数据属性（含属性链/传递属性） |
| `ontology/abox.ttl` | 干净的样例事实（保单、条款版本、声明、证据锚点） |
| `ontology/abox_dirty.ttl` | 注入已知差错的对比样本（缺单位、无来源、双结论、歧义） |
| `ontology/shapes.ttl` | SHACL 门禁：6 个节点形状、16 条属性约束 |
| `ontology/prov.ttl` | W3C PROV-O 事实级溯源链（Entity → Activity → Agent） |

这三个脚本直接读上述文件，可离线运行：

```bash
python src/validate.py   # 干净 ABOX 通过；脏数据拦截 5 类违规
python src/query.py      # 按事故时点选适用条款版本；沿 PROV-O 反向溯源
python src/reason.py     # HermiT 反证法推理（需要 owlready2 + Java，可选）
```

### 1.2 运行时语义层 `src/claimguard/semantic.py`

- 命名空间：`https://claimguard.local/ontology#`（前缀 `cg:`）
- `_ontology_graph()`：运行时 TBOX（17 类、104 条三元组，覆盖 ClaimCase / PolicyVersion / Diagnosis / Disease / Drug / Procedure / Hospital 等）
- `case_shacl()`：案件级 SHACL 形状（4 个节点形状、50 条三元组）
- `case_abox(case)`：为**每个案件**动态生成 RDF 图——案件、被保险人、医院、账单项目、诊断 → 疾病（含 `J18.900 → J18 → J` ICD 层级链）、既往病史事件与证据锚点
- `validate_case_graph(case)`：用 pySHACL 做案件准入门禁，返回 `conforms`、`triple_count`、报告

### 1.3 版本化语义发布物（生成产物）

| 路径 | 内容 |
|---|---|
| `artifacts/semantic/demo-2025.1/` | demo 合同发布快照：`tbox.ttl`、`abox.ttl`、`shapes.ttl`、`rulespec.json`（当前 18 条规则：2 个合同 × 9 类）与 `manifest.json`（SHA-256） |
| `data/real-releases/real-terms-3a7c3845e2b1/` | 某安 e生保（2023）认证真实条款发布包：6 条人工审核规则 + `TBOX/ABOX/SHACL/RuleSpec`，每条规则带原文页码与原文 PDF 的 `source_sha256` |

两者都由 `claimguard.semantic.publish_release()` 与 `claimguard.review.publish_human_baselines()` 生成；`build/` 下的是运行期产物，不进入 git。

## 2. 一次核验的过程（逐案）

入口：`POST /api/claims`（已确认案件事实），或只读读取已持久化的 `GET /api/runs/{run_id}`。`src/claimguard/webapp.py` 中 `create_claim` 的实际顺序：

1. **规则选择**：`apply_certified_rules(case)` 用服务端规则覆盖客户端保单参数
   - `CLAIMGUARD_RULE_SOURCE=demo`（默认）：自编演示合同 `demo-2025.1`
   - `CLAIMGUARD_RULE_SOURCE=certified`：加载 `data/real-releases/real-terms-3a7c3845e2b1`（某安 e生保）
2. **确定性核验**：`ReferenceAdjudicator.adjudicate(case)` 按固定顺序检查，命中即返回 `PENDING_*` / `REJECTED_*` 并说明理由
   - 必需材料 → 主诊断编码在 ICD-10 国家临床版表内 → 保单有效期 → 等待期 → 医院性质/等级/科室 → 健康告知回溯 → 既往症 ICD 共同类目 → 特药适应症匹配
   - 通过检查后做 4 步理算：`remove_excluded_items` → `apply_deductible` → `apply_reimbursement_ratio`（含 60% 医保罚则）→ `apply_remaining_annual_limit`
3. **SHACL 门禁**：`validate_case_graph(case)`，`conforms=false` 时拒绝出具底稿
4. **案件 ABOX**：`case_abox(case)` 生成 Turtle 图（`cg:` 命名空间）
5. **底稿与持久化**：写入 `dossier.json` 与 `abox.ttl` 到 `<data-dir>/runs/<run_id>/`，并把状态/金额/底稿 JSON 存入 SQLite `runs` 表
   - 底稿包含：`result`（状态、金额、4 步理算）、`shacl`、`rule_set`、`rule_refs`（认证模式下含 `rule_id/source_page/source_sha256/normalized_value`）、`input_sha256`、`artifacts.case_abox.sha256`
6. **可查询与下载**：`GET /api/runs/{run_id}`、`GET /api/runs/{run_id}/download?artifact=abox`、`GET /api/lineage?run_id=`；只读接口 `GET /api/certified-releases/{release_id}`、`GET /api/evaluation`

> 说明：逐案 `dossier.json` / `abox.ttl` 是运行时生成在本地数据目录的产物，不随仓库提交；仓库只保留一份静态示例见下节。

## 3. 示例：某安认证口径一案的真实底稿快照

`docs/examples/` 下是一份用 `CLAIMGUARD_RULE_SOURCE=certified` 实际生成的底稿（对应 `data/pingan_demo/cases/CG_535132E80EF3`）：

- `certified-case-dossier.json`
  - `release_id: real-terms-3a7c3845e2b1`，`rule_source: certified`
  - `result.status: APPROVED_PARTIAL`，`payable_amount: 11054.00`，4 步 calculation_steps，2 条 deductions
  - `shacl.conforms: true`，`triple_count: 73`
  - `rule_refs: 6` 条（如 `RULE-PINGAN-WAITING_PERIOD`：page 15、`source_sha256: 2803e18c…`）
  - `artifacts.case_abox.sha256`
- `certified-case-abox.ttl`：同一案件的 73 条三元组案件 ABOX

## 4. 复现命令

```bash
# 静态本体演示
python src/validate.py
python src/query.py

# 起服务后提交案件（示例用 data/pingan_demo 的 case_input.json + certified 口径）
CLAIMGUARD_RULE_SOURCE=certified claimguard serve --port 8000
# POST /api/claims  {"confirmed": true, "case": <case_input.json>}
```

## 5. 已知边界

- `ontology/`（手工演示本体）与 `semantic.py`（运行时 `cg:` 本体）仍是两套图，尚未合并；`src/reason.py` 只针对前者。
- `src/reason.py` 需要可选依赖 `owlready2` 与 Java 运行环境；未安装时明确报错。
- 认证模式的理算除外项仍走演示除外规则 `CG-DEMO-EXCLUSION-1`，真实条款的完整责任免除语义尚未逐条落入理算器。
- 不含真实客户数据；所有案件与金额为合成演示。
