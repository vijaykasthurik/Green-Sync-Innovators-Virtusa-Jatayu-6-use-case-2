"""Regression test: fallback reference policy must stay active across later runs."""

from __future__ import annotations

from pathlib import Path

from src.knowledge.policy_store import PolicyStore


def test_fallback_policy_stays_active_for_second_run(tmp_path: Path) -> None:
    store_dir = tmp_path / "policy_store"
    pdf = tmp_path / "kvb_msme_policy.pdf"
    pdf.write_bytes(b"%PDF-1.4 dummy reference policy for test\n" * 5)

    pstore = PolicyStore(store_dir)
    # Mirror scripts/run_pipeline.py: when no active policy exists, register fallback as active.
    make_active = pstore.get_active() is None
    pstore.register_local_file(pdf, uploaded_by="pipeline", make_active=make_active)

    # Simulate run 2 checking whether the store has an active policy.
    pstore2 = PolicyStore(store_dir)
    assert pstore2.has_any() is True
    active = pstore2.get_active()
    assert active is not None
    assert active.status == "active"
    assert pstore2.pdf_path(active.sha256).is_file()


def test_existing_active_policy_not_overridden_by_fallback(tmp_path: Path) -> None:
    store_dir = tmp_path / "policy_store"
    active_pdf = tmp_path / "bank_active.pdf"
    active_pdf.write_bytes(b"%PDF-1.4 bank active policy\n" * 5)
    fallback_pdf = tmp_path / "fallback.pdf"
    fallback_pdf.write_bytes(b"%PDF-1.4 fallback policy\n" * 5)

    pstore = PolicyStore(store_dir)
    active_entry, _ = pstore.register_upload(
        active_pdf.read_bytes(),
        name="Active Policy",
        filename="bank_active.pdf",
        uploaded_by="admin",
        make_active=True,
    )
    # Mirror scripts/run_pipeline.py: store already has an active policy -> make_active=False.
    pstore.register_local_file(
        fallback_pdf,
        uploaded_by="pipeline",
        make_active=(pstore.get_active() is None),
    )
    assert pstore.get_active() is not None
    assert pstore.get_active().sha256 == active_entry.sha256


def test_repro_make_active_false_blocks_second_run(tmp_path: Path) -> None:
    """Documents the exact bug on main when make_active=False on a fresh store."""
    store_dir = tmp_path / "policy_store_bug"
    pdf = tmp_path / "kvb_msme_policy.pdf"
    pdf.write_bytes(b"%PDF-1.4 dummy reference policy for test\n" * 5)

    pstore = PolicyStore(store_dir)
    pstore.register_local_file(pdf, uploaded_by="pipeline", make_active=False)
    assert pstore.has_any() is True
    assert pstore.get_active() is None  # bug: blocks all subsequent runs!
