"""Read user-supplied Synthea CSV into public PatientFacts; no remote fetching."""
import csv
from datetime import datetime
from pathlib import Path

from .models import MedicalEvent, PatientFacts


def _day(value, fallback):
    if not value:
        return fallback
    return datetime.fromisoformat(value[:10]).date()


class SyntheaCsvAdapter:
    def __init__(self, input_dir, as_of=None):
        self.root = Path(input_dir)
        self.as_of = as_of

    def _rows(self, filename):
        path = self.root / filename
        if not path.exists():
            return []
        with path.open(encoding="utf-8-sig", newline="") as handle:
            return list(csv.DictReader(handle))

    def read(self, limit=None) -> list[PatientFacts]:
        patients = self._rows("patients.csv")
        conditions = self._rows("conditions.csv")
        if limit is not None:
            patients = patients[:limit]
        output = []
        for row in patients:
            patient_id = row.get("Id") or row.get("ID")
            if not patient_id:
                raise ValueError("patients.csv is missing Id")
            birth = _day(row.get("BIRTHDATE"), datetime(1970, 1, 1).date())
            history = []
            for index, condition in enumerate(conditions):
                if condition.get("PATIENT") != patient_id:
                    continue
                start = _day(condition.get("START"), birth)
                if self.as_of is not None and start >= self.as_of:
                    continue
                description = condition.get("DESCRIPTION", "synthetic condition")
                history.append(MedicalEvent(
                    event_id=condition.get("Id") or f"SYNDIAG_{patient_id}_{index}",
                    event_date=start, recorded_at=start, diagnosis_text=description,
                    diagnosis_code=condition.get("CODE", ""),
                    keywords=[description] if description else [],
                    source="synthea_user_supplied_csv",
                ))
            output.append(PatientFacts(
                patient_id=patient_id,
                display_name=f"SyntheaSynthetic_{patient_id[:8]}",
                birth_date=birth, gender=row.get("GENDER", "unknown"),
                pre_policy_history=sorted(history, key=lambda e: e.event_date),
                source="synthea_user_supplied_csv",
            ))
        return output
