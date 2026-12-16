"""The medical rule 'diagnosis_code_valid' consumes the ICD-10 table.

The rule is the first piece of medical data actually enforced in
adjudication: a primary diagnosis code outside the ICD-10 国家临床版
table must not reach 理算 — it goes to PENDING_MEDICAL_REVIEW.
"""
from decimal import Decimal
from pathlib import Path

import pytest

from claimguard.adjudicator import ReferenceAdjudicator, indication_matches
from claimguard.case_factory import CaseFactory
from claimguard.drug_catalog import SOURCE_PDF, parse_drug_pdf
from claimguard.icd10_catalog import SOURCE_XLS, parse_icd10
from claimguard.models import Bill, BillItem, CaseInput, Hospital, Hospitalization, PatientFacts, Policy
from claimguard.semantic import rulespecs

HAS_ICD = Path(SOURCE_XLS).is_file()
HAS_DRUGS = Path(SOURCE_PDF).is_file()
requires_icd = pytest.mark.skipif(not HAS_ICD, reason="ICD-10 编码表不在仓库（gitignored）")
requires_drugs = pytest.mark.skipif(not HAS_DRUGS, reason="特药清单 PDF 不在仓库（gitignored）")


def _case(primary_code: str) -> CaseInput:
    clean = CaseFactory().build_clean("CLEAN_2025", 1, 42)
    clean.hospitalization = clean.hospitalization.model_copy(
        update={"primary_diagnosis_code": primary_code})
    return clean


@requires_icd
def test_valid_code_passes_through_to_adjudication():
    result = ReferenceAdjudicator().adjudicate(_case("J18.900"))
    assert result.status in {"APPROVED", "APPROVED_PARTIAL"}


@requires_icd
def test_legacy_short_code_is_normalized_before_lookup():
    result = ReferenceAdjudicator().adjudicate(_case("J18.9"))
    assert result.status in {"APPROVED", "APPROVED_PARTIAL"}


@requires_icd
def test_invalid_code_holds_for_medical_review():
    result = ReferenceAdjudicator().adjudicate(_case("ZZZ.999"))
    assert result.status == "PENDING_MEDICAL_REVIEW"
    assert any("编码表" in r for r in result.review_reasons)


def _with_special_drug(case: CaseInput) -> CaseInput:
    item = BillItem(
        item_code="DRUG_AKLC", name="阿基仑赛注射液", category="药品",
        quantity=Decimal("1"), unit_price=Decimal("100.00"),
        amount=Decimal("100.00"), contract_eligible=True,
    )
    case.bill = case.bill.model_copy(update={
        "items": [*case.bill.items, item],
        "reported_total": case.bill.reported_total + item.amount,
    })
    return case


def test_indication_matching_handles_clause_direction():
    # diagnosis shorter than indication clause
    assert indication_matches("肺炎", "社区获得性肺炎；下呼吸道感染")
    # diagnosis longer than indication clause
    assert indication_matches("社区获得性肺炎", "肺炎")
    # unrelated
    assert not indication_matches("肺炎", "淋巴瘤")
    assert not indication_matches("", "淋巴瘤")


@requires_drugs
def test_indication_pass_rate_on_drug_catalog():
    """Every indication clause should accept itself as a diagnosis."""
    drugs = parse_drug_pdf()
    total = matched = 0
    for drug in drugs:
        for clause in [c.strip() for c in drug["indications"].split("；") if c.strip()]:
            if len(clause) < 2:
                continue
            total += 1
            matched += indication_matches(clause, drug["indications"])
    assert total > 0
    assert matched == total, f"{matched}/{total} indication clauses match themselves"


@requires_icd
@requires_drugs
def test_special_drug_with_matching_indication_adjudicates():
    case = _with_special_drug(_case("C85.900"))
    case.hospitalization = case.hospitalization.model_copy(
        update={"primary_diagnosis_text": "淋巴瘤"})
    result = ReferenceAdjudicator().adjudicate(case)
    assert result.status in {"APPROVED", "APPROVED_PARTIAL"}


@requires_icd
@requires_drugs
def test_special_drug_indication_mismatch_holds_medical_review():
    case = _with_special_drug(_case("J18.900"))
    result = ReferenceAdjudicator().adjudicate(case)
    assert result.status == "PENDING_MEDICAL_REVIEW"
    assert "阿基仑赛注射液" in result.review_reasons[0]
    assert "肺炎" in result.review_reasons[0]


def test_rule_spec_exists_and_is_medical_type():
    medical = [s for s in rulespecs() if s.rule_type == "diagnosis_code_valid"]
    assert len(medical) == 2  # one per demo contract version
    assert medical[0].parameters["table"] == "ICD-10-国家临床版2.0"


@requires_icd
def test_injected_invalid_code_still_blocks_adjudication():
    from claimguard.error_injector import inject_errors
    clean = CaseFactory().build_clean("CLEAN_2025", 1, 42)
    observed = clean.model_copy(deep=True)
    observed.hospitalization = observed.hospitalization.model_copy(
        update={"primary_diagnosis_code": "DEMO_BOGUS"})
    result = ReferenceAdjudicator().adjudicate(observed)
    observed, errors = inject_errors(observed, result)
    assert result.status == "PENDING_MEDICAL_REVIEW"
