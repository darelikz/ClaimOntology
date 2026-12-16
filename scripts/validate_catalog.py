#!/usr/bin/env python3
"""分类交付物一致性与关键业务约束验证。"""
import csv
import json
import pathlib
import sqlite3
import sys
from openpyxl import load_workbook


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def main(directory):
    root = pathlib.Path(directory)
    products = read_csv(root / "product_master.csv")
    attachments = read_csv(root / "attachment_master.csv")
    priority = read_csv(root / "priority_medical_products.csv")
    candidates = read_csv(root / "parsing_candidates.csv")
    review = read_csv(root / "manual_review_queue.csv")
    summary = json.loads((root / "classification_summary.json").read_text(encoding="utf-8"))
    assert len(products) == 23146 == summary["products"]
    assert len(attachments) == 37560 == summary["attachments"]
    assert len({r["termsno"] for r in products}) == len(products)
    assert sum(summary["product_group"].values()) == len(products)
    assert sum(summary["project_priority"].values()) == len(products)
    assert sum(summary["medical_benefit_type"].values()) == summary["product_group"]["medical"]
    assert sum(summary["attachments_by_kind"].values()) == len(attachments) if "attachments_by_kind" in summary else True
    assert len(priority) == 3353
    assert len(review) == 731
    assert all(r["terms_url"].startswith("https://www.iachina.cn/") for r in products)
    assert all(r["review_status"] == "unreviewed" for r in products)

    p0 = [r for r in products if r["project_priority"] == "P0_core_candidate"]
    assert len(p0) == 626
    for row in p0:
        assert row["product_group"] == "medical"
        assert row["medical_benefit_type"] == "expense_reimbursement"
        assert row["coverage_type"] == "个人"
        assert row["main_or_rider_inferred"] == "not_marked_rider_in_name"
        assert "附加" not in row["product_name_detail"]
        assert "inpatient" in row["medical_scope_tags_inferred"] or "million_medical" in row["medical_scope_tags_inferred"]
    for row in products:
        is_rider = "附加" in row["product_name_detail"]
        assert (row["main_or_rider_inferred"] == "rider_name_inferred") == is_rider
        if row["product_group"] == "medical":
            assert row["medical_scope_tags_inferred"]
        else:
            assert not row["medical_scope_tags_inferred"]
    assert summary["product_group"]["unknown"] == 2
    assert summary["product_group"]["tax_advantaged_unspecified"] == 57

    assert len(candidates) == 48 == len({r["termsno"] for r in candidates})
    dev = [r for r in candidates if r["candidate_split"] == "parsing_development_candidate"]
    val = [r for r in candidates if r["candidate_split"] == "parsing_validation_candidate"]
    assert len(dev) == len(val) == 24
    assert not ({r["company"] for r in dev} & {r["company"] for r in val})
    p0_ids = {r["termsno"] for r in p0}
    assert all(r["termsno"] in p0_ids for r in candidates)
    assert all(r["gold_standard_status"] == "not_manually_reviewed" for r in candidates)

    jsonl_ids = {json.loads(line)["termsno"] for line in (root / "classified_products.jsonl").read_text(encoding="utf-8").splitlines()}
    assert jsonl_ids == {r["termsno"] for r in products}
    db = sqlite3.connect(f"file:{root / 'catalog.sqlite'}?mode=ro", uri=True)
    try:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert db.execute("SELECT count(*) FROM products").fetchone()[0] == len(products)
        assert db.execute("SELECT count(*) FROM attachments").fetchone()[0] == len(attachments)
        assert db.execute("SELECT count(*) FROM core_medical_candidates").fetchone()[0] == len(p0)
    finally:
        db.close()

    workbook = root / "ClaimGuard_健康险分类总览.xlsx"
    wb = load_workbook(workbook, read_only=True, data_only=True)
    try:
        expected_rows = {"产品主表": 23147, "附件主表": 37561, "P0核心候选": 627, "解析候选": 49, "人工复核": 732}
        for sheet, rows in expected_rows.items():
            actual = sum(1 for _ in wb[sheet].iter_rows(values_only=True))
            assert actual == rows, (sheet, actual, rows)
        stat_rows = list(wb["分类统计"].iter_rows(values_only=True))
        assert stat_rows[1][1] == 23146
        assert stat_rows[2][1] == 37560
        values = {row[0]: row[1] for row in stat_rows if row and row[0]}
        assert values["医疗保险"] == 11809
        assert values["疾病保险"] == 10247
        assert values["费用补偿型"] == 9568
        assert values["P0核心候选"] == 626
        assert values["保险条款"] == 23146
        assert values["费率表"] == 7747
        assert values["现金价值表"] == 2979
        assert values["产品说明书"] == 3688
    finally:
        wb.close()
    print(json.dumps({"status": "passed", "products": len(products), "attachments": len(attachments), "P0": len(p0), "candidates": len(candidates), "review": len(review), "candidate_company_overlap": 0, "sqlite_integrity": "ok", "workbook_cached_formula_checks": "passed"}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main(sys.argv[1])
