import json
from pathlib import Path

from claimguard.generator import generate_demo


def test_twenty_case_generation_and_gold_isolation(tmp_path):
    output = tmp_path / "demo"
    entries = generate_demo(output, 20, 42)
    assert len(entries) == 20
    assert sum(e["expected_clean"] for e in entries) == 5
    assert sum(not e["expected_clean"] for e in entries) == 15
    for entry in entries:
        case_dir = output / "cases" / entry["case_id"]
        input_dir = case_dir / "input"
        gold_dir = case_dir / "gold"
        assert len(list(input_dir.glob("documents/*.pdf"))) == 5
        case_input = json.loads((input_dir / "case_input.json").read_text(encoding="utf-8"))
        assert case_input["scenario"] == "BLINDED"
        assert case_input["seed"] is None
        assert "ReferenceAdjudicator" not in case_input["source_notes"]
        assert not entry["case_id"].startswith("CG_00")
        assert "expected_adjudication" not in case_input
        assert "injected_errors" not in case_input
        for path in input_dir.rglob("*"):
            if path.is_file() and path.suffix in {".json", ".csv"}:
                text = path.read_text(encoding="utf-8-sig")
                assert "差错副本" not in text
                assert "expected_payable" not in text
        gold = json.loads((gold_dir / "gold_standard.json").read_text(encoding="utf-8"))
        assert gold["gold_access"] == "evaluation_only"
        assert gold["expected_error_types"] == entry["error_types"]


def test_same_seed_reproduces_entire_case_package(tmp_path):
    first = tmp_path / "first"
    second = tmp_path / "second"
    generate_demo(first, 3, 123)
    generate_demo(second, 3, 123)
    first_files = {p.relative_to(first): p.read_bytes() for p in first.rglob("*") if p.is_file()}
    second_files = {p.relative_to(second): p.read_bytes() for p in second.rglob("*") if p.is_file()}
    assert first_files.keys() == second_files.keys()
    assert first_files == second_files


def test_different_seed_changes_case_ids_and_business_facts(tmp_path):
    first = tmp_path / "first-seed"
    second = tmp_path / "second-seed"
    a = generate_demo(first, 1, 42)[0]
    b = generate_demo(second, 1, 999)[0]
    assert a["case_id"] != b["case_id"]
    case_a = next((first / "cases").iterdir()) / "input" / "case_input.json"
    case_b = next((second / "cases").iterdir()) / "input" / "case_input.json"
    data_a = json.loads(case_a.read_text(encoding="utf-8"))
    data_b = json.loads(case_b.read_text(encoding="utf-8"))
    assert data_a["bill"]["reported_total"] != data_b["bill"]["reported_total"]


def test_nonempty_output_is_rejected(tmp_path):
    output = tmp_path / "demo"
    generate_demo(output, 1, 42)
    try:
        generate_demo(output, 1, 42)
    except FileExistsError:
        pass
    else:
        raise AssertionError("nonempty output must not be overwritten implicitly")
