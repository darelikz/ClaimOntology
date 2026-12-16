# Roadmap

Updated 2026-12-16. This is a capability roadmap for the single-company (某安 e生保 2023) ClaimOntology demo, not a promise of production support. Implementation status follows the frozen blueprint [v1.2](design/ClaimOntology完整实施蓝图.md).

## Available (in this repository)

- Clause parsing + evidence anchors; 6 human-reviewed clause rules for 某安 e生保 (2023); immutable certified release `real-terms-3a7c3845e2b1` (TBOX/ABOX/SHACL/RuleSpec + SHA-256).
- Deterministic adjudication: waiting period, hospital scope, deductible, reimbursement ratio (incl. 60% basic-medical penalty), annual limit, exclusions, diagnosis-code validity, special-drug indication match; `PENDING_*` manual review before auto-decision.
- Medical data in the loop: ICD-10 国家临床版 2.0 (34,708 codes) validity + hierarchy; NHSA 2026 catalog; IAC special-drug list; knowledge base 38,855 entries.
- Certified-parameter synthetic dataset (22 cases) with human-confirmed gold; certified evaluation 22/22 status and amount, 0 false alarms.
- Web workbench (13 pages, local role gate, audit log, case lifecycle); read-only FastAPI facade; read-only MCP server (5 tools).
- Explainable ontology stack: TBOX/ABOX/SHACL/PROV-O demos + per-case ABOX and SHACL gate.
- Model comparison on one document with three local models (selection summary included).

## Deferred / Optional

- **Phase 5: Postgres + AgentScope** — explicitly deferred; single-company demo runs on SQLite + JSONL.
- **100→300 synthetic cases**, OCR/multi-error injection, pgvector retrieval-gain evaluation — optional until a real need appears.
- **Hospital-level directory / 诊疗项目目录 / 医疗服务设施目录 / ICD-9-CM-3** — needed for "二级及以上" and item-compliance validation against real directories; not yet downloaded.
- **Specified-disease annual sub-limit** and **renewal-period total limit** modelling; hospital exclusion institutions mapping (疗养院/护理院/康复机构 etc.).
- **Real clause baselines for additional companies/products** — current master line is single-product by design.

## Before Any Public Release Claim

- Enable private vulnerability reporting in the GitHub repository.
- Run the CI workflow on the actual remote and keep the result.
- Independent review of the synthetic gold standard before any accuracy-like statement is made externally.

## Later Direction

- EDI 837 / medical-insurance settlement integration, mobile intake, regulatory reporting, production SSO/RBAC — out of scope for this demo.
