"""Parse IAC model clause PDFs into product knowledge.

Sources (official, publicly downloadable from iachina.cn):
- download/中保协_一般商业医疗保险（短期）示范条款_2026.pdf
- download/中保协_一般商业医疗保险（长期）示范条款_2026.pdf
- download/中保协_城市定制型商业医疗保险示范条款_2026.pdf

Clauses use numbered items (1.1, 2.7 ...) as article headings; each
article becomes one product knowledge entry so the 知识库 can be queried
per-article (等待期/免赔额/保险责任/责任免除...).
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pdfplumber

ROOT = Path(__file__).resolve().parents[2]
VERSION = "中保协-示范条款-2026-11-10"

CLAUSE_PDFS = {
    "短期": ROOT / "download" / "中保协_一般商业医疗保险（短期）示范条款_2026.pdf",
    "长期": ROOT / "download" / "中保协_一般商业医疗保险（长期）示范条款_2026.pdf",
    "城市定制型": ROOT / "download" / "中保协_城市定制型商业医疗保险示范条款_2026.pdf",
}

ARTICLE_RE = re.compile(r"^(\d+\.\d+)\s*(\S.*)$")


def _parse_articles(text):
    """Split clause text into (id, title, body) articles."""
    lines = text.splitlines()
    articles = []
    current = None
    for line in lines:
        match = ARTICLE_RE.match(line.strip())
        if match and not line.startswith("【"):
            if current:
                articles.append(current)
            current = {"id": match.group(1), "title": match.group(2).strip(), "body": []}
        elif current is not None:
            current["body"].append(line)
    if current:
        articles.append(current)
    return [{"id": a["id"], "title": a["title"],
             "body": "\n".join(a["body"]).strip()} for a in articles]


def parse_clause_pdf(path):
    """Return the clause title and its list of articles."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"示范条款PDF不存在：{path}")
    with pdfplumber.open(path) as pdf:
        text = "\n".join((page.extract_text() or "") for page in pdf.pages)
    title = next((l for l in text.splitlines() if "示范条款" in l and len(l) < 40), "示范条款")
    return title, _parse_articles(text)


def seed_clause_knowledge(knowledge, source_pdf=None):
    """Insert each article as a product knowledge entry; returns count inserted.

    Idempotent per clause file: skips when entries from this version exist.
    """
    inserted = 0
    for label, path in CLAUSE_PDFS.items():
        if not Path(path).is_file():
            continue
        title, articles = parse_clause_pdf(path)
        if knowledge.list("product", query=f"条款：{label}版"):
            continue  # this clause file already seeded
        for article in articles:
            content = (f"条款：{label}版《{title}》\n条目：{article['id']} {article['title']}\n"
                       f"正文：{article['body'] or '（见原文）'}\n"
                       f"来源：{VERSION}；示范条款为行业参考文本，不具强制性。"
                       f"仅限合成演示与内部知识验证。")
            knowledge.add("product", f"示范条款 · {label} {article['id']} {article['title']}",
                          content, ["示范条款", label, VERSION], "中保协条款解析", _timestamp())
            inserted += 1
    return inserted


def _timestamp():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()


def content_hash(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
