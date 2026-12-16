#!/usr/bin/env python3
"""ClaimGuard 产品库可复现分类：保留源字段，区分来源事实与名称推断。"""
import collections
import csv
import hashlib
import json
import pathlib
import re
import sqlite3
import sys


PRODUCT_COLUMNS = [
    "termsno", "company_list", "company_detail", "company_type_inferred",
    "product_name_list", "product_name_detail", "category_raw", "product_group",
    "medical_benefit_type", "disease_subtype", "medical_scope_tags_inferred",
    "main_or_rider_inferred", "coverage_type", "duration_type", "rate_adjustable",
    "tax_advantaged", "special_population", "design_type", "payment_mode",
    "sale_status", "sale_date", "stop_date", "terms_code", "product_year",
    "customer_service", "terms_url", "basic_url", "detail_url", "project_priority",
    "classification_basis", "review_status", "review_flags", "data_source",
]
ATTACHMENT_COLUMNS = [
    "termsno", "company", "product", "document_type", "document_type_zh", "url",
    "source_page", "downloaded", "local_path", "bytes", "sha256", "processing_status",
    "usage_scope",
]
DOC_ZH = {"TERMS": "保险条款", "RATE": "费率表", "VALUE": "现金价值表", "EXPLAIN": "产品说明书"}


def read_jsonl(path):
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def write_csv(path, rows, columns):
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def write_jsonl(path, rows):
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def norm(value):
    return re.sub(r"\s+", " ", value or "").strip()


def product_year(fields, product):
    match = re.search(r"(?<!\d)((?:19|20)\d{2})(?!\d)", fields.get("产品条款文字编码", ""))
    if match:
        return match.group(1)
    match = re.search(r"((?:19|20)\d{2})", product.get("saledate", ""))
    return match.group(1) if match else ""


def year_band(year):
    if not year:
        return "unknown"
    value = int(year)
    if value <= 2019:
        return "2019及以前"
    if value <= 2022:
        return "2020-2022"
    return "2023及以后"


def company_type(name):
    if "健康保险" in name:
        return "health_insurer_name_inferred"
    if "养老保险" in name:
        return "pension_insurer_name_inferred"
    if "人寿保险" in name or "人寿保险" in name:
        return "life_insurer_name_inferred"
    if "财产保险" in name:
        return "property_insurer_name_inferred"
    return "other_or_unconfirmed"


def classify_group(category):
    if "失能收入损失保险" in category:
        return "disability_income", "source_category"
    if "医疗意外保险" in category:
        return "medical_accident", "source_category"
    if "护理保险" in category:
        return "nursing", "source_category"
    if "疾病保险" in category or "重大疾病保险" in category or "其它疾病保险" in category:
        return "disease", "source_category"
    if "医疗保险" in category or "费用补偿型医疗保险" in category:
        return "medical", "source_category"
    if category == "个人税收优惠型健康保险" or category.endswith("-个人税收优惠型健康保险"):
        return "tax_advantaged_unspecified", "source_category_needs_review"
    return "unknown", "needs_manual_review"


def medical_scopes(name):
    patterns = [
        ("inpatient", r"住院|病房|床位"),
        ("million_medical", r"百万"),
        ("outpatient", r"门诊|门急诊|急诊"),
        ("special_drug_or_device", r"药品|药械|特药|用药|靶向药"),
        ("high_end_or_global", r"高端|全球|国际医疗|海外医疗|境外医疗"),
        ("allowance", r"津贴"),
        ("dental", r"牙科|齿科|口腔"),
        ("maternity", r"生育|母婴|孕|分娩"),
        ("accident_related", r"意外|救援"),
        ("proton_heavy_ion", r"质子|重离子"),
    ]
    tags = [tag for tag, pattern in patterns if re.search(pattern, name)]
    return tags or ["unspecified_from_name"]


