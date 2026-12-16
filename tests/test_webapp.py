import json
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from rdflib import Graph

from claimguard.adjudicator import ReferenceAdjudicator
from claimguard.case_factory import CaseFactory
from claimguard.models import CaseInput
from claimguard.semantic import apply_certified_rules, publish_release, rulespecs, validate_case_graph
from claimguard.webapp import create_app


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(tmp_path / "web"))


def sample_payload():
    case = CaseFactory().build_clean("CLEAN_2025", 1, 42)
    return {"confirmed": True, "case": json.loads(case.model_dump_json())}


def test_release_contains_versioned_machine_readable_artifacts(tmp_path):
    release = publish_release(tmp_path)
    assert {a.artifact_type for a in release.artifacts} == {"TBOX", "ABOX", "SHACL", "RuleSpec"}
    assert all(len(a.sha256) == 64 for a in release.artifacts)
    for artifact in release.artifacts:
        if artifact.path.endswith(".ttl"):
            assert len(Graph().parse(tmp_path / artifact.path)) > 0
    assert len(rulespecs()) == 18  # 2 contracts x 9 rule types (incl. two medical rules)


def test_case_abox_passes_shacl_and_server_selects_rules():
    case = CaseFactory().build_clean("CLEAN_2025", 1, 42)
    tampered = json.loads(case.model_dump_json())
    tampered["policy"]["annual_deductible"] = "0.00"
    tampered["policy"]["reimbursement_ratio"] = "1.00"
    applied, contract = apply_certified_rules(CaseInput.model_validate(tampered))
    assert applied.policy.annual_deductible == contract.annual_deductible == Decimal("8000.00")
    assert applied.policy.reimbursement_ratio == Decimal("0.90")
    assert validate_case_graph(applied)["conforms"] is True


def test_web_claim_run_persists_result_and_semantic_lineage(client):
    payload = sample_payload()
    response = client.post("/api/claims", json=payload)
    assert response.status_code == 200, response.text
    dossier = response.json()
    expected = ReferenceAdjudicator().adjudicate(CaseInput.model_validate(payload["case"]))
    assert dossier["result"]["payable_amount"] == str(expected.payable_amount)
    assert dossier["shacl"]["conforms"] is True
    assert dossier["result"]["rule_references"]
    run_id = dossier["run_id"]
    stored = client.get(f"/api/runs/{run_id}")
    assert stored.status_code == 200
    assert stored.json()["dossier"]["input_sha256"] == dossier["input_sha256"]
    cases = client.get("/api/claims", params={"q": payload["case"]["case_id"]}).json()["items"]
    assert len(cases) == 1
    assert cases[0]["run_id"] == run_id
    assert dossier["human_review_required"] is False


def test_web_requires_confirmation_and_valid_dates(client):
    payload = sample_payload()
    payload["confirmed"] = False
    assert client.post("/api/claims", json=payload).status_code == 409
    payload["confirmed"] = True
    payload["case"]["hospitalization"]["admission_date"] = "2030-01-01"
    assert client.post("/api/claims", json=payload).status_code == 422


def test_quick_form_does_not_finalize_unclassified_bill(client):
    payload = sample_payload()
    payload["input_mode"] = "quick_form"
    response = client.post("/api/claims", json=payload)
    assert response.json()["result"]["status"] == "PENDING_BILL_CLASSIFICATION_REVIEW"
    assert response.json()["result"]["payable_amount"] == "0.00"
    assert response.json()["human_review_required"] is True


def test_web_pending_preexisting_review_is_not_auto_rejected(client):
    case = CaseFactory().build_clean("PREEXISTING_REVIEW_MISSED", 1, 42)
    response = client.post("/api/claims", json={"confirmed": True, "case": json.loads(case.model_dump_json())})
    assert response.status_code == 200
    assert response.json()["result"]["status"] == "PENDING_PREEXISTING_REVIEW"
    assert response.json()["human_review_required"] is True


def test_endorsement_rule_selection_and_bill_total_gate(client):
    endorsed = CaseFactory().build_clean("CLEAN_ENDORSEMENT", 1, 42)
    response = client.post("/api/claims", json={"confirmed": True, "case": json.loads(endorsed.model_dump_json())})
    assert response.status_code == 200, response.text
    assert response.json()["result"]["deductible_applied"] == "5000.00"
    payload = sample_payload()
    payload["case"]["bill"]["reported_total"] = "1.00"
    assert client.post("/api/claims", json=payload).status_code == 422


def test_json_import_and_pdf_upload_do_not_silently_adjudicate(client, tmp_path):
    from reportlab.pdfgen import canvas
    pdf = tmp_path / "claim.pdf"
    c = canvas.Canvas(str(pdf))
    c.drawString(50, 760, "claim")
    c.save()
    response = client.post("/api/claims/import", files={"file": ("claim.json", json.dumps(sample_payload()["case"]).encode(), "application/json")})
    assert response.status_code == 200
    assert response.json()["requires_confirmation"] is True
    response = client.post("/api/claims/import", files={"file": ("claim.pdf", pdf.read_bytes(), "application/pdf")})
    assert response.status_code == 200
    assert response.json()["status"] == "needs_field_confirmation"
    assert "runs" not in response.json()
    assert client.post("/api/claims/import", files={"file": ("claim.exe", b"bad", "application/octet-stream")}).status_code == 415


