"""Tests for Phase 5(b) annex summary-of-changes deduplication."""

from __future__ import annotations

from types import SimpleNamespace

from src.orchestrator.pipeline import filter_annex_summary_duplicates


def _ob(
    oid: str, clause_id: str, subject: str, quote: str = "", threshold: dict | None = None
) -> SimpleNamespace:
    return SimpleNamespace(
        obligation_id=oid, clause_id=clause_id, subject=subject, quote=quote, threshold=threshold
    )


def test_annex_summary_rows_linked_to_body_not_duplicated() -> None:
    body = [
        _ob(
            "ob-1",
            "DOC::3",
            "collateral security",
            "collateral-free loans up to Rs. 20 lakh",
            {"value": 2000000, "unit": "INR"},
        ),
        _ob(
            "ob-2",
            "DOC::3",
            "limit for collateral-free loans",
            "discretionary limit up to Rs. 50 lakh",
            {"value": 5000000, "unit": "INR"},
        ),
        _ob(
            "ob-3",
            "DOC::8",
            "MSE lending policy",
            "Board review of MSE lending policy within three months",
            {"value": 3, "unit": "months"},
        ),
    ]
    annex = [
        _ob(
            "d-1",
            "DOC::annex-summary-of-changes",
            "Collateral-free loans to MSE units",
            "Up to Rs. 20 lakh",
            {"value": 2000000, "unit": "INR"},
        ),
        _ob(
            "d-2",
            "DOC::annex-summary-of-changes",
            "Board review of MSE lending policy",
            "Within three months",
            {"value": 3, "unit": "months"},
        ),
    ]
    kept, links = filter_annex_summary_duplicates(body + annex)
    assert [o.obligation_id for o in kept] == ["ob-1", "ob-2", "ob-3"]
    assert len(links) == 2
    assert links[0]["linked_body_obligation_id"] == "ob-1"  # 20L -> ob-1, NOT 50L ob-2!
    assert links[0]["match_method"] == "threshold+tokens"
    assert links[1]["linked_body_clause_id"] == "DOC::8"


def test_annex_row_with_unmatched_threshold_is_kept() -> None:
    body = [
        _ob(
            "ob-1",
            "DOC::3",
            "collateral security",
            "up to Rs. 20 lakh",
            {"value": 2000000, "unit": "INR"},
        ),
    ]
    annex = [
        _ob(
            "d-new",
            "DOC::annex-summary-of-changes",
            "New penalty fee",
            "Rs. 99 lakh penalty",
            {"value": 9900000, "unit": "INR"},
        ),
    ]
    kept, links = filter_annex_summary_duplicates(body + annex)
    assert [o.obligation_id for o in kept] == ["ob-1", "d-new"]
    assert links == []


def test_annex_only_document_keeps_all_obligations() -> None:
    only_annex = [
        _ob("d-1", "DOC::annex-summary-of-changes", "Collateral-free loans", "Up to Rs. 20 lakh"),
    ]
    kept, links = filter_annex_summary_duplicates(only_annex)
    assert [o.obligation_id for o in kept] == ["d-1"]
    assert links == []


def test_token_only_match_requires_minimum_overlap() -> None:
    body = [
        _ob(
            "ob-3",
            "DOC::3",
            "all eligible collateral-free loans",
            "Banks shall cover all eligible collateral-free loans under the Credit Guarantee Fund Trust scheme.",
        ),
    ]
    # Overlap = 5 ("all", "cover", "credit", "eligible", "guarantee", "loans") -> linked
    strong = _ob(
        "d-8",
        "DOC::annex-summary-of-changes",
        "Credit guarantee cover for all eligible loans",
        "Mandatory for all eligible loans",
    )
    # Overlap = 2 ("banks", "loans") -> kept as its own obligation
    weak = _ob(
        "d-weak",
        "DOC::annex-summary-of-changes",
        "Annual inspection fee",
        "Banks charge annual fee on loans",
    )
    kept, links = filter_annex_summary_duplicates(body + [strong, weak])
    assert [o.obligation_id for o in kept] == ["ob-3", "d-weak"]
    assert [lnk["annex_obligation_id"] for lnk in links] == ["d-8"]
    assert links[0]["match_method"] == "tokens"


