# ClaimOntology 完整实施蓝图（冻结版 v1.2）

> 目标：真实条款PDF → 确定性解析 → 模型候选 → 证据验证 → 人工审核 → 版本化规则 → 合成案件核验 → 可追溯底稿与独立评测。主文本模型采用 `gemma4:e2b-mlx`，通过Ollama本地运行。
>
> 本蓝图是后续实现顺序与验收依据，不再以零散脚本拼接功能。
> **v1.1（2026-12-14）修订**：收敛为单公司（某安）／单产品（e生保长期医疗 2023）部署；规则类型 5→9 类（补 `annual_limit`、`diagnosis_code_valid`、`drug_indication_match`）；Phase 1 交付物补 ICD-10、医保目录等数据清单；Web 审核工作台提前纳入 Phase 4；新增 `certified_release` 桥接模块。详见正文修订标记（✚）。
> **v1.2（2026-12-15）修订**：Phase 7 的 FastAPI／MCP 只读接口已交付；Phase 5（Postgres＋AgentScope）明确推迟（单公司演示以 SQLite＋JSONL 已够用）；Phase 6 口径-B 扩至 22 案（补医保罚则 0.6 与 annual_limit binding 两案并人工确认）。详见正文（✚）。

## 一、首轮范围与明确不做

### 首期范围

- 险种：个人费用补偿型住院／百万医疗险。
- 文档与产品：**某安 e生保长期医疗保险（费率可调）2023 版主条款**作为主线真实条款；其余公司 PDF 仅作来源留存与泛化参考，不进入基线、发布或评测。✚
- 九类规则：等待期、医院范围、免赔额、赔付比例、年度限额、责任免除，外加理算校验类 `diagnosis_code_valid`（ICD-10 编码有效性）与 `drug_indication_match`（特药适应症匹配）。✚
- 输入：数字版 PDF＋现有 20 个合成案件；认证模式下额外支持按某安参数生成的口径-B 合成案件。✚
- 输出：条款解析产物、候选／审核记录、认证 RuleSpec、核验底稿、模型对比与端到端报告；底稿区分 `demo_fixture` 与 `certified_real_terms` 两种规则来源。✚

### 首期不做

扫描件/OCR生产化、重疾／护理／失能、复杂多次赔付、真实客户数据、全量PDF下载、Neo4j、生产权限、多Agent投票理算、未经审核自动发布规则。

## 二、最终模块边界

```text
src/claimguard/
├── gateway/                 # Ollama／API统一模型接口、原始响应与调用记录
├── parsing/                 # PDF页、块、表格、坐标、章节与页面路由
├── extraction/              # 条款字段与原子声明候选、Prompt版本
├── semantic/                # Term、关系、TBOX／ABOX／RuleSpec候选
├── validation/              # Schema、逐字引用、坐标、SHACL、日期、金额验证
├── review/                  # 候选、审核、认证、驳回、重提、版本发布
├── orchestration/           # AgentScope 2.x工作流、中断恢复、人机节点
├── toolkit/                 # 确定性工具注册与权限边界
├── storage/                 # Catalog／Review／Run存储；Postgres与Demo文件
├── ontology/                # 认证后的TBOX／ABOX／SHACL发布物与diff
├── adjudicator/             # 现有Decimal参考理算与生产理算接口
├── generator/               # 现有案件与差错生成器
├── evaluation/              # 抽取指标、规则指标、端到端指标、消融
└── cli/                     # 统一命令入口
```

现有 `models.py`、`case_factory.py`、`adjudicator.py`、`generator.py` 保留并逐步迁移接口，不重写已通过的理算与生成逻辑。现有 `gateway.py`、`toolkit.py`、`extraction_eval.py` 是首轮原型，按本蓝图补齐而不是无限叠加函数。

## 三、核心数据契约

### 1. SourceDocument

`document_id, source_uri, local_path, sha256, product_id, terms_code, version, permission_scope, page_count, parser_version`

### 2. DocumentPage / TextBlock

`page_id, document_id, page_no, text, blocks[], tables[], anchors[], extraction_quality`

坐标必须可由PDF回读；无文字层页标`needs_ocr`，不能静默跳过。

### 3. ClauseSegment

`clause_id, document_id, heading, clause_number, text, page_start, page_end, anchors[], segment_method`

跨页条款要合并，保留每页来源。

### 4. RuleCandidate

`candidate_id, clause_id, rule_type, normalized_value, source_text, source_page, source_anchor, model, prompt_version, raw_output_path, status`

