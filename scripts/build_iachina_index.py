#!/usr/bin/env python3
"""核验中保协健康险采集结果，生成去重后的本地研究索引。"""
import collections
import json
import pathlib
import re
import sys


def read_jsonl(path):
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def write_jsonl(path, records):
    with path.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def main(out_arg):
    out = pathlib.Path(out_arg)
    products = read_jsonl(out / "products.jsonl")
    raw_details = read_jsonl(out / "details.jsonl")
    raw_downloads = read_jsonl(out / "attachments.jsonl")
    downloads = {(r.get("termsno"), r.get("url")): r for r in raw_downloads if r.get("ok")}
    by_id = {p["termsno"]: p for p in products}
    successes = {}
    for row in raw_details:
        if row.get("ok"):
            successes[row["termsno"]] = row

    missing = sorted(set(by_id) - set(successes))
    extra = sorted(set(successes) - set(by_id))
    if missing or extra or len(products) != len(by_id):
        raise SystemExit(f"完整性失败: missing={missing[:10]} extra={extra[:10]} duplicate_catalog={len(products)-len(by_id)}")

    full_records = []
    attachment_records = {}
    missing_core = collections.Counter()
    mismatch = []
    raw_mismatch = []
    core_fields = ["公司名称", "产品名称", "产品类别", "产品条款文字编码", "产品销售状态"]

    normalize = lambda value: re.sub(r"\s+", " ", value or "").strip()

    for product in products:
        termsno = product["termsno"]
        detail = successes[termsno]
        fields = detail.get("fields", {})
        for field in core_fields:
            if not fields.get(field):
                missing_core[field] += 1
        if fields.get("公司名称", "").strip() != product.get("inscomname", "").strip() or fields.get("产品名称", "").strip() != product.get("prodname", "").strip():
            raw_mismatch.append(termsno)
        if normalize(fields.get("公司名称")) != normalize(product.get("inscomname")) or normalize(fields.get("产品名称")) != normalize(product.get("prodname")):
            mismatch.append(termsno)
        attachments = detail.get("attachments", [])
        for attachment in attachments:
            key = (termsno, attachment["url"])
            downloaded = downloads.get(key, {})
            local_path = downloaded.get("localPath")
            attachment_records[key] = {
                "termsno": termsno,
                "company": product["inscomname"],
                "product": product["prodname"],
                **attachment,
                "localPath": local_path,
                "bytes": downloaded.get("bytes"),
                "sha256": downloaded.get("sha256"),
                "sourcePage": detail["detailUrl"],
                "downloaded": bool(local_path and (out / local_path).is_file()),
            }
        full_records.append({
            **product,
            "fields": fields,
            "basicUrl": detail["basicUrl"],
            "detailUrl": detail["detailUrl"],
            "attachments": attachments,
            "detailRetrievedAt": detail["retrievedAt"],
        })

    write_jsonl(out / "products_full.jsonl", full_records)
    attachments = list(attachment_records.values())
    write_jsonl(out / "attachment_index.jsonl", attachments)

    kind_counts = collections.Counter(a["kind"] for a in attachments)
    products_by_kind = collections.Counter()
    for record in full_records:
        for kind in {a["kind"] for a in record["attachments"]}:
            products_by_kind[kind] += 1
    summary = {
        "scope": "健康保险全量目录与详情；仅本地研究；不公开再分发原始数据",
        "catalogProducts": len(products),
        "completeDetails": len(successes),
        "unresolvedProducts": len(missing),
        "companyProductMismatchesAfterWhitespaceNormalization": len(mismatch),
        "rawCompanyProductNameDifferences": len(raw_mismatch),
        "companies": len({p["inscomname"] for p in products}),
        "saleStatus": dict(collections.Counter(p.get("salestatus") for p in products)),
        "missingCoreFields": dict(missing_core),
        "uniqueAttachments": len(attachments),
        "attachmentsByKind": dict(kind_counts),
        "productsWithAttachmentKind": dict(products_by_kind),
        "downloadedAttachments": sum(a["downloaded"] for a in attachments),
        "downloadedBytes": sum((out / a["localPath"]).stat().st_size for a in attachments if a["downloaded"]),
        "rawDetailRowsIncludingRetries": len(raw_details),
        "historicalFailureRowsResolvedBySuccess": sum(not r.get("ok") for r in raw_details),
        "mismatchTermsno": mismatch,
    }
    (out / "verification_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main(sys.argv[1])
