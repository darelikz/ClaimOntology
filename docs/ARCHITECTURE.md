# Architecture

ClaimOntology is a deterministic claim-verification demo for a single commercial health-insurance product (某安 e生保长期医疗 2023). It turns policy PDFs into evidence-anchored, human-reviewed rules, then uses those rules plus deterministic calculation and an ontology/SHACL/PROV layer to produce a traceable dossier for every synthetic case.

![Architecture](media/architecture.png)

## Module Boundaries

```text
src/claimguard/
├── parsing.py, toolkit.py        # PDF text/layout parsing, clause segmentation, anchor read-back
├── baselines.py, review.py       # human baseline template → reviewed entries → immutable certified release
├── certified_release.py          # load real-terms-* release and map rules → Contract parameters
├── adjudicator.py                # deterministic reference adjudicator (Decimal, ordered gates)
├── contracts.py, models.py       # demo contracts, policy/case models
├── case_factory.py, scenarios.py # synthetic case factory and 20-scenario catalogue
├── error_injector.py, generator.py, evaluation.py  # synthetic error injection, evaluation
├── pingan_cases.py               # certified-parameter (某安) synthetic cases + review sheet
├── semantic.py                   # TBOX/ABOX/SHACL generation, certified-rule application
├── knowledge.py                  # SQLite knowledge store (product/rule/medical/case) with versions
├── drug_catalog.py, clause_catalog.py, nhsa_catalog.py, icd10_catalog.py
│                                 # optional raw-data parsers → knowledge/CSV
├── store.py                      # SQLite persistence: cases, runs, reviews, audit log, lifecycle
├── webapp.py                     # FastAPI workbench (pages + /api/* + role gate)
├── readonly_api.py               # GET-only FastAPI facade (no role header)
├── mcp_server.py                 # dependency-free stdio JSON-RPC read-only MCP server
├── gateway.py, extraction_eval.py, model_comparison.py  # Ollama/OpenAI-compatible model access and comparison
└── cli.py                        # claimguard command entrypoints
src/reason.py, validate.py, query.py   # standalone ontology demos (HermiT, SHACL, SPARQL)
```

The full requirement and stage-gate document is [实施蓝图 v1.2](design/ClaimOntology完整实施蓝图.md); the ontology and per-case verification flow is described in [ontology-and-verification](ontology-and-verification.md).

## End-to-End Flow

```text
Policy PDF ──parse──► clauses + evidence anchors (page, bbox, SHA-256)
      │
      ├──► human baseline (6 clause rules from 某安 e生保 2023; reviewer signs per rule)
      │        └──► certified release real-terms-3a7c3845e2b1
      │                TBOX / ABOX / SHACL / RuleSpec, source page + source PDF SHA-256
      │
Synthetic case ──CLAIMGUARD_RULE_SOURCE=certified──► certified Contract parameters
      │
      ├──► ordered gates: required documents → ICD-10 code validity → policy period →
      │    waiting period → hospital scope → disclosure/preexisting review →
      │    special-drug indication → deterministic calculation
      │        (remove excluded → deductible → reimbursement ratio incl. 60% penalty →
      │         remaining annual limit)
      │
      ├──► case ABOX (cg: namespace; diagnosis → disease ICD chain) + SHACL validation
      │
      └──► dossier.json + abox.ttl + SQLite run row (rule refs, SHACL count, input hash)
```

Two rule sources coexist behind one switch:

| `CLAIMGUARD_RULE_SOURCE` | Contract | Source |
| --- | --- | --- |
| `demo` (default) | `demo-2025.1` V2024/V2025, 18 RuleSpecs (2 contracts × 9 types) | project-authored synthetic demo contract |
| `certified` | `real-terms-3a7c3845e2b1`, 6 rules | 某安 e生保 2023 human-reviewed baseline release |

## Ontology Layer

- `ontology/tbox.ttl` — 44 classes, 28 object properties, 22 datatype properties (demonstration TBOX, including Disease/Drug/Procedure).
- `ontology/abox.ttl`, `abox_dirty.ttl` — clean and intentionally dirty sample facts.
- `ontology/shapes.ttl` — 6 SHACL node shapes, 16 constraints used by the offline gate demo.
- `ontology/prov.ttl` — W3C PROV-O example chain (Entity → Activity → Agent).
- Runtime layer (`semantic.py`) uses namespace `https://claimguard.local/ontology#`: per-case ABOX with diagnosis→disease ICD hierarchy (`J18.900 → J18 → J`), and case-level SHACL gate (`validate_case_graph`).
- `src/reason.py` (HermiT refutation), `src/validate.py` (SHACL gate), `src/query.py` (SPARQL temporal/provenance).

## Medical Data in the Decision Loop

| Data | Size | Where used |
| --- | ---: | --- |
| ICD-10 国家临床版 2.0 | 34,708 codes | primary-diagnosis-code validity; shared-category preexisting review; case ABOX hierarchy |
| NHSA drug catalog 2026 | 3,929 entries (incl. 310 limited-payment notes) | medical knowledge base |
| Commercial innovative drugs | 28 | medical knowledge base |
| IAC model clauses | 128 articles | product knowledge base |
| IAC special-drug list | 58 drugs | drug-indication match rule (`drug_indication_match`) |
| Knowledge base total | 38,855 entries | `GET /api/knowledge`, MCP `query_knowledge` |

Raw PDF/XLS sources are local-only (see [data-sources](data-sources.md)). When absent, the parsers and tests that require them are skipped; the core adjudication/dossier path works without them.

## Interfaces

- **Web workbench** (`claimguard serve`, default :8000): 13 pages, role gate (`X-ClaimOntology-Role`), SQLite persistence, audit log, case lifecycle.
- **Read-only FastAPI** (`claimguard serve-readonly`, :8001): GET only, no role header — rules, certified releases, knowledge, claims, runs, evaluation summary.
- **MCP server** (`claimguard mcp-serve`): stdio JSON-RPC, 5 read-only tools (`query_knowledge`, `get_release`, `list_certified_releases`, `get_evaluation_summary`, `get_run`).
- **CLI** (`claimguard --help`): generate/evaluate cases, prepare baselines, publish releases, parse/compare models, serve.

## Deliberate Boundaries

- Not a production claim system: no production SSO/RBAC, no real medical-insurance settlement integration, no production OCR.
- All cases, patients, hospitals, amounts and reviewer signatures are synthetic; `审核员1` is a virtual demo reviewer.
- Evaluation results are internal synthetic regression, not real claims accuracy.
- Postgres/AgentScope orchestration (Phase 5) is explicitly deferred for this single-company demo; SQLite + JSONL is sufficient.
