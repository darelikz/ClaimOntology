import json

import pdfplumber

from claimguard.generator import generate_demo


def test_pdf_anchor_maps_back_to_visible_amount(tmp_path):
    output = tmp_path / "demo"
    entries = generate_demo(output, 1, 42)
    case_dir = output / "cases" / entries[0]["case_id"]
    anchors = json.loads((case_dir / "gold" / "evidence_anchors.json").read_text(encoding="utf-8"))
    anchor = next(a for a in anchors if a["field"] == "claim_notice.approved_amount")
    with pdfplumber.open(case_dir / "input" / "documents" / "claim_notice.pdf") as pdf:
        page = pdf.pages[anchor["page"] - 1]
        x0, y0, x1, y1 = anchor["bbox"]
        cropped = page.crop((x0, page.height - y1, x1, page.height - y0))
        assert anchor["text"] in cropped.extract_text()


def test_every_pdf_has_extractable_case_id(tmp_path):
    output = tmp_path / "demo"
    generate_demo(output, 2, 42)
    for case_dir in (output / "cases").iterdir():
        case_id = case_dir.name
        for path in (case_dir / "input" / "documents").glob("*.pdf"):
            with pdfplumber.open(path) as pdf:
                text = "".join(page.extract_text() or "" for page in pdf.pages)
            assert case_id in text
            assert "SYNTHETIC" in text or "合成" in text


def test_health_disclosure_question_text_is_not_overlapped(tmp_path):
    output = tmp_path / "demo-disclosure"
    entries = generate_demo(output, 1, 42)
    case_dir = output / "cases" / entries[0]["case_id"]
    disclosure = json.loads((case_dir / "input" / "health_disclosure.json").read_text(encoding="utf-8"))
    with pdfplumber.open(case_dir / "input" / "documents" / "health_disclosure.pdf") as pdf:
        text = "".join(page.extract_text() or "" for page in pdf.pages)
    compact = "".join(text.split())
    for question in disclosure["questions"]:
        assert "".join(question["question_text"].split()) in compact
