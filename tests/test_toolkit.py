import json

from claimguard.extraction_eval import (
    ExtractionCandidate, assess_candidate, evaluate_document, select_pages,
)
from claimguard.generator import generate_demo
from claimguard.toolkit import parse_pdf


def test_pdf_parser_returns_page_text_and_hash(tmp_path):
    output = tmp_path / "demo"
    entries = generate_demo(output, 1, 42)
    case_dir = output / "cases" / entries[0]["case_id"]
    path = case_dir / "input" / "documents" / "policy.pdf"
    document = parse_pdf(path)
    assert document.page_count == 1
    assert len(document.sha256) == 64
    assert entries[0]["case_id"] in document.pages[0]["text"]
    assert len(select_pages(document)) > 100


def test_evidence_check_rejects_paraphrase_and_wrong_page():
    text = "【PDF第1页】\n等待期为30日\n\n【PDF第2页】\n年免赔额为10000元"
    valid = ExtractionCandidate(rule_type="waiting_period", found=True, source_text="等待期为30日", source_page=1)
    assert assess_candidate(valid, text) == []
    paraphrase = valid.model_copy(update={"source_text": "等待期是三十天"})
    assert "source_text_not_verbatim_in_selected_pages" in assess_candidate(paraphrase, text)
    wrong_page = valid.model_copy(update={"source_page": 2})
    assert "source_text_on_wrong_page" in assess_candidate(wrong_page, text)


def test_missing_model_does_not_create_candidate(tmp_path):
    output = tmp_path / "demo"
    entries = generate_demo(output, 1, 42)
    case_dir = output / "cases" / entries[0]["case_id"]

    class FailingGateway:
        def extract_json(self, **kwargs):
            from claimguard.gateway import ModelGatewayError
            raise ModelGatewayError("offline")

    report = evaluate_document(FailingGateway(), "offline", case_dir / "input" / "documents" / "policy.pdf")
    assert report["schema_valid"] is False
    assert report["candidate_count"] == 0
    assert report["evidence_errors"] == 0
