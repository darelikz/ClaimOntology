"""Independent deterministic reference adjudicator. Never reads injected gold errors."""
import re
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from .models import (
    AdjudicationResult, Bill, CalculationStep, CaseInput, ClaimNotice,
    Deduction, money,
)

_INDICATION_SPLIT = re.compile(r"[；;，,、。\n]")


def indication_matches(diagnosis: str, indications: str) -> bool:
    """Diagnosis matches an indication when either direction contains the other.

    Real indications are clauses like '社区获得性肺炎' or '下呼吸道感染'; a
    diagnosis of '肺炎' matches the first, and a diagnosis of '社区获得性肺炎'
    matches the second after clause splitting. Very short clauses (<2 chars)
    are ignored to avoid noise.
    """
    diagnosis = "".join((diagnosis or "").split())
    indications = (indications or "").strip()
    if not diagnosis or not indications:
        return False
    compact = "".join(indications.split())
    if diagnosis in compact:
        return True
    for clause in _INDICATION_SPLIT.split(indications):
        clause = "".join(clause.split())
        if len(clause) >= 2 and clause in diagnosis:
            return True
    return False


_ICD10_TABLE: set[str] | None = None
_ICD10_LOADED = False
_SPECIAL_DRUGS: dict[str, dict] | None = None


def _special_drugs() -> dict[str, dict]:
    """IAC special-drug generic/trade names keyed to their indications.

    If the source PDF is not present (fresh clone without download/), return
    an empty map so the drug-indication rule is skipped instead of crashing.
    """
    global _SPECIAL_DRUGS
    if _SPECIAL_DRUGS is None:
        from .drug_catalog import parse_drug_pdf
        _SPECIAL_DRUGS = {}
        try:
            for drug in parse_drug_pdf():
                for name in {drug["generic_name"], drug["trade_name"]}:
                    if name:
                        _SPECIAL_DRUGS["".join(name.split())] = drug
        except FileNotFoundError:
            _SPECIAL_DRUGS = {}
    return _SPECIAL_DRUGS


def _icd10_table() -> set[str]:
    """Codes of the ICD-10 国家临床版 2.0 table (parsed once, cached).

    Returns an empty set when the source xls is unavailable (fresh clone
    without download/); callers treat empty as "cannot validate, skip".
    """
    global _ICD10_TABLE, _ICD10_LOADED
    if _ICD10_TABLE is None:
        from .icd10_catalog import parse_icd10
        try:
            _ICD10_TABLE = {c["code"] for c in parse_icd10()}
        except FileNotFoundError:
            _ICD10_TABLE = set()
        _ICD10_LOADED = True
    return _ICD10_TABLE


