import json
import os
from pathlib import Path

from claimguard.assistant import OpenAICompatibleGateway, load_local_env
from claimguard.webapp import create_app
from fastapi.testclient import TestClient


def test_llm_config_does_not_expose_secret(monkeypatch):
    monkeypatch.setenv("CLAIMGUARD_LLM_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setenv("CLAIMGUARD_LLM_API_KEY", "secret-test-key")
    monkeypatch.setenv("CLAIMGUARD_LLM_MODEL", "test-model")
    gateway = OpenAICompatibleGateway()
    assert gateway.configured
    public = json.dumps(gateway.public_config())
    assert "secret-test-key" not in public
    assert gateway.public_config()["api_key"] is None


def test_platform_routes_and_assistant_status(tmp_path):
    client = TestClient(create_app(tmp_path))
    for route in ["/", "/dashboard", "/claims", "/audit", "/rules", "/lineage", "/metrics", "/assistant", "/settings", "/tasks", "/notifications"]:
        response = client.get(route)
        assert response.status_code == 200
        assert 'id="assistant-panel"' in response.text
    status = client.get("/api/assistant").json()
    assert "api_key" in status["llm"] and status["llm"]["api_key"] is None
    assert status["mode"] in {"auditable_query_router", "llm_with_deterministic_tools"}
