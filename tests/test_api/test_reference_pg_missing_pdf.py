"""Regression tests for reference policy lookup on Postgres without local PDF."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from src.api import reference
from src.knowledge.policy_store import PolicyEntry


def _entry() -> PolicyEntry:
    return PolicyEntry(
        sha256="a" * 64,
        short_sha="a" * 12,
        name="Test Policy",
        filename="test.pdf",
        version=1,
        status="active",
        uploaded_at="2026-01-01T00:00:00+00:00",
        uploaded_by="admin",
        page_count=1,
    )


def test_active_and_chosen_policy_return_missing_reason_on_postgres(
    monkeypatch, tmp_path: Path
) -> None:
    entry = _entry()
    fake_settings = SimpleNamespace(data_dir=tmp_path)
    fake_stores = SimpleNamespace(backend="postgres")

    class FakePolicyStore:
        def __init__(self, root: Path) -> None:
            self.root = root

        def get_active(self) -> PolicyEntry:
            return entry

        def list_policies(self) -> list[PolicyEntry]:
            return [entry]

        def has_any(self) -> bool:
            return True

        def get(self, sha: str) -> PolicyEntry | None:
            return entry if sha == entry.sha256 else None

        def pdf_path(self, sha: str) -> Path:
            return self.root / f"{sha}.pdf"

    monkeypatch.setattr(reference, "get_settings", lambda: fake_settings)
    monkeypatch.setattr("src.db.stores.factory.get_stores", lambda: fake_stores)
    monkeypatch.setattr(reference, "PolicyStore", FakePolicyStore)

    active, pdf, reason = reference._active_policy()
    assert active == entry
    assert pdf is None
    assert reason == "the active stored bank policy file is missing"

    chosen, chosen_pdf, chosen_reason = reference._chosen_policy(entry.sha256)
    assert chosen == entry
    assert chosen_pdf is None
    assert chosen_reason == "the chosen bank policy file is missing"
