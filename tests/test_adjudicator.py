from decimal import Decimal

from claimguard.adjudicator import ReferenceAdjudicator
from claimguard.case_factory import CaseFactory


def test_reference_adjudication_uses_decimal_and_expected_amount():
    case = CaseFactory().build_clean("CLEAN_2024", 0, 42)
    result = ReferenceAdjudicator().adjudicate(case)
    assert case.bill.reported_total == Decimal("29925.00")
    assert result.eligible_amount == Decimal("25410.00")
    assert result.deductible_applied == Decimal("10000.00")
    assert result.payable_amount == Decimal("15410.00")
    assert [s.action for s in result.calculation_steps] == [
        "remove_excluded_items", "apply_deductible", "apply_reimbursement_ratio",
        "apply_remaining_annual_limit",
    ]


def test_waiting_period_and_missing_documents_are_not_auto_approved():
    waiting = CaseFactory().build_clean("WAITING_PERIOD_OVERRIDDEN", 5, 47)
    missing = CaseFactory().build_clean("REQUIRED_DOCUMENT_MISSING", 19, 61)
    engine = ReferenceAdjudicator()
    assert engine.adjudicate(waiting).status == "REJECTED_WAITING_PERIOD"
    assert engine.adjudicate(waiting).payable_amount == Decimal("0.00")
    assert engine.adjudicate(missing).status == "PENDING_DOCUMENTS"


def test_health_disclosure_review_is_not_automatic_rescission():
    factory = CaseFactory()
    engine = ReferenceAdjudicator()
    undisclosed = factory.build_clean("NON_DISCLOSURE_MISSED", 10, 52)
    disclosed = factory.build_clean("CLEAN_DISCLOSED_HISTORY", 3, 45)
    preexisting = factory.build_clean("PREEXISTING_REVIEW_MISSED", 11, 53)
    assert engine.adjudicate(undisclosed).status == "PENDING_UNDERWRITING_REVIEW"
    assert engine.adjudicate(preexisting).status == "PENDING_PREEXISTING_REVIEW"
    assert engine.adjudicate(disclosed).status == "APPROVED_PARTIAL"


def test_remaining_annual_limit_caps_payable_amount():
    case = CaseFactory().build_clean("ANNUAL_LIMIT_IGNORED", 18, 60)
    result = ReferenceAdjudicator().adjudicate(case)
    assert result.remaining_limit == Decimal("5000.00")
    assert result.payable_amount == Decimal("5000.00")
    assert result.calculation_steps[-1].output_amount == Decimal("5000.00")
