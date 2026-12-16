"""Versioned, inspectable semantic artifacts for the self-authored demo contracts."""
from __future__ import annotations

import hashlib
import json
import os
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

from pydantic import BaseModel, Field
from rdflib import Graph, Literal, Namespace, RDF, RDFS, XSD, OWL
from pyshacl import validate

from .contracts import DEMO_CONTRACTS
from .models import CaseInput, Contract, Policy

CG = Namespace("https://claimguard.local/ontology#")
RELEASE = "demo-2025.1"
BASE = "https://claimguard.local/"


class RuleSpec(BaseModel):
    rule_id: str
    rule_type: str
    expression: str
    parameters: dict[str, str | int | bool] = Field(default_factory=dict)
    contract_version: str
    valid_from: date
    valid_to: date
    source_text: str
    source_anchor: str
    review_status: str = "synthetic_fixture_approved"
    reviewer: str = "project_authored_contract_fixture"
    release: str = RELEASE


class Artifact(BaseModel):
    artifact_type: str
    path: str
    sha256: str


class SemanticRelease(BaseModel):
    release_id: str = RELEASE
    scope: str = "self_authored_synthetic_demo_not_real_insurance_terms"
    created_at: str
    rules: list[RuleSpec]
    artifacts: list[Artifact] = Field(default_factory=list)


def rulespecs() -> list[RuleSpec]:
    specs = []
    for contract in DEMO_CONTRACTS.values():
        common = dict(
            contract_version=contract.version, valid_from=contract.valid_from,
            valid_to=contract.valid_to, source_anchor=contract.source_clause,
        )
        definitions = [
            ("waiting_period", "admission_date >= effective_date + waiting_days", {"waiting_days": contract.waiting_period_days}, f"演示等待期：{contract.waiting_period_days}日"),
            ("hospital_scope", "qualification_valid AND is_public AND level IN eligible_levels AND department == '普通部'", {"eligible_levels": "二级及以上", "department": "普通部"}, contract.eligible_hospital_text),
            ("deductible", "max(eligible_amount - annual_deductible, 0)", {"amount": str(contract.annual_deductible), "currency": "CNY"}, f"年度免赔额：{contract.annual_deductible}元"),
            ("reimbursement_ratio", "after_deductible * reimbursement_ratio", {"ratio": str(contract.reimbursement_ratio)}, f"演示给付比例：{contract.reimbursement_ratio}"),
            ("annual_limit", "min(ratio_amount, annual_limit - prior_paid_amount)", {"amount": str(contract.annual_limit), "currency": "CNY"}, f"年度限额：{contract.annual_limit}元"),
            ("required_materials", "'discharge_summary' IN present_documents", {"required": "discharge_summary"}, "必须提供出院小结"),
            ("exclusions", "exclude items where contract_eligible is false", {"decision": "deterministic_bill_item_eligibility"}, "演示除外：非医疗陪护费用、滋补类药品"),
            ("diagnosis_code_valid", "primary_diagnosis_code IN icd10_clinical_table", {"table": "ICD-10-国家临床版2.0", "count": "34708"}, "主诊断编码必须在 ICD-10 国家临床版 2.0 编码表内"),
            ("drug_indication_match", "special_drug.indications CONTAINS primary_diagnosis_text", {"table": "中保协-药品保障推荐清单-第一版-2026", "count": "58"}, "特药费用必须与主诊断适应症匹配；不匹配进入医学用药复核"),
        ]
        for rule_type, expression, parameters, source in definitions:
            specs.append(RuleSpec(
                rule_id=f"CG-{contract.version}-{rule_type.upper()}", rule_type=rule_type,
                expression=expression, parameters=parameters, source_text=source, **common,
            ))
    return specs


def contract_for_incident(day: date) -> Contract:
    candidates = [c for c in DEMO_CONTRACTS.values() if c.valid_from <= day <= c.valid_to]
    if len(candidates) != 1:
        raise ValueError(f"事故日{day}未匹配唯一已发布演示合同版本")
    return candidates[0]


