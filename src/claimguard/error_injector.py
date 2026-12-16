"""Deterministic copy-and-mutate error injector. Gold truth is never an input here."""
from decimal import Decimal

from .models import AdjudicationResult, CaseInput, Deduction, InjectedError, money


def _error(case: CaseInput, kind: str, location: str, original, observed) -> InjectedError:
    return InjectedError(
        error_id=f"ERR_{case.case_id}_{kind}", error_type=kind, location=location,
        original_value=None if original is None else str(original),
        observed_value=None if observed is None else str(observed),
    )


def inject_errors(clean: CaseInput, result: AdjudicationResult) -> tuple[CaseInput, list[InjectedError]]:
    scenario = clean.scenario
    observed = clean.model_copy(deep=True)
    if scenario.startswith("CLEAN"):
        return observed, []

    policy = observed.policy
    notice = observed.claim_notice
    remaining = money(max(Decimal("0"), policy.annual_limit - policy.prior_paid_amount))
    eligible = money(sum((i.amount for i in observed.bill.items if i.contract_eligible), Decimal("0")))
    naive_deductible = min(eligible, policy.annual_deductible)
    naive = money(min(
        max(Decimal("0"), eligible - naive_deductible) * policy.reimbursement_ratio,
        remaining,
    ))

    approval_scenarios = {
        "WAITING_PERIOD_OVERRIDDEN", "INACTIVE_POLICY_OVERRIDDEN",
        "PRIVATE_HOSPITAL_OVERRIDDEN", "SPECIAL_DEPARTMENT_OVERRIDDEN",
        "NON_DISCLOSURE_MISSED", "PREEXISTING_REVIEW_MISSED", "REQUIRED_DOCUMENT_MISSING",
    }
    if scenario in approval_scenarios:
        original = notice.approved_amount
        notice.decision = "APPROVED_PARTIAL"
        notice.approved_amount = naive
        notice.applied_deductible = naive_deductible
        notice.deductions = [
            Deduction(item_code=i.item_code, item_name=i.name, amount=i.amount,
                      reason=i.exclusion_reason, rule_id="CG-DEMO-EXCLUSION-1")
            for i in observed.bill.items if not i.contract_eligible
        ]
        notice.rationale = "依据演示合同及已有材料完成审核。"
        kind = scenario
        return observed, [_error(clean, kind, "claim_notice.approved_amount", original, naive)]

    if scenario == "FALSE_NON_DISCLOSURE_REJECTION":
        original = notice.approved_amount
        notice.decision = "REJECTED_NON_DISCLOSURE"
        notice.approved_amount = Decimal("0.00")
        notice.rationale = "依据健康告知审核结论处理。"
        return observed, [_error(clean, scenario, "claim_notice.decision", "APPROVED_PARTIAL", notice.decision)]

    if scenario == "EXCLUDED_ITEM_OMITTED":
        deduction = notice.deductions[0]
        code = deduction.item_code
        original = deduction.amount
        notice.deductions = [d for d in notice.deductions if d.item_code != code]
        notice.approved_amount = money(min(result.payable_amount + original * policy.reimbursement_ratio, remaining))
        return observed, [_error(clean, scenario, f"claim_notice.deductions[{code}]", original, "0.00")]

    if scenario == "BILL_TOTAL_MISMATCH":
        original = observed.bill.reported_total
        changed = money(original + Decimal("1000.00"))
        observed.bill.reported_total = changed
        notice.claimed_amount = changed
        return observed, [_error(clean, scenario, "bill.reported_total", original, changed)]

    if scenario == "DEDUCTION_UNDERSTATED":
        deduction = notice.deductions[0]
        original = deduction.amount
        delta = min(Decimal("100.00"), original)
        deduction.amount = money(original - delta)
        notice.approved_amount = money(result.payable_amount + delta)
        return observed, [_error(clean, scenario, f"claim_notice.deductions[{deduction.item_code}]", original, deduction.amount)]

    if scenario == "DEDUCTIBLE_OMITTED":
        changed = money(min(result.eligible_amount * policy.reimbursement_ratio, remaining))
        original = notice.approved_amount
        notice.approved_amount = changed
        notice.applied_deductible = Decimal("0.00")
        return observed, [_error(clean, scenario, "claim_notice.applied_deductible", policy.annual_deductible, "0.00")]

    if scenario == "WRONG_REIMBURSEMENT_RATIO":
        changed_ratio = Decimal("0.60")
        changed = money(min(
            max(Decimal("0"), result.eligible_amount - result.deductible_applied) * changed_ratio,
            remaining,
        ))
        original = notice.approved_amount
        notice.applied_ratio = changed_ratio
        notice.approved_amount = changed
        return observed, [_error(clean, scenario, "claim_notice.applied_ratio", result.ratio_applied, changed_ratio)]

    if scenario == "ANNUAL_LIMIT_IGNORED":
        changed = money(max(Decimal("0"), result.eligible_amount - result.deductible_applied) * policy.reimbursement_ratio)
        original = notice.approved_amount
        notice.approved_amount = changed
        return observed, [_error(clean, scenario, "claim_notice.approved_amount", original, changed)]

    raise ValueError(f"Unsupported scenario: {scenario}")
