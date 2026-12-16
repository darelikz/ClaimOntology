#!/usr/bin/env python3
"""生成分类总览 Excel；全量产品、附件和候选均含来源及复核状态。"""
import csv
import json
import pathlib
import sys
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

PRODUCT_HEADERS = {
    "termsno": "产品UUID", "company_list": "列表公司名", "company_detail": "详情公司名",
    "company_type_inferred": "公司类型（名称推断）", "product_name_list": "列表产品名",
    "product_name_detail": "详情产品名", "category_raw": "官网原始类别", "product_group": "产品大类",
    "medical_benefit_type": "医疗给付方式", "disease_subtype": "疾病险子类",
    "medical_scope_tags_inferred": "医疗范围（名称推断）", "main_or_rider_inferred": "主附险（名称推断）",
    "coverage_type": "承保方式", "duration_type": "保险期间分类", "rate_adjustable": "费率可调",
    "tax_advantaged": "个人税优健康险", "special_population": "特殊人群", "design_type": "设计类型",
    "payment_mode": "交费方式", "sale_status": "销售状态", "sale_date": "销售日期",
    "stop_date": "停止／停用日期", "terms_code": "条款编码", "product_year": "年份",
    "customer_service": "客服电话", "terms_url": "条款PDF URL", "basic_url": "基本信息URL",
    "detail_url": "详情URL", "project_priority": "项目优先级", "classification_basis": "分类依据",
    "review_status": "复核状态", "review_flags": "复核标记", "data_source": "数据来源",
}
ATTACHMENT_HEADERS = {
    "termsno": "产品UUID", "company": "公司", "product": "产品", "document_type": "文档类型",
    "document_type_zh": "文档类型中文", "url": "附件URL", "source_page": "来源页面",
    "downloaded": "是否已下载", "local_path": "本地路径", "bytes": "字节数", "sha256": "SHA256",
    "processing_status": "处理状态", "usage_scope": "使用范围",
}
CANDIDATE_HEADERS = {
    "termsno": "产品UUID", "company": "公司", "product": "产品", "candidate_split": "候选分区",
    "year_band": "年份分层", "duration_type": "期间分类", "sale_status": "销售状态",
    "medical_scope_tags_inferred": "医疗范围（名称推断）", "terms_url": "条款PDF URL",
    "selection_basis": "选择依据", "gold_standard_status": "金标准状态",
}
REVIEW_HEADERS = {
    "termsno": "产品UUID", "company": "公司", "product": "产品", "project_priority": "项目优先级",
    "review_reason": "复核原因", "review_status": "复核状态", "terms_url": "条款PDF URL",
}


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        return reader.fieldnames, list(reader)


def safe(value):
    if value is None:
        return ""
    text = ILLEGAL_CHARACTERS_RE.sub("", str(value))
    return "'" + text if text.startswith("=") else text


def styled(cell, header=False, title=False):
    cell.font = Font(name="Arial", size=10 if not title else 16, bold=header or title, color="FFFFFF" if header else "17365D")
    if header:
        cell.fill = PatternFill("solid", fgColor="1F4E78")
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    return cell


def add_data_sheet(wb, title, columns, headers, rows, widths=None):
    sheet = wb.create_sheet(title)
    sheet.freeze_panes = "A2"
    header_cells = []
    for column in columns:
        cell = WriteOnlyCell(sheet, value=headers.get(column, column))
        styled(cell, header=True)
        if column in {"medical_scope_tags_inferred", "main_or_rider_inferred", "company_type_inferred"}:
            cell.comment = Comment("该标签由产品或公司名称推断，必须结合条款人工确认。", "ClaimGuard")
        header_cells.append(cell)
    sheet.append(header_cells)
    for row in rows:
        sheet.append([safe(row.get(column, "")) for column in columns])
    last_row = len(rows) + 1
    sheet.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{last_row}"
    for index, column in enumerate(columns, 1):
        if widths and column in widths:
            width = widths[column]
        elif "url" in column or column in {"product_name_list", "product_name_detail", "product", "review_reason"}:
            width = 42
        elif "company" in column:
            width = 30
        elif column in {"category_raw", "classification_basis", "review_flags"}:
            width = 38
        else:
            width = min(max(len(headers.get(column, column)) + 4, 14), 26)
        sheet.column_dimensions[get_column_letter(index)].width = width
    return sheet


