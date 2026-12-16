"""Tests for the 中保协 58-drug special-drug list parser and seeding."""
import csv
from pathlib import Path

import pytest

from claimguard.drug_catalog import (
    SOURCE_PDF,
    export_drugs_csv,
    parse_drug_pdf,
    seed_drug_knowledge,
)
from claimguard.knowledge import KnowledgeStore

pytestmark = pytest.mark.skipif(
    not Path(SOURCE_PDF).is_file(),
    reason="download/ 下的中保协特药清单 PDF 不在仓库（gitignored），"
           "新克隆环境跳过特药解析测试",
)


def test_drug_pdf_parses_all_58_rows():
    drugs = parse_drug_pdf()
    assert len(drugs) == 58
    assert [d["no"] for d in drugs] == list(range(1, 59))


def test_drug_fields_are_correct_on_known_rows():
    drugs = {d["no"]: d for d in parse_drug_pdf()}
    first = drugs[1]
    assert first["generic_name"] == "阿得贝利单抗注射液"
    assert first["trade_name"] == "艾瑞利"
    assert first["indications"] == "小细胞肺癌"
    assert first["approval_numbers"] == ["国药准字S20233106"]

    # wrapped generic name reassembled by table extraction
    wrapped = drugs[27]
    assert wrapped["generic_name"] == "帕妥珠曲妥珠单抗注射液（皮下注射）"
    assert wrapped["trade_name"] == "赫双妥"
    assert wrapped["indications"] == "乳腺癌"
    assert len(wrapped["approval_numbers"]) == 2

    # multi-line indications joined without loss
    pembrolizumab = drugs[25]
    assert "微卫星高度不稳定型或错配修复基因缺陷型肿瘤" in pembrolizumab["indications"]
    assert pembrolizumab["indications"].count("、") >= 10

    # multi-approval row
    assert len(drugs[34]["approval_numbers"]) == 4

    # device row legitimately carries no approval number
    assert drugs[47]["generic_name"] == "肿瘤电场疗法"
    assert drugs[47]["approval_numbers"] == []


def test_drug_knowledge_seeding_is_idempotent(tmp_path):
    knowledge = KnowledgeStore(tmp_path / "knowledge.sqlite3")
    knowledge.seed_if_empty()
    first = seed_drug_knowledge(knowledge)
    assert first == 58
    assert seed_drug_knowledge(knowledge) == 0  # second run adds nothing
    medical = knowledge.list("medical")
    assert len(medical) == 59  # 58 drugs + 1 ICD seed
    assert all("特药" in entry["title"] for entry in medical[:58])


def test_drugs_export_to_csv(tmp_path):
    drugs = parse_drug_pdf()
    path = export_drugs_csv(drugs, tmp_path / "drug_catalog.csv")
    with path.open(encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 58
    assert rows[0]["generic_name"] == "阿得贝利单抗注射液"
    assert rows[0]["trade_name"] == "艾瑞利"


def test_missing_pdf_raises(tmp_path):
    import pytest

    with pytest.raises(FileNotFoundError):
        parse_drug_pdf(tmp_path / "absent.pdf")
