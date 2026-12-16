"""Tests for the NHSA drug-catalog (2026) parser and seeding.

The catalog PDF is 186 pages and parsing takes ~20s, so the parsed result is
cached for the whole session — otherwise four tests each re-parse it and the
suite spends over a minute on identical work.
"""
from pathlib import Path

import pytest

from claimguard.knowledge import KnowledgeStore
from claimguard.nhsa_catalog import (
    COMMERCIAL_PDF,
    CATALOG_PDF,
    export_catalog_csv,
    parse_commercial_catalog,
    parse_nhsa_catalog,
    seed_catalog_knowledge,
    seed_commercial_knowledge,
)

pytestmark = pytest.mark.skipif(
    not Path(CATALOG_PDF).is_file() or not Path(COMMERCIAL_PDF).is_file(),
    reason="download/ 下的医保目录 PDF 不在仓库（gitignored），"
           "新克隆环境跳过目录解析测试",
)


def test_nhsa_catalog_parses_all_sections(catalog):
    assert len(catalog["western"]) >= 1900   # 西药 numbered rows
    assert len(catalog["tcm_patent"]) >= 1800  # 中成药 numbered rows
    assert len(catalog["herbal"]) >= 700    # 中药饮片
    # official total: 3331 drugs (西药+中成药, counting forms) + 885 herbal
    western = [d for d in catalog["western"] if not d["starred"]]
    assert western, "should contain non-starred base rows"


@pytest.fixture(scope="session")
def catalog():
    """Parse the 186-page PDF once per session."""
    return parse_nhsa_catalog()


def test_class_and_limited_payment_notes(catalog):
    assert all(d["class"] in {"甲", "乙"} for d in catalog["western"])
    limited = [d for d in catalog["western"] if d["note"]]
    assert limited, "限定支付范围 notes must exist (official count ~hundreds)"
    sample = next(d for d in limited if "奥美拉唑" in d["name"])
    assert "限" in sample["note"]


def test_commercial_catalog_all_28_drugs():
    drugs = parse_commercial_catalog()
    assert len(drugs) == 28
    assert [int(d["no"]) for d in drugs] == list(range(1, 29))
    first = drugs[0]
    assert first["name"] == "注射用维拉苷酶β"
    assert first["trade_name"] == "戈芮宁"
    assert "戈谢病" in first["indication"]


def test_catalog_seeding_is_idempotent(tmp_path, catalog):
    knowledge = KnowledgeStore(tmp_path / "k.sqlite3")
    knowledge.seed_if_empty()
    first = seed_catalog_knowledge(knowledge, catalog)
    assert first > 3000
    assert seed_catalog_knowledge(knowledge, catalog) == 0
    medical = knowledge.list("medical", limit=5000)
    assert len(medical) > 3000
    assert any("医保目录" in m["title"] for m in medical)
    # every seeded entry carries the version tag for dedup
    assert all(VERSION_TAG in m["content"] for m in medical if "医保目录" in m["title"])


def test_commercial_seeding_idempotent(tmp_path):
    knowledge = KnowledgeStore(tmp_path / "k.sqlite3")
    knowledge.seed_if_empty()
    assert seed_commercial_knowledge(knowledge) == 28
    assert seed_commercial_knowledge(knowledge) == 0
    hits = knowledge.list("medical", query="商保创新药", limit=5000)
    assert len(hits) == 28


def test_csv_export(tmp_path, catalog):
    path = export_catalog_csv(catalog, tmp_path / "nhsa.csv")
    text = path.read_text(encoding="utf-8-sig")
    lines = [l for l in text.splitlines() if l]
    assert len(lines) == len(catalog["western"]) + len(catalog["tcm_patent"]) + 1
    body = "\n".join(lines)
    assert "甲" in body and "乙" in body
    assert "western" in body and "tcm_patent" in body


def test_missing_pdfs_raise(tmp_path):
    with pytest.raises(FileNotFoundError):
        parse_nhsa_catalog(tmp_path / "absent.pdf")


VERSION_TAG = "国家医保药品目录-2026-版"
