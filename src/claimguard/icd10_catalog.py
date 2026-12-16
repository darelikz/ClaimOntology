"""Parse the ICD-10 国家临床版2.0 (disease classification codes) into medical knowledge.

Source: download/疾病分类与代码国家临床版2.0.xls — official attachment republished
by 福建省卫健委 (original from 国家卫健委), sheet "2.0" with 37k+ rows:
主要编码 | 附加编码 | 疾病名称.

Codes follow the clinical-version format (e.g. A00.000, F70.100x001) whose
letter+digit prefix defines the disease hierarchy used for 既往症回溯.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

import xlrd

ROOT = Path(__file__).resolve().parents[2]
SOURCE_XLS = ROOT / "download" / "疾病分类与代码国家临床版2.0.xls"
VERSION = "ICD-10-国家临床版2.0"

CODE_RE = re.compile(r"^[A-Z]\d{2}(\.\d{3}(x\d{3})?)?$")
# Raw xls cells carry dual-classification markers († = 中毒外因, * = 根本原因)
# and use 'x' placeholders for unspecified subcategories (A33.x00, R05.x00x001).
RAW_RE = re.compile(r"^([A-Z]\d{2}\.(?:[xX]\d{2}|\d{1,3})(?:[xX]\d{3})?)([†*]?)$")
# Short-form inputs from synthetic cases / WHO-style sources: J18.9, E11.9
SHORT_RE = re.compile(r"^[A-Z]\d{2}(\.(?:[xX]\d{2}|\d{1,3})(?:[xX]\d{3})?)?$")
MARKER_RE = re.compile(r"[†*]")


def _level_of(code):
    """Hierarchy depth: 'A' → 1 (chapter), 'A00' → 2 (category), 'A00.000' → 3.

    The clinical-version xls stores full codes (A00.000), so rows are level 3;
    chapter/category levels are derived via parent_of for hierarchy queries.
    """
    return 1 if "." not in code else 3


def parse_icd10(path=SOURCE_XLS, sheet="2.0"):
    """Return list of {code, alias, name, level, marker} rows.

    Accepts the clinical-version formats the xls actually stores:
    - A00.000 (exact subcategory)
    - A33.x00 / R05.x00x001 ('x' = 类别未特指)
    - A01.001† / K77.0* (†/* = dual-classification markers)
    The marker is stripped from the code and kept in 'marker' so the
    中毒外因/根本原因 classification is not lost.
    """
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"ICD-10 xls不存在：{path}")
    book = xlrd.open_workbook(str(path))
    if sheet not in book.sheet_names():
        raise ValueError(f"找不到工作表：{sheet}")
    sheet_obj = book.sheet_by_name(sheet)
    codes = []
    for row in range(1, sheet_obj.nrows):
        raw = str(sheet_obj.cell_value(row, 0)).strip()
        alias = str(sheet_obj.cell_value(row, 1)).strip()
        name = str(sheet_obj.cell_value(row, 2)).strip()
        if not raw or not name:
            continue
        match = RAW_RE.match(raw)
        if not match:
            continue
        code, marker = match.group(1), match.group(2)
        codes.append({"code": code, "alias": alias, "name": name,
                      "level": _level_of(code), "marker": marker})
    return codes


def canonical_icd10(code):
    """Normalize a diagnosis code to the clinical-version form.

    Synthetic cases (and WHO-style inputs) use short forms like 'J18.9' or
    'E11.9'; the clinical-version table stores 'J18.900'/'E11.900'. The
    last '.ddd' digit group is the 亚目 specifier, so 'J18.9' maps to
    'J18.900' — a prefix extension, never a lookup miss. Returns None when
    the input cannot be normalized.
    """
    code = (code or "").strip()
    if not code:
        return None
    # uppercase only the chapter letter; the table stores 'x' lowercase
    code = code[0].upper() + code[1:]
    if not SHORT_RE.match(code):
        return None
    parts = code.split(".")
    if len(parts) == 2 and len(parts[1]) == 1:
        return parts[0] + "." + parts[1] + "00"
    return code


def parent_of(code):
    """Parent code for hierarchy traversal (A00.000 → A00 → A)."""
    parts = code.split(".")
    if len(parts) == 3:
        return parts[0] + "." + parts[1]
    if len(parts) == 2:
        return parts[0]
    if len(code) == 1:
        return None
    return code[:-2]  # category 'A00' → chapter 'A'


def shared_disease_category(code_a, code_b):
    """Nearest shared ICD category, or None when diseases are unrelated.

    Both inputs are canonicalized first, so WHO short forms (E11.9) and
    clinical codes (E11.900) compare structurally. Chapter-level matches
    (a single letter such as J) are deliberately ignored: sharing an entire
    organ-system chapter is too broad for 既往症复核.
    """
    a, b = canonical_icd10(code_a), canonical_icd10(code_b)
    if not a or not b:
        return None

    def categories(code):
        result = {code}
        current = code
        while True:
            current = parent_of(current)
            if not current or len(current) == 1:
                break
            result.add(current)
        return result

    common = categories(a) & categories(b)
    return max(common, key=len) if common else None


CSV_COLUMNS = ["code", "alias", "name", "level", "parent", "marker"]


def export_icd10_csv(codes, path):
    """Write ICD-10 rows to CSV; returns the path written."""
    import csv
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh)
        writer.writerow(CSV_COLUMNS)
        for code in codes:
            writer.writerow([code["code"], code["alias"], code["name"],
                             code["level"], parent_of(code["code"]) or "",
                             code.get("marker", "")])
    return path


def seed_icd10_knowledge(knowledge, codes=None):
    """Insert ICD-10 codes as medical knowledge entries; returns count.

    Idempotent per version. The 33k clinical codes are seeded fully so the
    knowledge base can answer exact-diagnosis lookups; hierarchy traversal
    uses parent_of on the CSV/code table.
    """
    if knowledge.list("medical", query=VERSION):
        return 0
    codes = codes or parse_icd10()
    items = []
    for code in codes:
        dual = code.get("marker") or ""
        content = (f"编码表：{VERSION}\n"
                   f"疾病分类代码：{code['code']}\n疾病名称：{code['name']}\n"
                   f"层级：第{code['level']}级（字母章/三位数类目）\n"
                   f"父级：{parent_of(code['code']) or '（顶层）'}\n"
                   f"双分类标注：{dual or '无'}（†=中毒外因，*=根本原因）\n"
                   f"来源：国家卫健委国家临床版2.0；仅限合成演示与内部知识验证。")
        items.append((f"ICD-10 {code['code']} {code['name'][:20]}",
                      content, ["ICD-10", code["code"][:3], VERSION]))
    knowledge.add_many("medical", items, "ICD-10解析", _timestamp())
    return len(items)


def _timestamp():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()


def content_hash(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
