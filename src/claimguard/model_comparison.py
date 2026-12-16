"""Controlled real-model extraction comparison, with immutable raw outputs and failures."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from .baselines import DOCUMENTS
from .extraction_eval import ExtractionResponse, assess_candidate, extraction_prompt
from .gateway import ModelGatewayError, validate_json
from .toolkit import parse_pdf

CONFIG = {"schema_version": "clause-extraction-v1", "prompt_version": "verbatim-v1", "temperature": 0.0}
PAGES = {"pingan": [3, 4, 7, 8, 9, 10, 15]}


def _document_record(document, page_numbers):
    return {"document_id": document.document_id, "sha256": document.sha256,
            "page_count": document.page_count, "pages": page_numbers}


def summarize(report: dict) -> dict:
    """Per-model metrics and a selection conclusion for the pingan comparison."""
    by_model: dict[str, dict] = {}
    for run in report.get("runs", []):
        model = run["model"]
        agg = by_model.setdefault(model, {
            "runs": 0, "schema_valid_runs": 0, "candidate_count": 0,
            "evidence_errors": 0, "found_rule_types": set(), "failed": False,
            "not_applicable": False,
        })
        agg["runs"] += 1
        if run.get("not_applicable"):
            agg["not_applicable"] = True
        if run.get("schema_valid"):
            agg["schema_valid_runs"] += 1
            checks = run.get("checks", [])
            agg["candidate_count"] += len(checks)
            agg["evidence_errors"] += sum(1 for c in checks if c["errors"])
            for c in checks:
                if c["candidate"].get("found"):
                    agg["found_rule_types"].add(c["candidate"]["rule_type"])
        if run.get("failed"):
            agg["failed"] = True
    rows = []
    excluded = []
    for model, agg in sorted(by_model.items()):
        row = {
            "model": model,
            "runs": agg["runs"],
            "schema_valid_runs": agg["schema_valid_runs"],
            "candidate_count": agg["candidate_count"],
            "evidence_errors": agg["evidence_errors"],
            "found_rule_types": sorted(agg["found_rule_types"]),
            "found_rule_type_count": len(agg["found_rule_types"]),
            "all_failed": agg["failed"],
            "not_applicable": agg["not_applicable"],
        }
        if agg["not_applicable"]:
            excluded.append({"model": model, "reason": "decision_model_no_chat_api"})
        else:
            rows.append(row)
    complete = bool(rows) and all(r["schema_valid_runs"] == r["runs"] for r in rows)
    selection = None
    if complete:
        ranked = sorted(rows, key=lambda r: (-r["found_rule_type_count"], r["evidence_errors"]))
        selection = {
            "winner": ranked[0]["model"],
            "rationale": "按六个条款规则类型的覆盖率排序，覆盖率相同时证据错误少者优先；仅覆盖本机模型对比样本，不等于生产准确率。",
            "ranking": [r["model"] for r in ranked],
        }
    return {
        "models": rows,
        "excluded_not_applicable": excluded,
        "selection": selection,
        "selection_status": "complete" if complete else "incomplete_or_failed_no_selection",
        "note": "所有候选仍为unreviewed；模型对照只验证可用性与证据格式，不替代人工金标准。",
    }


def run_comparison(models, output_dir, gateway, document_slugs=None):
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    started = datetime.now(timezone.utc).isoformat()
    report = {"started_at": started, "config": CONFIG, "runs": [],
              "baseline_status": "pending_human_review_no_accuracy_claim"}
    for slug in document_slugs or DOCUMENTS:
        document = parse_pdf(Path("download") / DOCUMENTS[slug])
        page_numbers = PAGES[slug]
        prompt = extraction_prompt(document, page_numbers)
        input_path = output / f"{slug}-input.txt"
        input_path.write_text(prompt, encoding="utf-8")
        for model in models:
            record = {"document_id": slug, "model": model,
                      "input_sha256": hashlib.sha256(prompt.encode()).hexdigest(), "config": CONFIG}
            try:
                payload, raw = gateway.extract_json(
                    model=model, schema=ExtractionResponse.model_json_schema(),
                    system="你是保险条款信息抽取器，只能引用提供的条款，不得推断。", prompt=prompt,
                    temperature=CONFIG["temperature"],
                )
                raw_path = output / f"{slug}-{model.replace(':', '_')}-raw.json"
                raw_path.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
                response = validate_json(ExtractionResponse, payload)
                checks = [{"candidate": c.model_dump(mode="json"),
                           "errors": assess_candidate(c, prompt)} for c in response.candidates]
                record.update(schema_valid=True, candidate_count=len(response.candidates),
                              checks=checks, raw_output_path=raw_path.name)
            except (ModelGatewayError, ValueError) as error:
                record.update(schema_valid=False, candidate_count=None, error=str(error),
                              failed=True, raw_output_path=None)
                if "does not support chat" in str(error) or "does not support generate" in str(error):
                    record["not_applicable"] = True
                    record["not_applicable_reason"] = "decision_model_no_chat_api"
            report["runs"].append(record)
    report["all_succeeded"] = all(r["schema_valid"] for r in report["runs"])
    report["summary"] = summarize(report)
    report["finished_at"] = datetime.now(timezone.utc).isoformat()
    (output / "comparison.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report