`rule_type ∈ waiting_period | hospital_scope | deductible | reimbursement_ratio | annual_limit | exclusions | diagnosis_code_valid | drug_indication_match`  
其中条款抽取类为前六项；`diagnosis_code_valid` 与 `drug_indication_match` 为医学合理性校验类，数据源为 ICD-10 国家临床版与特药清单，不由条款 PDF 抽取。✚

状态：`draft → schema_validated → evidence_validated → pending_human → certified | rejected | superseded`；认证后另有`published`，禁止模型直接写入。

### 5. TermCandidate / RelationCandidate

术语、同义词、实体类型与关系候选必须带来源、模型和审核状态。患者、保单和案件实例只能进入ABOX，不能混入TBOX。

### 6. RuleVersion

`rule_id, rule_type, expression, parameters, source_candidate_ids, valid_from, valid_to, recorded_at, review_id, reviewer, published_at, artifact_hash`

### 7. VerificationRun / Dossier

`run_id, case_id, rule_set_version, input_hash, tool_versions, assertions, findings, calculation_trace, human_reviews, prov_path, created_at`

### 8. EvaluationRecord

`model, prompt_version, document_set, schema_valid, field_metrics, evidence_metrics, manual_acceptance, latency, cost, error_categories`

## 四、工作流契约

### A. 条款编译

```text
register_document
→ parse_pages
→ segment_clauses
→ route_relevant_clauses
→ extract_rule_candidates
→ validate_schema
→ validate_verbatim_quote_and_page
→ validate_anchor_coordinates
→ human_review
→ publish_rule_version
→ emit_tbox_rule_spec_diff
```

### B. 案件核验

```text
load_blinded_case
→ validate_input
→ select_policy_version
→ retrieve_certified_rules
→ check_materials_dates_hospital
→ review_disclosure_preexisting
→ verify_bill_exclusions
→ decimal_recompute
→ human_gate_if_needed
→ emit_dossier_and_metrics
```

### C. 模型对比

相同文档、相同页段、相同Prompt／Schema、相同温度，改变模型。保存原始响应与错误，不允许失败时返回“成功空候选”。

## 五、阶段计划与验收门槛

### Phase 0：规格冻结与测试夹具（0.5–1天）

交付：本蓝图、RuleSpec Schema（条款抽取 6 类 + 医学校验 2 类）✚、主线文档的页面范围与人工金标准模板、目录骨架。

验收：每个候选字段、状态、来源和指标有定义；确定金标准由人工读原文填写，不能用模型答案反填。

### Phase 1：确定性解析、数据资产与人工基线（1–2天）

交付：PDF页解析、条款切分、跨页合并、坐标锚点、相关页路由、某安 e生保 2023 版 6 类规则人工基线；✚ ICD-10 国家临床版 2.0（34,708 条）、国家医保药品目录 2026（含甲乙类与限定支付）、商保创新药目录 28 条、中保协示范条款 128 条、特药清单 58 款的结构化解析产物。

验收：某安 PDF 页数与哈希一致；6 类规则页段完整；每条人工基线能回读原文和坐标；失败页有质量报告；✚ 数据资产在理算路径中被使用（ICD-10 有效性校验、特药适应症校验）。

### Phase 2：模型网关与抽取实测（1–2天）

交付：Ollama连接、`gemma4:e2b-mlx`结构化抽取、原始输出存档、逐字引用／页码／坐标验证、Schema错误分类。

验收：Mac `curl localhost:11434/api/tags`成功；✚ 主线某安文档产出报告；每条候选可定位；无模型时显式失败。允许业务抽取效果不佳，但必须被指标暴露。

### Phase 3：指标与模型对照（1天）

交付：`gemma4:e2b-mlx`与`tev1:4b`／`ornith-1.5:9b`（至少一个）的同条件对照；Embedding `0.6b`与`4b`检索基线。

指标：字段精确率／召回率、漏字段率、证据页准确率、逐字引用通过率、Schema失败率、人工接受率、人工修改量、耗时、内存／成本。

验收：有对比表与模型选型结论；不是“能输出JSON”就通过。主模型不达标时换API或调整范围，不继续堆Prompt掩盖问题。

### Phase 4：审核、版本化发布与桥接（1–2天）

交付：审核记录、通过／驳回／修改后通过、规则版本、来源回溯、TBOX／RuleSpec diff、不可变发布快照；✚ Web 审核工作台（人工基线填写与签署 UI，本地演示角色门禁）已建成并纳入本阶段交付；✚ `certified_release` 桥接模块：加载已认证发布包、映射理算参数、`CLAIMGUARD_RULE_SOURCE=demo|certified` 双口径开关、底稿携带 `release_id` 与 `rule_refs`。

