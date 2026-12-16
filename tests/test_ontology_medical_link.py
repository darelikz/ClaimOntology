"""验证「案件 → 诊断 → 疾病」语义链真正可导航（Palantir P1 任务式验证）。

这不是单元测试字段，而是回答监管式问题：
  1. 这个案件的既往症判断，依据哪条病史、哪个 ICD 码？
  2. 本案诊断能否沿 ICD 层级上溯到类目？
  3. 医院等级能否从图里查出来（而不是硬编码）？
"""
from pathlib import Path

import pytest
from rdflib import Graph

from claimguard.case_factory import CaseFactory
from claimguard.icd10_catalog import SOURCE_XLS, parse_icd10
from claimguard.semantic import CG, case_abox


def _graph(scenario="PREEXISTING_REVIEW_MISSED"):
    case = CaseFactory().build_clean(scenario, 1, 42)
    return case, case_abox(case)


def test_case_links_insured_hospital_diagnosis():
    case, graph = _graph()
    assert (CG[f"case/{case.case_id}"], CG.hasInsured, None) in graph
    subjects = list(graph.objects(CG[f"case/{case.case_id}"], CG.atHospital))
    assert subjects, "案件必须链接到医院"
    assert list(graph.objects(CG[f"case/{case.case_id}"], CG.hasDiagnosis)), \
        "案件必须链接到主要诊断"


def test_diagnosis_points_to_disease_with_icd_code():
    case, graph = _graph()
    dx = next(graph.objects(CG[f"case/{case.case_id}"], CG.hasDiagnosis))
    disease = next(graph.objects(dx, CG.diagnoses))
    code = next(graph.objects(disease, CG.icdCode))
    assert str(code) == case.hospitalization.primary_diagnosis_code


def test_icd_parent_chain_is_traversable():
    case, graph = _graph()
    dx = next(graph.objects(CG[f"case/{case.case_id}"], CG.hasDiagnosis))
    disease = next(graph.objects(dx, CG.diagnoses))
    # 传递闭包：J18.900 → J18 → J
    ancestors = {str(o).rsplit("/", 1)[-1] for o in graph.objects(disease, CG.icdParent)}
    assert ancestors, "疾病必须有父级，否则既往症无法上溯"
    deep = set()
    for a in graph.objects(disease, CG.icdParent):
        deep |= {str(o).rsplit("/", 1)[-1] for o in graph.objects(a, CG.icdParent)}
    assert deep, "父级之上还应继续可上溯到章"


@pytest.mark.skipif(not Path(SOURCE_XLS).is_file(), reason="ICD-10 原始编码表不在仓库（gitignored）")
def test_history_diagnosis_code_hits_authoritative_table():
    case, graph = _graph()
    patient = next(graph.objects(CG[f"case/{case.case_id}"], CG.hasInsured))
    events = list(graph.objects(patient, CG.hasMedicalEvent))
    assert events, "既往症场景必须有病史事件"
    table = {c["code"] for c in parse_icd10()}
    for event in events:
        dx = next(graph.objects(event, CG.eventDiagnosis))
        disease = next(graph.objects(dx, CG.diagnoses))
        code = str(next(graph.objects(disease, CG.icdCode)))
        assert code in table, f"病史编码 {code} 不在权威 ICD-10 表"


def test_hospital_level_queryable():
    case, graph = _graph()
    hospital = next(graph.objects(CG[f"case/{case.case_id}"], CG.atHospital))
    level = next(graph.objects(hospital, CG.hospitalLevel))
    code = str(next(graph.objects(level, CG.hospitalLevelCode)))
    assert code == case.hospital.level
