"""Tests for the Phase 7 read-only API facade and MCP read-only server."""
import io
import json

from fastapi.testclient import TestClient

from claimguard.mcp_server import handle_message, serve_stdio, tool_definitions
from claimguard.readonly_api import create_readonly_app


def test_readonly_api_exposes_only_get_routes(tmp_path):
    app = create_readonly_app(tmp_path / "data")
    for route in app.routes:
        methods = getattr(route, "methods", None)
        if methods:
            assert methods <= {"GET", "HEAD"}, f"non-readonly route: {route.path} {methods}"
    client = TestClient(app)
    assert all(client.post(path, json={}).status_code in {404, 405}
               for path in ["/api/rules", "/api/knowledge", "/api/claims"])


def test_readonly_api_serves_rules_knowledge_and_certified_releases(tmp_path):
    client = TestClient(create_readonly_app(tmp_path / "data"))
    assert client.get("/api/health").json()["mode"] == "readonly"
    rules = client.get("/api/rules").json()["items"]
    assert any(r["rule_type"] == "diagnosis_code_valid" for r in rules)
    categories = client.get("/api/knowledge/categories").json()["categories"]
    assert set(categories) == {"product", "rule", "medical", "case"}
    certified = client.get("/api/certified-releases").json()["items"]
    assert any(item["release_id"].startswith("real-terms-") for item in certified)


def test_readonly_api_evaluation_summaries_have_no_records(tmp_path):
    client = TestClient(create_readonly_app(tmp_path / "data"))
    evaluation = client.get("/api/evaluation").json()
    assert evaluation["certified"]["rule_source"] == "certified_real_terms"
    assert "records" not in evaluation["certified"]


def test_mcp_initialize_and_tools_list():
    init = handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert init["result"]["serverInfo"]["name"] == "claimguard-readonly"
    listed = handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    names = {t["name"] for t in listed["result"]["tools"]}
    assert {"query_knowledge", "get_release", "list_certified_releases", "get_evaluation_summary", "get_run"} == names


def test_mcp_tool_call_is_readonly_and_returns_text_content(tmp_path):
    response = handle_message({
        "jsonrpc": "2.0", "id": 3, "method": "tools/call",
        "params": {"name": "get_release", "arguments": {}},
    }, data_dir=tmp_path / "data")
    content = response["result"]["content"][0]
    assert content["type"] == "text" and response["result"]["isError"] is False
    payload = json.loads(content["text"])
    assert payload["release_id"]


def test_mcp_stdio_round_trip():
    messages = "\n".join([
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize"}),
        json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
        json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
    ]) + "\n"
    out = io.StringIO()
    serve_stdio(io.StringIO(messages), out)
    lines = [json.loads(line) for line in out.getvalue().splitlines()]
    assert [line.get("id") for line in lines] == [1, 2]
