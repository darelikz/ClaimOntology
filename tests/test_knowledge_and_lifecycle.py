import json
from pathlib import Path

from fastapi.testclient import TestClient

from claimguard.case_factory import CaseFactory
from claimguard.webapp import create_app


def test_knowledge_and_lifecycle_and_audit_log(tmp_path):
    client = TestClient(create_app(tmp_path / "web"))
    case = CaseFactory().build_clean("LIFECYCLE_2025", 1, 42)
    run = client.post("/api/claims", json={"confirmed": True, "case": json.loads(case.model_dump_json())}).json()
    case_id = run["case_id"]

    categories = client.get("/api/knowledge/categories").json()["categories"][0]
    assert set(categories) == {"product", "rule", "medical", "case"}

    entries = client.get("/api/knowledge", params={"limit": 40000}).json()["items"]
    if Path("download").is_dir():
        # 4 seeds + 58 drugs + 128 clause articles + 3929 NHSA catalog + 28 commercial
        # + 34708 ICD-10 clinical codes (incl. x-placeholder and dual-marker)
        assert len(entries) == 38855
    else:
        # fresh clone without gitignored download/: only the 4 built-in seeds
        assert len(entries) >= 4
    created = client.post("/api/knowledge", json={"category": "rule", "title": "测试规则知识", "content": "仅作测试", "tags": ["测试"]})
    assert created.status_code == 200
    entry_id = created.json()["entry_id"]
    assert client.get(f"/api/knowledge/{entry_id}").status_code == 200
    updated = client.put(f"/api/knowledge/{entry_id}", json={"category": "rule", "title": "测试规则知识", "content": "更新后内容", "tags": []})
    assert updated.status_code == 200
    assert client.get(f"/api/knowledge/{entry_id}").json()["version"] == 2

    denied = client.post("/api/knowledge", json={"category": "rule", "title": "越权", "content": "x"}, headers={"X-ClaimGuard-Role": "claims"})
    assert denied.status_code == 403

    lifecycle = client.get(f"/api/cases/{case_id}/lifecycle").json()
    assert lifecycle["stage"] == "reported"
    assert lifecycle["events"][0]["to_stage"] == "reported"
    transition = client.post(f"/api/cases/{case_id}/lifecycle", json={"to_stage": "filed", "note": "立案分配"})
    assert transition.status_code == 200
    assert client.get(f"/api/cases/{case_id}/lifecycle").json()["stage"] == "filed"
    assert len(client.get(f"/api/cases/{case_id}/lifecycle").json()["events"]) == 2
    assert client.get(f"/api/cases/{case_id}/lifecycle").json()["events"][1]["note"] == "立案分配"
    customer_blocked = client.post(f"/api/cases/{case_id}/lifecycle", json={"to_stage": "archived"}, headers={"X-ClaimGuard-Role": "customer"})
    assert customer_blocked.status_code == 403

    log = client.get("/api/audit-log").json()["items"]
    assert any(item["action"] == "knowledge_create" for item in log)
    assert any(item["action"] == "case_transition" for item in log)
    assert client.get("/api/audit-log", headers={"X-ClaimGuard-Role": "claims"}).status_code == 403
