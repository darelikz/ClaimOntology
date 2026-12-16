"""Loader and contract mapping for certified real-term releases.

A certified release is a human-reviewed semantic artifact set (TBOX, ABOX,
SHACL, RuleSpec) produced by `review.publish_human_baselines`. This module
bridges the release into the deterministic adjudicator: the reviewer's rules
become contract parameters, rule IDs become `source_clause` values, and the
release's artifact hashes are carried in the dossier so every adjudication can
be traced back to the exact certified terms.
"""
from __future__ import annotations

import json
import os
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .contracts import DEMO_CONTRACTS
from .models import Contract

ROOT = Path(__file__).resolve().parents[2]
RELEASES_DIRS = (
    ROOT / "data" / "real-releases",
    ROOT / "build" / "real-releases",
)
RULE_SOURCE = os.getenv("CLAIMGUARD_RULE_SOURCE", "demo")


def list_certified_releases() -> list[tuple[str, Path]]:
    """Return (release_id, manifest_path) for every certified release.

    Looks in data/real-releases (tracked in the repo) and build/real-releases
    (local output), skips `real-terms-latest` symlinks and de-duplicates by
    the manifest's release_id.
    """
    results = []
    seen = set()
    for directory in RELEASES_DIRS:
        if not directory.is_dir():
            continue
        for path in sorted(directory.glob("real-terms-*/manifest.json")):
            if path.parent.name == "real-terms-latest" or path.parent.is_symlink():
                continue
            try:
                manifest = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            release_id = manifest.get("release_id", path.parent.name)
            if release_id in seen:
                continue
            seen.add(release_id)
            results.append((release_id, path))
    return sorted(results)


def load_certified_release(release_id: str | None = None) -> dict:
    """Load a certified release manifest.

    If release_id is omitted, return the lexicographically latest release.
    """
    releases = list_certified_releases()
    if not releases:
        raise FileNotFoundError("没有已认证的真实条款发布包")
    if release_id is None:
        release_id = releases[-1][0]
    manifest_path = next((p for rid, p in releases if rid == release_id), None)
    if not manifest_path:
        raise FileNotFoundError(f"认证发布包不存在：{release_id}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["_dir"] = manifest_path.parent
    return manifest


def _rule_map(release: dict) -> dict[str, dict]:
    """Index rules by rule_type."""
    return {rule["rule_type"]: rule for rule in release["rules"]}


def _parse_json_value(text: str) -> dict:
    try:
        return json.loads(text)
    except json.JSONDecodeError as err:
        raise ValueError(f"认证规则 normalized_value 不是合法 JSON：{text[:60]}") from err


def to_contract_params(release: dict | None = None) -> Contract:
    """Convert a certified release to a Contract usable by ReferenceAdjudicator.

    Missing pieces are filled from the latest DEMO contract effective dates so
    the Contract has a valid 保障区间； numeric parameters always come from the
    certified rules. The `source_clause` is set to the release's release_id so
    the dossier traces back to the certified artifact set.
    """
    release = release or load_certified_release()
    rules = _rule_map(release)

    # Waiting period
    waiting = _parse_json_value(rules["waiting_period"]["normalized_value"])
    waiting_days = int(waiting["days"])

    # Deductible
    deductible = _parse_json_value(rules["deductible"]["normalized_value"])
    annual_deductible = Decimal(str(deductible["amount"]))

    # Reimbursement ratio
    ratio = _parse_json_value(rules["reimbursement_ratio"]["normalized_value"])
    reimbursement_ratio = Decimal(str(ratio["default"]))
    penalty = ratio.get("basic_medical_insurance_penalty")
    penalty_ratio = Decimal(str(penalty)) if penalty is not None else None

    # Annual limit — pingan has split limits; use general limit as policy cap
    limit = _parse_json_value(rules["annual_limit"]["normalized_value"])
    annual_limit = Decimal(str(limit.get("general", limit.get("guaranteed_renewal_period", 0))))

    # Hospital scope: preserve key constraints as a short text for demo logic
    scope = _parse_json_value(rules["hospital_scope"]["normalized_value"])
    eligible_hospital_text = (
        f"{scope.get('level','')} {scope.get('ownership','')} {scope.get('department','')}"
        f"（认证发布 {release['release_id']}）"
    )

    # Effective date scaffolding: inherit from the latest demo contract dates so
    # existing synthetic cases keep a valid incident interval.
    demo = DEMO_CONTRACTS["V2025"]

    return Contract(
        contract_id="CG_PINGAN_CERTIFIED",
        version=release["release_id"],
        valid_from=demo.valid_from,
        valid_to=demo.valid_to,
        waiting_period_days=waiting_days,
        annual_limit=annual_limit,
        annual_deductible=annual_deductible,
        reimbursement_ratio=reimbursement_ratio,
        penalty_ratio=penalty_ratio,
        eligible_hospital_text=eligible_hospital_text,
        preexisting_requires_review=True,
        source_clause=release["release_id"],
        certified_real_terms=True,
    )


def active_rule_source() -> str:
    return RULE_SOURCE