def apply_certified_rules(case: CaseInput, rule_source: str | None = None) -> tuple[CaseInput, Contract]:
    """Server-owned rules override client-supplied policy and contract parameters.

    rule_source selects the rule set; falls back to CLAIMGUARD_RULE_SOURCE:
      - "demo" (default): existing synthetic demo contracts, unchanged semantics.
      - "certified": the latest human-reviewed real-term release (e.g. 某安 e生保).
    """
    rule_source = rule_source or os.getenv("CLAIMGUARD_RULE_SOURCE", "demo")
    if rule_source == "certified":
        from .certified_release import load_certified_release, to_contract_params
        contract = to_contract_params(load_certified_release())
        policy = case.policy.model_copy(update={
            "contract_version": contract.version,
            "annual_limit": contract.annual_limit,
            "annual_deductible": contract.annual_deductible,
            "reimbursement_ratio": contract.reimbursement_ratio,
            "source_clause": contract.source_clause,
        })
        return CaseInput.model_validate({
            **case.model_dump(mode="json"),
            "contract": contract.model_dump(mode="json"),
            "policy": policy.model_dump(mode="json"),
        }), contract

    contract = contract_for_incident(case.hospitalization.admission_date)
    if case.policy.endorsements:
        if not (case.policy.endorsements == ["END_2024_DEDUCTIBLE_5000"]
                and contract.version == "V2024" and case.hospitalization.admission_date >= date(2024, 7, 1)):
            raise ValueError("批单不在已认证规则范围内，需人工审核")
        policy = case.policy.model_copy(update={
            "contract_version": contract.version, "annual_limit": contract.annual_limit,
            "annual_deductible": Decimal("5000.00"), "reimbursement_ratio": contract.reimbursement_ratio,
            "source_clause": "CG-DEMO-END-2024-01",
        })
    else:
        policy = case.policy.model_copy(update={
            "contract_version": contract.version, "annual_limit": contract.annual_limit,
            "annual_deductible": contract.annual_deductible,
            "reimbursement_ratio": contract.reimbursement_ratio,
            "source_clause": contract.source_clause,
        })
    return CaseInput.model_validate({**case.model_dump(mode="json"), "contract": contract.model_dump(mode="json"), "policy": policy.model_dump(mode="json")}), contract


