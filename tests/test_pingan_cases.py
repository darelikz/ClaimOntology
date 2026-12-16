"""Tests for 某安 certified-parameter case generation and evaluation."""
import csv
import json
from pathlib import Path

import pytest

from claimguard.evaluation import evaluate_certified_cases
from claimguard.pingan_cases import generate_pingan_demo, generate_pingan_supplement


@pytest.fixture()
def dataset(tmp_path):
    return tmp_path / "pingan_demo"


def test_generator_writes_certified_parameters_and_blank_review_sheet(dataset):
    info = generate_pingan_demo(dataset, count=4, seed=42)
    assert info["cases"] == 4
    rows = list(csv.DictReader((dataset / "review" / "review_sheet.csv").open(encoding="utf-8-sig")))
    assert len(rows) == 4
    assert all(not r["human_status"] and not r["human_payable"] for r in rows)
    for row in rows:
        gold = json.loads(
            (dataset / "cases" / row["case_id"] / "gold" / "gold_candidate.json").read_text(encoding="utf-8"))
        assert gold["gold_status"] == "candidate_pending_human_confirmation"
        assert gold["human_confirmed"] is False
        params = gold["contract_parameters"]
        assert params["annual_deductible"] == "10000"
        assert params["annual_limit"] == "2000000"
        assert params["waiting_period_days"] == 90


def test_certified_evaluation_reports_self_consistency_not_accuracy(dataset, tmp_path):
    generate_pingan_demo(dataset, count=4, seed=42)
    report = evaluate_certified_cases(dataset, tmp_path / "eval")
    assert report["rule_source"] == "certified_real_terms"
    assert report["gold_status"] == "candidate_pending_human_confirmation"
    assert report["accuracy_reporting_allowed"] is False
    assert report["status_consistent"] == report["cases"]
    assert report["amount_consistent"] == report["cases"]
    assert report["release_id"].startswith("real-terms-")


def test_blinded_input_has_no_scenario_or_seed(dataset):
    generate_pingan_demo(dataset, count=2, seed=42)
    for path in dataset.glob("cases/*/input/case_input.json"):
        payload = json.loads(path.read_text(encoding="utf-8"))
        assert payload["scenario"] == "BLINDED"
        assert payload["seed"] is None


@pytest.mark.skipif(
    not Path("data/pingan_demo").is_dir(),
    reason="某安口径数据集未生成",
)
def test_pingan_demo_gold_standard_is_human_confirmed_with_known_gaps():
    golds = list(Path("data/pingan_demo").glob("cases/*/gold/gold_standard.json"))
    assert len(golds) == 22
    for path in golds:
        gold = json.loads(path.read_text(encoding="utf-8"))
        assert gold["human_confirmed"] is True
        assert gold["reviewer"] == "审核员1"
    # 原 20 案记录两个已知缺口；2 个补案记录新增覆盖
    gap_notes = [n for p in golds for n in json.loads(p.read_text(encoding="utf-8"))["notes"]]
    assert any("annual_limit" in n for n in gap_notes)
    assert any("hospital_scope" in n for n in gap_notes)
    assert any("医保罚则 0.6" in n for n in gap_notes)
    assert any("annual_limit binding" in n for n in gap_notes)


def test_supplement_covers_penalty_and_binding_limit(dataset):
    generate_pingan_demo(dataset, count=2, seed=42)
    info = generate_pingan_supplement(dataset, seed=42, start_index=20)
    assert info["supplement_cases"] == 2
    by_scenario = {c["scenario"]: json.loads(
        (dataset / "cases" / c["case_id"] / "gold" / "gold_candidate.json").read_text(encoding="utf-8"))
        for c in info["cases"]}
    penalty = by_scenario["BASIC_MEDICAL_INSURANCE_PENALTY"]
    steps = {s["action"]: s for s in penalty["reference_adjudication"]["calculation_steps"]}
    assert steps["apply_reimbursement_ratio"]["details"]["ratio"] == "0.6"
    binding = by_scenario["ANNUAL_LIMIT_BINDING"]
    assert binding["reference_adjudication"]["payable_amount"] == "5000.00"
    assert binding["reference_adjudication"]["remaining_limit"] == "5000.00"
    manifest = json.loads((dataset / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["case_count"] == 4
