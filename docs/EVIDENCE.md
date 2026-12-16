# Verification Evidence

Updated 2026-12-16 (Asia/Shanghai). These are **local results on synthetic data**, not a production certificate and not real-claims accuracy. Raw third-party PDF/XLS files, temporary databases and raw screen recordings are not published; only synthetic artifacts under `data/` and selected media under [docs/media](media/README.md) are included.

## Current Results

| Area | Command / method | Result |
| --- | --- | --- |
| Public source tests (no raw PDF/XLS) | `pip install -e '.[dev,web]'` then `python -m pytest tests/ -q` | **82 passed, 40 skipped, 0 failed** (skips require gitignored `download/` or local `build/baselines`) |
| Full local workspace tests (with raw sources) | `PYTHONPATH=src python -m pytest tests/` | **122 passed** |
| Syntax checks | `python -m compileall -q src`; inline workbench JS `node --check` | Passed |
| ICD-10 catalog parse | `parse_icd10()` on 国家临床版 2.0 xls (37,290 rows) | **34,708 valid codes**, matches official count; includes x-placeholder (`A33.x00`) and dual-marker (`A01.001†`) rows |
| NHSA 2026 drug catalog | `parse_nhsa_catalog()` | western 1,999 + TCM patent 1,930 + herbal 809 rows; 310 limited-payment notes |
| Knowledge base total | `/api/knowledge` after lazy seeding | **38,855 entries** = 4 seeds + 58 special drugs + 128 clause articles + 3,929 NHSA + 28 commercial innovative + 34,708 ICD-10 |
| Certified real-term release | `publish-reviewed-rules --document pingan` | `real-terms-3a7c3845e2b1`: 6 rules, 4 artifacts (TBOX/ABOX/SHACL/RuleSpec) with SHA-256; 6/6 reviewer-signed |
| Certified-parameter evaluation | `CLAIMGUARD_RULE_SOURCE=certified claimguard evaluate-cases --dataset data/pingan_demo` | **22 cases**: status_match **22/22**, amount_match **22/22**, clean false alarms **0**, discrepancy detected **0**, human-review routed 8; `gold_status: human_confirmed`; `accuracy_reporting_allowed: true` (internal synthetic regression only) |
| Model comparison (Ollama) | `claimguard compare-models --models gemma4:e2b-mlx,tev1:4b,ornith-1.5:9b --documents pingan` | Single document (7 pages, 8,970 chars, same prompt SHA `edb6b166ae74…`): `ornith-1.5:9b` 6/6 rule types, 18 candidates, 3 evidence errors; `gemma4:e2b-mlx` 1/6 types, 3 candidates, 1 evidence error; `tev1:4b` is a decision-only model and not applicable to chat extraction (excluded); selection status `complete` |
| Web workbench browser run | Headless Chromium (Playwright) walkthrough, 2026-12-16 | 13-chapter auditor workflow recorded end-to-end; review saved and appended to audit history; lineage graph renders run + 6 rules; knowledge search returns ICD-10 + drug catalog hits |
| Offline ontology demos | `python src/validate.py` / `python src/query.py` | SHACL gate passes clean ABOX and blocks 5 dirty-data violations; SPARQL temporal selection and PROV-O chain return expected rows |
| HermiT refutation | `python src/reason.py` | Requires optional `owlready2` + Java; not available in the recording sandbox and not claimed as run here |

Artifact snapshots in the repository:

- [docs/reports/evaluation-certified.json](reports/evaluation-certified.json) — certified evaluation summary (records omitted from doc copy).
- [docs/reports/model-comparison.json](reports/model-comparison.json) — three-model comparison output.
- [docs/examples/certified-case-dossier.json](examples/certified-case-dossier.json) + [certified-case-abox.ttl](examples/certified-case-abox.ttl) — real dossier for case `CG_535132E80EF3` (APPROVED_PARTIAL, 11,054.00, 4 calculation steps, 6 rule refs, SHACL 73 triples).

## How to Re-run

```bash
python3 -m pip install -e '.[dev,web]'
PYTHONPATH=src python -m pytest tests/ -q

# certified evaluation (uses data/pingan_demo and data/real-releases in the repo)
CLAIMGUARD_RULE_SOURCE=certified claimguard evaluate-cases --dataset data/pingan_demo --output build/pingan-evaluation

# offline ontology demos
python src/validate.py
python src/query.py
```

Tests that need raw third-party files skip automatically on a fresh clone; put the files described in [data-sources](data-sources.md) under `download/` to enable them.

## Missing, Not Verified, or Out of Scope

- **Not real-claims accuracy.** The 22-case certified regression is synthetic; independent human review of gold standards is simulated by the virtual reviewer `审核员1`. No production accuracy claim is made.
- **Known modelling gaps (recorded in gold notes):** ① annual limit uses only the general-medical 2,000,000 CNY cap; the specified-disease sub-limit and 8,000,000 renewal-period total are not modelled; ② hospital exclusion institutions (疗养院/护理院/康复机构 etc.) are not mapped to the adjudicator (特需部/VIP is covered by `department=普通部`).
- **No production readiness:** local role switch is not SSO/RBAC; no EDI 837 / real medical-insurance settlement / production OCR / multi-tenant deployment.
- **Phase 5 (Postgres + AgentScope)** is explicitly deferred for this single-company demo; SQLite and JSONL are the current persistence.
- **Docker and remote CI** are not verified here; the GitHub Actions workflow runs the same pytest command as above and has not yet run on a remote.
- **Model comparison** is one document, one run per available model; `ornith-1.5:9b` needs `OLLAMA_NUM_CTX=8192` and `think:false`.
- **Reproducibility limits:** raw source PDFs/XLS are not redistributed, so a fresh clone reproduces the code tests and the certified evaluation but not the PDF parsing tests or baseline extraction without local sources.

## Boundary Statement

All claim cases, patients, hospitals, amounts, audit comments and reviewer signatures in this repository are project-authored synthetic data. Public policy PDFs and government catalogs are used locally for parsing/certification demonstrations and are not committed. See [data-sources](data-sources.md), [DATA_CARD](../DATA_CARD.md) and [media provenance](media/README.md).
