"""Tests for the ICD-10 国家临床版2.0 parser and seeding.

The 37k-row xls is parsed once per session and shared across tests; re-parsing
it in every test made the suite spend most of its time on identical I/O.
"""
import csv
from pathlib import Path

import pytest

from claimguard.icd10_catalog import (
    SOURCE_XLS,
    canonical_icd10,
    export_icd10_csv,
    parent_of,
    shared_disease_category,
    parse_icd10,
    seed_icd10_knowledge,
)
from claimguard.knowledge import KnowledgeStore

pytestmark = pytest.mark.skipif(
    not Path(SOURCE_XLS).is_file(),
    reason="download/疾病分类与代码国家临床版2.0.xls 不在仓库（gitignored），"
           "新克隆环境跳过 ICD-10 解析测试",
)


@pytest.fixture(scope="session")
def codes():
    """Parse the authoritative table once per session."""
    return parse_icd10()


def test_icd10_parses_full_clinical_table(codes):
    assert len(codes) == 34708  # official row count for clinical v2.0
    assert all(c["code"] and c["name"] for c in codes)
    # codes follow the clinical-version format A00.000 / F70.100x001
    assert any(c["code"].startswith("J18") for c in codes)
    assert any(c["code"].startswith("E11") for c in codes)
    # x-placeholder and dual-marker formats are kept, not dropped
    assert any(c["code"].startswith("A33.x00") for c in codes)
    assert any(c["marker"] for c in codes)


def test_canonical_icd10_maps_short_forms(codes):
    table = {c["code"] for c in codes}
    assert canonical_icd10("J18.9") == "J18.900" and "J18.900" in table
    assert canonical_icd10("E11.9") == "E11.900" and "E11.900" in table
    # already-canonical and x-form pass through unchanged
    assert canonical_icd10("A00.000") == "A00.000"
    assert canonical_icd10("A33.x00") == "A33.x00" and "A33.x00" in table
    assert canonical_icd10("") is None
    assert canonical_icd10("bad code") is None


def test_shared_disease_category_uses_icd_hierarchy():
    assert shared_disease_category("J18.9", "J18.901") == "J18"
    assert shared_disease_category("E11.900", "E11") == "E11"
    assert shared_disease_category("J18.900", "E11.900") is None
    # chapter-only overlap is too broad for 既往症判定
    assert shared_disease_category("J18.900", "J00.x00") is None


def test_hierarchy_parents():
    assert parent_of("A00.000") == "A00"
    assert parent_of("A00") == "A"
    assert parent_of("A") is None
    # synthetic cases use J18.9 (pneumonia) — category level must resolve
    assert parent_of("J18.9") == "J18"


def test_csv_export(tmp_path, codes):
    path = export_icd10_csv(codes, tmp_path / "icd10.csv")
    with path.open(encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == len(codes)
    assert rows[0]["parent"] == "A00"
    assert "肺炎" in next(r["name"] for r in rows if r["code"].startswith("J18.9"))


def test_seeding_is_idempotent(tmp_path, codes):
    knowledge = KnowledgeStore(tmp_path / "k.sqlite3")
    knowledge.seed_if_empty()
    first = seed_icd10_knowledge(knowledge, codes)
    assert first == 34708
    assert seed_icd10_knowledge(knowledge, codes) == 0
    medical = knowledge.list("medical", query="ICD-10", limit=5000)
    assert len(medical) == 5000  # capped by limit, not by data
    # synthetic-case short forms resolve to real clinical-version entries
    j189 = next(m for m in knowledge.list("medical", query="J18.900") if m["title"].startswith("ICD-10 J18.900"))
    assert "肺炎" in j189["content"]


def test_missing_source_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        parse_icd10(tmp_path / "absent.xls")
