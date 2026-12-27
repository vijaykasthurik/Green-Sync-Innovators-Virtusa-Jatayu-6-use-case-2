"""Tests for partial OCR failure tolerance, concurrency determinism, and live blocks."""

from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest

from src.contracts.enums import DocType
from src.contracts.rule import RuleStatus, RuleVersion
from src.docintel.api import run_layer2_pipeline
from src.docintel.ocr.base import OcrResult
from src.docintel.ocr.cascade import OcrCascade, OcrEngine
from src.rollout.ledger import Ledger
from src.rollout.service import StageRefused, change_stage
from src.store.rules import RuleStore


class _PageAwareOcrEngine(OcrEngine):
    """Fake OCR engine that returns clean text or empty text depending on call count."""

    name = "fake_ocr"

    def __init__(self, fail_every: int | None = None) -> None:
        self._calls = 0
        self._fail_every = fail_every

    def is_available(self) -> bool:
        return True

    def run(self, image, region=None) -> list[OcrResult]:
        self._calls += 1
        if self._fail_every is not None and self._calls % self._fail_every == 0:
            return []
        return [
            OcrResult(
                text="2. Collateral Limit\nBanks shall not require collateral up to Rs. 20 lakh.",
                bbox=(72.0, 72.0, 500.0, 140.0),
                confidence=0.95,
            )
        ]


def _make_mixed_pdf(tmp_path: Path, *, scanned_pages: int = 1) -> Path:
    path = tmp_path / "mixed.pdf"
    doc = pymupdf.open()
    p1 = doc.new_page()
    p1.insert_text(
        (72, 72),
        "1. Application\nThese instructions apply to all MSE borrowers under the MSMED Act, 2006.\n"
        * 4,
    )
    for idx in range(scanned_pages):
        # Image-only page (no text layer -> routed to OCR_NEEDED)
        p = doc.new_page()
        pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 200, 200), False)
        pix.set_rect(pix.irect, (255, 255, 255))
        p.insert_image(pymupdf.Rect(50, 50, 450, 450), pixmap=pix)
        _ = idx
    doc.save(path)
    doc.close()
    return path


def test_partial_unreadable_page_does_not_abort_readable_pages(tmp_path: Path, monkeypatch) -> None:
    pdf_path = _make_mixed_pdf(tmp_path, scanned_pages=1)
    eng = _PageAwareOcrEngine(fail_every=1)
    cascade = OcrCascade(primary=eng, fallback=eng)
    monkeypatch.setattr("src.docintel.api.create_cascade", lambda **kw: cascade)

    art = run_layer2_pipeline(pdf_path, DocType.CIRCULAR, raise_on_ocr_escalation=True)
    assert len(art.registry.clauses) >= 1
    assert art.record.failed_pages == [2]
    assert art.record.failed_page_count == 1
    assert any("empty OCR" in w for w in art.record.warnings)


def test_concurrent_ocr_pages_preserve_clause_order(tmp_path: Path, monkeypatch) -> None:
    pdf_path = _make_mixed_pdf(tmp_path, scanned_pages=3)
    eng = _PageAwareOcrEngine()
    cascade = OcrCascade(primary=eng, fallback=eng)
    monkeypatch.setattr("src.docintel.api.create_cascade", lambda **kw: cascade)
    art1 = run_layer2_pipeline(pdf_path, DocType.CIRCULAR)
    art2 = run_layer2_pipeline(pdf_path, DocType.CIRCULAR)
    assert [c.clause_id for c in art1.registry.clauses] == [
        c.clause_id for c in art2.registry.clauses
    ]
    assert [c.text for c in art1.registry.clauses] == [c.text for c in art2.registry.clauses]


def test_rule_from_incomplete_extraction_cannot_reach_live(tmp_path: Path, monkeypatch) -> None:
    rstore = RuleStore(tmp_path / "rules.sqlite3")
    ledger = Ledger(tmp_path / "ledger.sqlite3")
    rv = RuleVersion(
        rule_id="RULE-TEST-INCOMPLETE",
        version=1,
        status=RuleStatus.DRAFT,
        description="Test rule",
        dsl="IF borrower_class == 'MSE' THEN require_collateral = FALSE",
        action="prohibit",
        subject="Collateral",
        linked_policy_clause="KVB-MSME-POLICY::para-1",
        source_run="run-incomplete-1",
        created_at="2026-12-27T00:00:00Z",
        created_by="analyst",
    )
    rstore.create_draft(rv, actor="analyst", role="analyst")
    rstore.set_status(
        "RULE-TEST-INCOMPLETE",
        1,
        RuleStatus.SHADOW,
        actor="admin",
        actor_role="admin",
        gates_passed={"validators": True, "backtest": True, "selftest": True, "impact": True},
        gates_source="server",
    )
    from types import SimpleNamespace

    monkeypatch.setattr(
        "src.rollout.service.check_issues",
        lambda rule_id, version: SimpleNamespace(blocks=False, reason=None, status="clear"),
    )
    monkeypatch.setattr(
        "src.rollout.service._source_run_incomplete_reason",
        lambda rule: "source extraction for run run-incomplete-1 was incomplete",
    )
    with pytest.raises(StageRefused) as exc_info:
        change_stage(
            rstore,
            ledger,
            "RULE-TEST-INCOMPLETE",
            5,
            actor="admin",
            actor_role="admin",
            reason="Attempt promotion",
        )
    assert "incomplete" in str(exc_info.value)
