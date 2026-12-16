"""Self-authored demo contracts; no restricted policy text is embedded."""
from datetime import date
from decimal import Decimal

from .models import Contract


DEMO_CONTRACTS = {
    "V2024": Contract(
        contract_id="CG_MEDICAL_DEMO", version="V2024",
        valid_from=date(2024, 1, 1), valid_to=date(2024, 12, 31),
        waiting_period_days=90, annual_limit=Decimal("200000.00"),
        annual_deductible=Decimal("10000.00"), reimbursement_ratio=Decimal("1.00"),
        eligible_hospital_text="二级及以上公立医院普通部（演示约定）",
        source_clause="CG-DEMO-2024-2.4",
    ),
    "V2025": Contract(
        contract_id="CG_MEDICAL_DEMO", version="V2025",
        valid_from=date(2025, 1, 1), valid_to=date(2025, 12, 31),
        waiting_period_days=30, annual_limit=Decimal("200000.00"),
        annual_deductible=Decimal("8000.00"), reimbursement_ratio=Decimal("0.90"),
        eligible_hospital_text="二级及以上公立医院普通部（演示约定）",
        source_clause="CG-DEMO-2025-2.4",
    ),
}

ENDORSEMENTS = {
    "END_2024_DEDUCTIBLE_5000": {
        "effective_from": date(2024, 7, 1),
        "description": "演示批单：年度免赔额调整为5000元",
        "annual_deductible": Decimal("5000.00"),
        "source_clause": "CG-DEMO-END-2024-01",
    }
}


def contract_for_date(day: date) -> Contract:
    for contract in DEMO_CONTRACTS.values():
        if contract.valid_from <= day <= contract.valid_to:
            return contract
    raise ValueError(f"No demo contract valid on {day}")
