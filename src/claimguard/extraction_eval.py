"""Small-sample clause extraction evaluation, with deterministic evidence checks."""
from __future__ import annotations

import json
import time
from pathlib import Path

import re

from pydantic import BaseModel, Field

from .gateway import ModelGatewayError, OllamaGateway, validate_json
from .toolkit import parse_pdf

RULE_TYPES = ["waiting_period", "hospital_scope", "deductible", "reimbursement_ratio", "annual_limit", "exclusions"]


class ExtractionCandidate(BaseModel):
    rule_type: str
    found: bool
    value: dict = Field(default_factory=dict)
    source_text: str
    source_page: int = Field(ge=1)
    candidate_status: str = "unreviewed"


class ExtractionResponse(BaseModel):
    candidates: list[ExtractionCandidate]


def select_pages(document, page_numbers=None, max_chars=14000):
    pages = document.pages if page_numbers is None else [p for p in document.pages if p["page"] in page_numbers]
    text = "\n\n".join(f"【PDF第{p['page']}页】\n{p['text']}" for p in pages)
    if len(text) > max_chars:
        raise ValueError(f"Selected text is too large ({len(text)} > {max_chars}); split the clause input")
    return text


def extraction_prompt(document, page_numbers=None):
    text = select_pages(document, page_numbers)
    return f"""请从下列中国保险条款PDF文本中抽取六类候选：waiting_period、hospital_scope、deductible、reimbursement_ratio、annual_limit、exclusions。
要求：
1. 每类最多返回3条候选；原文没有依据的found=false，source_text=""，value为空对象，source_page=1。
2. source_text必须逐字连续摘自所给文本，不得总结、翻译、补全或引入行业惯例。
3. source_page必须使用该段前标注的【PDF第N页】编号，source_text不得包含该标记。
4. value只填写原文明确的结构化参数，不确定的留空；数值字符串保留原单位。
5. 不判断合同整体效力，不生成可执行规则，不计算赔款，不推测隐含条件。
6. 所有结果仍是unreviewed候选。

条款文本：
{text}"""


def normalize_text(text):
    return "".join(text.split())


def _page_text(selected_text, page):
    match = re.search(rf"【PDF第{page}页(?:｜[^】]*)?】", selected_text)
    if not match:
        return None
    text = selected_text[match.end():]
    next_marker = re.search(r"【PDF第\d+页(?:｜[^】]*)?】", text)
    return text[:next_marker.start()] if next_marker else text


def assess_candidate(candidate, selected_text):
    errors = []
    if candidate.found:
        if not candidate.source_text:
            errors.append("missing_source_text")
        elif normalize_text(candidate.source_text) not in normalize_text(selected_text):
            errors.append("source_text_not_verbatim_in_selected_pages")
        page_text = _page_text(selected_text, candidate.source_page)
        if page_text is None:
            errors.append("source_page_outside_selected_pages")
        elif candidate.source_text and normalize_text(candidate.source_text) not in normalize_text(page_text):
            errors.append("source_text_on_wrong_page")
    elif candidate.source_text or candidate.value:
        errors.append("not_found_but_has_source_or_value")
    return errors


def evaluate_document(gateway, model, pdf_path, page_numbers=None):
    started = time.perf_counter()
    document = parse_pdf(pdf_path)
    selected = select_pages(document, page_numbers)
    prompt = extraction_prompt(document, page_numbers)
    try:
        payload, raw = gateway.extract_json(
            model=model, schema=ExtractionResponse.model_json_schema(),
            system="你是保险条款信息抽取器，只能引用提供的条款，不得推断。",
            prompt=prompt,
        )
        response = validate_json(ExtractionResponse, payload)
        schema_valid = True
        error = None
        candidates = response.candidates
    except (ModelGatewayError, ValueError) as exc:
        schema_valid = False
        error = str(exc)
        raw = None
        candidates = []
    checks = [{"candidate": c.model_dump(mode="json"), "errors": assess_candidate(c, selected)} for c in candidates]
    elapsed = time.perf_counter() - started
    return {
        "document": document.document_id, "pdf_path": str(pdf_path),
        "selected_pages": page_numbers or "all", "model": model,
        "schema_valid": schema_valid, "error": error,
        "candidate_count": len(candidates),
        "rule_types_returned": sorted({c.rule_type for c in candidates}),
        "evidence_errors": sum(bool(c["errors"]) for c in checks),
        "checks": checks, "elapsed_seconds": round(elapsed, 3),
        "review_status": "unreviewed_not_business_gold",
    }


def write_report(report, output):
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return path
