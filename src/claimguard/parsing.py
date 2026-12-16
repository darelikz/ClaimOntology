"""Deterministic clause segmentation and recall routing for insurance PDFs.

This module does not interpret contract meaning. It proposes source segments and
recall candidates; every resulting rule still requires evidence and human review.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Literal

from pydantic import BaseModel, Field

from .toolkit import ParsedDocument

RULE_TYPES = (
    "waiting_period", "hospital_scope", "deductible", "reimbursement_ratio", "annual_limit", "exclusions",
)
RULE_KEYWORDS = {
    "waiting_period": ("等待期", "合同生效三十日", "合同生效30日", "合同生效九十日", "合同生效90日"),
    "hospital_scope": ("医院范围", "认可的医院", "约定的医院", "医院", "医疗机构"),
    "deductible": ("免赔额",),
    "reimbursement_ratio": ("给付比例", "赔付比例"),
    "annual_limit": ("赔付限额", "保险期间内赔付限额", "年度限额"),
    "exclusions": ("责任免除", "责任除外", "除外责任", "不承担保险责任", "不承担给付保险金"),
}
ARTICLE_HEADING = re.compile(r"^第[一二三四五六七八九十百零〇0-9]+条(?:\s+|(?=[^\s]))(?P<title>.*)$")
DECIMAL_HEADING = re.compile(r"^(?P<number>\d+(?:\.\d+){1,3})(?:\s+|(?=[^\s]))(?P<title>.*)$")
CN_SUBHEADING = re.compile(r"^(?P<number>[一二三四五六七八九十百零〇]+)、(?P<title>\S.{0,40})$")


class TextAnchor(BaseModel):
    page: int = Field(ge=1)
    bbox: list[float] = Field(default_factory=list, description="PDF user-space [x0, y0, x1, y1]")


class ClausePart(BaseModel):
    page: int = Field(ge=1)
    text: str
    anchors: list[TextAnchor] = Field(default_factory=list)


class ClauseSegment(BaseModel):
    clause_id: str
    document_id: str
    heading: str
    clause_number: str
    page_start: int = Field(ge=1)
    page_end: int = Field(ge=1)
    parts: list[ClausePart]
    segment_method: Literal["numbered_heading", "page_fallback"] = "numbered_heading"

    @property
    def text(self) -> str:
        return "\n".join(part.text for part in self.parts)


class RouteCandidate(BaseModel):
    rule_type: str
    clause_id: str
    score: int
    matched_keywords: list[str]
    page_start: int
    page_end: int


class ClauseBatch(BaseModel):
    batch_id: str
    pages: list[int]
    clause_ids: list[str]
    text: str
    char_count: int
    complete: bool


class PageQuality(BaseModel):
    page: int
    char_count: int
    text_length: int
    extraction_quality: Literal["ok", "needs_ocr"]


def _normalize_heading_spacing(text: str) -> str:
    """Remove spaces introduced between CJK glyphs by PDF text extraction."""
    previous = None
    while previous != text:
        previous = text
        text = re.sub(r"(?<=[㐀-鿿])\s+(?=[㐀-鿿])", "", text)
    return text


def _heading(line: str) -> tuple[str, str] | None:
    compact = _normalize_heading_spacing(line.strip())
    article = ARTICLE_HEADING.match(compact)
    if article:
        return compact.split(maxsplit=1)[0], compact
    decimal = DECIMAL_HEADING.match(compact)
    if decimal:
        return decimal.group("number"), compact
    subheading = CN_SUBHEADING.match(compact)
    if subheading:
        return subheading.group("number"), compact
    return None


def _line_anchors(page, raw_line):
    normalized = "".join(raw_line.split())
    if not normalized:
        return []
    matches = []
    for line in page.get("lines", []):
        if normalized == "".join(line["text"].split()):
            matches.append({"page": page["page"], "bbox": line["bbox"]})
    return matches


def _recurring_lines(document: ParsedDocument) -> set[str]:
    """Detect exact running headers/footers without deleting ordinary body text."""
    lines = (line.strip() for page in document.pages for line in page["text"].splitlines() if line.strip())
    counts = Counter(lines)
    threshold = max(3, len(document.pages) // 2)
    return {line for line, count in counts.items() if count >= threshold and len(line) <= 100}


def segment_clauses(document: ParsedDocument) -> list[ClauseSegment]:
    """Split at numbered headings and merge their continuation pages.

    Original per-page text and character bboxes remain available. A document with
    no recognizable headings falls back to whole-page segments instead of failing
    silently or inventing clause numbers.
    """
    recurring = _recurring_lines(document)
    entries: list[dict] = []
    current = None
    for page in document.pages:
        if not page["text"].strip():
            continue
        for raw_line in page["text"].splitlines():
            line = raw_line.strip()
            if not line or line in recurring or re.fullmatch(r"-?\s*\d+\s*-?", line):
                continue
            heading = _heading(line)
            if heading:
                number, title = heading
                current = {
                    "number": number, "heading": title, "page": page["page"],
                    "parts": [{"page": page["page"], "lines": [line], "anchors": _line_anchors(page, line)}],
                }
                entries.append(current)
            elif current is not None:
                if current["parts"][-1]["page"] != page["page"]:
                    current["parts"].append({"page": page["page"], "lines": [], "anchors": []})
                current["parts"][-1]["lines"].append(raw_line)
                current["parts"][-1]["anchors"].extend(_line_anchors(page, raw_line))
        # Text before the first heading is deliberately not attributed to it.
    if not entries:
        return [
            ClauseSegment(
                clause_id=f"{document.document_id}:page-{page['page']:03d}",
                document_id=document.document_id, heading="", clause_number="",
                page_start=page["page"], page_end=page["page"],
                parts=[ClausePart(page=page["page"], text=page["text"], anchors=page.get("anchors", []))],
                segment_method="page_fallback",
            )
            for page in document.pages if page["text"].strip()
        ]
    # Each recognized heading starts a clause; following pages remain in that
    # clause until the next recognized heading, including text at page top.
    segments = []
    for index, entry in enumerate(entries, 1):
        parts = [
            ClausePart(
                page=part["page"], text="\n".join(part["lines"]).strip(),
                anchors=part["anchors"],
            )
            for part in entry["parts"]
        ]
        segments.append(ClauseSegment(
            clause_id=f"{document.document_id}:clause-{index:04d}",
            document_id=document.document_id, heading=entry["heading"],
            clause_number=entry["number"], page_start=entry["page"], page_end=parts[-1].page,
            parts=parts,
        ))
    return segments


def score_clause(clause: ClauseSegment, rule_type: str) -> RouteCandidate | None:
    if rule_type not in RULE_KEYWORDS:
        raise ValueError(f"Unsupported rule type: {rule_type}")
    text = clause.text + "\n" + clause.heading
    matches = [keyword for keyword in RULE_KEYWORDS[rule_type] if keyword in text]
    if not matches:
        return None
    heading = _normalize_heading_spacing(clause.heading)
    score = sum(text.count(keyword) for keyword in matches)
    if any(keyword in heading for keyword in matches):
        score += 20
    if clause.clause_number:
        score += 2
    return RouteCandidate(
        rule_type=rule_type, clause_id=clause.clause_id, score=score,
        matched_keywords=matches, page_start=clause.page_start, page_end=clause.page_end,
    )


def route_clauses(clauses: list[ClauseSegment], rule_types=None, limit=5) -> dict[str, list[RouteCandidate]]:
    types = tuple(rule_types or RULE_TYPES)
    unknown = set(types) - set(RULE_TYPES)
    if unknown:
        raise ValueError(f"Unsupported rule types: {sorted(unknown)}")
    return {
        rule_type: sorted(
            filter(None, (score_clause(clause, rule_type) for clause in clauses)),
            key=lambda candidate: (-candidate.score, candidate.page_start, candidate.clause_id),
        )[:limit]
        for rule_type in types
    }


def build_extraction_batches(
    document: ParsedDocument, clauses: list[ClauseSegment], routes=None, max_chars=14000,
) -> list[ClauseBatch]:
    """Build deterministic, page-grounded batches; never truncate a clause.

    A single clause exceeding max_chars is marked incomplete and must be manually
    narrowed. This prevents silently discarding exclusions or cross-page terms.
    """
    routes = routes or route_clauses(clauses)
    selected_ids = {candidate.clause_id for candidates in routes.values() for candidate in candidates}
    selected = [clause for clause in clauses if clause.clause_id in selected_ids]
    batches = []
    current: list[ClauseSegment] = []
    current_size = 0

    def rendered(items):
        parts = []
        for clause in items:
            for part in clause.parts:
                parts.append(
                    f"【PDF第{part.page}页｜条款{clause.clause_number or '未编号'}｜{clause.heading}】\n{part.text}"
                )
        return "\n\n".join(parts)

    for clause in selected:
        size = len(rendered([clause]))
        if size > max_chars:
            if current:
                text = rendered(current)
                batches.append(_make_batch(len(batches) + 1, current, text, True))
                current, current_size = [], 0
            text = rendered([clause])
            batches.append(_make_batch(len(batches) + 1, [clause], text, False))
            continue
        if current and current_size + size + 2 > max_chars:
            text = rendered(current)
            batches.append(_make_batch(len(batches) + 1, current, text, True))
            current, current_size = [], 0
        current.append(clause)
        current_size += size + (2 if current_size else 0)
    if current:
        text = rendered(current)
        batches.append(_make_batch(len(batches) + 1, current, text, True))
    return batches


def _make_batch(number, clauses, text, complete):
    return ClauseBatch(
        batch_id=f"batch-{number:03d}", pages=sorted({p.page for c in clauses for p in c.parts}),
        clause_ids=[c.clause_id for c in clauses], text=text,
        char_count=len(text), complete=complete,
    )


def quality_report(document: ParsedDocument) -> list[PageQuality]:
    return [
        PageQuality(page=page["page"], char_count=page["chars"], text_length=len(page["text"].strip()),
                    extraction_quality="ok" if page["text"].strip() else "needs_ocr")
        for page in document.pages
    ]
