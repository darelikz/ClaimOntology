"""Tests for the IAC model-clause parser and product knowledge seeding."""
from pathlib import Path

import pytest

from claimguard.clause_catalog import CLAUSE_PDFS, parse_clause_pdf, seed_clause_knowledge
from claimguard.knowledge import KnowledgeStore

pytestmark = pytest.mark.skipif(
    not all(Path(p).is_file() for p in CLAUSE_PDFS.values()),
    reason="download/ 下的示范条款 PDF 不在仓库（gitignored），"
           "新克隆环境跳过条款解析测试",
)


def test_all_three_clauses_parse():
    counts = {}
    for label, path in CLAUSE_PDFS.items():
        title, articles = parse_clause_pdf(path)
        assert title and "示范条款" in title
        assert articles, f"{label} parsed no articles"
        assert all(a["id"] and a["title"] for a in articles)
        counts[label] = len(articles)
    # official press release: 短期 51 / 长期 59 / 城市定制 36 条（含备注条目）；
    # parser captures every numbered article, so counts must be within range
    assert 40 <= counts["短期"] <= 51
    assert 45 <= counts["长期"] <= 59
    assert 25 <= counts["城市定制型"] <= 36


def test_key_articles_are_extractable():
    _, articles = parse_clause_pdf(CLAUSE_PDFS["短期"])
    by_title = {a["title"]: a for a in articles}
    assert "等待期" in by_title
    assert "免赔额" in by_title
    assert "保险责任" in by_title
    assert "责任免除" in by_title
    # article body carries real clause text, not just the heading
    assert "保险事故" in by_title["等待期"]["body"] or "不承担" in by_title["等待期"]["body"]


def test_clause_seeding_is_idempotent(tmp_path):
    knowledge = KnowledgeStore(tmp_path / "knowledge.sqlite3")
    knowledge.seed_if_empty()
    first = seed_clause_knowledge(knowledge)
    assert first > 100  # 46 + 53 + 29 articles
    assert seed_clause_knowledge(knowledge) == 0
    products = knowledge.list("product", limit=500)
    assert len(products) > 100
    # every product entry is either the original seed or a parsed clause article
    assert all(p["title"].startswith("示范条款") or p["title"] == "商业健康险合成演示条款" for p in products)


def test_missing_pdf_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        parse_clause_pdf(tmp_path / "absent.pdf")
