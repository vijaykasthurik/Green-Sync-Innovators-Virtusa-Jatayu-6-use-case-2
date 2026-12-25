"""A rulebook held in memory: the entries are given by the caller, none are written here.

The product has no connection to an outside rulebook yet, so the API creates no source at all
and says so (``src/api/rulebook.py``). This class is what a real connection has to look like.
"""

from __future__ import annotations

from datetime import UTC, datetime

from src.rulebook.models import RulebookEntry


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


class LocalRulebookSource:
    """In-memory regulatory Rulebook source. Callers fetch from it; never write via API."""

    def __init__(self, entries: list[RulebookEntry]) -> None:
        self._entries: dict[str, RulebookEntry] = {}
        for item in entries:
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
