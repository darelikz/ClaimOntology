"""Parse the IAC 中保协 special-drug recommendation list into structured knowledge.

Source: download/中保协_商业健康保险药品保障推荐清单（第一版）_2026.pdf
Fields: 序号 | 通用名 | 商品名 | 适应症 | 批准文号.

pdfplumber's table extraction already reassembles multi-line cells (wrapped
通用名, multi-line 适应症, split 批准文号), so each page yields clean rows.
The trailing 说明 block is dropped explicitly.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pdfplumber

ROOT = Path(__file__).resolve().parents[2]
SOURCE_PDF = ROOT / "download" / "中保协_商业健康保险药品保障推荐清单（第一版）_2026.pdf"
VERSION = "中保协-药品保障推荐清单-第一版-2026"

APPROVAL_RE = re.compile(r"国药准字\s*[A-Z]{1,2}\d{6,12}")
SEQ_RE = re.compile(r"^(\d{1,2})$")
# trailing 说明 block after the table must not leak into the last drug
FOOTNOTE_RE = re.compile(r"说明|本清单适用于|准新增规格|核准的药品说明书")


def _clean(text):
    return re.sub(r"\s+", "", text or "")


def _is_header_row(row):
    return bool(row) and _clean(row[0]) == "序号" and "通用名" in _clean(row[1] if len(row) > 1 else "")


def parse_drug_pdf(path=SOURCE_PDF):
    """Return list of drug dicts: no, generic_name, trade_name, indications, approval_numbers."""
    if not Path(path).is_file():
        raise FileNotFoundError(f"特药清单PDF不存在：{path}")
    drugs = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            table = page.extract_table()
            if not table:
                continue
            for row in table:
                if not row or len(row) < 4 or _is_header_row(row):
                    continue
                cells = [(_clean(c) if c else "") for c in row[:5]]
                if not SEQ_RE.match(cells[0]):
                    continue
                if FOOTNOTE_RE.search(cells[0] + cells[1]):
                    break  # trailing notes block reached
                generic, trade = cells[1], cells[2]
                indications = APPROVAL_RE.sub("", cells[3]).strip(" 、，,、")
                approvals = APPROVAL_RE.findall(cells[3] + " " + (cells[4] if len(row) > 4 else ""))
                drugs.append({
                    "no": int(cells[0]), "generic_name": generic,
                    "trade_name": trade, "indications": indications,
                    "approval_numbers": approvals,
                })
    # normalize: join wrapped generic names that lost their line breaks
    for drug in drugs:
        drug["generic_name"] = drug["generic_name"].strip()
        drug["trade_name"] = drug["trade_name"].strip()
        drug["indications"] = drug["indications"].strip(" 、，,、")
    return drugs


CSV_COLUMNS = ["no", "generic_name", "trade_name", "indications", "approval_numbers"]


def export_drugs_csv(drugs, path):
    """Write parsed drugs to CSV; returns the path written."""
    import csv
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh)
        writer.writerow(CSV_COLUMNS)
        for drug in drugs:
            writer.writerow([
                drug["no"], drug["generic_name"], drug["trade_name"],
                drug["indications"], "、".join(drug["approval_numbers"]),
            ])
    return path


def seed_drug_knowledge(knowledge, source_pdf=SOURCE_PDF):
    """Insert parsed drugs as medical knowledge entries; returns count inserted.

    Idempotent: skips when entries from this catalog version already exist.
    """
    if knowledge.list("medical", query=VERSION):
        return 0
    drugs = parse_drug_pdf(source_pdf)
    inserted = 0
    for drug in drugs:
        content = (f"通用名：{drug['generic_name']}\n商品名：{drug['trade_name'] or '（未标注）'}\n"
                   f"适应症：{drug['indications'] or '（见原文）'}\n"
                   f"批准文号：{'、'.join(drug['approval_numbers']) or '（见原文）'}\n"
                   f"来源：{VERSION}；仅限合成演示与内部知识验证，不构成用药建议。")
        knowledge.add("medical", f"特药 · {drug['generic_name']}",
                      content, ["特药", drug["generic_name"][:12], VERSION],
                      "中保协清单解析", _timestamp())
        inserted += 1
    return inserted


def _timestamp():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()


def content_hash(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