def classify_product(product, terms_by_id):
    fields = product["fields"]
    category = norm(fields.get("产品类别"))
    name = norm(fields.get("产品名称"))
    group, group_basis = classify_group(category)
    benefit = ""
    disease = ""
    if "费用补偿型" in category:
        benefit = "expense_reimbursement"
    elif "定额给付型" in category:
        benefit = "fixed_benefit_medical"
    elif group == "medical":
        benefit = "unspecified_medical_benefit"
    if "重大疾病" in category:
        disease = "critical_illness"
    elif "防癌" in category:
        disease = "cancer_disease"
    elif group == "disease":
        disease = "other_disease"

    rider = "rider_name_inferred" if "附加" in name else "not_marked_rider_in_name"
    scopes = medical_scopes(name) if group == "medical" else []
    duration_raw = norm(fields.get("保险期间类型"))
    duration = "short_one_year_or_less" if "短期" in duration_raw else "long_or_contains_guaranteed_renewal" if "长期" in duration_raw else "unknown"
    year = product_year(fields, product)
    source_name_difference = norm(fields.get("公司名称")) != norm(product.get("inscomname")) or norm(fields.get("产品名称")) != norm(product.get("prodname"))
    exact_name_difference = (fields.get("公司名称") or "").strip() != (product.get("inscomname") or "").strip() or (fields.get("产品名称") or "").strip() != (product.get("prodname") or "").strip()
    flags = []
    if exact_name_difference:
        flags.append("source_list_detail_name_difference")
    if group == "unknown" or group == "tax_advantaged_unspecified":
        flags.append("product_group_needs_manual_review")
    if not category.startswith("健康保险"):
        flags.append("nonstandard_or_legacy_category")
    if group == "medical" and scopes == ["unspecified_from_name"]:
        flags.append("medical_scope_not_determinable_from_name")
    if rider == "rider_name_inferred":
        flags.append("rider_status_requires_clause_confirmation")
    if duration == "unknown":
        flags.append("duration_needs_review")

    if group == "medical" and benefit == "expense_reimbursement":
        if fields.get("承保方式") == "个人" and rider != "rider_name_inferred":
            priority = "P0_core_candidate" if {"inpatient", "million_medical"} & set(scopes) else "P1_other_personal_medical_candidate"
        else:
            priority = "P2_group_or_rider_medical"
    else:
        priority = "P3_outside_initial_expense_medical_scope"
    terms = terms_by_id.get(product["termsno"], {})
    return {
        "termsno": product["termsno"],
        "company_list": product.get("inscomname", ""),
        "company_detail": fields.get("公司名称", ""),
        "company_type_inferred": company_type(norm(fields.get("公司名称"))),
        "product_name_list": product.get("prodname", ""),
        "product_name_detail": fields.get("产品名称", ""),
        "category_raw": category,
        "product_group": group,
        "medical_benefit_type": benefit,
        "disease_subtype": disease,
        "medical_scope_tags_inferred": "|".join(scopes),
        "main_or_rider_inferred": rider,
        "coverage_type": fields.get("承保方式", ""),
        "duration_type": duration,
        "rate_adjustable": str("费率可调" in category or "费率可调" in name).lower(),
        "tax_advantaged": str("个人税收优惠型健康保险" in category).lower(),
        "special_population": fields.get("产品特殊属性", ""),
        "design_type": fields.get("设计类型", ""),
        "payment_mode": fields.get("产品交费方式", ""),
        "sale_status": product.get("salestatus") or fields.get("产品销售状态", ""),
        "sale_date": product.get("saledate", ""),
        "stop_date": fields.get("停止销售日期") or fields.get("停用日期", ""),
        "terms_code": fields.get("产品条款文字编码", ""),
        "product_year": year,
        "customer_service": fields.get("客户服务电话", ""),
        "terms_url": terms.get("url", ""),
        "basic_url": product.get("basicUrl", ""),
        "detail_url": product.get("detailUrl", ""),
        "project_priority": priority,
        "classification_basis": f"product_group={group_basis};scope_and_rider=name_inferred",
        "review_status": "unreviewed",
        "review_flags": "|".join(flags),
        "data_source": "iachina_health_local_snapshot_2026-12-09",
        "_year_band": year_band(year),
        "_source_name_difference": source_name_difference,
    }


