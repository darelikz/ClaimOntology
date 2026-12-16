import json
from pathlib import Path

import pytest

from claimguard.evaluation import evaluate_cases
from claimguard.icd10_catalog import SOURCE_XLS, canonical_icd10, parse_icd10
from claimguard.review import publish_human_baselines


@pytest.mark.skipif(not (Path("data/public_demo").is_dir() and SOURCE_XLS.is_file()),
                    reason="公共 demo 数据集或 ICD-10 原始编码表不在仓库")
def test_public_demo_codes_are_canonical_and_present_in_icd10_table():
    """Persisted evaluation data must use the same code form as adjudication."""
    table = {c["code"] for c in parse_icd10()}
    for path in Path("data/public_demo").glob("cases/*/input/case_input.json"):
        case = json.loads(path.read_text(encoding="utf-8"))
        code = case["hospitalization"]["primary_diagnosis_code"]
        assert canonical_icd10(code) == code
        assert code in table


@pytest.mark.skipif(not Path("data/public_demo").is_dir(),
                    reason="公共 demo 数据集不在仓库（纯净版只保留单公司演示数据）")
def test_20_blinded_cases_detect_all_injected_discrepancies(tmp_path):
    report = evaluate_cases("data/public_demo", tmp_path)
    assert report["cases"] == 20
    assert report["clean_cases"] == 5
    assert report["notice_discrepancy_detected"] == 15
    assert report["clean_case_false_alarms"] == 0
    assert report["status_match"] == 19
    assert report["amount_match"] == 20
    assert report["human_review_routed"] == 9
    assert not any(r["recomputed_status"] == "PENDING_MEDICAL_REVIEW" for r in report["records"])
    assert report["accuracy_reporting_allowed"] is False
    assert report["independent_human_gold_review_completed"] is False
    assert all("seed" not in r and "scenario" not in r for r in report["records"])
    assert report["by_error_type"]["BILL_TOTAL_MISMATCH"]["notice_discrepancy_detected"] == 1


@pytest.mark.skipif(
    not (Path("download").is_dir() and Path("build/baselines").is_dir()),
    reason="需要本地 download/ 与 build/baselines（gitignored）；新克隆环境跳过",
)
def test_incomplete_baselines_cannot_publish_real_rules(tmp_path):
    pending = tmp_path / "pending-baselines"
    pending.mkdir()
    for slug in ["pingan"]:
        data = json.loads(Path(f"build/baselines/{slug}.json").read_text(encoding="utf-8"))
        for entry in data["entries"]:
            entry["expected_status"] = "pending_human_review"
        (pending / f"{slug}.json").write_text(
            json.dumps(data, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="禁止发布"):
        publish_human_baselines(pending, "download", tmp_path / "release")
    assert not (tmp_path / "release" / "manifest.json").exists()


@pytest.mark.skipif(
    not (Path("download").is_dir() and Path("build/baselines").is_dir()),
    reason="需要本地 download/ 与 build/baselines（gitignored）；新克隆环境跳过",
)
def test_one_document_can_publish_with_blocked_external_reference(tmp_path):
    """A single reviewed document publishes; unresolved terms stay explicit."""
    baselines = tmp_path / "baselines"
    baselines.mkdir()
    for slug in ["pingan"]:
        data = json.loads(Path(f"build/baselines/{slug}.json").read_text(encoding="utf-8"))
        for entry in data["entries"]:
            entry["reviewer"] = "审核员1"
            entry["review_date"] = "2026-12-14"
            if entry["rule_type"] == "waiting_period":
                entry["expected_status"] = "blocked_external_reference"
                entry["notes"] = "缺少投保约定，等待期映射待业务确认"
            else:
                entry["expected_status"] = "reviewed"
                entry["expected_value"] = "人工抄录演示值"
        (baselines / f"{slug}.json").write_text(
            json.dumps(data, ensure_ascii=False), encoding="utf-8")

    release = publish_human_baselines(
        baselines, "download", tmp_path / "releases", document_id="pingan")
    assert len(release.rules) == 5
    assert {r.document_id for r in release.rules} == {"pingan"}
    assert release.documents == [{
        "document_id": "pingan", "total": 6, "reviewed": 5,
        "blocked_external_reference": 1, "pending": 0,
    }]
    assert release.blocked_references[0]["rule_type"] == "waiting_period"
    assert "投保约定" in release.blocked_references[0]["missing_data"]
    assert (tmp_path / "releases" / release.release_id / "manifest.json").exists()