def _ontology_graph():
    graph = Graph()
    graph.bind("cg", CG)
    classes = {
        "ClaimCase": "理赔案件", "Policy": "保单", "PolicyVersion": "条款版本",
        "Hospital": "医疗机构", "HospitalLevel": "医院等级", "MedicalEncounter": "就诊",
        "BillItem": "账单项目", "Rule": "认证规则", "EvidenceAnchor": "证据锚点",
        "SemanticRelease": "语义发布",
        # 医学领域实体（对齐 ICD-10 与医院等级名录）
        "Patient": "被保险人", "Insured": "在保被保险人", "Disease": "疾病",
        "Diagnosis": "诊断", "MedicalEvent": "病史事件", "Drug": "药品",
        "Procedure": "诊疗项目",
    }
    for name, label in classes.items():
        graph.add((CG[name], RDF.type, OWL.Class))
        graph.add((CG[name], RDFS.label, Literal(label, lang="zh")))
    properties = {
        "governedBy": ("ClaimCase", "PolicyVersion"), "hasBillItem": ("ClaimCase", "BillItem"),
        "hasEvidence": ("ClaimCase", "EvidenceAnchor"), "derivedFromRule": ("ClaimCase", "Rule"),
        "supersedes": ("PolicyVersion", "PolicyVersion"),
        "hasInsured": ("ClaimCase", "Patient"), "atHospital": ("ClaimCase", "Hospital"),
        "hasDiagnosis": ("ClaimCase", "Diagnosis"), "hasMedicalEvent": ("Patient", "MedicalEvent"),
        "eventDiagnosis": ("MedicalEvent", "Diagnosis"), "diagnoses": ("Diagnosis", "Disease"),
        "icdParent": ("Disease", "Disease"), "hospitalLevel": ("Hospital", "HospitalLevel"),
    }
    for name, (domain, range_) in properties.items():
        graph.add((CG[name], RDF.type, OWL.ObjectProperty))
        graph.add((CG[name], RDFS.domain, CG[domain]))
        graph.add((CG[name], RDFS.range, CG[range_]))
    # icdParent 传递：让「某章下的全部疾病」可一次上溯
    graph.add((CG.icdParent, RDF.type, OWL.TransitiveProperty))
    datatypes = {
        "version": ("PolicyVersion", XSD.string), "itemCode": ("BillItem", XSD.string),
        "amount": ("BillItem", XSD.decimal), "incidentDate": ("ClaimCase", XSD.date),
        "policyId": ("ClaimCase", XSD.string), "totalBilled": ("ClaimCase", XSD.decimal),
        "icdCode": ("Disease", XSD.string), "eventDate": ("MedicalEvent", XSD.date),
        "hospitalIsPublic": ("Hospital", XSD.boolean),
        "hospitalLevelCode": ("HospitalLevel", XSD.string),
    }
    for name, (domain, range_) in datatypes.items():
        graph.add((CG[name], RDF.type, OWL.DatatypeProperty))
        graph.add((CG[name], RDFS.domain, CG[domain]))
        graph.add((CG[name], RDFS.range, range_))
    return graph


def _rules_graph(specs):
    graph = Graph()
    graph.bind("cg", CG)
    for spec in specs:
        uri = CG[spec.rule_id]
        graph.add((uri, RDF.type, CG.Rule))
        graph.add((uri, CG.ruleType, Literal(spec.rule_type)))
        graph.add((uri, CG.expression, Literal(spec.expression)))
        graph.add((uri, CG.sourceText, Literal(spec.source_text, lang="zh")))
        graph.add((uri, CG.sourceAnchor, Literal(spec.source_anchor)))
        graph.add((uri, CG.reviewStatus, Literal(spec.review_status)))
        graph.add((uri, CG.release, Literal(spec.release)))
        graph.add((uri, CG.validFrom, Literal(spec.valid_from, datatype=XSD.date)))
        graph.add((uri, CG.validTo, Literal(spec.valid_to, datatype=XSD.date)))
        for key, value in spec.parameters.items():
            graph.add((uri, CG.parameter, Literal(f"{key}={value}")))
    return graph


def _icd_chain(code: str) -> list[str]:
    """ICD-10 clinical code → ancestor chain, e.g. J18.900 → [J18, J].

    Mirrors icd10_catalog.parent_of so the graph hierarchy and the CSV
    hierarchy agree. Missing parents are still materialised so a code with
    no seeded category does not silently break the chain.
    """
    from .icd10_catalog import parent_of

    chain, current = [], code
    while True:
        parent = parent_of(current)
        if not parent:
            break
        chain.append(parent)
        current = parent
    return chain


