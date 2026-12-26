"""Tests for general C5 match acceptance rules (no topic-specific special cases)."""

from __future__ import annotations

from types import SimpleNamespace

from src.checks.c5_diff import (
    NormalisedForm,
    RuleRecord,
    _unit_family,
    resolve_rule_for_obligation,
    select_best_policy_hit,
)
from src.contracts.obligation import Obligation


def _ob(
    oid: str,
    cid: str,
    subject: str,
    quote: str,
    action: str = "prohibit",
    threshold: dict | None = None,
) -> Obligation:
    return Obligation(
        obligation_id=oid,
        document_id="DOC",
        clause_id=cid,
        action=action,
        subject=subject,
        quote=quote,
        threshold=threshold,
        has_ocr=False,
        is_scanned_doc=False,
        min_confidence=0.95,
    )


def test_unit_family_classification() -> None:
    assert _unit_family({"value": 2000000, "unit": "INR"}) == "money"
    assert _unit_family({"value": 7, "unit": "working_days"}) == "time"
    assert _unit_family({"value": 3, "unit": "months"}) == "time"
    assert _unit_family({"value": 5, "unit": "%"}) == "percent"
    assert _unit_family(None) is None


def test_policy_and_rule_match_rejects_incompatible_threshold_units() -> None:
    ob = _ob(
        "ob-time",
        "DOC::7",
        "rejection notice",
        "Communicate collateral rejection reasons within 7 working days.",
        threshold={"value": 7, "unit": "working_days", "comparator": "<="},
    )
    hits = [
        SimpleNamespace(
            clause_id="POLICY::9-concessions-to-msmes::c",
            text="Collateral-free loans up to Rs. 20 lakh for MSE units",
            score=0.9,
        ),
    ]
    pforms = {
        "POLICY::9-concessions-to-msmes::c": NormalisedForm(
            action="prohibit",
            subject="collateral security",
            threshold={"value": 2000000, "unit": "INR", "comparator": "<="},
        )
    }
    assert select_best_policy_hit(ob, hits, policy_forms=pforms) == "unmatched-policy"

    rec = RuleRecord(
        rule_id="RULE-MSE-COLLATERAL-01",
        version=1,
        action="require",
        subject="collateral security",
        description="Require collateral security for MSE loans above Rs. 5 lakh",
        keywords=["collateral", "security", "mse"],
        dsl="collateral_required = true",
        linked_policy_clause="POLICY::9-concessions-to-msmes::a",
    )
    rf = NormalisedForm(
        action="require",
        subject="collateral security",
        threshold={"value": 500000, "unit": "INR", "comparator": "<="},
    )
    matched, _, res = resolve_rule_for_obligation(
        ob, "unmatched-policy", {"RULE-MSE-COLLATERAL-01": rf}, {"RULE-MSE-COLLATERAL-01": rec}
    )
    assert matched is None
    assert res.matched is False


def test_single_shared_word_rejected_and_strong_policy_match_accepted() -> None:
    ob = _ob(
        "ob-9",
        "DOC::9",
        "MSE lending policy",
        "Banks shall review their MSE lending policy and place the revised policy before their Board within three months.",
        action="require",
    )
    hits = [
        SimpleNamespace(
            clause_id="POLICY::21-banking-codes-and-standards-board-of-india",
            text="Banking Codes and Standards Board of India compliance commitment",
            score=0.45,
        ),
        SimpleNamespace(
            clause_id="POLICY::22-review-of-policy",
            text="Review of MSE lending policy by the Board",
            score=0.78,
        ),
    ]
    assert select_best_policy_hit(ob, hits) == "POLICY::22-review-of-policy"
