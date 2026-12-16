"""Certified semantic releases from independently reviewed human baselines.

A human baseline is not automatically an executable claim rule. Conditional or
external-reference terms must receive a separately reviewed executable mapping.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel, Field
from rdflib import Graph, Literal, Namespace, RDF, XSD

from .baselines import DOCUMENTS, BaselineEntry, load_reviewed_baselines

NS = Namespace("https://claimguard.local/certified#")


class CertifiedRule(BaseModel):
    rule_id: str
    document_id: str
    rule_type: str
    normalized_value: str
    exact_source_text: str
    source_page: int
    source_bbox: list[float]
    source_sha256: str
    reviewer: str
    review_date: str
    execution_status: str = "not_executable_until_operational_certification"


class RealRuleRelease(BaseModel):
    release_id: str
    created_at: str
    scope: str = "human_reviewed_terms_semantic_release_not_production_claim_decision"
    rules: list[CertifiedRule]
    artifacts: list[dict] = Field(default_factory=list)
    documents: list[dict] = Field(default_factory=list)
    blocked_references: list[dict] = Field(default_factory=list)


def _document_status(baseline_dir, selected=None):
    """Report each document separately; missing external terms are explicit.

    A reviewed entry becomes a rule. `blocked_external_reference` requires a
    reviewer, date and notes naming the missing contract/endorsement data;
    pending entries stay visible in the manifest but do not block other rules.
    """
    documents = []
    blocked = []
    for slug in DOCUMENTS:
        if selected and slug != selected:
            continue
        data = json.loads((Path(baseline_dir) / f"{slug}.json").read_text(encoding="utf-8"))
        counts = {"reviewed": 0, "blocked_external_reference": 0, "pending": 0}
        for raw in data["entries"]:
            entry = BaselineEntry.model_validate(raw)
            if entry.expected_status == "blocked_external_reference":
                if not entry.reviewer.strip() or not entry.review_date.strip() or not entry.notes.strip():
                    raise ValueError(f"{entry.baseline_id}:外部引用阻塞必须记录reviewer/review_date/notes")
                counts["blocked_external_reference"] += 1
                blocked.append({
                    "baseline_id": entry.baseline_id, "document_id": slug,
                    "rule_type": entry.rule_type, "missing_data": entry.notes,
                    "reviewer": entry.reviewer, "review_date": entry.review_date,
                })
            elif entry.expected_status == "reviewed":
                counts["reviewed"] += 1
            else:
                counts["pending"] += 1
        documents.append({"document_id": slug, "total": len(data["entries"]), **counts})
    return documents, blocked


def publish_human_baselines(baseline_dir, pdf_dir, output_dir, document_id=None):
    if document_id and document_id not in DOCUMENTS:
        raise ValueError(f"未知基线文档：{document_id}")
    entries = load_reviewed_baselines(baseline_dir, pdf_dir)
    if document_id:
        entries = [e for e in entries if e.document_id == document_id]
    if not entries:
        raise ValueError("0条人工基线完成，禁止发布空真实条款规则包")
    documents, blocked = _document_status(baseline_dir, document_id)
    release_id = "real-terms-" + hashlib.sha256("".join(
        f"{e.baseline_id}:{e.expected_value}:{e.reviewer}:{e.review_date}" for e in entries
    ).encode() + json.dumps(blocked, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:12]
    output = Path(output_dir) / release_id
    output.mkdir(parents=True, exist_ok=True)
    # convenience symlink so stable URLs/scripts still find the latest release
    latest_link = Path(output_dir) / "real-terms-latest"
    if latest_link.is_symlink() or latest_link.exists():
        latest_link.unlink()
    try:
        latest_link.symlink_to(output.name, target_is_directory=True)
    except OSError:
        pass  # on systems that do not support symlinks just skip the convenience link
    rules = [CertifiedRule(
        rule_id=e.baseline_id.replace("BASE", "RULE"), document_id=e.document_id,
        rule_type=e.rule_type, normalized_value=e.expected_value,
        exact_source_text=e.exact_source_text, source_page=e.source_page,
        source_bbox=e.source_bbox, source_sha256=e.source_sha256,
        reviewer=e.reviewer, review_date=e.review_date,
    ) for e in entries]
    release = RealRuleRelease(
        release_id=release_id, created_at=datetime.now(timezone.utc).isoformat(),
        rules=rules, documents=documents, blocked_references=blocked,
    )
    tbox = Graph()
    for name in ["InsuranceProduct", "PolicyVersion", "Rule", "EvidenceAnchor", "HumanReview"]:
        tbox.add((NS[name], RDF.type, NS.SemanticClass))
    abox = Graph()
    for rule in rules:
        uri = NS[rule.rule_id]
        abox.add((uri, RDF.type, NS.Rule))
        abox.add((uri, NS.normalizedValue, Literal(rule.normalized_value, lang="zh")))
        abox.add((uri, NS.exactSourceText, Literal(rule.exact_source_text, lang="zh")))
        abox.add((uri, NS.sourcePage, Literal(rule.source_page, datatype=XSD.integer)))
        abox.add((uri, NS.sourceSha256, Literal(rule.source_sha256)))
        abox.add((uri, NS.reviewer, Literal(rule.reviewer)))
        abox.add((uri, NS.executionStatus, Literal(rule.execution_status)))
    shapes = Graph().parse(data="""
@prefix c: <https://claimguard.local/certified#> .
@prefix sh: <http://www.w3.org/ns/shacl#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
c:CertifiedRuleShape a sh:NodeShape ; sh:targetClass c:Rule ;
 sh:property [ sh:path c:exactSourceText ; sh:minCount 1 ; sh:message "认证规则必须保留逐字原文" ] ;
 sh:property [ sh:path c:sourcePage ; sh:minCount 1 ; sh:datatype xsd:integer ] ;
 sh:property [ sh:path c:sourceSha256 ; sh:minCount 1 ] ;
 sh:property [ sh:path c:reviewer ; sh:minCount 1 ] .
""", format="turtle")
    paths = {"TBOX": "tbox.ttl", "ABOX": "abox.ttl", "SHACL": "shapes.ttl", "RuleSpec": "rulespec.json"}
    for kind, filename in paths.items():
        path = output / filename
        if filename.endswith(".ttl"):
            {"TBOX": tbox, "ABOX": abox, "SHACL": shapes}[kind].serialize(path, format="turtle")
        else:
            path.write_text(json.dumps([r.model_dump() for r in rules], ensure_ascii=False, indent=2), encoding="utf-8")
        release.artifacts.append({"type": kind, "path": filename, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
    (output / "manifest.json").write_text(release.model_dump_json(indent=2), encoding="utf-8")
    return release
