"""Polls the Rulebook source, detects revision changes, records pending updates."""

from __future__ import annotations

from src.rulebook.models import RulebookUpdate
from src.rulebook.source import LocalRulebookSource
from src.rulebook.store import RulebookStore


def fetch_updates(
    source: LocalRulebookSource,
    store: RulebookStore,
    *,
    actor: str = "system:fetch",
) -> list[RulebookUpdate]:
    """Fetch every entry from source; emit at most one pending update per new revision."""
    detected: list[RulebookUpdate] = []
    for entry in source.list_entries():
        upd = store.record_fetched_entry(entry, actor=actor)
        if upd is not None:
            detected.append(upd)
    return detected
