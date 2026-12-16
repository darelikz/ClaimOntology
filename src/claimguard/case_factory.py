"""Deterministic construction of policy, disclosure, provider and CNY bill facts."""
import hashlib
import random
from datetime import date, timedelta
from decimal import Decimal

from .adjudicator import ReferenceAdjudicator, notice_from_result
from .contracts import ENDORSEMENTS, contract_for_date
from .icd10_catalog import canonical_icd10


def _clinical(code: str) -> str:
    """Synthetic cases store WHO-short codes (J18.9); canonicalize to the
    clinical-version form (J18.900) so every case diagnosis resolves in the
    ICD-10 knowledge table."""
    return canonical_icd10(code) or code
from .models import (
    Bill, BillItem, CaseInput, ClaimNotice, DisclosureQuestion, HealthDisclosure,
    Hospital, Hospitalization, MedicalEvent, PatientFacts, Policy, money,
)


class CaseFactory:
    def _history(self, scenario: str, application: date):
        if scenario in {"NON_DISCLOSURE_MISSED", "CLEAN_DISCLOSED_HISTORY"}:
            return [MedicalEvent(
                event_id="HIST_THYROID_001", event_date=application - timedelta(days=180),
                recorded_at=application - timedelta(days=180), diagnosis_text="甲状腺结节",
                diagnosis_code=_clinical("E04.1"), keywords=["甲状腺", "结节"],
            )]
        if scenario == "PREEXISTING_REVIEW_MISSED":
            return [MedicalEvent(
                event_id="HIST_DIABETES_001", event_date=application - timedelta(days=3 * 365),
                recorded_at=application - timedelta(days=3 * 365), diagnosis_text="2型糖尿病",
                diagnosis_code=_clinical("E11.9"), keywords=["糖尿病"],
            )]
        return [MedicalEvent(
            event_id="HIST_FRACTURE_001", event_date=application - timedelta(days=5 * 365),
            recorded_at=application - timedelta(days=5 * 365), diagnosis_text="陈旧性桡骨骨折",
            diagnosis_code=_clinical("S52.5"), keywords=["骨折"],
        )]

    def _disclosure(self, scenario: str, case_id: str, application: date, history) -> HealthDisclosure:
        def related(keywords, prefixes, lookback):
            for event in history:
                if event.event_date >= application:
                    continue
                if lookback is not None and event.event_date < application - timedelta(days=lookback):
                    continue
                if any(k in event.diagnosis_text for k in keywords) or any(event.diagnosis_code.startswith(p) for p in prefixes):
                    return True
            return False

        thyroid_related = related(["甲状腺"], ["E04", "C73"], 730)
        diabetes_related = related(["糖尿病", "高血压"], ["E10", "E11", "I10"], None)
        thyroid_answer = thyroid_related
        diabetes_answer = diabetes_related
        if scenario == "NON_DISCLOSURE_MISSED":
            thyroid_answer = False
        if scenario == "CLEAN_DISCLOSED_HISTORY":
            thyroid_answer = True
        if scenario == "PREEXISTING_REVIEW_MISSED":
            diabetes_answer = True
        return HealthDisclosure(
            disclosure_id=f"HD_{case_id}",
            questions=[
                DisclosureQuestion(
                    question_id="HD_Q_THYROID", question_version="CG_HD_V1",
                    question_text="过去两年内是否因甲状腺结节或甲状腺恶性肿瘤就诊、检查或治疗？（演示问题）",
                    lookback_days=730, keywords=["甲状腺"], diagnosis_code_prefixes=["E04", "C73"],
                    answer=thyroid_answer, answered_at=application,
                ),
                DisclosureQuestion(
                    question_id="HD_Q_METABOLIC", question_version="CG_HD_V1",
                    question_text="投保前是否已确诊糖尿病或高血压？（演示问题）",
                    lookback_days=None, keywords=["糖尿病", "高血压"],
                    diagnosis_code_prefixes=["E10", "E11", "I10"], answer=diabetes_answer,
                    answered_at=application,
                ),
            ],
        )

    def _bill(self, case_id: str, seed: int) -> Bill:
        rng = random.Random(seed)
        factor = Decimal("0.85") + Decimal(rng.randrange(0, 31)) / Decimal("100")
        specs = [
            ("BED", "普通床位费", "床位", Decimal("8"), Decimal("150"), True, ""),
            ("EXAM", "检查化验费", "检查", Decimal("1"), Decimal("6000"), True, ""),
            ("TREAT", "治疗费", "治疗", Decimal("1"), Decimal("15000"), True, ""),
            ("MED", "常规药品费", "药品", Decimal("1"), Decimal("2000"), True, ""),
            ("COMPANION", "陪护费", "非医疗费用", Decimal("8"), Decimal("100"), False, "演示合同：非医疗陪护费用除外"),
            ("TONIC", "滋补类中药", "中药饮片", Decimal("1"), Decimal("3500"), False, "演示合同：滋补类药品除外"),
        ]
        items = []
        for code, name, category, qty, base_price, eligible, reason in specs:
            unit_price = money(base_price * factor)
            items.append(BillItem(
                item_code=f"DEMO_{code}", name=name, category=category, quantity=qty,
                unit_price=unit_price, amount=money(qty * unit_price),
                contract_eligible=eligible, exclusion_reason=reason,
            ))
        return Bill(
            bill_id=f"BILL_{case_id}", items=items,
            reported_total=money(sum((item.amount for item in items), Decimal("0"))),
        )

    def build_clean(self, scenario: str, index: int, seed: int, patient: PatientFacts | None = None) -> CaseInput:
        case_id = "CG_" + hashlib.sha256(f"{seed}:{index}:public-case".encode()).hexdigest()[:12].upper()
        effective = date(2025, 1, 1) if scenario in {"CLEAN_2025", "CLEAN_DISCLOSED_HISTORY"} else date(2024, 1, 1)
        application = effective - timedelta(days=5)
        expiry = date(effective.year, 12, 31)
        contract = contract_for_date(effective)
        admission = effective + timedelta(days=180)
        if scenario == "CLEAN_ENDORSEMENT":
            admission = date(2024, 8, 1)
        if scenario == "WAITING_PERIOD_OVERRIDDEN":
            admission = effective + timedelta(days=30)
        if scenario == "INACTIVE_POLICY_OVERRIDDEN":
            admission = expiry + timedelta(days=5)

        history = self._history(scenario, application)
        if patient is None:
            patient = PatientFacts(
                patient_id=f"PAT_{case_id}",
                display_name="合成患者" + hashlib.sha256(f"{seed}:patient".encode()).hexdigest()[:6].upper(),
                birth_date=date(1975 + index % 25, 1 + index % 12, 1 + index % 27),
                gender="unknown", pre_policy_history=history,
            )
        else:
            patient = patient.model_copy(deep=True)
            external_history = [e for e in patient.pre_policy_history if e.event_date < application]
            if scenario in {"NON_DISCLOSURE_MISSED", "PREEXISTING_REVIEW_MISSED", "CLEAN_DISCLOSED_HISTORY"}:
                external_history.extend(history)
            elif not external_history:
                external_history = history
            patient.pre_policy_history = external_history

        diagnosis = "肺炎"
        diagnosis_code = _clinical("J18.9")
        if scenario == "PREEXISTING_REVIEW_MISSED":
            diagnosis, diagnosis_code = "2型糖尿病", _clinical("E11.9")
        present_documents = ["discharge_summary", "itemized_bill", "medical_record"]
        if scenario == "REQUIRED_DOCUMENT_MISSING":
            present_documents.remove("discharge_summary")
        hospitalization = Hospitalization(
            encounter_id=f"ENC_{case_id}", admission_date=admission,
            discharge_date=admission + timedelta(days=8), primary_diagnosis_text=diagnosis,
            primary_diagnosis_code=diagnosis_code,
            history_notes="合成病历摘要：" + "；".join(e.diagnosis_text for e in patient.pre_policy_history),
            present_documents=present_documents,
        )
        hospital = Hospital(
            hospital_id=f"HOSP_SYN_{index % 5 + 1:02d}", name=f"演示公立医院{index % 5 + 1}号",
            level="三级甲等", is_public=True, department="普通部",
        )
        if scenario == "PRIVATE_HOSPITAL_OVERRIDDEN":
            hospital.name, hospital.is_public = "演示私立医院", False
        if scenario == "SPECIAL_DEPARTMENT_OVERRIDDEN":
            hospital.department = "特需部"

        deductible = contract.annual_deductible
        endorsements = []
        source_clause = contract.source_clause
        if scenario == "CLEAN_ENDORSEMENT":
            endorsement = ENDORSEMENTS["END_2024_DEDUCTIBLE_5000"]
            deductible = endorsement["annual_deductible"]
            endorsements = ["END_2024_DEDUCTIBLE_5000"]
            source_clause = endorsement["source_clause"]
        prior_paid = Decimal("0.00")
        if scenario == "ANNUAL_LIMIT_IGNORED":
            prior_paid = contract.annual_limit - Decimal("5000.00")
        policy = Policy(
            policy_id=f"POL_{case_id}", contract_version=contract.version,
            application_date=application, effective_date=effective, expiry_date=expiry,
            annual_limit=contract.annual_limit, annual_deductible=deductible,
            reimbursement_ratio=contract.reimbursement_ratio, prior_paid_amount=prior_paid,
            endorsements=endorsements, source_clause=source_clause,
        )
        bill = self._bill(case_id, seed)
        placeholder = ClaimNotice(
            claim_id=f"CLM_{case_id}", case_id=case_id, decision="PENDING_GENERATION",
            claimed_amount=bill.reported_total, approved_amount=Decimal("0.00"),
            applied_deductible=Decimal("0.00"), applied_ratio=policy.reimbursement_ratio,
            rationale="占位通知书，生成完成后由参考理算结果替换。",
        )
        case = CaseInput(
            case_id=case_id, seed=seed, scenario=scenario, contract=contract, policy=policy,
            patient=patient, health_disclosure=self._disclosure(scenario, case_id, application, patient.pre_policy_history),
            hospitalization=hospitalization, hospital=hospital, bill=bill, claim_notice=placeholder,
            source_notes=[
                "全部合同、费用、机构和文档为项目自编合成演示，不代表真实保险产品价格或行业统一规则。",
                "金额单位为CNY；理算真值由独立ReferenceAdjudicator生成。",
            ],
        )
        result = ReferenceAdjudicator().adjudicate(case)
        required_status = {
            "WAITING_PERIOD_OVERRIDDEN": "REJECTED_WAITING_PERIOD",
            "INACTIVE_POLICY_OVERRIDDEN": "REJECTED_INACTIVE_POLICY",
            "PRIVATE_HOSPITAL_OVERRIDDEN": "REJECTED_HOSPITAL_INELIGIBLE",
            "SPECIAL_DEPARTMENT_OVERRIDDEN": "REJECTED_HOSPITAL_INELIGIBLE",
            "NON_DISCLOSURE_MISSED": "PENDING_UNDERWRITING_REVIEW",
            "PREEXISTING_REVIEW_MISSED": "PENDING_PREEXISTING_REVIEW",
            "REQUIRED_DOCUMENT_MISSING": "PENDING_DOCUMENTS",
        }
        if scenario in required_status and result.status != required_status[scenario]:
            raise ValueError(f"Patient facts incompatible with {scenario}: got {result.status}")
        payable_errors = {
            "FALSE_NON_DISCLOSURE_REJECTION", "EXCLUDED_ITEM_OMITTED", "BILL_TOTAL_MISMATCH",
            "DEDUCTION_UNDERSTATED", "DEDUCTIBLE_OMITTED", "WRONG_REIMBURSEMENT_RATIO",
            "ANNUAL_LIMIT_IGNORED",
        }
        if scenario in payable_errors and result.payable_amount <= 0:
            raise ValueError(f"Patient facts incompatible with payable scenario {scenario}")
        case.claim_notice = notice_from_result(case, result)
        return case
