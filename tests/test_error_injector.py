from decimal import Decimal

import pytest

from claimguard.adjudicator import ReferenceAdjudicator
from claimguard.case_factory import CaseFactory
from claimguard.error_injector import inject_errors
from claimguard.models import money


@pytest.mark.parametrize("scenario,index", [
    ("WAITING_PERIOD_OVERRIDDEN", 5),
    ("INACTIVE_POLICY_OVERRIDDEN", 7),
    ("PRIVATE_HOSPITAL_OVERRIDDEN", 8),
    ("SPECIAL_DEPARTMENT_OVERRIDDEN", 9),
    ("NON_DISCLOSURE_MISSED", 10),
    ("PREEXISTING_REVIEW_MISSED", 11),
    ("REQUIRED_DOCUMENT_MISSING", 19),
])
def test_early_decision_error_preserves_all_other_calculation_rules(scenario, index):
    clean = CaseFactory().build_clean(scenario, index, 42 + index)
    result = ReferenceAdjudicator().adjudicate(clean)
    observed, errors = inject_errors(clean, result)
    eligible = money(sum((i.amount for i in clean.bill.items if i.contract_eligible), Decimal("0")))
    deductible = min(eligible, clean.policy.annual_deductible)
    remaining = clean.policy.annual_limit - clean.policy.prior_paid_amount
    expected = money(min(max(Decimal("0"), eligible - deductible) * clean.policy.reimbursement_ratio, remaining))
    assert observed.claim_notice.approved_amount == expected
    assert observed.claim_notice.applied_deductible == deductible
    assert money(sum((d.amount for d in observed.claim_notice.deductions), Decimal("0"))) == money(clean.bill.computed_total() - eligible)
    assert observed.bill == clean.bill
    assert observed.policy == clean.policy
    assert len(errors) == 1


def test_nondisclosure_error_does_not_also_hide_preexisting_review():
    clean = CaseFactory().build_clean("NON_DISCLOSURE_MISSED", 10, 52)
    assert clean.hospitalization.primary_diagnosis_text == "肺炎"
    fixed = clean.model_copy(deep=True)
    fixed.health_disclosure.questions[0].answer = True
    corrected = ReferenceAdjudicator().adjudicate(fixed)
    assert corrected.status == "APPROVED_PARTIAL"
    assert corrected.payable_amount > 0


def test_specific_calculation_error_amounts_are_exact():
    factory = CaseFactory()
    engine = ReferenceAdjudicator()
    for scenario, index in [("DEDUCTIBLE_OMITTED", 16), ("WRONG_REIMBURSEMENT_RATIO", 17), ("ANNUAL_LIMIT_IGNORED", 18)]:
        clean = factory.build_clean(scenario, index, 42 + index)
        result = engine.adjudicate(clean)
        observed, _ = inject_errors(clean, result)
        if scenario == "DEDUCTIBLE_OMITTED":
            assert observed.claim_notice.approved_amount == money(result.eligible_amount * clean.policy.reimbursement_ratio)
        elif scenario == "WRONG_REIMBURSEMENT_RATIO":
            base = result.eligible_amount - result.deductible_applied
            assert observed.claim_notice.approved_amount == money(base * Decimal("0.60"))
        else:
            assert result.payable_amount == Decimal("5000.00")
            assert observed.claim_notice.approved_amount > Decimal("5000.00")


def test_bill_total_error_only_changes_reported_total_and_claimed_amount():
    clean = CaseFactory().build_clean("BILL_TOTAL_MISMATCH", 14, 56)
    result = ReferenceAdjudicator().adjudicate(clean)
    observed, errors = inject_errors(clean, result)
    assert observed.bill.reported_total == money(clean.bill.reported_total + Decimal("1000.00"))
    assert observed.bill.computed_total() == clean.bill.computed_total()
    assert observed.claim_notice.approved_amount == result.payable_amount
    assert errors[0].location == "bill.reported_total"
