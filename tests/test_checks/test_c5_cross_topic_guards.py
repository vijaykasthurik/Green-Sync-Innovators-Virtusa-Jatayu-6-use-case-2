"""Tests for C5 cross-topic guards preventing false policy/rule pairings."""

from __future__ import annotations

from types import SimpleNamespace

from src.checks.c5_diff import (
    NormalisedForm,
    RuleRecord,
    resolve_rule_for_obligation,
    select_best_policy_hit,
)
from src.contracts.obligation import Obligation


def _ob(oid: str, cid: str, subject: str, quote: str, action: str = "prohibit") -> Obligation:
    return Obligation(
        obligation_id=oid,
        document_id="DOC",
        clause_id=cid,
        action=action,
        subject=subject,
        quote=quote,
        has_ocr=False,
        is_scanned_doc=False,
        min_confidence=0.95,
    )


def test_rejection_obligation_does_not_match_collateral_limit_policy_or_rule() -> None:
    ob = _ob(
        "ob-2",
        "DOC::7",
        "loan application of an MSE unit",
        "Banks shall not reject a loan application of an MSE unit solely on the ground that collateral security is not available",
    )
    hits = [
        SimpleNamespace(
            clause_id="POLICY::9-concessions-to-msmes::c",
            text="Collateral-free loans up to Rs. 20 lakh for MSE units",
        ),
        SimpleNamespace(
            clause_id="POLICY::15-disbursement",
            text="Disbursement of sanctioned MSE loans",
        ),
    ]
    assert select_best_policy_hit(ob, hits) == "unmatched-policy"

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
    rf = NormalisedForm(action="require", subject="collateral security")
    matched, matched_rec, res = resolve_rule_for_obligation(
        ob,
        "unmatched-policy",
        {"RULE-MSE-COLLATERAL-01": rf},
        {"RULE-MSE-COLLATERAL-01": rec},
    )
    assert matched is None
    assert matched_rec is None
    assert res.matched is False


def test_board_review_obligation_skips_bcsbi_and_picks_review_of_policy() -> None:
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
        ),
        SimpleNamespace(
            clause_id="POLICY::22-review-of-policy",
            text="Review of MSE lending policy by the Board",
        ),
    ]
    assert select_best_policy_hit(ob, hits) == "POLICY::22-review-of-policy"
