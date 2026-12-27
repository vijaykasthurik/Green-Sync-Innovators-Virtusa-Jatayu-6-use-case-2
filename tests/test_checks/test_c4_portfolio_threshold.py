"""Tests that portfolio-threshold obligations yield UNKNOWN when the profile omits the field."""

from __future__ import annotations

from datetime import date

from src.checks.c4_applicability import build_predicate, can_auto_pass, evaluate
from src.contracts.obligation import Obligation
from src.knowledge.profile import BankProfile, ProfileField


def _profile() -> BankProfile:
    return BankProfile(
        bank_id="KVB",
        fields={
            "bank_category": ProfileField(
                field="bank_category",
                type="string",
                value="scheduled_commercial_bank_private",
                source="demo",
                as_of=date(2026, 1, 1),
            ),
            "lends_to_mse": ProfileField(
                field="lends_to_mse",
                type="boolean",
                value=True,
                source="demo",
                as_of=date(2026, 1, 1),
            ),
        },
    )


def test_digital_lending_portfolio_threshold_returns_unknown_and_blocks() -> None:
    ob = Obligation(
        obligation_id="ob-dl-1",
        document_id="CIRC",
        clause_id="CIRC::10",
        subject="MSE digital lending disclosures",
        action="require",
        condition="for banks with a digital-lending portfolio above Rs. 500 crore",
        quote=(
            "Scheduled commercial banks with a digital-lending portfolio above "
            "Rs. 500 crore shall publish quarterly disclosures."
        ),
    )
    prof = _profile()
    pred = build_predicate(ob, prof)
    assert "digital_lending_portfolio_inr" in pred.fields
    app = evaluate(pred, prof)
    assert app.value == "UNKNOWN"
    assert "digital_lending_portfolio_inr" in app.missing_fields
    assert can_auto_pass(ob, applicability=app) is False
