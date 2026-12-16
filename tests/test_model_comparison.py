"""Tests for Phase 3 model comparison summarizer."""
from claimguard.model_comparison import summarize


def _run(model, found_types, evidence_errors=0, schema_valid=True):
    checks = []
    for t in found_types:
        checks.append({
            "candidate": {"rule_type": t, "found": True},
            "errors": ["bad"] if evidence_errors else [],
        })
    return {
        "model": model, "schema_valid": schema_valid,
        "candidate_count": len(checks) if schema_valid else None,
        "checks": checks,
        "failed": not schema_valid,
    }


def test_summary_selects_model_with_broadest_coverage():
    report = {"runs": [
        _run("gemma4:e2b-mlx", ["waiting_period", "deductible", "annual_limit"]),
        _run("tev1:4b", ["waiting_period", "deductible", "annual_limit", "exclusions"]),
        _run("ornith-1.5:9b", ["waiting_period"]),
    ]}
    summary = summarize(report)
    assert summary["selection_status"] == "complete"
    assert summary["selection"]["winner"] == "tev1:4b"
    assert summary["selection"]["ranking"][0] == "tev1:4b"


def test_summary_refuses_selection_when_any_run_failed():
    report = {"runs": [
        _run("gemma4:e2b-mlx", ["waiting_period"]),
        _run("tev1:4b", [], schema_valid=False),
    ]}
    summary = summarize(report)
    assert summary["selection"] is None
    assert summary["selection_status"] == "incomplete_or_failed_no_selection"


def test_summary_excludes_decision_only_model_from_selection():
    failed = _run("tev1:4b", [], schema_valid=False)
    failed["not_applicable"] = True
    report = {"runs": [
        _run("gemma4:e2b-mlx", ["waiting_period"]),
        _run("ornith-1.5:9b", ["waiting_period", "annual_limit"]),
        failed,
    ]}
    summary = summarize(report)
    assert summary["selection"]["winner"] == "ornith-1.5:9b"
    assert summary["excluded_not_applicable"][0]["model"] == "tev1:4b"
