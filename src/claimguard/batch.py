"""Reusable synthetic PDF samples and bounded folder batch ingestion."""
from __future__ import annotations

import json
from pathlib import Path

from .case_factory import CaseFactory
from .documents import render_case_documents
from .toolkit import parse_pdf

SAMPLE_SCENARIOS = [
    "CLEAN_2025", "CLEAN_DISCLOSED_HISTORY", "PREEXISTING_REVIEW_MISSED",
    "NON_DISCLOSURE_MISSED", "PRIVATE_HOSPITAL_OVERRIDDEN", "REQUIRED_DOCUMENT_MISSING",
]


def generate_pdf_samples(output_dir, count=6):
    if count < 1 or count > 20:
        raise ValueError("样例数量必须在1至20份之间")
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    entries = []
    for index in range(count):
        scenario = SAMPLE_SCENARIOS[index % len(SAMPLE_SCENARIOS)]
        case = CaseFactory().build_clean(scenario, index, 100 + index)
        case_dir = output / f"{index + 1:02d}_{case.case_id}_{scenario.lower()}"
        case_dir.mkdir(exist_ok=True)
        case_path = case_dir / "case_input.json"
        case_path.write_text(case.model_dump_json(indent=2), encoding="utf-8")
        manifest, _ = render_case_documents(case, case_dir / "input")
        for doc in manifest:
            entries.append({"file": str((case_dir / "input" / doc["path"]).relative_to(output)),
                            "case_id": case.case_id, "scenario": scenario,
                            "case_json": str(case_path.relative_to(output)), "synthetic": True})
    (output / "manifest.json").write_text(json.dumps({"count": count, "files": entries}, ensure_ascii=False, indent=2), encoding="utf-8")
    return entries


def ingest_pdf_folder(input_dir, output_dir, limit=50, recursive=False):
    source, output = Path(input_dir), Path(output_dir)
    if not source.is_dir():
        raise ValueError("批量输入目录不存在")
    paths = sorted(source.rglob("*.pdf") if recursive else source.glob("*.pdf"))[:limit]
    if not paths:
        raise ValueError("目录顶层没有PDF文件；请选择包含PDF的文件夹")
    output.mkdir(parents=True, exist_ok=True)
    records = []
    for index, path in enumerate(paths, 1):
        try:
            document = parse_pdf(path)
            payload = {"document": document.model_dump(exclude={"pages"}),
                       "pages": [{"page": p["page"], "text": p["text"], "chars": p["chars"]} for p in document.pages],
                       "status": "parsed_requires_field_confirmation"}
            target = output / f"document-{index:03d}.json"
            target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            records.append({"file": path.name, "status": "parsed", "page_count": document.page_count,
                            "sha256": document.sha256, "needs_ocr_pages": [p["page"] for p in document.pages if not p["text"].strip()],
                            "output": target.name})
        except Exception as error:
            records.append({"file": path.name, "status": "failed", "error": f"{type(error).__name__}: {str(error)[:300]}"})
    report = {"batch_type": "pdf_text_ingestion", "total": len(paths),
              "succeeded": sum(r["status"] == "parsed" for r in records),
              "failed": sum(r["status"] == "failed" for r in records),
              "requires_field_confirmation": True, "records": records}
    (output / "batch-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report
