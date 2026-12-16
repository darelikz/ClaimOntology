# Testing

```bash
python3 -m pip install -e '.[dev,web]'
PYTHONPATH=src python -m pytest tests/ -q
```

## Current Results

| Environment | Command | Result |
| --- | --- | --- |
| Public source (no `download/`, no `build/`) | `python -m pytest tests/ -q` | 82 passed, 40 skipped, 0 failed |
| Full local workspace with raw PDF/XLS and local baselines | `PYTHONPATH=src python -m pytest tests/` | 122 passed |

The public-source run needs no network and no raw third-party files.

## Test Groups

| Area | What is covered |
| --- | --- |
| Parsing / anchors | PDF page text and SHA-256, evidence-coordinate read-back, clause segmentation |
| Adjudicator | Decimal amounts, waiting period, hospital gate, disclosure/preexisting review, annual limit, manual-review statuses |
| Certified link | Synthetic diagnosis codes resolve in ICD-10 table; drug-indication matching; medical rule tests |
| Release / bridge | Certified release load and Contract parameter mapping; certified vs demo rule source; per-document publishing with blocked external references |
| Evaluation | Public-demo 20-case regression (local raw-data env) and certified 22-case self-consistency; evaluation metadata fields |
| Knowledge / lifecycle | Knowledge store CRUD/versioning, roles, lifecycle transitions, audit log, read-only API and MCP server |
| Ontology | Case ABOX links (insured → diagnosis → disease → ICD ancestors), SHACL shape conformance |
| Web app | API routes, evaluation summaries, read-only route guard |

## Automatic Skips on a Fresh Clone

40 tests skip automatically when files excluded by `.gitignore` are absent:

- `download/` raw sources (policy PDF, ICD-10 xls, NHSA catalog PDF, IAC clauses/drug list) — parsing, catalog seeding, baseline preparation and respective medical-rule tests;
- local `build/baselines` — baseline-review roundtrip tests.

The skips are intentional: raw third-party files are not redistributed. Put them under `download/` (see [data-sources](data-sources.md)) to enable the full 122-test run.

## Browser / Media Checks

The walkthrough media in [docs/media](media/README.md) was produced with headless Chromium (Playwright) against a temporary local data directory. Re-recording is optional and needs a Chromium installation plus the extra steps shown in the media provenance document; it is not part of `pytest`.

## Syntax Checks

```bash
python -m compileall -q src
# inline workbench script:
python - <<'EOF'
s=open('web/index.html').read(); i=s.rfind('<script>'); j=s.rfind('</script>')
open('/tmp/app.js','w').write(s[i+8:j])
EOF
node --check /tmp/app.js
```
