from datetime import date

from claimguard.synthea_adapter import SyntheaCsvAdapter


def test_as_of_filters_future_conditions(tmp_path):
    (tmp_path / "patients.csv").write_text("Id,BIRTHDATE,GENDER\np1,1980-01-01,F\n", encoding="utf-8")
    (tmp_path / "conditions.csv").write_text(
        "Id,PATIENT,START,CODE,DESCRIPTION\nc1,p1,2020-01-01,E11.9,Diabetes\nc2,p1,2026-01-01,X99,Future\n",
        encoding="utf-8",
    )
    patients = SyntheaCsvAdapter(tmp_path, as_of=date(2024, 1, 1)).read()
    assert len(patients[0].pre_policy_history) == 1
    assert patients[0].pre_policy_history[0].diagnosis_code == "E11.9"
