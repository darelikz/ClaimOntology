from pathlib import Path

import pytest
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen import canvas

from claimguard.cli import main
from claimguard.extraction_eval import ExtractionCandidate, assess_candidate
from claimguard.parsing import (
    build_extraction_batches, quality_report, route_clauses, segment_clauses,
)
from claimguard.toolkit import ClauseEvidence, ParsedDocument, parse_pdf, verify_anchor


def document(pages):
    return ParsedDocument(
        document_id="contract", path="contract.pdf", sha256="a" * 64,
        page_count=len(pages),
        pages=[{"page": i, "text": text, "chars": len(text), "anchors": []} for i, text in enumerate(pages, 1)],
    )


def test_cross_page_clause_preserves_both_source_pages():
    clauses = segment_clauses(document([
        "第六条 保险责任\n在等待期后发生的医疗费用\n第七条 责任免除\n不承担既往症责任",
        "等待期内确诊的疾病不承担保险责任。\n第八条 其他\n其他事项",
    ]))
    assert len(clauses) == 3
    exclusion = clauses[1]
    assert exclusion.page_start == 1
    assert exclusion.page_end == 2
    assert [p.page for p in exclusion.parts] == [1, 2]
    assert "等待期内确诊" in exclusion.parts[1].text
    assert "第八条" not in exclusion.text


def test_routing_is_deterministic_and_does_not_certify():
    clauses = segment_clauses(document([
        "第五条 年免赔额和给付比例\n年免赔额为10000元，给付比例为60%。",
        "第九条 责任免除\n被保险人在不符合本合同约定的医院就诊发生的医疗费用",
    ]))
    routes = route_clauses(clauses)
    assert routes["deductible"][0].clause_id == clauses[0].clause_id
    assert routes["reimbursement_ratio"][0].score >= 20
    assert routes["exclusions"][0].clause_id == clauses[1].clause_id
    with pytest.raises(ValueError):
        route_clauses(clauses, ["not_a_rule"])


def test_batches_never_silently_truncate_oversized_clause():
    clauses = segment_clauses(document(["第六条 责任免除\n" + "除外责任" * 20]))
    routes = route_clauses(clauses)
    batches = build_extraction_batches(document([]), clauses, routes, max_chars=20)
    assert len(batches) == 1
    assert batches[0].complete is False
    assert "除外责任" * 20 in batches[0].text


def test_missing_text_layer_is_reported_not_skipped():
    report = quality_report(document(["第六条 保险责任\n内容", ""]))
    assert report[1].extraction_quality == "needs_ocr"
    assert report[1].char_count == 0


def test_effective_date_waiting_language_is_recalled_but_not_interpreted():
    clauses = segment_clauses(document([
        "第四条 保险责任\n在本合同生效三十日后因疾病发生的医疗费用，本公司承担保险责任。",
    ]))
    routes = route_clauses(clauses)
    assert routes["waiting_period"][0].matched_keywords == ["合同生效三十日"]
    assert routes["waiting_period"][0].score < 20


def test_glossary_subheadings_are_independently_routable():
    clauses = segment_clauses(document([
        "第七部分 释义\n四、等待期\n指自本合同生效日起计算的一段时间。\n五、医院\n指二级及二级以上的公立医院。",
    ]))
    waiting = next(c for c in clauses if c.heading == "四、等待期")
    hospital = next(c for c in clauses if c.heading == "五、医院")
    assert route_clauses(clauses)["waiting_period"][0].clause_id == waiting.clause_id
    assert route_clauses(clauses)["hospital_scope"][0].clause_id == hospital.clause_id


def test_routed_evidence_checker_accepts_cross_page_markers_and_checks_page():
    text = "【PDF第3页｜条款2.2.1｜等待期】\n等待期为90天\n\n【PDF第4页｜条款2.2.1｜等待期】\n续保无等待期"
    candidate = ExtractionCandidate(rule_type="waiting_period", found=True, source_text="续保无等待期", source_page=4)
    assert assess_candidate(candidate, text) == []
    assert "source_text_on_wrong_page" in assess_candidate(candidate.model_copy(update={"source_page": 3}), text)


def test_real_pdf_has_character_anchors_and_parse_cli(tmp_path):
    pdf = tmp_path / "sample.pdf"
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    c = canvas.Canvas(str(pdf))
    c.setFont("STSong-Light", 12)
    c.drawString(50, 760, "第六条 等待期")
    c.drawString(50, 740, "等待期为30日")
    c.save()
    parsed = parse_pdf(pdf)
    assert parsed.pages[0]["lines"]
    assert parsed.pages[0]["lines"][0]["bbox"]
    clauses = segment_clauses(parsed)
    assert all(len(part.text.splitlines()) == len(part.anchors) for c in clauses for part in c.parts)
    anchor = clauses[0].parts[0].anchors[0]
    assert verify_anchor(pdf, ClauseEvidence(
        document_id=parsed.document_id, page=1,
        text=clauses[0].parts[0].text.splitlines()[0], bbox=anchor.bbox,
    ))
    output = tmp_path / "report.json"
    assert main(["parse-clauses", "--pdf", str(pdf), "--output", str(output)]) == 0
    assert output.exists()