def main(catalog_dir):
    catalog = pathlib.Path(catalog_dir)
    product_columns, products = read_csv(catalog / "product_master.csv")
    attachment_columns, attachments = read_csv(catalog / "attachment_master.csv")
    priority_columns, priority = read_csv(catalog / "priority_medical_products.csv")
    candidate_columns, candidates = read_csv(catalog / "parsing_candidates.csv")
    review_columns, review = read_csv(catalog / "manual_review_queue.csv")
    summary = json.loads((catalog / "classification_summary.json").read_text(encoding="utf-8"))

    wb = Workbook(write_only=True)
    wb._fonts[0] = Font(name="Arial", size=10)
    info = wb.create_sheet("分类说明")
    info.column_dimensions["A"].width = 24
    info.column_dimensions["B"].width = 110
    title = WriteOnlyCell(info, value="ClaimGuard 健康险数据分类总览")
    styled(title, title=True)
    info.append([title])
    notes = [
        ("数据范围", "中保协健康险全量本地快照：23,146个产品、37,560条附件索引、101家公司。"),
        ("重要限制", "所有记录均为机器分类、尚未条款级人工复核；P0与解析候选不等于金标准。"),
        ("来源事实", "产品大类、医疗给付方式、疾病险子类主要来自官网产品类别字段。"),
        ("名称推断", "医疗范围、主附险、公司类型为名称推断，需结合条款确认。"),
        ("P0核心候选", "个人、费用补偿型、名称未显示附加险、名称含住院或百万医疗；共626条，仍需条款复核。"),
        ("P1其他候选", "其他个人、名称未显示附加险的费用补偿型医疗险，共2,727条。"),
        ("P2医疗险", "团体或名称推断为附加险的费用补偿型医疗险。"),
        ("P3非主线", "疾病、护理、失能、医疗意外及定额给付型医疗险等，不进入首期费用报销主线。"),
        ("解析候选", "开发24份、验证24份；按公司、期间、销售状态和年份确定性分层，两组公司不重叠。"),
        ("人工复核", "队列731条，包含P0候选、源站字段差异、未知类别及解析候选；其他名称推断标记保留在产品主表。"),
        ("原始数据", "download/iachina_health/products_full.jsonl 与 attachment_index.jsonl。"),
        ("机器处理", "product_master.csv、attachment_master.csv、classified_products.jsonl、catalog.sqlite。"),
        ("许可", "中保协原始数据仅本地研究，不公开再分发。分类结果发布前也应确认衍生数据许可。"),
        ("日期", "分类基于2026-12-09本地快照；销售状态和产品版本会变化。"),
    ]
    for key, value in notes:
        key_cell = WriteOnlyCell(info, value=key)
        key_cell.font = Font(name="Arial", size=10, bold=True, color="17365D")
        value_cell = WriteOnlyCell(info, value=value)
        value_cell.font = Font(name="Arial", size=10)
        value_cell.alignment = Alignment(wrap_text=True, vertical="top")
        info.append([key_cell, value_cell])

    add_data_sheet(wb, "产品主表", product_columns, PRODUCT_HEADERS, products)
    add_data_sheet(wb, "附件主表", attachment_columns, ATTACHMENT_HEADERS, attachments)
    p0 = [r for r in priority if r["project_priority"] == "P0_core_candidate"]
    add_data_sheet(wb, "P0核心候选", priority_columns, PRODUCT_HEADERS, p0)
    add_data_sheet(wb, "解析候选", candidate_columns, CANDIDATE_HEADERS, candidates)
    add_data_sheet(wb, "人工复核", review_columns, REVIEW_HEADERS, review)

    stats = wb.create_sheet("分类统计", 1)
    stats.column_dimensions["A"].width = 42
    stats.column_dimensions["B"].width = 18
    stats.column_dimensions["C"].width = 22
    header_cells = [styled(WriteOnlyCell(stats, value=value), header=True) for value in ["指标", "数量", "占比／说明"]]
    stats.append(header_cells)
    stats_row = 1

    def append_stat(label, count="", note="", percent=False, bold=False):
        nonlocal stats_row
        target_row = stats_row + 1
        cells = [WriteOnlyCell(stats, value=label), WriteOnlyCell(stats, value=count), WriteOnlyCell(stats, value=note)]
        for cell in cells:
            cell.font = Font(name="Arial", size=10, bold=bold, color="17365D" if bold else "000000")
        cells[1].number_format = "#,##0"
        if percent:
            cells[2].number_format = "0.0%"
        stats.append(cells)
        stats_row = target_row

    p_end = len(products) + 1
    a_end = len(attachments) + 1
    group_col = get_column_letter(product_columns.index("product_group") + 1)
    benefit_col = get_column_letter(product_columns.index("medical_benefit_type") + 1)
    priority_col = get_column_letter(product_columns.index("project_priority") + 1)
    type_col = get_column_letter(attachment_columns.index("document_type") + 1)
    append_stat("产品总数", f"=COUNTA('产品主表'!A2:A{p_end})", "应等于23,146")
    append_stat("附件总数", f"=COUNTA('附件主表'!A2:A{a_end})", "应等于37,560")
    append_stat("")
    sections = [
        ("产品大类", group_col, p_end, "产品主表", 2,
         [("medical", "医疗保险"), ("disease", "疾病保险"), ("nursing", "护理保险"), ("disability_income", "失能收入损失保险"), ("medical_accident", "医疗意外保险"), ("tax_advantaged_unspecified", "税优类型待确认"), ("unknown", "未知")]),
        ("医疗给付方式", benefit_col, p_end, "产品主表", 2,
         [("expense_reimbursement", "费用补偿型"), ("fixed_benefit_medical", "定额给付型"), ("unspecified_medical_benefit", "给付方式待确认")]),
        ("项目优先级", priority_col, p_end, "产品主表", 2,
         [("P0_core_candidate", "P0核心候选"), ("P1_other_personal_medical_candidate", "P1其他个人医疗候选"), ("P2_group_or_rider_medical", "P2团体或附加医疗"), ("P3_outside_initial_expense_medical_scope", "P3非首期主线")]),
        ("附件类型", type_col, a_end, "附件主表", 3,
         [("TERMS", "保险条款"), ("RATE", "费率表"), ("VALUE", "现金价值表"), ("EXPLAIN", "产品说明书")]),
    ]
    for section, column, end, sheet_name, total_row, items in sections:
        append_stat(section, bold=True)
        for code, label in items:
            count_formula = f'=COUNTIF(\'{sheet_name}\'!${column}$2:${column}${end},"{code}")'
            share_formula = f"=B{stats_row + 1}/$B${total_row}"
            append_stat(label, count_formula, share_formula, percent=True)
        append_stat("")
    stats.freeze_panes = "A2"

    output = catalog / "ClaimGuard_健康险分类总览.xlsx"
    wb.save(output)
    print(output)
    print(json.dumps({"products": len(products), "attachments": len(attachments), "P0": len(p0), "candidates": len(candidates), "review": len(review), "summary_source_products": summary["products"]}, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1])
