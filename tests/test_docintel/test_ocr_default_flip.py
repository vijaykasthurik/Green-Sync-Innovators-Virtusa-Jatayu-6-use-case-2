"""Tests P190-P194 for default flip to ocria-nano, licences, and fallback warnings."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts.run_pipeline import run_end_to_end
from scripts.track_b_e2e import _StrictTrackingClient, _TestControlledOpenAI
from src.audit.c6 import AuditLog
from src.contracts.enums import DocType
from src.docintel.api import run_layer2_pipeline, track_a_audit_context
from src.docintel.ocr.cascade import (
    FALLBACK_CURRENCY_WARNING,
    OCR_BACKEND_LICENCES,
    create_cascade,
    get_ocr_backend_licence,
)
from src.docintel.ocr.ocria import check_ocria_weights
from src.knowledge.profile import synthetic_kvb_profile
from tests.test_docintel.test_ocria_engine import _make_clean_scanned_pdf


def _require_ocria_weights() -> None:
    avail = check_ocria_weights()
    if not avail.available:
        pytest.skip(f"not_run_missing_dependency: {avail.reason}")


def test_p190_default_config_weights_absent_falls_to_rapidocr_and_completes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("OCR_BACKEND", raising=False)
    monkeypatch.delenv("OCR_PRIMARY", raising=False)
    empty_local = tmp_path / "no_weights"
    empty_local.mkdir()
    monkeypatch.setenv("LOCALAPPDATA", str(empty_local))

    pdf_path = _make_clean_scanned_pdf(tmp_path, "p190_absent.pdf")
    audit = AuditLog(db_path=tmp_path / "p190_audit.db")
    with track_a_audit_context(audit, "tr-p190"):
        artifacts = run_layer2_pipeline(pdf_path, DocType.CIRCULAR)

    assert artifacts.ocr_backend == "rapidocr"
    assert artifacts.ocr_backend_licence == "Apache-2.0"
    assert artifacts.used_fallback is True
    assert artifacts.fallback_reason and "weights absent" in artifacts.fallback_reason
    assert artifacts.ocr_traces[1][0].fell_back is True
    assert artifacts.ocr_traces[1][0].fallback_reason
    assert any("weights absent" in f for f in artifacts.ocr_traces[1][0].gate_failures)
    assert any("weights absent" in w for w in artifacts.record.warnings)
    events = audit.list_events("tr-p190")
    assert any(
        ev["action"] == "ocr"
        and ev["outcome"] == "fallback"
        and "weights absent" in str(ev["payload"].get("detail", ""))
        for ev in events
    )
    audit.close()


@pytest.mark.ocria_weights
def test_p191_default_config_weights_present_sets_ocr_backend_ocria_nano(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("OCR_BACKEND", raising=False)
    monkeypatch.delenv("OCR_PRIMARY", raising=False)
    _require_ocria_weights()

    artifacts = run_layer2_pipeline(
        "tests/fixtures/track_a/pdfs/rbi_msme_amendment_2026_scanned.pdf",
        DocType.CIRCULAR,
    )
    assert artifacts.ocr_backend == "ocria-nano"
    assert artifacts.ocr_backend_licence == "modified-OpenRAIL-M"
    assert artifacts.used_fallback is False
    assert artifacts.ocr_traces[1][0].ocr_backend == "ocria-nano"
    assert artifacts.ocr_traces[1][0].ocr_backend_licence == "modified-OpenRAIL-M"

    # Also verify run_pipeline artefact carries ocr_backend and ocr_backend_licence (0 live LLM).
    profile_path = tmp_path / "profile.json"
    profile_path.write_text(synthetic_kvb_profile().model_dump_json(), encoding="utf-8")
    out_json = tmp_path / "p191_artifact.json"

    class _StubTrackingClient(_StrictTrackingClient):
        def __init__(self, slot, config, **kwargs):
            super().__init__(
                slot,
                config,
                client=_TestControlledOpenAI(lambda _: json.dumps({"obligations": []})),
                use_cache=False,
                records=kwargs.get("records"),
            )

    from config.settings import settings

    monkeypatch.setattr("scripts.run_pipeline._StrictTrackingClient", _StubTrackingClient)
    monkeypatch.setattr(
        "scripts.run_pipeline.settings",
        settings.model_copy(update={"storage_dir": tmp_path / "storage"}),
    )
    artifact = run_end_to_end(
        "tests/fixtures/track_a/pdfs/rbi_msme_amendment_2026_scanned.pdf",
        profile_path,
        out_path=out_json,
        offline=True,
    )
    assert artifact["ocr_backend"] == "ocria-nano"
    assert artifact["ocr_backend_licence"] == "modified-OpenRAIL-M"
    assert artifact["used_fallback"] is False
    assert artifact["ocr_fallback_reason"] is None
    assert all(p["ocr_backend"] == "ocria-nano" for p in artifact["ocr_pages"])
    assert all(p["fallback_reason"] is None for p in artifact["ocr_pages"])


def test_p192_ocr_backend_licence_lookup_table_for_all_three_backends(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert OCR_BACKEND_LICENCES == {
        "ocria-nano": "modified-OpenRAIL-M",
        "rapidocr": "Apache-2.0",
        "doctr": "Apache-2.0",
    }
    assert get_ocr_backend_licence("ocria-nano") == "modified-OpenRAIL-M"
    assert get_ocr_backend_licence("rapidocr") == "Apache-2.0"
    assert get_ocr_backend_licence("doctr") == "Apache-2.0"
    with pytest.raises(KeyError):
        get_ocr_backend_licence("unknown-ocr")

    pdf_path = _make_clean_scanned_pdf(tmp_path, "p192_licence.pdf")
    for backend, expected_licence in (
        ("rapidocr", "Apache-2.0"),
        ("doctr", "Apache-2.0"),
    ):
        monkeypatch.setenv("OCR_BACKEND", backend)
        art = run_layer2_pipeline(pdf_path, DocType.CIRCULAR)
        assert art.ocr_backend in (backend, "rapidocr", "doctr")
        assert art.ocr_backend_licence == expected_licence


def test_p193_fallback_on_ocr_page_emits_currency_warning_in_page_and_record(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("OCR_BACKEND", raising=False)
    monkeypatch.delenv("OCR_PRIMARY", raising=False)
    empty_local = tmp_path / "empty_weights"
    empty_local.mkdir()
    monkeypatch.setenv("LOCALAPPDATA", str(empty_local))

    expected_warn = (
        "fallback OCR path has known currency-symbol corruption on scanned content; "
        "amounts on this page are lower confidence"
    )
    assert FALLBACK_CURRENCY_WARNING == expected_warn

    pdf_path = _make_clean_scanned_pdf(tmp_path, "p193_fb_warn.pdf")
    artifacts = run_layer2_pipeline(pdf_path, DocType.CIRCULAR)

    page_trace = artifacts.ocr_traces[1][0]
    assert page_trace.used_fallback is True
    assert page_trace.fallback_reason
    assert expected_warn in page_trace.quality_warnings
    assert expected_warn in artifacts.record.warnings


def test_p194_ocr_backend_rapidocr_env_selects_rapid_primary_no_code_edit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OCR_BACKEND", "rapidocr")
    cascade = create_cascade(use_cache=False)
    assert cascade.primary.name == "rapidocr"
    assert cascade.fallback.name == "doctr"

    pdf_path = _make_clean_scanned_pdf(tmp_path, "p194_rapid_env.pdf")
    artifacts = run_layer2_pipeline(pdf_path, DocType.CIRCULAR)
    assert artifacts.ocr_backend == "rapidocr"
    assert artifacts.ocr_backend_licence == "Apache-2.0"
