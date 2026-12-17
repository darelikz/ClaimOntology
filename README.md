<p align="center">
  <img src="logo.svg" alt="ClaimOntology logo" width="72" height="72">
</p>

<h1 align="center">ClaimOntology</h1>

<p align="center">Evidence-grounded claim verification for commercial health insurance — deterministic, traceable, recomputable.</p>

[简体中文](README.zh-CN.md) · [Quick Start](docs/QUICKSTART.md) · [Architecture](docs/ARCHITECTURE.md) · [Demo Videos](docs/DEMO.md) · [Evidence](docs/EVIDENCE.md) · [Roadmap](docs/ROADMAP.md) · [CSDN Blog](https://blog.csdn.net/dare_kz/article/details/172566810)

**Synthetic-data research demo, not production-ready.** No real patient/claim data is included; nothing here is a real insurance claim decision, production claim engine or legal/insurance advice.

ClaimOntology turns a policy PDF into **verifiable, traceable, recomputable** rules, then uses deterministic adjudication and an ontology/SHACL/PROV layer to produce an auditable dossier for every synthetic case.


> The Python package and CLI remain named `claimguard`. Earlier walkthrough media still show the ClaimGuard product label.

**Policy PDF → deterministic parsing + evidence anchors → human-reviewed baselines → certified rule release → synthetic case adjudication → traceable dossier → evaluation**

Large language models may assist extraction, but every amount is computed deterministically with `Decimal`; every rule and figure traces back to source page, bbox and SHA-256.

## Watch The Walkthroughs

**Overview (2:09, Chinese narration + matching Chinese captions):** the full pipeline — clause rules, certified release, four-step calculation, traceable dossier, ontology, evaluation, read-only API/MCP.


https://github.com/user-attachments/assets/ac828d10-fff0-4e09-8af9-481f99c0f303

[Download overview MP4](docs/media/claimguard-overview.zh-CN.mp4) · [Subtitles SRT](docs/media/claimguard-overview.zh-CN.srt)

**Auditor operation (2:20, real browser recording):** switch to the risk-reviewer role, open the pending audit case, read the dossier, submit a “退回补充材料” decision, inspect an approved dossier, certified baselines, knowledge search, semantic lineage and metrics.


https://github.com/user-attachments/assets/d4725b52-5363-442d-baf2-b056f582dcda

[Download auditor MP4](docs/media/claimguard-auditor.zh-CN.mp4) · [Subtitles SRT](docs/media/claimguard-auditor.zh-CN.srt)

Both videos use synthetic data only; narration is a synthetic TTS voice and captions equal the narration verbatim. Details in [docs/media/README.md](docs/media/README.md) and [docs/DEMO.md](docs/DEMO.md).

![ClaimOntology workbench — dashboard after switching to the reviewer role](docs/media/workbench-dashboard.png)

## What Is Verified

| Area | Current state |
| --- | --- |
| Public-source tests (no raw PDF/XLS) | 82 passed, 40 skipped, 0 failed; full local workspace 122 passed |
| Clause baseline & certified release | 6 rules for 某安 e生保 (2023) signed by demo reviewer “审核员1”; `real-terms-3a7c3845e2b1` with 4 artifact types + SHA-256 |
| Deterministic adjudication | Waiting period, hospital scope, deductible, reimbursement ratio incl. 60% basic-medical penalty, annual limit, exclusions |
| Medical rules in the loop | ICD-10 国家临床版 2.0 (34,708 codes) code validity + hierarchy; 58 special-drug indication match; ICD shared-category preexisting review |
| Knowledge base | 38,855 entries: 128 model-clause articles, 3,929 NHSA catalog, 28 commercial innovative drugs, 58 special drugs, 34,708 ICD-10 |
| Certified-parameter evaluation | 22 synthetic cases, human-confirmed gold: status 22/22, amount 22/22, 0 false alarms (internal synthetic regression only) |
| Web workbench | FastAPI + SQLite, 13 pages, role gate (local demo), audit log, case lifecycle, semantic lineage |
| Open interfaces | Read-only FastAPI (`serve-readonly`, GET only) + stdio MCP server (`mcp-serve`, 5 read-only tools) |
| Model comparison | One document, 3 local models: `ornith-1.5:9b` 6/6 clause types, `gemma4:e2b-mlx` 1/6, `tev1:4b` decision-only (not applicable) |

See [EVIDENCE.md](docs/EVIDENCE.md) for dates, commands and limits.

## Architecture

![ClaimOntology architecture](docs/media/architecture.png)

- **Rule layer:** parsed clause anchors → human baseline → immutable certified release (`TBOX/ABOX/SHACL/RuleSpec`) → `certified_release` bridge maps rules to a deterministic `Contract`.
- **Adjudication:** ordered gates (documents, ICD-10 validity, policy period, waiting period, hospital scope, disclosure/preexisting review, drug indication) then four decimal calculation steps; `PENDING_*` manual review is never auto-rejected.
- **Ontology & provenance:** per-case ABOX (`cg:` namespace) with diagnosis→disease ICD chain, SHACL gate, PROV-O demo chain; HermiT refutation demo in `src/reason.py`.
- **Two rule sources:** `CLAIMGUARD_RULE_SOURCE=demo` (default synthetic contract) or `certified` (某安 e生保 release). Dossiers carry `rule_source` and `rule_refs`.

Details: [ARCHITECTURE.md](docs/ARCHITECTURE.md) · [ontology-and-verification.md](docs/ontology-and-verification.md).

## Quick Start

Requires Python ≥ 3.10.

```bash
python3 -m pip install -e '.[dev,web]'

# tests (fresh clone automatically skips tests that need gitignored raw sources)
PYTHONPATH=src python -m pytest tests/ -q

# Web workbench (read/write, local role switch)
claimguard serve --port 8000

# Read-only API facade (GET only, no role header)
claimguard serve-readonly --port 8001

# Read-only MCP server over stdio (query_knowledge / get_release / list_certified_releases / get_evaluation_summary / get_run)
claimguard mcp-serve
```

To use the certified product rules: `CLAIMGUARD_RULE_SOURCE=certified claimguard serve --port 8000`.

Raw third-party files (policy PDFs, ICD-10 xls, NHSA catalog) are **not committed**; see [docs/data-sources.md](docs/data-sources.md). Put them under `download/` to enable full parsing/baseline tests and rebuild the certified release. The certified dataset and release needed for the default demo and evaluation are committed (`data/pingan_demo`, `data/real-releases`).

More steps including the auditor walkthrough: [docs/QUICKSTART.md](docs/QUICKSTART.md).

## Repository Layout

```text
claimguard/
├── src/claimguard/      # core package: adjudicator, semantic, knowledge, catalog parsers, webapp, readonly_api, mcp_server
├── src/{reason,validate,query}.py   # HermiT refutation, SHACL gate, SPARQL temporal/provenance demos
├── ontology/            # tbox.ttl, abox.ttl, abox_dirty.ttl, shapes.ttl, prov.ttl
├── data/
│   ├── pingan_demo/     # 22 certified-parameter synthetic cases + review sheet + confirmed gold
│   └── real-releases/   # certified release real-terms-3a7c3845e2b1
├── docs/
│   ├── QUICKSTART.md / ARCHITECTURE.md / DEMO.md / EVIDENCE.md / ROADMAP.md
│   ├── TESTING.md / data-sources.md / ontology-and-verification.md
│   ├── examples/        # certified case dossier + ABOX example
│   ├── reports/         # evaluation summary, model comparison
│   └── media/           # walkthrough videos + SRT, screenshots, architecture image
├── sample_data/         # 6 synthetic PDF samples for upload
├── tests/               # pytest regression suite
└── web/                 # workbench frontend
```

## Docs

- [Quick Start](docs/QUICKSTART.md) · [Architecture](docs/ARCHITECTURE.md) · [Demo videos](docs/DEMO.md) · [Evidence](docs/EVIDENCE.md) · [Roadmap](docs/ROADMAP.md) · [Testing](docs/TESTING.md)
- [Data sources & licensing](docs/data-sources.md) · [Data card](DATA_CARD.md) · [Third-party notices](THIRD_PARTY_NOTICES.md)
- [Ontology & verification (zh)](docs/ontology-and-verification.md)
- [Evaluation summary](docs/reports/evaluation-certified.json) · [Model comparison](docs/reports/model-comparison.json)

## Data Boundary and Known Limitations

- **All cases, patients, hospitals, amounts, audit comments and reviewer signatures are synthetic.** `审核员1` is a virtual demo reviewer, not an independent human review.
- Evaluation results are internal synthetic regression, **not** real-claims accuracy.
- Known modelling gaps: ① annual limit uses the general-medical 2,000,000 CNY cap only (specified-disease sub-limit and 8,000,000 renewal-period total not modelled); ② hospital exclusion institutions (疗养院/护理院/康复机构 etc.) are not mapped; ③ the model comparison is one document, one run per model.
- Not a production system: no production SSO/RBAC, no EDI/medical-settlement integration, no production OCR; Postgres + AgentScope (Phase 5) is explicitly deferred for this single-company demo.

## License

Code is [Apache-2.0](LICENSE). Third-party public documents and raw datasets are not in this repository; see [docs/data-sources.md](docs/data-sources.md) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
