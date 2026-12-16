"""某安 e生保参数口径（certified）合成案件生成器。

产出结构与 data/public_demo 一致，但：
- 合同/保单参数来自已认证发布包（免赔 10000、限额 200 万、等待期 90、比例 1.0/0.6）；
- 参考理算结果只作为“候选金标准”，写入 review/review_sheet.csv 供人工确认；
- gold_candidate.json 显式标记 human_confirmed=false，禁止把它当独立准确率金标准。
"""
from __future__ import annotations

import csv
import json
from decimal import Decimal
from pathlib import Path

from pydantic import BaseModel

from .adjudicator import ReferenceAdjudicator, notice_from_result
from .case_factory import CaseFactory
from .models import CaseInput, money
from .scenarios import SCENARIOS
from .semantic import apply_certified_rules


def _write_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="json")
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, default=str) + "\n",
        encoding="utf-8",
    )


def _write_candidate_case(output: Path, applied, contract, result, scenario: str):
    """Write input files, gold candidate and a review-sheet row for one case."""
    applied = applied.model_copy(update={"claim_notice": notice_from_result(applied, result)})
    case_dir = output / "cases" / applied.case_id
    blinded = applied.model_copy(deep=True)
    blinded.scenario = "BLINDED"
    blinded.seed = None
    blinded.source_notes = ["某安 e生保参数口径合成案件；全部内容为项目自编，不代表真实理赔决定。"]
    _write_json(case_dir / "input" / "case_input.json", blinded)
    _write_json(case_dir / "input" / "policy.json", applied.policy)
    _write_json(case_dir / "input" / "bill.json", applied.bill)
    _write_json(case_dir / "input" / "claim_notice.json", applied.claim_notice)
    _write_json(case_dir / "gold" / "gold_candidate.json", {
        "case_id": applied.case_id,
        "gold_status": "candidate_pending_human_confirmation",
        "human_confirmed": False,
        "release_id": contract.version,
        "scenario": scenario,
        "contract_parameters": {
            "waiting_period_days": contract.waiting_period_days,
            "annual_deductible": str(contract.annual_deductible),
            "annual_limit": str(contract.annual_limit),
            "reimbursement_ratio": str(contract.reimbursement_ratio),
            "penalty_ratio": str(contract.penalty_ratio) if contract.penalty_ratio is not None else None,
            "eligible_hospital_text": contract.eligible_hospital_text,
        },
        "reference_adjudication": json.loads(result.model_dump_json()),
        "note": "候选金标准由参考理算器生成，只供人工逐案确认；确认前不得用于准确率报告。",
    })
    return {
        "case_id": applied.case_id,
        "scenario": scenario,
        "reference_status": result.status,
        "reference_payable": str(result.payable_amount),
        "human_status": "",
        "human_payable": "",
        "reviewer": "",
        "review_date": "",
        "notes": "",
    }


def generate_pingan_demo(output_dir, count=20, seed=42):
    """Generate certified-parameter cases with candidate gold for human review."""
    output = Path(output_dir)
    if output.exists() and any(output.iterdir()):
        raise FileExistsError(f"输出目录非空：{output}")
    output.mkdir(parents=True, exist_ok=True)
    scenarios = [SCENARIOS[i % len(SCENARIOS)] for i in range(count)]
    review_rows = []
    for index, scenario in enumerate(scenarios):
        clean = CaseFactory().build_clean(scenario, index, seed + index)
        applied, contract = apply_certified_rules(clean, rule_source="certified")
        result = ReferenceAdjudicator().adjudicate(applied)
        review_rows.append(_write_candidate_case(output, applied, contract, result, scenario))
    review_dir = output / "review"
    review_dir.mkdir(parents=True, exist_ok=True)
    with (review_dir / "review_sheet.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(review_rows[0].keys()))
        writer.writeheader()
        writer.writerows(review_rows)
    _write_json(output / "manifest.json", {
        "schema_version": "1.0",
        "dataset": "pingan_certified_parameters",
        "case_count": count,
        "gold_status": "candidate_pending_human_confirmation",
        "accuracy_reporting_allowed": False,
        "note": "候选案件与候选金标准；须人工逐案确认后才能用于认证口径评测。",
    })
    return {"output": str(output), "cases": count, "review_sheet": str(review_dir / "review_sheet.csv")}


def generate_pingan_supplement(output_dir, seed=42, start_index=20):
    """Append 2 supplemental cases covering 0.6 penalty and binding annual limit.

    Both are candidates only; human confirmation is still required before they
    can be treated as gold standards.
    """
    output = Path(output_dir)
    specs = [
        ("CLEAN_2025", start_index, "BASIC_MEDICAL_INSURANCE_PENALTY"),
        ("CLEAN_2025", start_index + 1, "ANNUAL_LIMIT_BINDING"),
    ]
    review_rows = []
    for scenario, index, label in specs:
        clean = CaseFactory().build_clean(scenario, index, seed + index)
        applied, contract = apply_certified_rules(clean, rule_source="certified")
        policy = applied.policy.model_copy(deep=True)
        if label == "BASIC_MEDICAL_INSURANCE_PENALTY":
            policy = policy.model_copy(update={"basic_medical_insurance_penalty": True})
        elif label == "ANNUAL_LIMIT_BINDING":
            remaining_target = Decimal("5000.00")
            policy = policy.model_copy(update={
                "prior_paid_amount": money(policy.annual_limit - remaining_target)})
        applied = applied.model_copy(update={"policy": policy})
        result = ReferenceAdjudicator().adjudicate(applied)
        review_rows.append(_write_candidate_case(output, applied, contract, result, label))

    review_path = output / "review" / "review_sheet.csv"
    existing = []
    if review_path.is_file():
        with review_path.open(encoding="utf-8-sig", newline="") as fh:
            existing = list(csv.DictReader(fh))
    with review_path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(review_rows[0].keys()))
        writer.writeheader()
        writer.writerows(existing + review_rows)

    manifest_path = output / "manifest.json"
    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["case_count"] = int(manifest.get("case_count", 0)) + len(review_rows)
        manifest["supplement_cases"] = manifest.get("supplement_cases", 0) + len(review_rows)
        _write_json(manifest_path, manifest)
    return {"output": str(output), "supplement_cases": len(review_rows),
            "review_sheet": str(review_path), "cases": review_rows}
