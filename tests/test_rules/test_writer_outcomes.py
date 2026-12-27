"""The draft writer must never say the opposite of the circular.

These tests run the generated rule on loans and check what it DECIDES. The shape of the text is not
enough: the old writer produced a well-formed rule that demanded collateral from exactly the
borrowers the regulator protects.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.contracts.obligation import Obligation, ThresholdSpec
from src.contracts.rule import RuleStatus, RuleVersion
from src.rules.evaluate import evaluate
from src.rules.writer import DraftRefused, draft_from_change_intent

LAKH = 100_000
RECORDED = Path(__file__).resolve().parents[1] / "test_api" / "fixtures" / "recorded"
NO_COLLATERAL_20 = (
    "Banks are mandated not to accept collateral security in the case of loans up to ₹20 lakh "
    "extended to units in the MSE sector."
)


def live_rule(
    dsl: str = "IF borrower_class == 'MSE' AND facility_amount > 500000 "
    "THEN require_collateral = TRUE",
    **more,
) -> RuleVersion:
    fields = {
        "rule_id": "RULE-MSE-COLLATERAL-01",
        "version": 7,
        "status": RuleStatus.LIVE,
        "description": "Collateral requirement for MSE credit facilities",
        "subject": "Collateral requirement for MSE credit facilities",
        "keywords": ["collateral"],
        "dsl": dsl,
        "action": "require",
        "created_at": "t",
        "created_by": "t",
    }
    return RuleVersion(**(fields | more))


def circular(
    quote: str,
    action: str,
    value: float,
    comparator: str,
    subject: str = "collateral security",
    unit: str = "INR",
    **more,
) -> Obligation:
    return Obligation(
        obligation_id="OB-1",
        document_id="RBI-1",
        clause_id="C-1",
        quote=quote,
        subject=subject,
        action=action,
        threshold=ThresholdSpec(value=value, unit=unit, comparator=comparator),
        **more,
    )


def write(ob: Obligation, parent: RuleVersion | None = None, **more) -> RuleVersion:
    return draft_from_change_intent(
        SimpleNamespace(intent_id="CI-1"),
        ob,
        parent or live_rule(),
        created_at="t",
        created_by="t",
        **more,
    )


def takes_effect(rule: RuleVersion, amount: float, **application) -> bool:
    d = evaluate(
        rule,
        {"borrower_class": "MSE", "purpose": "business", "facility_amount": amount} | application,
    )
    assert d.outcome != "indeterminate", d.reason
    return d.matched


def refusal(ob: Obligation, parent: RuleVersion | None = None) -> str:
    with pytest.raises(DraftRefused) as exc:
        write(ob, parent)
    assert len(str(exc.value)) > 20, "a refusal must say why"
    return exc.value.code


# ------------------------------------------------------------------ outcomes


def test_no_collateral_up_to_20_lakh_never_demands_it_up_to_20_lakh():
    draft = write(circular(NO_COLLATERAL_20, "prohibit", 20 * LAKH, "<="))
    for amount in (1, 5 * LAKH, 5 * LAKH + 1, 12 * LAKH, 20 * LAKH):
        assert not takes_effect(draft, amount), f"collateral demanded at {amount}"
    for amount in (20 * LAKH + 0.01, 20 * LAKH + 1, 90 * LAKH):
        assert takes_effect(draft, amount), f"the rule stopped working at {amount}"
    assert not takes_effect(draft, 90 * LAKH, borrower_class="Corporate")
    assert draft.dsl == (
        "IF borrower_class == 'MSE' AND facility_amount > 2000000 THEN require_collateral = TRUE"
    )


@pytest.mark.parametrize(
    ("quote", "action", "subject", "comparator", "at_limit"),
    [
        ("Banks shall not accept collateral for loans below Rs. 20 lakh.",
         "prohibit", "collateral", "<", True),
        ("Banks shall extend collateral-free loans up to Rs. 20 lakh.",
         "require", "collateral-free loans", "<=", False),
        ("No collateral shall be taken for loans not exceeding Rs. 20,00,000.",
         "prohibit", "collateral", "max", False),
    ],
)  # fmt: skip
def test_other_ways_of_saying_no_collateral(quote, action, subject, comparator, at_limit):
    draft = write(circular(quote, action, 20 * LAKH, comparator, subject))
    assert not takes_effect(draft, 19 * LAKH)
    assert takes_effect(draft, 20 * LAKH) is at_limit
    assert takes_effect(draft, 21 * LAKH)


def test_a_circular_that_tightens_the_limit():
    """Collateral from 3 lakh instead of 5: more borrowers must give it, none may escape."""
    ob = circular("Banks shall obtain collateral for loans above Rs. 3 lakh.", "require",
                  3 * LAKH, ">")  # fmt: skip
    draft = write(ob)
    assert not takes_effect(draft, 3 * LAKH)
    for amount in (3 * LAKH + 1, 4 * LAKH, 5 * LAKH, 5 * LAKH + 1, 90 * LAKH):
        assert takes_effect(draft, amount), f"the tighter limit is not applied at {amount}"


def test_a_tighter_limit_on_a_rule_that_was_loosened_before():
    ob = circular("Collateral is mandatory for loans of Rs. 10 lakh and above.", "require",
                  10 * LAKH, ">=", "collateral")  # fmt: skip
    parent = live_rule(
        "IF borrower_class == 'MSE' AND facility_amount > 2000000 THEN require_collateral = TRUE"
    )
    draft = write(ob, parent)
    assert not takes_effect(draft, 10 * LAKH - 1)
    assert takes_effect(draft, 10 * LAKH) and takes_effect(draft, 15 * LAKH)


def test_a_rule_that_forbids_a_charge_is_widened_not_reversed():
    parent = live_rule(
        "IF borrower_class == 'MSE' AND purpose == 'business' AND facility_amount <= 5000000 "
        "THEN prepayment_charge_pct = 0",
        rule_id="RULE-MSE-PREPAY-01",
    )
    ob = circular(
        "Banks shall not levy pre-payment charges on business loans up to Rs. 1 crore.",
        "prohibit", 1, "<=", "pre-payment charges", unit="crore",
    )  # fmt: skip
    draft = write(ob, parent)
    assert takes_effect(draft, 100 * LAKH), "the charge must be forbidden up to one crore"
    assert not takes_effect(draft, 100 * LAKH + 1)
    assert takes_effect(draft, 100 * LAKH, purpose="business")


# ------------------------------------------------------------------ refusals


@pytest.mark.parametrize(
    ("ob", "code"),
    [
        # The recorded action contradicts the circular's own sentence.
        (circular(NO_COLLATERAL_20, "require", 20 * LAKH, "<="), "outcome_unclear"),
        (circular("Banks shall obtain collateral for loans above Rs. 3 lakh.", "prohibit",
                  3 * LAKH, ">"), "outcome_unclear"),
        (circular("Collateral shall not be waived for loans above Rs. 3 lakh.", "require",
                  3 * LAKH, ">", "collateral"), "outcome_unclear"),
        # The amount or its direction does not match the sentence.
        (circular(NO_COLLATERAL_20, "prohibit", 20 * LAKH, ">"), "direction_unclear"),
        (circular(NO_COLLATERAL_20, "prohibit", 25 * LAKH, "<="), "amount_unclear"),
        (circular("Banks shall not accept collateral for loans below Rs. 20 lakh.", "prohibit",
                  20 * LAKH, "<="), "direction_unclear"),
        (circular("Banks shall not accept collateral for loans under any scheme of Rs. 20 lakh.",
                  "prohibit", 20 * LAKH, "<"), "scope_unclear"),
        (circular("Banks shall not accept collateral for loans of Rs. 20 lakh.", "prohibit",
                  20 * LAKH, "<="), "direction_unclear"),
        (circular("Banks shall not accept collateral for loans above Rs. 10 lakh and up to "
                  "Rs. 20 lakh.", "prohibit", 20 * LAKH, "<="), "amount_unclear"),
        (circular(NO_COLLATERAL_20, "prohibit", 20 * LAKH, "=="), "not_a_limit"),
        (circular(NO_COLLATERAL_20, "prohibit", 20, "<=", unit="days"), "not_an_amount"),
        # A choice is not a requirement.
        (circular("Banks may dispense with collateral for loans up to ₹25 lakh.", "permit",
                  25 * LAKH, "<="), "not_binding"),
        (circular("Banks may accept collateral for loans above ₹25 lakh.", "require",
                  25 * LAKH, ">"), "not_binding"),
        # The circular covers a group the rule cannot test, even if only the sentence says so.
        (circular("Banks shall extend collateral-free loans up to Rs. 20 lakh to units financed "
                  "under the PMEGP.", "require", 20 * LAKH, "<=", "collateral-free loans"),
         "scope_unclear"),
        (circular(NO_COLLATERAL_20, "prohibit", 20 * LAKH, "<=", exceptions=["gold loans"]),
         "has_exceptions"),
        (circular("Banks shall not accept collateral for loans up to Rs. 20 lakh except gold.",
                  "prohibit", 20 * LAKH, "<="), "has_exceptions"),
        # Another subject.
        (circular("Banks shall not levy a processing fee on loans up to Rs. 5 lakh.", "prohibit",
                  5 * LAKH, "<=", "processing fee"), "different_topic"),
        (circular("Banks shall not levy a processing fee on collateral loans up to Rs. 6 lakh.",
                  "prohibit", 6 * LAKH, "<=", "processing fee on collateral loans"),
         "scope_unclear"),
        # The rule already complies: 3 lakh is inside the 5 lakh already free of collateral.
        (circular("Banks shall not accept collateral for loans up to Rs. 3 lakh.", "prohibit",
                  3 * LAKH, "<="), "already_met"),
        # One comparison cannot say "from 5 to 50 lakh".
        (circular("Banks shall not accept collateral for loans above Rs. 50 lakh.", "prohibit",
                  50 * LAKH, ">"), "not_one_limit"),
    ],
)  # fmt: skip
def test_the_writer_refuses_what_it_cannot_say_safely(ob, code):
    assert refusal(ob) == code


@pytest.mark.parametrize(
    ("dsl", "code"),
    [
        ("IF borrower_class == 'MSE' THEN require_collateral = TRUE", "no_single_amount"),
        ("IF facility_amount > 1 AND facility_amount < 9 THEN require_collateral = TRUE",
         "no_single_amount"),
        ("IF existing_exposure > 500000 THEN require_collateral = TRUE", "no_single_amount"),
        ("IF facility_amount > 5 OR borrower_class == 'MSE' THEN require_collateral = TRUE",
         "rule_not_simple"),
        ("IF facility_amount <= 2500000 THEN sanction_sla_days = 14", "effect_not_yes_no"),
        ("IF facility_amount <= 500000 THEN waive_collateral = TRUE", "effect_not_yes_no"),
        ("IF facility_amount > 500000 THEN require collateral", "effect_not_yes_no"),
        ("IF facility_amount > 500000 THEN require_collateral = TRUE", "scope_unclear"),
    ],
)  # fmt: skip
def test_the_writer_refuses_live_rules_it_cannot_change_safely(dsl, code):
    """The last one: the circular names MSE borrowers, and that rule has no such condition."""
    assert refusal(circular(NO_COLLATERAL_20, "prohibit", 20 * LAKH, "<="), live_rule(dsl)) == code


def test_a_rule_that_forbids_collateral_is_not_turned_into_one_that_demands_it():
    parent = live_rule("IF facility_amount <= 500000 THEN require_collateral = FALSE")
    ob = circular("Banks shall obtain collateral for loans above Rs. 3 lakh.", "require",
                  3 * LAKH, ">")  # fmt: skip
    assert refusal(ob, parent) == "effect_opposite"


# ------------------------------------------------------------------ what really came out of runs


@pytest.mark.parametrize("name", ["digital", "digital_with_policy", "scanned"])
def test_every_recorded_obligation_is_written_correctly_or_refused(name):
    """Real extractions. Only the 20 lakh mandate may produce a rule, and it must be right."""
    run = json.loads((RECORDED / name / "run_store.json").read_text(encoding="utf-8"))
    written = []
    for finding in run["findings"]:
        ob = Obligation.model_validate(finding["obligation"])
        try:
            draft = write(ob)
        except DraftRefused:
            continue
        written.append(ob.quote)
        assert not takes_effect(draft, 20 * LAKH) and takes_effect(draft, 20 * LAKH + 1)
    assert len(written) == 1 and written[0].startswith("Banks are mandated not to accept")


def test_the_draft_says_where_it_came_from_and_keeps_what_the_rule_is_about():
    ob = circular(NO_COLLATERAL_20, "prohibit", 20 * LAKH, "<=")
    draft = write(ob, version=11, finding_id="F-001", source_run="r-1")
    assert (draft.version, draft.parent_version, draft.status) == (11, 7, RuleStatus.DRAFT)
    assert draft.source_quote == ob.quote and draft.source_circular == "RBI-1"
    assert (draft.finding_id, draft.source_run, draft.change_intent) == ("F-001", "r-1", "CI-1")
    # A later run finds the rule by its subject. "Banks" or a loan phrase must not replace it.
    assert draft.action == "require", "the rule still requires; only its amounts changed"
    assert draft.subject == live_rule().subject and draft.keywords == ["collateral"]


def test_parenthetical_rupees_in_words_and_micro_or_small_enterprise_draft_cleanly():
    quote = (
        "Banks shall not require collateral security for a credit facility of up to "
        "Rs. 20,00,000 (Rupees twenty lakh only) sanctioned to a micro or small enterprise."
    )
    subject = (
        "collateral security for a credit facility of up to Rs. 20,00,000 sanctioned to a "
        "micro or small enterprise"
    )
    draft = write(circular(quote, "prohibit", 20 * LAKH, "<=", subject=subject))
    assert draft.dsl == (
        "IF borrower_class == 'MSE' AND facility_amount > 2000000 THEN require_collateral = TRUE"
    )
    assert not takes_effect(draft, 20 * LAKH)
    assert takes_effect(draft, 20 * LAKH + 1)

    # Standalone "only" outside a parenthetical rupee amount still guards against hidden scope.
    narrow = (
        "Banks shall not require collateral security for loans up to Rs. 20,00,000 "
        "(Rupees twenty lakh only) to new borrowers only."
    )
    assert refusal(circular(narrow, "prohibit", 20 * LAKH, "<=")) == "scope_unclear"