验收：未认证规则不能用于核赔；人工修改在后续编译中保留；同一来源重新发布产生新hash；驳回规则不进入执行集；✚ certified 模式底稿可追溯到认证发布包与逐条原文 SHA-256；demo 模式行为不变。

### Phase 5：Postgres与AgentScope编排（明确推迟，2026-12-15）

✚ 本阶段在 v1.2 标注为推迟：当前定位为单公司（某安）演示，SQLite＋JSONL 已满足需求；待有多租户／并发／生产化需求时再启动。

交付：Postgres Catalog／Review／Run表、导入脚本、AgentScope文档与审核工作流、Toolkit权限、断点与重跑。

验收：Python≥3.11；锁定AgentScope 2.x版本；任务失败可恢复；Agent无法调用gold、改写真值或直接发布；JSONL Demo仍可无Postgres运行。

### Phase 6：案件核验与独立评测（2–3天）

交付：✚ demo 规则与 certified 真实规则分别驱动的核验、底稿、错误分类、干净案误报、人工回溯统计、Baseline／SHACL／Full对照；✚ 口径-B 某安参数合成案 22 案（20 案 + 医保罚则 0.6、annual_limit binding 补案各 1，均已人工确认）。

验收：业务input无gold／seed／场景泄漏；金额只由Decimal计算；人工状态不被自动拒赔替代；✚ 两条口径分别报告（`rule_source: demo_fixture` / `certified_real_terms`）；口径-B 某安参数合成案的金标准须人工确认后才报告效果；独立人工审核 20 案金标准后才报告准确率。

### Phase 7：服务化与扩展（只读接口已交付，其余可选）

FastAPI／MCP只读接口（✚ 2026-12-15 已交付：`serve-readonly` 仅 GET、`mcp-serve` stdio 只读工具）、✚ 轻量审核UI 已于 Phase 4 提前建成并随主线迭代、100→300案、多差错与OCR、pgvector检索增益评估（✚ 后三项标注为可选/按需，演示价值有限，暂缓）。

## 六、测试矩阵

| 层 | 必测内容 |
|---|---|
| 解析 | 页数、哈希、跨页、无文字层、表格、坐标回读、乱码 |
| 模型网关 | 超时、连接失败、空内容、非JSON、Schema错误、原始响应存档 |
| 候选 | 六类条款规则✚、未找到、重复、跨页引用、近义改写、虚构页码、数值单位 |
| 审核 | 通过、驳回、修改、重提、版本覆盖、未认证禁止执行 |
| 编排 | 工具权限、失败恢复、人工节点、重跑、Agent不能访问gold |
| 理算 | 手写金额、等待期边界、限额、材料缺失、人工回溯、单差错精确金额 |
| 端到端 | 20案input／gold隔离、底稿可追溯、错误类型与位置匹配、干净案误报 |
| 许可 | 原始受限数据不入Git、第三方模型上传前确认、公开Demo无受限原文 |

## 七、首轮人工金标准格式

每份文档六类条款规则各一张表✚：

`document_id, rule_type, expected_value, exact_source_text, source_page, source_anchor, reviewer, review_date`

模型不得参与生成expected值。审核者从PDF原文复制，并记录缺省／多值／计划差异。数值以原文为准，规范值与原文同时保存。

## 八、风险与停止条件

- Ollama连接失败：先解决网络，不修改抽取结果或伪造报告。
- 模型证据引用不可靠：停止自动发布，保留确定性解析与人工基线，评估更强模型／API。
- 规则覆盖不全：不扩写条款规则，标`incomplete`，不得补行业惯例。
- 人工基线未完成：不报告抽取准确率，只能报告Schema与证据格式通过率。
- Postgres／AgentScope阻塞：确定性流水线仍可独立运行，不拖累MVP。

## 九、当前立即执行批次

1. 用`gemma4:e2b-mlx`替换文档中的主模型候选；`qwen3-vl:4b`为视觉备用。
2. 完成主线某安 e生保 2023 版六类规则的人工基线，再运行模型，避免用模型输出当答案。✚
3. 完成页面路由、跨页条款与坐标回读，再扩展到整份PDF。
4. 跑`gemma4:e2b-mlx`与至少一个已有模型的同条件对照。
5. 通过Phase 3评审后，才引入Postgres与AgentScope。

每一阶段都先写契约和失败测试，再实现；未达验收门槛不进入下一阶段。
