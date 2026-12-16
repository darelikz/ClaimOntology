# Changelog

## v1.2 — 2026-12-16

### Changed
- Repository renamed to **ClaimOntology** (folder `GitPush/ClaimOntology`); Python package and CLI remain `claimguard`. Removed stale internal runbook and publication checklist.

### Added
- Public-facing documentation set: `docs/QUICKSTART.md`, `ARCHITECTURE.md`, `DEMO.md`, `EVIDENCE.md`, `ROADMAP.md`, `TESTING.md`, `media/README.md`.
- Walkthrough media in `docs/media/`: overview video (2:09), auditor operation video (2:20) with Chinese narration and matching SRT; workbench screenshots; architecture image; `logo.svg`.
- Community files: `CHANGELOG.md`, `CODE_OF_CONDUCT.md`, `THIRD_PARTY_NOTICES.md`; GitHub issue/PR templates, Dependabot config, `.gitattributes`, `verify.yml` workflow.
- Workbench fixes found during browser recording: repaired inline JS syntax errors (`query-demo` keys, `applyRole` brace/semicolon) that blocked the SPA; removed missing `icons.js` reference; replaced literal `${icon(...)}` placeholders in static HTML; fixed `/api/lineage?run_id=` for certified runs (KeyError on `source_text`); reset scroll on view change; stopped auto-scroll on initial artifact preview.

## v1.2 — 2026-12-15

### Added
- Certified-parameter synthetic dataset (22 cases) in `data/pingan_demo`, including two supplement cases: 60% basic-medical-insurance penalty, annual-limit binding.
- Read-only FastAPI facade (`claimguard serve-readonly`) and read-only MCP server (`claimguard mcp-serve`, 5 tools).
- `docs/ontology-and-verification.md` with ontology assets, per-case verification flow and certified example dossier (`docs/examples/`).
- Certified evaluation summary and model comparison output in `docs/reports/`.
- 22-case human-confirmed gold, certified evaluation 22/22 status, 22/22 amount, 0 false alarms.

### Changed
- Added `Contract.penalty_ratio` and `Policy.basic_medical_insurance_penalty`; adjudicator applies 60% penalty when triggered.
- Model comparison: extraction prompt covers six clause types incl. `annual_limit`; summary/selection only when all runs succeed; decision-only models marked not applicable.
- Docs frozen at v1.2 (blueprint, roadmap). Phase 5 (Postgres + AgentScope) explicitly deferred.

## v1.1 — 2026-12-14

### Added
- Single-company/single-product scope: 某安 e生保长期医疗 (2023); other company PDFs archived as reference only.
- 6-rule certified release `real-terms-3a7c3845e2b1` with `annual_limit` baseline; 4 artifact types and source PDF SHA-256 per rule.
- `certified_release.py` bridge: `CLAIMGUARD_RULE_SOURCE=demo|certified`, contract parameter mapping, dossier `rule_refs`.
- ICD-10 国家临床版 2.0 parser fixed to official full count 34,708 (x-placeholder and †/* dual-classification markers), `canonical_icd10()` mapping for synthetic short codes.
- Medical rules in adjudication: `diagnosis_code_valid` (ICD-10) and `drug_indication_match` (IAC 58 special drugs), ICD shared-category preexisting review.

## v1.0 — 2026-12-11 and earlier

- Deterministic reference adjudicator, synthetic case factory/error injector, TBOX/ABOX/SHACL/PROV demos, 20-case public demo flow.
- IAC clause/special-drug parsers, NHSA 2026 catalog parser (incl. commercial innovative catalog), knowledge store with versioning.
- Web workbench (FastAPI + SQLite), role gate, audit log, case lifecycle, knowledge base, lineage, evaluation.
