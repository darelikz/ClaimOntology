"""Deterministic parsing and evidence tools. No LLM calls in this module."""
from __future__ import annotations

import hashlib
from pathlib import Path

import pdfplumber
from pydantic import BaseModel, Field


class ClauseEvidence(BaseModel):
    document_id: str
    page: int = Field(ge=1)
    text: str
    bbox: list[float] = Field(default_factory=list)


class ClauseCandidate(BaseModel):
    clause_id: str
    rule_type: str
    source_text: str
    evidence: ClauseEvidence
    value: dict[str, str | int | float | bool | list[str]] = Field(default_factory=dict)
    candidate_status: str = "unreviewed"


class ParsedDocument(BaseModel):
    document_id: str
    path: str
    sha256: str
    page_count: int
    pages: list[dict]
    source_uri: str = ""
    product_id: str = ""
    terms_code: str = ""
    version: str = ""
    permission_scope: str = "local_unspecified"
    parser_version: str = "pdfplumber-line-v1"


def parse_pdf(path, document_id=None) -> ParsedDocument:
    source = Path(path)
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    pages = []
    with pdfplumber.open(source) as pdf:
        for number, page in enumerate(pdf.pages, 1):
            text = page.extract_text() or ""
            lines = []
            for line in page.extract_text_lines(return_chars=True):
                if not line["chars"]:
                    continue
                lines.append({
                    "text": line["text"],
                    "bbox": [line["x0"], page.height - line["bottom"], line["x1"], page.height - line["top"]],
                })
            pages.append({"page": number, "text": text, "chars": len(page.chars), "lines": lines})
    return ParsedDocument(
        document_id=document_id or source.stem, path=str(source), sha256=digest,
        page_count=len(pages), pages=pages,
    )


def find_evidence(path, needle, document_id=None) -> list[ClauseEvidence]:
    results = []
    normalized = "".join(needle.split())
    with pdfplumber.open(path) as pdf:
        for number, page in enumerate(pdf.pages, 1):
            for match in page.search(needle, regex=False):
                x0, top, x1, bottom = match["x0"], match["top"], match["x1"], match["bottom"]
                context = page.crop((0, max(0, top - 15), page.width, min(page.height, bottom + 40))).extract_text() or ""
                results.append(ClauseEvidence(
                    document_id=document_id or Path(path).stem, page=number,
                    text=context,
                    bbox=[x0, page.height - bottom, x1, page.height - top],
                ))
    if not results:
        with pdfplumber.open(path) as pdf:
            page_text = "".join((page.extract_text() or "") for page in pdf.pages).split()
        if normalized and normalized in "".join(page_text):
            raise ValueError("Text exists but coordinates could not be found; evidence must not be invented")
    return results


def verify_anchor(path, anchor: ClauseEvidence) -> bool:
    with pdfplumber.open(path) as pdf:
        if not 1 <= anchor.page <= len(pdf.pages):
            raise ValueError(f"Evidence page {anchor.page} outside document page range 1-{len(pdf.pages)}")
        page = pdf.pages[anchor.page - 1]
        if anchor.bbox:
            x0, y0, x1, y1 = anchor.bbox
            text = page.crop((x0, page.height - y1, x1, page.height - y0)).extract_text() or ""
        else:
            text = page.extract_text() or ""
    return bool(anchor.text.strip()) and "".join(anchor.text.split()) in "".join(text.split())