def case_abox(case: CaseInput) -> Graph:
    graph = Graph()
    graph.bind("cg", CG)
    case_uri = CG[f"case/{case.case_id}"]
    version_uri = CG[f"contract/{case.contract.version}"]
    graph.add((case_uri, RDF.type, CG.ClaimCase))
    graph.add((case_uri, CG.governedBy, version_uri))
    graph.add((case_uri, CG.incidentDate, Literal(case.hospitalization.admission_date, datatype=XSD.date)))
    graph.add((case_uri, CG.policyId, Literal(case.policy.policy_id)))
    graph.add((case_uri, CG.totalBilled, Literal(case.bill.computed_total(), datatype=XSD.decimal)))
    graph.add((version_uri, RDF.type, CG.PolicyVersion))
    graph.add((version_uri, CG.version, Literal(case.contract.version)))

    # --- 医学链：被保险人 → 病史 → 诊断 → 疾病（ICD 层级） ---
    # 设计依据：Palantir P1「建模现实世界」+ P1「身份与观测分开」
    patient_uri = CG[f"case/{case.case_id}/patient/{case.patient.patient_id}"]
    graph.add((case_uri, CG.hasInsured, patient_uri))
    graph.add((patient_uri, RDF.type, CG.Insured))
    graph.add((patient_uri, RDFS.label, Literal(case.patient.display_name, lang="zh")))

    hospital_uri = CG[f"hospital/{case.hospital.hospital_id}"]
    graph.add((case_uri, CG.atHospital, hospital_uri))
    graph.add((hospital_uri, RDF.type, CG.Hospital))
    graph.add((hospital_uri, RDFS.label, Literal(case.hospital.name, lang="zh")))
    graph.add((hospital_uri, CG.hospitalIsPublic, Literal(case.hospital.is_public)))
    level_uri = CG[f"hospitalLevel/{case.hospital.level}"]
    graph.add((hospital_uri, CG.hospitalLevel, level_uri))
    graph.add((level_uri, RDF.type, CG.HospitalLevel))
    graph.add((level_uri, CG.hospitalLevelCode, Literal(case.hospital.level)))

    # 同一案件的多个诊断可能共享父节点（如两个 J18 子类），label 只写一次
    labeled = set()

    def _disease_diagnosis(code: str, text: str, prefix: str):
        """Materialise Disease (+ICD ancestors) and a Diagnosis observation."""
        if not code:
            return None
        disease_uri = CG[f"disease/{code}"]
        graph.add((disease_uri, RDF.type, CG.Disease))
        graph.add((disease_uri, CG.icdCode, Literal(code)))
        if disease_uri not in labeled:
            graph.add((disease_uri, RDFS.label, Literal(text, lang="zh")))
            labeled.add(disease_uri)
        # full transitive chain: J18.900 -> J18 -> J
        previous = disease_uri
        for parent in _icd_chain(code):
            parent_uri = CG[f"disease/{parent}"]
            graph.add((parent_uri, RDF.type, CG.Disease))
            graph.add((parent_uri, CG.icdCode, Literal(parent)))
            if parent_uri not in labeled:
                graph.add((parent_uri, RDFS.label, Literal(f"ICD-10 类目 {parent}", lang="zh")))
                labeled.add(parent_uri)
            graph.add((previous, CG.icdParent, parent_uri))
            previous = parent_uri
        diagnosis_uri = CG[f"case/{case.case_id}/{prefix}"]
        graph.add((diagnosis_uri, RDF.type, CG.Diagnosis))
        graph.add((diagnosis_uri, CG.diagnoses, CG[f"disease/{code}"]))
        return diagnosis_uri

    primary_dx = _disease_diagnosis(
        case.hospitalization.primary_diagnosis_code,
        case.hospitalization.primary_diagnosis_text, "diagnosis/primary")
    if primary_dx:
        graph.add((case_uri, CG.hasDiagnosis, primary_dx))

    for event in case.patient.pre_policy_history:
        event_uri = CG[f"case/{case.case_id}/medicalEvent/{event.event_id}"]
        graph.add((patient_uri, CG.hasMedicalEvent, event_uri))
        graph.add((event_uri, RDF.type, CG.MedicalEvent))
        graph.add((event_uri, RDFS.label, Literal(event.diagnosis_text, lang="zh")))
        graph.add((event_uri, CG.eventDate, Literal(event.event_date, datatype=XSD.date)))
        event_dx = _disease_diagnosis(
            event.diagnosis_code, event.diagnosis_text, f"diagnosis/history-{event.event_id}")
        if event_dx:
            graph.add((event_uri, CG.eventDiagnosis, event_dx))

    for item in case.bill.items:
        item_uri = CG[f"case/{case.case_id}/bill/{item.item_code}"]
        graph.add((case_uri, CG.hasBillItem, item_uri))
        graph.add((item_uri, RDF.type, CG.BillItem))
        graph.add((item_uri, CG.itemCode, Literal(item.item_code)))
        graph.add((item_uri, CG.amount, Literal(item.amount, datatype=XSD.decimal)))
    return graph


