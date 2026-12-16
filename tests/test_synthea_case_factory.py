from datetime import date

import pytest

from claimguard.adjudicator import ReferenceAdjudicator
from claimguard.case_factory import CaseFactory
from claimguard.models import MedicalEvent, PatientFacts


def test_external_diabetes_english_text_uses_icd_family_and_filters_future():
    patient = PatientFacts(
        patient_id="external-synthetic", display_name="ExternalSynthetic", birth_date=date(1980, 1, 1),
        gender="unknown", source="synthea_user_supplied_csv",
        pre_policy_history=[
            MedicalEvent(event_id="diabetes", event_date=date(2020, 1, 1), recorded_at=date(2020, 1, 1),
                         diagnosis_text="Diabetes mellitus", diagnosis_code="E11.9", keywords=["Diabetes mellitus"],
                         source="synthea_user_supplied_csv"),
            MedicalEvent(event_id="future", event_date=date(2026, 1, 1), recorded_at=date(2026, 1, 1),
                         diagnosis_text="Future condition", diagnosis_code="X99", keywords=["Future"],
                         source="synthea_user_supplied_csv"),
        ],
    )
    case = CaseFactory().build_clean("PREEXISTING_REVIEW_MISSED", 11, 53, patient=patient)
    assert all(e.event_date < case.policy.application_date for e in case.patient.pre_policy_history)
    assert "Future condition" not in case.hospitalization.history_notes
    result = ReferenceAdjudicator().adjudicate(case)
    assert result.status == "PENDING_PREEXISTING_REVIEW"


def test_incompatible_external_patient_is_rejected_instead_of_writing_false_gold():
    patient = PatientFacts(
        patient_id="external-synthetic", display_name="ExternalSynthetic", birth_date=date(1980, 1, 1),
        gender="unknown", source="synthea_user_supplied_csv",
        pre_policy_history=[MedicalEvent(
            event_id="pneumonia", event_date=date(2020, 1, 1), recorded_at=date(2020, 1, 1),
            diagnosis_text="肺炎", diagnosis_code="J18.9", keywords=["肺炎"],
        )],
    )
    with pytest.raises(ValueError, match="incompatible"):
        CaseFactory().build_clean("DEDUCTIBLE_OMITTED", 16, 58, patient=patient)