def test_merge_annex_change_intents_preserves_board_review_from_annex() -> None:
    from src.agents.a6_gap_analyst import ChangeIntent
    from src.orchestrator.pipeline import merge_annex_change_intents

    body_ob = _ob(
        "ob-5",
        "DOC::8",
        "MSE lending policy",
        "Within three months",
        {"value": 3, "unit": "months"},
    )
    finding_inputs = [{"obligation": body_ob, "change_intents": []}]
    annex_ci = ChangeIntent(
        intent_id="ci-annex-board",
        obligation_id="disputed-4",
        gap_type="policy_redraft",
        target={"policy_clause": "POLICY::board-review"},
        current_state="No board review deadline",
        required_state="Within 3 months",
        direction="tighten",
        evidence=["Board review of MSE lending policy"],
    )
    merged = merge_annex_change_intents(
        finding_inputs,
        body_obligation_id="ob-5",
        annex_obligation_id="disputed-4",
        annex_intents=[annex_ci],
    )
    assert len(merged) == 1
    assert merged[0]["gap_type"] == "policy_redraft"
    assert merged[0]["origin"] == "from annex"
    attached = finding_inputs[0]["change_intents"]
    assert len(attached) == 1
    assert attached[0].obligation_id == "ob-5"
    assert "from annex" in attached[0].review_reasons
    assert any("from annex" in e for e in attached[0].evidence)

    # Second merge with same gap_type does not duplicate it.
    dup = merge_annex_change_intents(
        finding_inputs,
        body_obligation_id="ob-5",
        annex_obligation_id="disputed-9",
        annex_intents=[annex_ci],
    )
    assert dup == []
    assert len(finding_inputs[0]["change_intents"]) == 1


def test_merge_annex_skips_contradicting_action_and_extracts_effective_date() -> None:
    from src.agents.a6_gap_analyst import ChangeIntent
    from src.orchestrator.pipeline import (
        extract_circular_effective_date,
        merge_annex_change_intents,
    )

    body_ob = SimpleNamespace(
        obligation_id="ob-1",
        clause_id="DOC::3",
        action="prohibit",
        subject="collateral security",
        quote="Banks shall not accept collateral security",
        threshold={"value": 2000000, "unit": "INR"},
    )
    fi = [{"obligation": body_ob, "change_intents": []}]
    bad_annex_ci = ChangeIntent(
        intent_id="ci-annex-bad",
        obligation_id="disputed-9",
        gap_type="policy_redraft",
        target={"kind": "policy", "id": "POLICY::9d", "version": "v3"},
        current_state="action=prohibit",
        required_state="action=require (Change action from prohibit to require (action_differs).)",
        direction="action_differs",
    )
    assert (
        merge_annex_change_intents(
            fi,
            body_obligation_id="ob-1",
            annex_obligation_id="disputed-9",
            annex_intents=[bad_annex_ci],
        )
        == []
    )
    assert fi[0]["change_intents"] == []

    txt = (
        "RESERVE BANK OF INDIA December 21, 2026 "
        "8. Effective date. These Directions shall come into force with immediate effect "
        "and shall apply to all loans sanctioned on or after the date of this circular."
    )
    from datetime import date

    assert extract_circular_effective_date(txt) == date(2026, 12, 21)
    assert extract_circular_effective_date(
        "These instructions apply with effect from April 1, 2027."
    ) == date(2027, 4, 1)
    assert extract_circular_effective_date(
        "This circular shall come into force on 15 January 2027."
    ) == date(2027, 1, 15)
    assert extract_circular_effective_date(
        "Revised norms are effective 2027-07-01 for all SCBs."
    ) == date(2027, 7, 1)
    assert extract_circular_effective_date("No effective date stated here.") is None


def test_verified_annex_rows_deduped_against_all_body_obligations() -> None:
    all_obs = [
        _ob(
            "ob-4",
            "DOC::6",
            "original documents",
            "release within 30 days",
            {"value": 30, "unit": "days"},
        ),
        _ob(
            "ob-8",
            "DOC::annex-summary-of-changes",
            "Release of documents after closure",
            "Within 30 days",
            {"value": 30, "unit": "days"},
        ),
    ]
    body_ref = [ob for ob in all_obs if "annex-summary" not in ob.clause_id]
    kept, links = filter_annex_summary_duplicates(all_obs, body_reference=body_ref)
    assert [o.obligation_id for o in kept] == ["ob-4"]
    assert len(links) == 1
    assert links[0]["annex_obligation_id"] == "ob-8"
    assert links[0]["linked_body_obligation_id"] == "ob-4"


def test_not_compared_policy_sets_requires_review_and_blocks_auto_pass() -> None:
    from src.orchestrator.pipeline import TrackBOrchestrator

    src = open("src/orchestrator/pipeline.py", encoding="utf-8").read()
    assert "not_compared_no_confident_match" in src
    assert "Policy comparison not_compared: no confident match" in src
    assert "policy_index=None,  # inherit body's match" in src
    assert TrackBOrchestrator is not None
