# Walkthrough Media

These assets were produced on 2026-12-16 for the public ClaimOntology repository. Every case, patient, hospital, amount, reviewer name ("审核员1") and audit comment shown is project-authored synthetic data. No real customer, patient, policy or credential data is included.

## Videos

| File | Length | Content |
| --- | --- | --- |
| ![claimguard-overview.zh-CN.mp4](claimguard-overview.zh-CN.mp4) | 2:09 | 10-slide overview: policy PDF → evidence anchors → human baselines → certified release → deterministic adjudication → traceable dossier → ontology & medical data → evaluation → read-only API/MCP |
| ![claimguard-auditor.zh-CN.mp4](claimguard-auditor.zh-CN.mp4) | 2:20 | Real browser recording of an auditor workflow in the Web workbench: switch to 风控 role, open the pending audit case, review the dossier, submit a "退回补充材料" decision, inspect an approved dossier, calibrated 6-rule release baselines, knowledge search, semantic lineage and evaluation metrics |

Both videos have Chinese narration (edge-tts `zh-CN-XiaoxiaoNeural`, a synthetic system voice — not a cloned person) and burned-in Chinese captions whose text matches the narration verbatim. Matching subtitle files are provided for download:

- [claimguard-overview.zh-CN.srt](claimguard-overview.zh-CN.srt)
- [claimguard-auditor.zh-CN.srt](claimguard-auditor.zh-CN.srt)

The overview video is a rendered slide deck built from real artifacts in this repository (`data/real-releases/real-terms-3a7c3845e2b1`, `docs/examples/certified-case-dossier.json`, `docs/reports/evaluation-certified.json`), not a browser recording. The auditor video is an actual headless Chromium recording (Playwright video) of the local workbench with `CLAIMGUARD_RULE_SOURCE=certified`; a green cursor overlay marks mouse position and clicks. Pauses were added for readability; do not infer real processing latency from the edited video.

## Workbench Screenshots

| File | Shows |
| --- | --- |
| [workbench-dashboard.png](workbench-dashboard.png) | 运营看板 after switching to the 风控 demo role |
| [workbench-dossier.png](workbench-dossier.png) | Approved dossier `CG_535132E80EF3`: four-step deterministic calculation |
| [workbench-audit-history.png](workbench-audit-history.png) | Appended audit history after saving a reviewer decision |
| [workbench-baselines.png](workbench-baselines.png) | The six human-reviewed clause baselines |
| [workbench-knowledge.png](workbench-knowledge.png) | Knowledge search for 戈谢病 across ICD-10 and drug catalogs |
| [workbench-lineage.png](workbench-lineage.png) | Semantic lineage for a certified run (release → rules → case ABOX) |

Screenshots were captured from the same synthetic demo dataset with headless Chromium at 1600×900.

## Architecture Image

[architecture.png](architecture.png) is the project architecture diagram (`docs/images` in earlier drafts); it is an original project diagram, not a runtime screenshot.

## Re-recording Notes

The demo data directory used for recording is throwaway (`/tmp/cg_record_web`); raw recording files and temporary audio segments are not part of this repository. Re-running the walkthrough locally only needs the commands in [QUICKSTART](../QUICKSTART.md); the workbench is a local demo with synthetic cases and a local role switch, not a hosted service.
