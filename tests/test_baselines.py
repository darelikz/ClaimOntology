import json
import shutil
from pathlib import Path

import pytest

from claimguard.baselines import BaselineEntry, load_reviewed_baselines, prepare_baselines
from claimguard.model_comparison import run_comparison
from claimguard.gateway import ModelGatewayError
from claimguard.toolkit import parse_pdf
from claimguard.webapp import create_app
from fastapi.testclient import TestClient

pytestmark = pytest.mark.skipif(
    not (Path("download").is_dir() and Path("build/baselines").is_dir()),
    reason="需要本地 download/ 与 build/baselines（gitignored）；新克隆环境跳过",
)


def test_real_baselines_have_6_unfilled_verified_evidence_entries(tmp_path):
    summary = prepare_baselines("download", tmp_path)
    assert summary["expected_rules"] == 6
    assert summary["human_reviewed"] == 0
    for slug in ["pingan"]:
        data = json.loads((tmp_path / f"{slug}.json").read_text())
        assert len(data["entries"]) == 6
        assert all(not e["expected_value"] for e in data["entries"])
        assert all(e["context_text"] for e in data["entries"])


def test_unreviewed_baseline_cannot_be_certified(tmp_path):
    prepare_baselines("download", tmp_path)
    assert load_reviewed_baselines(tmp_path, "download") == []


def test_comparison_preserves_failure_and_fixed_inputs(tmp_path):
    class Offline:
        def extract_json(self, **kwargs):
            raise ModelGatewayError("offline fixture")

    report = run_comparison(["model-a", "model-b"], tmp_path, Offline(), ["pingan"])
    assert not report["all_succeeded"]
    assert len(report["runs"]) == 2
    assert all(r["failed"] and r["candidate_count"] is None for r in report["runs"])
    assert len({r["input_sha256"] for r in report["runs"]}) == 1


def test_web_baseline_review_roundtrip_and_reject_paraphrase(tmp_path):
    import os
    old = os.environ.get("CLAIMGUARD_BASELINES")
    isolated = tmp_path / "baselines"
    shutil.copytree("build/baselines", isolated)
    os.environ["CLAIMGUARD_BASELINES"] = str(isolated.resolve())
    try:
        client = TestClient(create_app(tmp_path))
        items = client.get("/api/baselines").json()["items"]
        assert len(items) == 6
        assert not client.get("/api/baselines").json()["ready_for_accuracy_metrics"]
        entry = items[0]
        payload = {"expected_value": "人工审核示例：不进入执行集", "exact_source_text": entry["exact_source_text"],
                   "reviewer": "独立审核员", "review_date": "2026-12-09", "notes": "人工复核"}
        assert client.post(f"/api/baselines/{entry['baseline_id']}/review", json=payload).status_code == 200
        saved = client.get("/api/baselines").json()["items"][0]
        assert saved["expected_status"] == "reviewed"
        assert saved["expected_value"] == payload["expected_value"]
        assert client.get("/api/rules").json()["release"] == "demo-2025.1"
        payload["exact_source_text"] = "编造的条款"
        assert client.post(f"/api/baselines/{entry['baseline_id']}/review", json=payload).status_code == 422
    finally:
        if old is None:
            os.environ.pop("CLAIMGUARD_BASELINES", None)
        else:
            os.environ["CLAIMGUARD_BASELINES"] = old
