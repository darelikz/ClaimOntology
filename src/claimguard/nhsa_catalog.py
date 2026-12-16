"""Parse the NHSA 国家基本医疗保险药品目录 (2026) into medical knowledge.

Sources (official, per 医保发〔2026〕29号, effective 2027-01-01):
- download/国家基本医疗保险生育保险和工伤保险药品目录（2026年）.pdf
  西药部分 / 中成药部分 (numbered rows: 甲乙类|编号|药品名称|剂型|备注)
  中药饮片部分 (序号|饮片名称|备注, double-column layout)
- download/商业健康保险创新药品目录（2026年）.pdf (28 drugs, 商保衔接)

Per download/数据来源与使用说明.md: the parsed CSV and knowledge entries live
in the repo; the raw government PDFs stay local only.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pdfplumber

ROOT = Path(__file__).resolve().parents[2]
CATALOG_PDF = ROOT / "download" / "国家基本医疗保险生育保险和工伤保险药品目录（2026年）.pdf"
COMMERCIAL_PDF = ROOT / "download" / "商业健康保险创新药品目录（2026年）.pdf"
VERSION = "国家医保药品目录-2026-版"

CLASS_RE = re.compile(r"^[甲乙]$")
NO_RE = re.compile(r"^★?\(?(\d+)\)?$")
HERBAL_RE = re.compile(r"(\d{1,3})\s*([^\s\d]+)\s*(□?)")


def _section_pages(pages):
    """Locate the 西药/中成药/中药饮片 body page ranges."""
    marks = {}
    for idx, page in enumerate(pages):
        text = page.extract_text() or ""
        for name in ("西药部分", "中成药部分", "中药饮片部分"):
            if re.search(rf"^{name}\s*$", text, re.M) and name not in marks:
                marks[name] = idx
    return marks


def _parse_drug_rows(pages, start, end):
    """Parse numbered drug rows (甲乙类|编号|名称|剂型|备注)."""
    drugs = []
    for page in pages[start:end]:
        for row in (page.extract_table() or []):
            cells = [(c or "").strip() for c in row]
            # locate the 甲乙 class cell first; drug rows follow it
            try:
                cls_idx = next(i for i, c in enumerate(cells) if CLASS_RE.match(c))
            except StopIteration:
                continue
            rest = cells[cls_idx + 1:]
            if len(rest) < 3:
                continue
            no_txt, name = rest[0], rest[1]
            no_match = NO_RE.match(no_txt)
            if not no_match or not name:
                continue
            form = rest[2] if len(rest) > 2 else ""
            note = rest[3] if len(rest) > 3 else ""
            drugs.append({
                "class": cells[cls_idx], "no": int(no_match.group(1)),
                "starred": "★" in no_txt,
                "name": re.sub(r"\s+", "", name), "form": form,
                "note": re.sub(r"\s+", "", note),
            })
    return drugs


def _parse_herbal_rows(pages, start):
    """Parse 中药饮片 double-column rows (序号|饮片名称|备注 ×2)."""
    herbs = []
    for page in pages[start:]:
        text = page.extract_text() or ""
        if "（二）" in text and "不予支付" in text and herbs:
            break  # second subsection reached
        for line in text.splitlines():
            for no, name, mark in HERBAL_RE.findall(line):
                herbs.append({"no": int(no), "name": name, "note": mark})
    return herbs


def parse_commercial_catalog(path=COMMERCIAL_PDF):
    """Parse the 商保创新药目录 (28 drugs) into rows (table based).

    The header row only appears on the first table page; later pages reuse
    the remembered column indexes.
    """
    path = Path(path)
    if not path.is_file():
        return []
    drugs = []
    columns = None
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            table = page.extract_table() or []
            if not table:
                continue
            header = [(c or "").strip() for c in table[0]]
            if "编号" in header and "药品名称" in header:
                columns = {name: i for i, name in enumerate(header)}
            if columns is None:
                continue
            for row in table[1:] if "编号" in header else table:
                cells = [(c or "").strip() for c in row]
                no_idx, name_idx = columns["编号"], columns["药品名称"]
                if len(cells) <= max(no_idx, name_idx):
                    continue
                if not cells[no_idx].isdigit():
                    continue  # class/code rows
                drugs.append({
                    "no": cells[no_idx],
                    "name": re.sub(r"\s+", "", cells[name_idx]),
                    "trade_name": cells[columns["商品名"]] if "商品名" in columns else "",
                    "indication": re.sub(r"\s+", "", cells[columns["适应症"]]) if "适应症" in columns else "",
                    "holder": re.sub(r"\s+", "", cells[columns["上市许可持有人"]]) if "上市许可持有人" in columns else "",
                    "validity": re.sub(r"\s+", "", cells[columns["有效期"]]) if "有效期" in columns else "",
                })
    return drugs


def parse_nhsa_catalog(path=CATALOG_PDF):
    """Return {'western': [...], 'tcm_patent': [...], 'herbal': [...]}."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"医保目录PDF不存在：{path}")
    with pdfplumber.open(path) as pdf:
        marks = _section_pages(pdf.pages)
        western = _parse_drug_rows(pdf.pages, marks.get("西药部分", 0) + 1, marks.get("中成药部分", len(pdf.pages)))
        tcm_patent = _parse_drug_rows(pdf.pages, marks.get("中成药部分", 0) + 1, marks.get("中药饮片部分", len(pdf.pages)))
        herbal = _parse_herbal_rows(pdf.pages, marks.get("中药饮片部分", 0) + 1)
    return {"western": western, "tcm_patent": tcm_patent, "herbal": herbal}


