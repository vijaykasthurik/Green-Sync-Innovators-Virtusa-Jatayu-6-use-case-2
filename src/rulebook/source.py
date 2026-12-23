"""Local read-only Rulebook source service so the demo runs with zero network."""

from __future__ import annotations

from datetime import UTC, datetime

from src.rulebook.models import RulebookEntry


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


DEFAULT_ENTRIES: list[RulebookEntry] = [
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


class LocalRulebookSource:
    """In-memory regulatory Rulebook source. Callers fetch from it; never write via API."""

    def __init__(self, entries: list[RulebookEntry] | None = None) -> None:
        self._entries: dict[str, RulebookEntry] = {}
        for item in entries if entries is not None else DEFAULT_ENTRIES:
            self._entries[item.rule_id] = item.model_copy(deep=True)

    def list_entries(self) -> list[RulebookEntry]:
        return [e.model_copy(deep=True) for e in self._entries.values()]

    def publish_revision(
        self,
        *,
        rule_id: str,
        threshold_value: float,
        source_ref: str,
        source_quote: str,
        effective_from: str | None = None,
    ) -> RulebookEntry:
        """Demo/test helper simulating an outside regulator revising a Rulebook entry."""
        current = self._entries[rule_id]
        next_rev = current.revision + 1
        updated = current.model_copy(
            update={
                "entry_id": f"{current.entry_id.rsplit('-R', 1)[0]}-R{next_rev}",
                "revision": next_rev,
                "threshold_value": float(threshold_value),
                "source_ref": source_ref,
                "source_quote": source_quote,
                "effective_from": effective_from or current.effective_from,
                "fetched_at": _utc_now(),
            }
        )
        self._entries[rule_id] = updated
        return updated.model_copy(deep=True)