class ReferenceAdjudicator:
    def _effective_ratio(self, case: CaseInput) -> Decimal:
        """60% penalty when basic-medical-insurance status was chosen at
        underwriting but no basic-medical compensation was obtained at visit."""
        if case.policy.basic_medical_insurance_penalty and case.contract.penalty_ratio is not None:
            return case.contract.penalty_ratio
        return case.policy.reimbursement_ratio

    def _early(self, case: CaseInput, status: str, reason: str, total: Decimal) -> AdjudicationResult:
        remaining = money(max(Decimal("0"), case.policy.annual_limit - case.policy.prior_paid_amount))
        return AdjudicationResult(
            status=status, total_billed=total, eligible_amount=Decimal("0.00"),
            deductible_applied=Decimal("0.00"), ratio_applied=self._effective_ratio(case),
            remaining_limit=remaining, payable_amount=Decimal("0.00"),
            calculation_steps=[CalculationStep(
                step=1, action=status, input_amount=total, output_amount=Decimal("0.00"),
                rule_id=case.policy.source_clause, details={"reason": reason},
            )],
            review_reasons=[reason], rule_references=[case.policy.source_clause],
        )

    def _disclosure_review(self, case: CaseInput) -> str | None:
        application = case.policy.application_date
        for question in case.health_disclosure.questions:
            for event in case.patient.pre_policy_history:
                if event.event_date >= application:
                    continue
                if question.lookback_days is not None and event.event_date < application - timedelta(days=question.lookback_days):
                    continue
                related = any(k in event.diagnosis_text for k in question.keywords) or any(
                    k in event.keywords for k in question.keywords
                ) or any(event.diagnosis_code.startswith(prefix) for prefix in question.diagnosis_code_prefixes)
                if related and not question.answer:
                    return f"{question.question_id}:存在投保前相关病史且告知为否，需人工核保回溯"
        return None

    def _preexisting_review(self, case: CaseInput) -> str | None:
        if not case.contract.preexisting_requires_review:
            return None
        from .icd10_catalog import shared_disease_category
        current = case.hospitalization.primary_diagnosis_text
        current_code = case.hospitalization.primary_diagnosis_code
        for event in case.patient.pre_policy_history:
            if event.event_date >= case.policy.effective_date:
                continue
            shared = shared_disease_category(current_code, event.diagnosis_code)
            if shared or any(keyword and keyword in current for keyword in event.keywords):
                detail = f"ICD共同类目 {shared}" if shared else "诊断关键词相关"
                return f"{event.event_id}:投保前疾病与本次诊断相关（{detail}），需人工既往症复核"
        return None

    def _drug_indication_review(self, case: CaseInput) -> str | None:
        """Known special drugs must match the primary diagnosis indication.

        Unknown/generic bill items are not inferred to be drugs. A mismatch is
        held for medical review, never auto-rejected as a clinical decision.
        """
        drugs = _special_drugs()
        diagnosis = case.hospitalization.primary_diagnosis_text
        for item in case.bill.items:
            drug = drugs.get("".join(item.name.split()))
            if not drug:
                continue
            indications = drug["indications"]
            if not indication_matches(diagnosis, indications):
                return (f"{item.item_code}:{drug['generic_name']}与主诊断“{diagnosis}”"
                        f"的适应症不匹配（清单适应症：{indications or '未标注'}），需医学用药复核")
        return None

    def adjudicate(self, case: CaseInput) -> AdjudicationResult:
        total = case.bill.computed_total()
        if "discharge_summary" not in case.hospitalization.present_documents:
            return self._early(case, "PENDING_DOCUMENTS", "缺少出院小结，不反推缺失材料", total)
        from .icd10_catalog import canonical_icd10
        primary_code = case.hospitalization.primary_diagnosis_code
        normalized_code = canonical_icd10(primary_code) or primary_code
        icd_table = _icd10_table()
        if primary_code and icd_table and normalized_code not in icd_table:
            return self._early(
                case, "PENDING_MEDICAL_REVIEW",
                f"主诊断编码 {primary_code} 不在 ICD-10 国家临床版 2.0 编码表内，需医学编码复核", total,
            )
        admission = case.hospitalization.admission_date
        if not (case.policy.effective_date <= admission <= case.policy.expiry_date):
            return self._early(case, "REJECTED_INACTIVE_POLICY", "就诊日不在保单有效期内", total)
        days_since_effective = (admission - case.policy.effective_date).days
        if days_since_effective < case.contract.waiting_period_days:
            return self._early(case, "REJECTED_WAITING_PERIOD", "疾病就诊发生在演示等待期内", total)
        hospital = case.hospital
        eligible_hospital = (
            hospital.qualification_valid and hospital.is_public
            and (hospital.level.startswith("二级") or hospital.level.startswith("三级"))
            and hospital.department == "普通部"
        )
        if not eligible_hospital:
            return self._early(case, "REJECTED_HOSPITAL_INELIGIBLE", "医院性质、等级、部门或资质不符合演示合同", total)
        disclosure_reason = self._disclosure_review(case)
        if disclosure_reason:
            return self._early(case, "PENDING_UNDERWRITING_REVIEW", disclosure_reason, total)
        preexisting_reason = self._preexisting_review(case)
        if preexisting_reason:
            return self._early(case, "PENDING_PREEXISTING_REVIEW", preexisting_reason, total)
        drug_reason = self._drug_indication_review(case)
        if drug_reason:
            return self._early(case, "PENDING_MEDICAL_REVIEW", drug_reason, total)

        eligible = money(sum((i.amount for i in case.bill.items if i.contract_eligible), Decimal("0")))
        deductions = [
            Deduction(
                item_code=i.item_code, item_name=i.name, amount=i.amount,
                reason=i.exclusion_reason, rule_id="CG-DEMO-EXCLUSION-1",
            ) for i in case.bill.items if not i.contract_eligible
        ]
        remaining = money(max(Decimal("0"), case.policy.annual_limit - case.policy.prior_paid_amount))
        deductible = min(eligible, case.policy.annual_deductible)
        after_deductible = money(max(Decimal("0"), eligible - deductible))
        ratio = self._effective_ratio(case)
        ratio_amount = money(after_deductible * ratio)
        payable = money(min(ratio_amount, remaining))
        steps = [
            CalculationStep(step=1, action="remove_excluded_items", input_amount=total,
                            output_amount=eligible, rule_id="CG-DEMO-EXCLUSION-1",
                            details={"excluded_total": str(money(total - eligible))}),
            CalculationStep(step=2, action="apply_deductible", input_amount=eligible,
                            output_amount=after_deductible, rule_id=case.policy.source_clause,
                            details={"deductible": str(money(deductible))}),
            CalculationStep(step=3, action="apply_reimbursement_ratio", input_amount=after_deductible,
                            output_amount=ratio_amount, rule_id=case.policy.source_clause,
                            details={"ratio": str(ratio)}),
            CalculationStep(step=4, action="apply_remaining_annual_limit", input_amount=ratio_amount,
                            output_amount=payable, rule_id=case.policy.source_clause,
                            details={"remaining_limit": str(remaining)}),
        ]
        status = "APPROVED" if payable == total else "APPROVED_PARTIAL"
        return AdjudicationResult(
            status=status, total_billed=total, eligible_amount=eligible,
            deductible_applied=money(deductible), ratio_applied=ratio,
            remaining_limit=remaining, payable_amount=payable, calculation_steps=steps,
            deductions=deductions, rule_references=[case.policy.source_clause, "CG-DEMO-EXCLUSION-1"],
        )


def notice_from_result(case: CaseInput, result: AdjudicationResult) -> ClaimNotice:
    return ClaimNotice(
        claim_id=f"CLM_{case.case_id}", case_id=case.case_id, decision=result.status,
        claimed_amount=case.bill.reported_total, approved_amount=result.payable_amount,
        applied_deductible=result.deductible_applied, applied_ratio=result.ratio_applied,
        deductions=[d.model_copy(deep=True) for d in result.deductions],
        rationale=f"依据{case.policy.source_clause}及演示除外规则生成；金额可追溯至逐步理算记录。",
    )