CSV_COLUMNS = ["class", "no", "starred", "name", "form", "note", "section"]


def export_catalog_csv(catalog, path):
    """Write western + patent-TCM rows to CSV; returns rows written."""
    import csv
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh)
        writer.writerow(CSV_COLUMNS)
        for section in ("western", "tcm_patent"):
            for drug in catalog[section]:
                writer.writerow([drug["class"], drug["no"], int(drug["starred"]),
                                 drug["name"], re.sub(r"\s+", "", drug["form"]),
                                 drug["note"], section])
                count += 1
    return path


def seed_catalog_knowledge(knowledge, catalog=None):
    """Insert catalog drugs as medical knowledge entries; returns count.

    Idempotent per version. Western + patent TCM only (herbal list exported
    separately to keep the knowledge base queryable).
    """
    if knowledge.list("medical", query=VERSION):
        return 0
    catalog = catalog or parse_nhsa_catalog()
    inserted = 0
    for section, label in (("western", "西药"), ("tcm_patent", "中成药")):
        for drug in catalog[section]:
            note = drug["note"] or "（无限定支付范围）"
            content = (f"目录：{VERSION}（{label}部分）\n"
                       f"类别：{'甲类' if drug['class'] == '甲' else '乙类'}"
                       f"{'（限定支付）' if drug['starred'] else ''}\n"
                       f"编号：{drug['no']}\n药品名称：{drug['name']}\n剂型：{drug['form'] or '（见原文）'}\n"
                       f"备注（限定支付范围）：{note}\n"
                       f"来源：国家医保局 医保发〔2026〕29号；仅限合成演示与内部知识验证，不构成用药建议。")
            tags = ["医保目录", drug["class"], VERSION]
            if drug["note"]:
                tags.append("限定支付")
            knowledge.add("medical", f"医保目录 · {label} {drug['class']}类 {drug['no']} {drug['name']}",
                          content, tags, "医保目录解析", _timestamp())
            inserted += 1
    return inserted


def seed_commercial_knowledge(knowledge, path=COMMERCIAL_PDF):
    """Insert 商保创新药目录 drugs; returns count inserted. Idempotent."""
    if knowledge.list("medical", query="商保创新药"):
        return 0
    drugs = parse_commercial_catalog(path)
    inserted = 0
    for drug in drugs:
        content = (f"目录：商保创新药目录（2026年）\n序号：{drug['no']}\n"
                   f"药品名称：{drug['name']}\n商品名：{drug['trade_name'] or '（未标注）'}\n"
                   f"适应症：{drug['indication'] or '（见原文）'}\n"
                   f"上市许可持有人：{drug['holder'] or '（见原文）'}\n"
                   f"有效期：{drug['validity'] or '（见原文）'}\n"
                   f"来源：国家医保局；商保创新药目录内药品医保基金不予支付，"
                   f"供商业健康保险参考；仅限合成演示与内部知识验证。")
        knowledge.add("medical", f"商保创新药 · {drug['no']} {drug['name']}",
                      content, ["商保创新药", VERSION, "商保衔接"], "医保目录解析", _timestamp())
        inserted += 1
    return inserted


def _timestamp():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()


def content_hash(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
