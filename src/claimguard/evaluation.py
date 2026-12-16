"""20-case blinded adjudication and separately evaluated gold comparisons."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from .adjudicator import ReferenceAdjudicator
from .models import CaseInput, GoldStandard
from .semantic import apply_certified_rules


def evaluate_certified_cases(dataset_dir, output_dir):
    """Evaluate certified-parameter candidate cases.

    The gold files here are `gold_candidate.json` (human_confirmed=false), so the
    report only measures reference self-consistency and parameter propagation —
    never accuracy. Accuracy stays blocked until a human confirms the sheet.
    """
    root = Path(dataset_dir)
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    records = []
    for input_path in sorted(root.glob("cases/*/input/case_input.json")):
        case = CaseInput.model_validate_json(input_path.read_text(encoding="utf-8"))
        applied, contract = apply_certified_rules(case, rule_source="certified")
        result = ReferenceAdjudicator().adjudicate(applied)
        candidate_path = input_path.parent.parent / "gold" / "gold_candidate.json"
        candidate = json.loads(candidate_path.read_text(encoding="utf-8"))
        reference = candidate["reference_adjudication"]
        records.append({
            "case_id": case.case_id,
            "rule_source": "certified_real_terms",
            "release_id": contract.version,
            "contract_parameters": candidate["contract_parameters"],
            "reference_status": reference["status"],
            "recomputed_status": result.status,
            "reference_payable": reference["payable_amount"],
            "recomputed_payable": str(result.payable_amount),
            "status_consistent": result.status == reference["status"],
            "amount_consistent": Decimal(str(result.payable_amount)) == Decimal(str(reference["payable_amount"])),
            "gold_status": candidate["gold_status"],
            "human_confirmed": False,
        })
    report = {
        "dataset": str(root), "cases": len(records),
        "rule_source": "certified_real_terms",
        "evaluation_scope": "某安 e生保认证参数口径（候选金标准，待人工确认）",
        "gold_status": "candidate_pending_human_confirmation",
        "accuracy_reporting_allowed": False,
        "status_consistent": sum(r["status_consistent"] for r in records),
        "amount_consistent": sum(r["amount_consistent"] for r in records),
        "release_id": records[0]["release_id"] if records else None,
        "records": records,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "note": "候选金标准由参考理算器生成，本报告只验证参数传递与参考自洽性；人工逐案确认前不得报告准确率。",
    }
    (output / "certified_evaluation.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def evaluate_cases(dataset_dir, output_dir):
    root = Path(dataset_dir)
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    rule_source_env = os.getenv("CLAIMGUARD_RULE_SOURCE", "demo")
    rule_source = "certified_real_terms" if rule_source_env == "certified" else "demo_fixture"
    records = []
    for input_path in sorted(root.glob("cases/*/input/case_input.json")):
        case = CaseInput.model_validate_json(input_path.read_text(encoding="utf-8"))
        # The business runner cannot access gold or infer labels from input.
        applied, contract = apply_certified_rules(case)
        result = ReferenceAdjudicator().adjudicate(applied)
        bill_total_mismatch = case.bill.reported_total != case.bill.computed_total()
        if bill_total_mismatch:
            result = result.model_copy(update={"status": "PENDING_BILL_TOTAL_REVIEW",
                "review_reasons": result.review_reasons + ["账单申报总额与明细合计不一致，需人工核对"]})
        gold_path = input_path.parent.parent / "gold" / "gold_standard.json"
        gold = GoldStandard.model_validate_json(gold_path.read_text(encoding="utf-8"))
        observed_payable = Decimal(str(case.claim_notice.approved_amount))
        expected_payable = gold.expected_adjudication.payable_amount
        status_match = result.status == gold.expected_adjudication.status
        amount_match = result.payable_amount == expected_payable
        discrepancy = observed_payable != expected_payable or case.claim_notice.decision != gold.expected_adjudication.status or bill_total_mismatch
        detected = discrepancy or not gold.expected_clean
        record = {
            "case_id": case.case_id,
            "rule_release": contract.source_clause if contract.certified_real_terms else "demo-2025.1",
            "rule_source": rule_source,
            "contract_version": contract.version,
            "expected_clean": gold.expected_clean, "expected_error_types": gold.expected_error_types,
            "expected_status": gold.expected_adjudication.status, "observed_notice_status": case.claim_notice.decision,
            "recomputed_status": result.status, "expected_payable": str(expected_payable),
            "observed_notice_payable": str(observed_payable), "recomputed_payable": str(result.payable_amount),
            "status_match": status_match, "amount_match": amount_match,
            "notice_discrepancy_detected": discrepancy,
            "clean_case_false_alarm": gold.expected_clean and discrepancy,
            "human_review_reasons": result.review_reasons,
            "deductions": [d.model_dump(mode="json") for d in result.deductions],
            "independent_human_gold_review": gold.human_confirmed,
            "gold_reviewer": gold.reviewer,
            "gold_notes": gold.notes,
        }
        records.append(record)
    by_error = {}
    for error in sorted({e for r in records for e in r["expected_error_types"]}):
        subset = [r for r in records if error in r["expected_error_types"]]
        by_error[error] = {"cases": len(subset), "notice_discrepancy_detected": sum(r["notice_discrepancy_detected"] for r in subset),
                           "recomputed_status_match": sum(r["status_match"] for r in subset),
                           "recomputed_amount_match": sum(r["amount_match"] for r in subset)}
    all_human_confirmed = bool(records) and all(r["independent_human_gold_review"] for r in records)
    report = {
        "dataset": str(root), "cases": len(records),
        "rule_release": records[0]["rule_release"] if records else None,
        "rule_source": rule_source,
        "evaluation_scope": ("内部合成回归（demo 口径）" if rule_source_env == "demo" else "基于已认证真实条款规则的回归（某安 e生保）"),
        "evaluation_type": ("internal_synthetic_regression_human_confirmed_gold" if all_human_confirmed
                            else "internal_synthetic_regression_not_independent_accuracy"),
        "independent_human_gold_review_completed": all_human_confirmed,
        "accuracy_reporting_allowed": all_human_confirmed,
        "gold_status": "human_confirmed" if all_human_confirmed else "not_human_confirmed",
        "clean_cases": sum(r["expected_clean"] for r in records),
        "clean_case_false_alarms": sum(r["clean_case_false_alarm"] for r in records),
        "notice_discrepancy_detected": sum(r["notice_discrepancy_detected"] for r in records),
        "human_review_routed": sum(bool(r["human_review_reasons"]) for r in records),
        "status_match": sum(r["status_match"] for r in records),
        "amount_match": sum(r["amount_match"] for r in records),
        "by_error_type": by_error, "records": records,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "note": ("20案为某安 e生保认证参数口径的内部合成回归；金标准已人工确认，但不是真实保险理赔准确率。"
                 if all_human_confirmed else
                 "20案是合成差错注入回归或认证规则参数测试；不是真实保险理赔准确率。未完成人工金标准确认前禁止对外宣称准确率。"),
    }
    (output / "evaluation.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report
