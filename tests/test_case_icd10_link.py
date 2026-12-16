"""Every synthetic-case diagnosis code must resolve in the ICD-10 clinical table."""
from pathlib import Path

import pytest

from claimguard.case_factory import CaseFactory
from claimguard.icd10_catalog import SOURCE_XLS, parse_icd10

pytestmark = pytest.mark.skipif(
    not Path(SOURCE_XLS).is_file(),
    reason="ICD-10 原始编码表不在仓库（gitignored）",
)


def test_case_diagnosis_codes_resolve_in_icd10_table():
    table = {c["code"] for c in parse_icd10()}
    factory = CaseFactory()
    for scenario in {"CLEAN_2025", "CLEAN_2024", "CLEAN_ENDORSEMENT",
                     "WAITING_PERIOD_OVERRIDDEN", "INACTIVE_POLICY_OVERRIDDEN",
                     "NON_DISCLOSURE_MISSED", "PREEXISTING_REVIEW_MISSED",
                     "CLEAN_DISCLOSED_HISTORY"}:
        case = factory.build_clean(scenario, 1, 42)
        primary = case.hospitalization.primary_diagnosis_code
        assert primary in table, f"{scenario}: {primary} 不在权威编码表"
        for event in case.patient.pre_policy_history:
            assert event.diagnosis_code in table, (
                f"{scenario}: 既往史 {event.diagnosis_code} 不在权威编码表")
