"""Tests for content-hashed PolicyStore and admin bank policy endpoints."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from src.api import config, jobs, reference
from src.api.app import create_app
from src.api.users import add_user
from src.contracts.clause import Clause, ClauseRegistry
from src.contracts.document import DocumentRecord
from src.contracts.enums import DocType
from src.knowledge.policy_store import PolicyStore


def _minimal_pdf(label: bytes) -> bytes:
    return b"%PDF-1.4\n% " + label + b"\n" + (b"x" * 200) + b"\n%%EOF\n"


def test_policy_store_deduplicates_by_hash_and_versions_updates(tmp_path: Path) -> None:
    store = PolicyStore(tmp_path / "policy_store")
    p1_bytes = _minimal_pdf(b"policy-v1")
    p2_bytes = _minimal_pdf(b"policy-v2")

    e1, is_new1 = store.register_upload(
        p1_bytes, name="Policy v1", filename="p1.pdf", uploaded_by="admin"
    )
    assert is_new1 is True
    assert e1.version == 1
    assert e1.status == "active"
    assert e1.clause_count is None  # never fabricated before parsing

    # Uploading identical bytes under a different filename reuses the same SHA-256 entry
    e1_dup, is_new_dup = store.register_upload(
        p1_bytes, name="Renamed", filename="renamed.pdf", uploaded_by="admin"
    )
    assert is_new_dup is False
    assert e1_dup.sha256 == e1.sha256
    assert e1_dup.version == 1

    # Uploading different bytes creates v2 while keeping v1 active (multi-active policies)
    e2, is_new2 = store.register_upload(
        p2_bytes, name="Policy v2", filename="p2.pdf", uploaded_by="admin"
    )
    assert is_new2 is True
    assert e2.version == 2
    assert e2.status == "active"
    assert store.get(e1.sha256) is not None
    assert store.get(e1.sha256).status == "active"  # type: ignore[union-attr]
    assert store.pdf_path(e1.sha256).is_file()


def test_policy_store_roundtrips_parse_and_never_falls_back_when_withdrawn(
    tmp_path: Path, monkeypatch
) -> None:
    data_dir = tmp_path / "api_data"
    data_dir.mkdir()
    monkeypatch.setenv("API_DATA_DIR", str(data_dir))
    monkeypatch.setenv("API_POLICY_MODE", "required")
    config.get_settings.cache_clear()
    try:
        store = PolicyStore(data_dir / "policy_store")
        e1, _ = store.register_upload(
            _minimal_pdf(b"v1"), name="KVB Policy", filename="kvb.pdf", uploaded_by="admin"
        )
        rec = DocumentRecord(
            document_id="POL-1",
            doc_type=DocType.POLICY,
            title="KVB MSME Policy",
            effective_date=None,
            pdf_sha256=e1.sha256,
            storage_path=str(store.pdf_path(e1.sha256)),
            relation="new",
            relates_to=[],
            page_count=1,
            ocr_page_count=0,
            is_scanned_doc=False,
            failed_page_count=0,
            failed_pages=[],
            ingested_at="2026-12-25T06:00:00+00:00",
        )
        reg = ClauseRegistry(
            document_id="POL-1",
            clauses=[
                Clause(
                    clause_id="POL-1::1",
                    document_id="POL-1",
                    heading_path=[],
                    text="Banks shall comply.",
                    fragments=[],
                    page_start=1,
                    page_end=1,
                    char_start=0,
                    char_end=19,
                )
            ],
            full_text="Banks shall comply.",
        )
        store.index_path(e1.sha256).write_bytes(b"sqlite-placeholder")
        store.save_parse(e1.sha256, rec, reg, embedding_backend="test")
        assert store.has_cached_parse(e1.sha256)
        loaded_rec, loaded_reg = store.load_parse(e1.sha256)
        assert loaded_rec.document_id == "POL-1"
        assert len(loaded_reg.clauses) == 1
        assert store.get(e1.sha256).clause_count == 1  # type: ignore[union-attr]

        # Active policy is picked by default
        inc, reason = reference.policy_decision()
        assert inc is True and reason is None

        # Withdrawing all stored policies must NOT fall back silently to the test fixture
        store.withdraw(e1.sha256)
        inc2, reason2 = reference.policy_decision()
        assert inc2 is False
        assert reason2 is not None and "withdrawn" in reason2.lower()
        assert store.pdf_path(e1.sha256).is_file()  # bytes preserved
    finally:
        config.get_settings.cache_clear()


def test_admin_policies_rbac_and_delete_refused_when_in_use(
    tmp_path: Path, monkeypatch
) -> None:
    data_dir = tmp_path / "api"
    data_dir.mkdir()
    monkeypatch.setenv("API_DATA_DIR", str(data_dir))
    monkeypatch.setenv("API_RUN_SUPERVISOR", "false")
    monkeypatch.setenv("API_SECURE_COOKIES", "false")
    config.get_settings.cache_clear()
    try:
        add_user("analyst@test.local", "Analyst", "analyst", "pw-12345678")
        add_user("admin@test.local", "Admin", "admin", "pw-12345678")

        with TestClient(create_app()) as tc:
            # Analyst gets 403
            r_a = tc.post(
                "/api/auth/login", json={"email": "analyst@test.local", "password": "pw-12345678"}
            )
            assert r_a.status_code == 200
            assert tc.get("/api/admin/policies").status_code == 403

            # Admin can list empty store
            r_adm = tc.post(
                "/api/auth/login", json={"email": "admin@test.local", "password": "pw-12345678"}
            )
            assert r_adm.status_code == 200
            csrf = r_adm.json()["csrf"]
            listing = tc.get("/api/admin/policies")
            assert listing.status_code == 200
            assert listing.json()["policies"] == []

            # Register a policy directly (skip background OCR thread in unit test)
            store = PolicyStore(data_dir / "policy_store")
            entry, _ = store.register_upload(
                _minimal_pdf(b"ref-policy"),
                name="Ref Policy",
                filename="ref.pdf",
                uploaded_by="Admin",
            )
            # Simulate a past run referencing this policy hash
            run_dir = jobs.get_settings().runs_dir / "r-past-001"
            run_dir.mkdir(parents=True, exist_ok=True)
            (run_dir / "job.json").write_text(
                json.dumps(
                    {
                        "run_id": "r-past-001",
                        "display_name": "past.pdf",
                        "created_at": "2026-12-25T00:00:00+00:00",
                        "status": "succeeded",
                        "reference": {"policy_sha": entry.short_sha},
                    }
                ),
                encoding="utf-8",
            )

            # DELETE must refuse with 409 because r-past-001 compared against it
            del_r = tc.delete(
                f"/api/admin/policies/{entry.sha256}", headers={"X-CSRF-Token": csrf}
            )
            assert del_r.status_code == 409
            body = del_r.json()
            assert body.get("code") == "policy_in_use"
            assert "r-past-001" in body.get("used_by_runs", [])

            # Withdraw succeeds and keeps the bytes intact
            w_r = tc.post(
                f"/api/admin/policies/{entry.sha256}/withdraw", headers={"X-CSRF-Token": csrf}
            )
            assert w_r.status_code == 200
            assert w_r.json()["status"] == "withdrawn"
            assert store.pdf_path(entry.sha256).is_file()
    finally:
        config.get_settings.cache_clear()


def test_save_parse_activates_policy_by_default_and_preserves_withdrawn(tmp_path: Path) -> None:
    store = PolicyStore(tmp_path / "policy_store")
    entry, _ = store.register_upload(
        _minimal_pdf(b"auto-active"),
        name="Auto Active Policy",
        filename="auto.pdf",
        uploaded_by="admin",
        make_active=False,
    )
    assert entry.status != "active"
    rec = DocumentRecord(
        document_id="POL-AUTO",
        doc_type=DocType.POLICY,
        title="Auto Active Policy",
        effective_date=None,
        pdf_sha256=entry.sha256,
        storage_path=str(store.pdf_path(entry.sha256)),
        relation="new",
        relates_to=[],
        page_count=1,
        ocr_page_count=0,
        is_scanned_doc=False,
        failed_page_count=0,
        failed_pages=[],
        ingested_at="2026-12-27T07:00:00+00:00",
    )
    reg = ClauseRegistry(
        document_id="POL-AUTO",
        clauses=[
            Clause(
                clause_id="POL-AUTO::1",
                document_id="POL-AUTO",
                heading_path=[],
                text="Policy clause text.",
                fragments=[],
                page_start=1,
                page_end=1,
                char_start=0,
                char_end=19,
            )
        ],
        full_text="Policy clause text.",
    )
    store.index_path(entry.sha256).write_bytes(b"sqlite-placeholder")
    store.save_parse(entry.sha256, rec, reg, embedding_backend="test")
    assert store.get(entry.sha256).status == "active"  # type: ignore[union-attr]

    # Withdrawn policy stays withdrawn even if re-saved
    store.withdraw(entry.sha256)
    store.save_parse(entry.sha256, rec, reg, embedding_backend="test")
    assert store.get(entry.sha256).status == "withdrawn"  # type: ignore[union-attr]
