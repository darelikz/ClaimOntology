# Third-Party Notices

ClaimOntology's own code and synthetic data are licensed under Apache-2.0 (see [LICENSE](LICENSE)). This repository does not redistribute third-party source documents or datasets. This notice records what is referenced locally and what is deliberately excluded.

## Third-Party Public Documents (Referenced Locally, Not Committed)

The following files are used locally for parsing / certification demonstrations under `download/` (gitignored) and are **not** included in this repository:

- 某安 e生保互联网长期医疗保险（费率可调）条款 2023 — public policy PDF, used for the 6-rule human baseline and certified release.
- 中保协 model clauses and special-drug recommendation list — public PDFs; parsed summaries (128 clause articles, 58 drugs) enter the knowledge base at runtime.
- 国家基本医疗保险、生育保险和工伤保险药品目录（2026年） and 商业健康保险创新药品目录（2026年） — public government PDFs; parsed summaries enter the knowledge base at runtime.
- 疾病分类与代码国家临床版 2.0 (.xls) — public classification table; parsed code entries enter the knowledge base at runtime.

Sources, dates and usage boundaries are recorded in [docs/data-sources.md](docs/data-sources.md). Parsed products committed here are small synthetic/derived artifacts (`data/real-releases`, `data/pingan_demo`, `docs/reports`); raw PDFs/XLS remain local only.

## Deliberately Excluded

- Raw third-party PDFs/XLS (`download/`), industry product catalog extractions (`data/catalog/`), T2ER datasets (no license), interview/internal working notes.
- No real patient, customer, policy, or claim data exists in this repository.

## Runtime Dependencies (Installed by the User, Own Licenses Apply)

Declared in `pyproject.toml`: pydantic, reportlab, pdfplumber, rdflib, pyshacl, xlrd; optional dev: pytest, httpx; optional web: fastapi, uvicorn, python-multipart. Opt-in demos additionally use owlready2 + Java (HermiT) and Ollama local models. Each dependency retains its own license; consult the installed package metadata.

## Media

Videos in `docs/media/` are original screen recordings / rendered slides from this project's synthetic data. Narration uses edge-tts synthetic voice; no third-party music, imagery, or real-person likeness is included. See [docs/media/README.md](docs/media/README.md).
