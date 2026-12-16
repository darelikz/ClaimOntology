"""Public data contracts for synthetic ClaimGuard cases."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class CaseModel(BaseModel):
    model_config = ConfigDict(validate_assignment=True, extra="forbid")


class Contract(CaseModel):
    contract_id: str
    version: str
    valid_from: date
    valid_to: date
    waiting_period_days: int = Field(ge=0)
    annual_limit: Decimal = Field(gt=0)
    annual_deductible: Decimal = Field(ge=0)
    reimbursement_ratio: Decimal = Field(gt=0, le=1)
    penalty_ratio: Decimal | None = Field(default=None, gt=0, le=1)
    eligible_hospital_text: str
    preexisting_requires_review: bool = True
    source_clause: str
    synthetic_demo: Literal[True] | bool = True
    certified_real_terms: bool = False


class Policy(CaseModel):
    policy_id: str
    contract_version: str
    application_date: date
    effective_date: date
    expiry_date: date
    annual_limit: Decimal = Field(gt=0)
    annual_deductible: Decimal = Field(ge=0)
    reimbursement_ratio: Decimal = Field(gt=0, le=1)
    basic_medical_insurance_penalty: bool = False
    prior_paid_amount: Decimal = Field(ge=0, default=Decimal("0"))
    endorsements: list[str] = Field(default_factory=list)
    source_clause: str


class MedicalEvent(CaseModel):
    event_id: str
    event_date: date
    recorded_at: date
    diagnosis_text: str
    diagnosis_code: str = ""
    keywords: list[str] = Field(default_factory=list)
    evidence_type: str = "synthetic_structured_history"
    source: str = "claimguard_builtin_synthetic"


class PatientFacts(CaseModel):
    patient_id: str
    display_name: str
    birth_date: date
    gender: str
    pre_policy_history: list[MedicalEvent] = Field(default_factory=list)
    source: str = "claimguard_builtin_synthetic"
    synthetic: Literal[True] = True


class DisclosureQuestion(CaseModel):
    question_id: str
    question_version: str
    question_text: str
    lookback_days: int | None = Field(default=None, ge=0)
    keywords: list[str]
    diagnosis_code_prefixes: list[str] = Field(default_factory=list)
    answer: bool
    answered_at: date


class HealthDisclosure(CaseModel):
    disclosure_id: str
    questions: list[DisclosureQuestion]


class Hospitalization(CaseModel):
    encounter_id: str
    admission_date: date
    discharge_date: date
    primary_diagnosis_text: str
    primary_diagnosis_code: str
    history_notes: str
    present_documents: list[str] = Field(default_factory=lambda: [
        "discharge_summary", "itemized_bill", "medical_record"
    ])


class Hospital(CaseModel):
    hospital_id: str
    name: str
    level: str
    is_public: bool
    department: str
    qualification_valid: bool = True
    source: str = "claimguard_synthetic_provider"


class BillItem(CaseModel):
    item_code: str
    name: str
    category: str
    quantity: Decimal = Field(gt=0)
    unit_price: Decimal = Field(ge=0)
    amount: Decimal = Field(ge=0)
    contract_eligible: bool
    exclusion_reason: str = ""

    @model_validator(mode="after")
    def amount_matches_quantity(self):
        expected = (self.quantity * self.unit_price).quantize(Decimal("0.01"))
        if self.amount.quantize(Decimal("0.01")) != expected:
            raise ValueError(f"{self.item_code}: quantity * unit_price != amount")
        if self.contract_eligible and self.exclusion_reason:
            raise ValueError("eligible item cannot have an exclusion reason")
        return self


class Bill(CaseModel):
    bill_id: str
    currency: Literal["CNY"] = "CNY"
    reported_total: Decimal = Field(ge=0)
    items: list[BillItem]
    price_source: str = "project_defined_synthetic_prices_not_market_rates"

    def computed_total(self) -> Decimal:
        return money(sum((item.amount for item in self.items), Decimal("0")))


class Deduction(CaseModel):
    item_code: str
    item_name: str
    amount: Decimal = Field(ge=0)
    reason: str
    rule_id: str


class CalculationStep(CaseModel):
    step: int
    action: str
    input_amount: Decimal
    output_amount: Decimal
    rule_id: str
    details: dict[str, str] = Field(default_factory=dict)


class AdjudicationResult(CaseModel):
    status: str
    total_billed: Decimal
    eligible_amount: Decimal
    deductible_applied: Decimal
    ratio_applied: Decimal
    remaining_limit: Decimal
    payable_amount: Decimal
    calculation_steps: list[CalculationStep] = Field(default_factory=list)
    deductions: list[Deduction] = Field(default_factory=list)
    review_reasons: list[str] = Field(default_factory=list)
    rule_references: list[str] = Field(default_factory=list)


class ClaimNotice(CaseModel):
    claim_id: str
    case_id: str
    decision: str
    claimed_amount: Decimal
    approved_amount: Decimal
    applied_deductible: Decimal
    applied_ratio: Decimal
    deductions: list[Deduction] = Field(default_factory=list)
    rationale: str


class CaseInput(CaseModel):
    case_id: str
    seed: int | None
    scenario: str
    synthetic_demo: Literal[True] = True
    contract: Contract
    policy: Policy
    patient: PatientFacts
    health_disclosure: HealthDisclosure
    hospitalization: Hospitalization
    hospital: Hospital
    bill: Bill
    claim_notice: ClaimNotice
    source_notes: list[str] = Field(default_factory=list)


class InjectedError(CaseModel):
    error_id: str
    error_type: str
    location: str
    original_value: str | int | bool | None
    observed_value: str | int | bool | None
    expected_detection: bool = True


class EvidenceAnchor(CaseModel):
    document_id: str
    field: str
    text: str
    page: int = Field(ge=1)
    bbox: list[float]
    coordinate_system: Literal["pdf_bottom_up"] = "pdf_bottom_up"


class GoldStandard(CaseModel):
    case_id: str
    expected_clean: bool
    expected_adjudication: AdjudicationResult
    clean_claim_notice: ClaimNotice
    injected_errors: list[InjectedError] = Field(default_factory=list)
    expected_error_types: list[str] = Field(default_factory=list)
    gold_access: Literal["evaluation_only"] = "evaluation_only"
    human_confirmed: bool = False
    reviewer: str = ""
    review_date: str = ""
    notes: list[str] = Field(default_factory=list)


def money(value: Decimal | str | int | float) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"))
