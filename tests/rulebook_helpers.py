"""One rulebook entry for the tests. The product itself has no built-in entries."""

from __future__ import annotations

from src.rulebook.models import RulebookEntry

ENTRIES = [
    RulebookEntry(
        entry_id="RBE-MSE-COLLAT-R7",
        rule_id="RULE-MSE-COLLATERAL-01",
        revision=7,
        subject="Collateral requirement for MSE credit facilities",
        condition_field="facility_amount",
        condition_op="<=",
        threshold_value=2000000.0,
        threshold_unit="INR",
        action="no_collateral_required",
        effective_from="2025-04-01",
        source_ref="RBI/2025-26/42",
        source_quote=(
            "Banks shall extend collateral-free loans up to Rs. 20 lakh "
            "to all units in the Micro and Small Enterprises (MSE) sector."
        ),
        fetched_at="2025-04-01T00:00:00+00:00",
    ),
]
