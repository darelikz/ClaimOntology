import csv

from claimguard.synthea_adapter import SyntheaCsvAdapter


def test_user_supplied_synthea_csv_is_adapted_without_network(tmp_path):
    (tmp_path / "patients.csv").write_text(
        "Id,BIRTHDATE,GENDER\nsyn-001,1980-01-02,F\n", encoding="utf-8"
    )
    (tmp_path / "conditions.csv").write_text(
        "Id,PATIENT,START,CODE,DESCRIPTION\ncond-1,syn-001,2020-03-04,E04.1,Thyroid nodule\n",
        encoding="utf-8",
    )
    patients = SyntheaCsvAdapter(tmp_path).read()
    assert len(patients) == 1
    patient = patients[0]
    assert patient.patient_id == "syn-001"
    assert patient.display_name == "SyntheaSynthetic_syn-001"
    assert patient.pre_policy_history[0].diagnosis_text == "Thyroid nodule"
    assert patient.pre_policy_history[0].source == "synthea_user_supplied_csv"
    assert patient.synthetic is True