def test_rules_lineage_metrics_and_reviews_use_real_state(client):
    run = client.post("/api/claims", json=sample_payload()).json()
    assert len(client.get("/api/rules", params={"contract_version": "V2025"}).json()["items"]) == 9
    assert len(client.get("/api/rules", params={"rule_type": "waiting_period"}).json()["items"]) == 2
    semantic = client.get("/api/semantic").json()
    assert len(semantic["artifacts"]) == 4
    for kind in ["TBOX", "ABOX", "SHACL", "RuleSpec"]:
        assert client.get(f"/api/artifacts/{kind}").status_code == 200
    assert client.get("/api/artifacts/../../secret").status_code in {404, 405, 422}
    metrics = client.get("/api/metrics").json()
    assert metrics["cases"] == 1 and metrics["runs"] == 1
    assert client.post(f"/api/runs/{run['run_id']}/reviews", json={"decision": "approved", "reviewer": "演示审核员"}).status_code == 200
    assert client.get("/api/metrics").json()["human_reviews"] == 1
def test_workflow_audit_dashboard_assistant_and_lineage(client):
    from claimguard.case_factory import CaseFactory
    case = CaseFactory().build_clean("PREEXISTING_REVIEW_MISSED", 2, 42)
    run = client.post("/api/claims", json={"confirmed": True, "case": json.loads(case.model_dump_json())}).json()
    assert client.get("/api/sample?download=true").headers["content-disposition"].endswith('claimguard-sample-claim.json"')
    assert client.get(f"/api/runs/{run['run_id']}/download").status_code == 200
    assert client.get(f"/api/runs/{run['run_id']}/download?artifact=abox").status_code == 200
    dashboard = client.get("/api/dashboard").json()
    assert dashboard["pending_audits"] == 1
    queue = client.get("/api/audit").json()["items"]
    assert queue[0]["run_id"] == run["run_id"]
    review = client.post(f"/api/runs/{run['run_id']}/reviews", json={"decision": "returned", "reviewer": "审计员A", "comment": "请补充既往症资料"})
    assert review.status_code == 200
    assert client.get("/api/dashboard").json()["returned_audits"] == 1
    assert client.get("/api/dashboard").json()["pending_audits"] == 0
    history = client.get(f"/api/runs/{run['run_id']}/reviews").json()["items"]
    assert history[0]["comment"] == "请补充既往症资料"
    lineage = client.get("/api/lineage", params={"run_id": run["run_id"]}).json()
    assert any(n["kind"] == "run" and n["label"] == case.case_id for n in lineage["nodes"])
    assert len([n for n in lineage["nodes"] if n["kind"] == "rule"]) == len(run["rule_set"])
    assert any(n.get("href", "").endswith("artifact=abox") for n in lineage["nodes"])
    answer = client.post("/api/assistant", json={"message": "当前案件的免赔额是多少？", "run_id": run["run_id"]}).json()
    assert answer["sources"] == ["/api/rules"]
    assert answer["rule_ids"]
    answer = client.post("/api/assistant", json={"message": "当前案件的结果和金额", "run_id": run["run_id"]}).json()
    assert case.case_id in answer["answer"]
    assert "人工复核" in answer["answer"]
    assert client.get("/api/workflows.css").status_code == 404
    assert client.get("/assets/workflows.css").status_code == 200
    assert client.get("/assets/app.css").status_code == 200
    assert 'id="i-shield"' in client.get("/assets/icons.svg").text
    assert client.get("/assets/../../secret").status_code in {404, 405, 422}


def test_local_role_gates_writes_and_exposes_role_state(client):
    roles = client.get("/api/roles").json()
    assert roles["current"] == "administrator"
    assert set(roles["definition"]) == {"administrator", "risk", "claims", "customer"}
    assert "本地演示角色" in roles["note"]
    run = client.post("/api/claims", json=sample_payload()).json()
    blocked = client.post(f"/api/runs/{run['run_id']}/reviews",
                          json={"decision": "approved", "reviewer": "客户"}, headers={"X-ClaimGuard-Role": "customer"})
    assert blocked.status_code == 403
    allowed = client.post(f"/api/runs/{run['run_id']}/reviews",
                          json={"decision": "approved", "reviewer": "风控"}, headers={"X-ClaimGuard-Role": "risk"})
    assert allowed.status_code == 200
    denied = client.post("/api/claims", json=sample_payload(), headers={"X-ClaimGuard-Role": "customer"})
    assert denied.status_code == 403
    assert client.get("/api/claims").status_code == 200
    assert client.get("/api/claims", params={"q": "CG_CF053F48E3D8"}).json()["items"]
