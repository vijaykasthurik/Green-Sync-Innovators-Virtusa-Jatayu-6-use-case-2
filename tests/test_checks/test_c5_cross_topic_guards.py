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
            text="22. Review of Policy: The policy shall be reviewed on an annual basis or in the interim as and when there is a change in regulatory stance.",
            score=0.45,
        ),
    ]
    assert select_best_policy_hit(ob, hits) == "POLICY::22-review-of-policy"


def test_rule_resolver_enforces_topic_jaccard_when_one_side_has_no_threshold() -> None:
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
    # ::7 has NO threshold, overlap=2 ('collateral','security'), but topic Jaccard=0.167 < 0.20 -> REJECT!
    ob7 = _ob(
        "ob-2",
        "DOC::7",
        "loan application of an MSE unit",
        "Banks shall not reject a loan application of an MSE unit solely on the ground that collateral security is not available",
        threshold=None,
    )
    m7, _, r7 = resolve_rule_for_obligation(
        ob7, "unmatched-policy", {"RULE-MSE-COLLATERAL-01": rf}, {"RULE-MSE-COLLATERAL-01": rec}
    )
    assert m7 is None
    assert r7.matched is False

    # ::3 has compatible money threshold, overlap=2, topic Jaccard=0.250 >= 0.20 -> ACCEPT!
    ob3 = _ob(
        "ob-3",
        "DOC::3",
        "collateral security",
        "Banks shall not accept collateral security in the case of loans up to Rs. 20 lakh extended to units in the MSE sector.",
        threshold={"value": 2000000, "unit": "INR", "comparator": "<="},
    )
    m3, _, r3 = resolve_rule_for_obligation(
        ob3, "unmatched-policy", {"RULE-MSE-COLLATERAL-01": rf}, {"RULE-MSE-COLLATERAL-01": rec}
    )
    assert m3 is not None
    assert r3.matched is True
    assert r3.rule_id == "RULE-MSE-COLLATERAL-01"


def test_real_rule_repository_matches_para3_and_rejects_para7() -> None:
    from pathlib import Path

    from src.checks.c5_diff import load_rule_repository

    rf_map, rec_map = load_rule_repository(Path("tests/fixtures/standalone/rule_repository.json"))
    ob3 = _ob(
        "disputed-1",
        "DOC::3",
        "collateral security",
        "Banks shall not accept collateral security in the case of loans up to Rs. 20 lakh extended to units in the MSE sector.",
        threshold={"value": 2000000, "unit": "INR", "comparator": "<="},
    )
    m3, _, r3 = resolve_rule_for_obligation(ob3, "unmatched-policy", rf_map, rec_map)
    assert m3 is not None and r3.matched is True and r3.rule_id == "RULE-MSE-COLLATERAL-01"

    ob7 = _ob(
        "ob-2",
        "DOC::7",
        "loan application of an MSE unit",
        "Banks shall not reject a loan application of an MSE unit solely on the ground that collateral security is not available",
        threshold=None,
    )
    m7, _, r7 = resolve_rule_for_obligation(ob7, "unmatched-policy", rf_map, rec_map)
    assert m7 is None and r7.matched is False


def test_c3_compare_doc_effective_date_resolves_none_vs_doc_date() -> None:
    from datetime import date

    from src.agents.a1_extractor import ExtractedObligation
    from src.checks.c3_comparator import compare

    def _eo(eff):
        return ExtractedObligation(
            clause_id="DOC::3",
            action="prohibit",
            subject="collateral security",
            quote="Banks shall not accept collateral security in the case of loans up to Rs. 20 lakh.",
            effective_date=eff,
        )

    # One says None, other says 2026-12-21 matching doc date -> NOT a disagreement
    res_ok = compare([_eo(None)], [_eo(date(2026, 12, 21))], doc_effective_date=date(2026, 12, 21))
    assert res_ok.field_conflicts == []

    # One says None, other says wrong date 2025-01-01 != doc date -> STILL a disagreement
    res_bad = compare([_eo(None)], [_eo(date(2025, 1, 1))], doc_effective_date=date(2026, 12, 21))
    assert len(res_bad.field_conflicts) == 1
    assert res_bad.field_conflicts[0].field == "effective_date"


def test_embed_never_rescues_below_015_band() -> None:
    ob = _ob(
        "ob-low",
        "DOC::7",
        "rejection reasons",
        "Communicate collateral rejection reasons within 7 working days to applicants in writing.",
    )
    hits = [
        SimpleNamespace(
            clause_id="POLICY::9-concessions-to-msmes::c",
            text="Collateral-free loans up to Rs. 20 lakh for MSE units with various conditions and terms.",
            cosine_score=0.95,
            score=0.03,
        ),
    ]
    # Even with cosine_score=0.95, Jaccard < 0.15 and no heading match -> MUST REJECT!
    assert select_best_policy_hit(ob, hits) == "unmatched-policy"


def test_micro_or_small_enterprise_phrase_matches_mse_rule() -> None:
    from pathlib import Path

    from src.checks.c5_diff import load_rule_repository

    rf_map, rec_map = load_rule_repository(Path("tests/fixtures/standalone/rule_repository.json"))
    ob = _ob(
        "ob-micro-or-small",
        "DOC::2a",
        (
            "collateral security for a credit facility of up to Rs. 20,00,000 "
            "sanctioned to a micro or small enterprise"
        ),
        (
            "Banks shall not require collateral security for a credit facility of up to "
            "Rs. 20,00,000 (Rupees twenty lakh only) sanctioned to a micro or small enterprise."
        ),
        threshold={"value": 2000000, "unit": "INR", "comparator": "<="},
    )
    matched, _, res = resolve_rule_for_obligation(ob, "unmatched-policy", rf_map, rec_map)
    assert matched is not None and res.matched is True and res.rule_id == "RULE-MSE-COLLATERAL-01"
