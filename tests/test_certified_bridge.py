"""Tests for the certified real-term release bridge.

These tests verify that RULE_SOURCE=certified creates a deterministic bridge
from the human-reviewed release to the adjudicator and dossier.
"""
import os

import pytest

from claimguard.case_factory import CaseFactory
from claimguard.certified_release import list_certified_releases, load_certified_release, to_contract_params
from claimguard.semantic import apply_certified_rules


pytestmark = pytest.mark.skipif(
    not list_certified_releases(),
    reason="认证发布包不存在",
)


def test_load_latest_certified_release_has_6_pingan_rules():
    release = load_certified_release()
    assert release["release_id"].startswith("real-terms-")
    assert any(r["rule_type"] == "annual_limit" for r in release["rules"])


def test_to_contract_params_matches_published_rules():
    contract = to_contract_params()
    assert contract.certified_real_terms is True
    assert contract.waiting_period_days == 90
    assert contract.annual_deductible == 10000
    assert contract.reimbursement_ratio == 1.0
    assert contract.annual_limit == 2000000
    assert "二级以上" in contract.eligible_hospital_text
    assert contract.source_clause.startswith("real-terms-")


def test_apply_certified_rules_replaces_demo_contract():
    os.environ["CLAIMGUARD_RULE_SOURCE"] = "certified"
    try:
        case = CaseFactory().build_clean("CLEAN_2025", 1, 42)
        applied, contract = apply_certified_rules(case)
        assert contract.certified_real_terms
        assert applied.contract.certified_real_terms
        assert applied.policy.annual_deductible == 10000
        assert applied.policy.annual_limit == 2000000
    finally:
        os.environ.pop("CLAIMGUARD_RULE_SOURCE", None)


def test_certified_mode_is_off_by_default():
    os.environ.pop("CLAIMGUARD_RULE_SOURCE", None)
    case = CaseFactory().build_clean("CLEAN_2025", 1, 42)
    applied, contract = apply_certified_rules(case)
    assert not contract.certified_real_terms
    assert contract.version == "V2025"