def case_shacl() -> Graph:
    return Graph().parse(data="""
@prefix cg: <https://claimguard.local/ontology#> .
@prefix sh: <http://www.w3.org/ns/shacl#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
cg:ClaimCaseShape a sh:NodeShape ; sh:targetClass cg:ClaimCase ;
 sh:property [ sh:path cg:governedBy ; sh:minCount 1 ; sh:maxCount 1 ; sh:message "案件必须绑定唯一合同版本" ] ;
 sh:property [ sh:path cg:incidentDate ; sh:minCount 1 ; sh:datatype xsd:date ; sh:message "缺少事故日期" ] ;
 sh:property [ sh:path cg:policyId ; sh:minCount 1 ; sh:message "缺少保单号" ] ;
 sh:property [ sh:path cg:totalBilled ; sh:minCount 1 ; sh:datatype xsd:decimal ; sh:message "账单金额必须为decimal" ] ;
 sh:property [ sh:path cg:hasInsured ; sh:minCount 1 ; sh:maxCount 1 ; sh:message "案件必须绑定唯一被保险人" ] ;
 sh:property [ sh:path cg:hasDiagnosis ; sh:minCount 1 ; sh:message "缺少主要诊断，不得出具核赔结论" ] .

cg:DiagnosisShape a sh:NodeShape ; sh:targetClass cg:Diagnosis ;
 sh:property [ sh:path cg:diagnoses ; sh:minCount 1 ; sh:maxCount 1 ; sh:message "诊断必须且只能指向一个疾病概念" ] .

cg:DiseaseShape a sh:NodeShape ; sh:targetClass cg:Disease ;
 sh:property [ sh:path cg:icdCode ; sh:minCount 1 ; sh:datatype xsd:string ; sh:message "疾病必须携带 ICD-10 编码" ] .

cg:HospitalShape a sh:NodeShape ; sh:targetClass cg:Hospital ;
 sh:property [ sh:path cg:hospitalLevel ; sh:minCount 1 ; sh:message "医院必须绑定等级，否则无法判定是否在合同范围内" ] .
""", format="turtle")


def validate_case_graph(case: CaseInput):
    graph = case_abox(case)
    conforms, _, report = validate(graph, shacl_graph=case_shacl(), advanced=True)
    return {"conforms": bool(conforms), "report": str(report), "triple_count": len(graph)}


def publish_release(output_dir) -> SemanticRelease:
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    specs = rulespecs()
    created = datetime.now(timezone.utc).isoformat()
    rules_path = output / "rulespec.json"
    rules_path.write_text(json.dumps([s.model_dump(mode="json") for s in specs], ensure_ascii=False, indent=2), encoding="utf-8")
    tbox_path = output / "tbox.ttl"
    _ontology_graph().serialize(tbox_path, format="turtle")
    abox_path = output / "abox.ttl"
    _rules_graph(specs).serialize(abox_path, format="turtle")
    shapes_path = output / "shapes.ttl"
    case_shacl().serialize(shapes_path, format="turtle")
    release = SemanticRelease(created_at=created, rules=specs)
    for kind, path in [("TBOX", tbox_path), ("ABOX", abox_path), ("SHACL", shapes_path), ("RuleSpec", rules_path)]:
        release.artifacts.append(Artifact(artifact_type=kind, path=path.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
    manifest = output / "manifest.json"
    manifest.write_text(release.model_dump_json(indent=2), encoding="utf-8")
    return release
