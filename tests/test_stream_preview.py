import json

from claimguard.webapp import create_app
from fastapi.testclient import TestClient


def test_artifact_preview_displays_all_assets(tmp_path):
    client = TestClient(create_app(tmp_path))
    for kind in ["TBOX", "ABOX", "SHACL", "RuleSpec"]:
        response = client.get(f"/api/artifacts/{kind}/preview")
        assert response.status_code == 200
        data = response.json()
        assert data["content"]
        assert data["format"] in {"turtle", "json"}
        assert data["bytes"] > 0
        assert data["sha256"]
    assert client.get("/api/artifacts/unknown/preview").status_code == 404


def test_assistant_stream_emits_status_and_deterministic_result(monkeypatch, tmp_path):
    monkeypatch.delenv("CLAIMGUARD_LLM_BASE_URL", raising=False)
    monkeypatch.delenv("CLAIMGUARD_LLM_API_KEY", raising=False)
    monkeypatch.delenv("CLAIMGUARD_LLM_MODEL", raising=False)
    client = TestClient(create_app(tmp_path))
    response = client.post("/api/assistant/stream", json={"message": "查询免赔额规则"})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/x-ndjson")
    events = [json.loads(line) for line in response.text.splitlines() if line.strip()]
    assert [event["type"] for event in events] == ["status", "status", "result"]
    assert events[0]["stage"] == "understanding"
    assert events[1]["stage"] == "query"
    assert events[-1]["data"]["sources"] == ["/api/rules"]