def select_candidates(products, per_split=24):
    eligible = [p for p in products if p["project_priority"] == "P0_core_candidate" and p["terms_url"]]
    selected = []
    selected_ids = set()
    development_companies = set()
    for split in ("parsing_development_candidate", "parsing_validation_candidate"):
        split_companies = set()
        split_strata = set()
        split_years = set()
        for _ in range(min(per_split, len(eligible) - len(selected))):
            best = None
            best_score = None
            for product in eligible:
                if product["termsno"] in selected_ids:
                    continue
                company = product["company_detail"]
                stratum = f"{product['duration_type']}|{product['sale_status']}|{product['medical_scope_tags_inferred']}"
                score = 0
                if company not in split_companies:
                    score += 1000
                if stratum not in split_strata:
                    score += 100
                if product["_year_band"] not in split_years:
                    score += 30
                if split == "parsing_validation_candidate" and company not in development_companies:
                    score += 10000
                score += int(hashlib.sha256(product["termsno"].encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
                if best_score is None or score > best_score:
                    best, best_score = product, score
            if best is None:
                break
            selected_ids.add(best["termsno"])
            split_companies.add(best["company_detail"])
            split_strata.add(f"{best['duration_type']}|{best['sale_status']}|{best['medical_scope_tags_inferred']}")
            split_years.add(best["_year_band"])
            selected.append({
                "termsno": best["termsno"], "company": best["company_detail"],
                "product": best["product_name_detail"], "candidate_split": split,
                "year_band": best["_year_band"], "duration_type": best["duration_type"],
                "sale_status": best["sale_status"], "medical_scope_tags_inferred": best["medical_scope_tags_inferred"],
                "terms_url": best["terms_url"], "selection_basis": "deterministic_company_duration_status_year_stratification",
                "gold_standard_status": "not_manually_reviewed",
            })
        if split == "parsing_development_candidate":
            development_companies = split_companies.copy()
    return selected


def main(source_dir, output_dir):
    source = pathlib.Path(source_dir)
    out = pathlib.Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    raw_products = read_jsonl(source / "products_full.jsonl")
    raw_attachments = read_jsonl(source / "attachment_index.jsonl")
    terms_by_id = {a["termsno"]: a for a in raw_attachments if a["kind"] == "TERMS"}
    products = [classify_product(p, terms_by_id) for p in raw_products]
    assert len(products) == len({p["termsno"] for p in products}) == len(raw_products)
    assert all(p["terms_url"] for p in products)

    candidates = select_candidates(products)
    candidate_by_id = {r["termsno"]: r for r in candidates}
    attachments = [{
        "termsno": a["termsno"], "company": norm(a["company"]), "product": norm(a["product"]),
        "document_type": a["kind"], "document_type_zh": DOC_ZH.get(a["kind"], a["kind"]),
        "url": a["url"], "source_page": a["sourcePage"], "downloaded": str(a["downloaded"]).lower(),
        "local_path": a.get("localPath") or "", "bytes": a.get("bytes") or "",
        "sha256": a.get("sha256") or "",
        "processing_status": "downloaded_not_parsed" if a["downloaded"] else "indexed_not_downloaded",
        "usage_scope": "local_research_only_no_raw_redistribution",
    } for a in raw_attachments]
    priority = [p for p in products if p["project_priority"] in {"P0_core_candidate", "P1_other_personal_medical_candidate"}]
    review = []
    for product in products:
        reasons = []
        critical_flags = [flag for flag in product["review_flags"].split("|") if flag in {
            "source_list_detail_name_difference", "product_group_needs_manual_review", "nonstandard_or_legacy_category"
        }]
        if critical_flags:
            reasons.extend(critical_flags)
        if product["project_priority"] == "P0_core_candidate":
            reasons.append("P0_candidate_requires_clause_level_human_confirmation")
        if product["termsno"] in candidate_by_id:
            reasons.append("parsing_candidate_not_gold_standard")
        if reasons:
            review.append({
                "termsno": product["termsno"], "company": product["company_detail"],
                "product": product["product_name_detail"], "project_priority": product["project_priority"],
                "review_reason": "|".join(reasons), "review_status": "unreviewed",
                "terms_url": product["terms_url"],
            })

    write_csv(out / "product_master.csv", products, PRODUCT_COLUMNS)
    write_csv(out / "attachment_master.csv", attachments, ATTACHMENT_COLUMNS)
    write_csv(out / "priority_medical_products.csv", priority, PRODUCT_COLUMNS)
    candidate_columns = ["termsno", "company", "product", "candidate_split", "year_band", "duration_type", "sale_status", "medical_scope_tags_inferred", "terms_url", "selection_basis", "gold_standard_status"]
    write_csv(out / "parsing_candidates.csv", candidates, candidate_columns)
    write_csv(out / "manual_review_queue.csv", review, ["termsno", "company", "product", "project_priority", "review_reason", "review_status", "terms_url"])
    write_jsonl(out / "classified_products.jsonl", [{k: v for k, v in p.items() if not k.startswith("_")} for p in products])

    taxonomy = {
        "version": "1.0.0", "review_status": "machine_classified_unreviewed",
        "principles": ["保留源字段", "来源类别与名称推断分离", "多标签表达医疗范围", "候选集不等于人工金标准"],
        "product_group": {"medical": "医疗保险", "disease": "疾病保险", "nursing": "护理保险", "disability_income": "失能收入损失保险", "medical_accident": "医疗意外保险", "tax_advantaged_unspecified": "税优健康险具体类型待确认", "unknown": "待人工分类"},
        "medical_benefit_type": {"expense_reimbursement": "费用补偿型", "fixed_benefit_medical": "定额给付型", "unspecified_medical_benefit": "医疗给付方式待确认"},
        "project_priority": {"P0_core_candidate": "个人费用补偿型、名称未示附加险、名称含住院或百万医疗；须人工复核", "P1_other_personal_medical_candidate": "其他个人非附加费用补偿型医疗险候选", "P2_group_or_rider_medical": "团体或名称推断附加险费用补偿型医疗险", "P3_outside_initial_expense_medical_scope": "不属于首期个人费用补偿型医疗险主线"},
        "inference_warning": "medical_scope_tags_inferred、main_or_rider_inferred、company_type_inferred 为名称推断，不是条款事实。",
        "document_type": DOC_ZH,
    }
    (out / "taxonomy.json").write_text(json.dumps(taxonomy, ensure_ascii=False, indent=2), encoding="utf-8")

    db_path = out / "catalog.sqlite"
    if db_path.exists():
        db_path.unlink()
    db = sqlite3.connect(db_path)
    try:
        product_sql = ",".join(f'"{c}" TEXT' for c in PRODUCT_COLUMNS)
        attachment_sql = ",".join(f'"{c}" TEXT' for c in ATTACHMENT_COLUMNS)
        db.execute(f"CREATE TABLE products ({product_sql})")
        db.execute(f"CREATE TABLE attachments ({attachment_sql})")
        db.executemany(f"INSERT INTO products VALUES ({','.join('?' for _ in PRODUCT_COLUMNS)})", [[str(p.get(c, "")) for c in PRODUCT_COLUMNS] for p in products])
        db.executemany(f"INSERT INTO attachments VALUES ({','.join('?' for _ in ATTACHMENT_COLUMNS)})", [[str(a.get(c, "")) for c in ATTACHMENT_COLUMNS] for a in attachments])
        for column in ("product_group", "medical_benefit_type", "project_priority", "sale_status", "company_detail"):
            db.execute(f'CREATE INDEX idx_products_{column} ON products("{column}")')
        db.execute("CREATE INDEX idx_attachments_termsno ON attachments(termsno)")
        db.execute("CREATE INDEX idx_attachments_type ON attachments(document_type)")
        db.execute("CREATE VIEW core_medical_candidates AS SELECT * FROM products WHERE project_priority='P0_core_candidate'")
        db.commit()
        assert db.execute("SELECT count(*) FROM products").fetchone()[0] == len(products)
        assert db.execute("SELECT count(*) FROM attachments").fetchone()[0] == len(attachments)
    finally:
        db.close()

    dev_companies = {r["company"] for r in candidates if r["candidate_split"] == "parsing_development_candidate"}
    val_companies = {r["company"] for r in candidates if r["candidate_split"] == "parsing_validation_candidate"}
    summary = {
        "products": len(products), "attachments": len(attachments), "companies": len({p["company_detail"] for p in products}),
        "product_group": dict(collections.Counter(p["product_group"] for p in products)),
        "medical_benefit_type": dict(collections.Counter(p["medical_benefit_type"] for p in products if p["medical_benefit_type"])),
        "disease_subtype": dict(collections.Counter(p["disease_subtype"] for p in products if p["disease_subtype"])),
        "project_priority": dict(collections.Counter(p["project_priority"] for p in products)),
        "coverage_type": dict(collections.Counter(p["coverage_type"] for p in products)),
        "sale_status": dict(collections.Counter(p["sale_status"] for p in products)),
        "main_or_rider_inferred": dict(collections.Counter(p["main_or_rider_inferred"] for p in products)),
        "medical_scope_tags_inferred": dict(collections.Counter(tag for p in products for tag in p["medical_scope_tags_inferred"].split("|") if tag)),
        "priority_medical_products": len(priority), "manual_review_queue": len(review),
        "parsing_candidates": dict(collections.Counter(r["candidate_split"] for r in candidates)),
        "candidate_company_overlap": len(dev_companies & val_companies),
        "source_name_differences_normalized": sum(p["_source_name_difference"] for p in products),
        "source_name_differences_exact": sum("source_list_detail_name_difference" in p["review_flags"] for p in products),
        "all_terms_url_present": all(bool(p["terms_url"]) for p in products),
        "warning": "分类与候选均由确定性规则生成，尚未进行条款级人工复核。",
    }
    (out / "classification_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
