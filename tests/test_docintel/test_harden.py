import time
from pathlib import Path

import numpy as np
import pymupdf
import pytest

from src.contracts.enums import DocType
from src.docintel.api import run_layer2_pipeline
from src.docintel.events import PipelineEvent
from src.docintel.ocr.base import OcrResult
from src.docintel.ocr.cache import OcrCache, compute_ocr_cache_key
from src.docintel.ocr.cascade import OcrCascade

FIXTURE_RBI = Path("tests/fixtures/track_a/pdfs/rbi_prepayment_charges.pdf")


class _CountingEngine:
    def __init__(self, name: str = "rapidocr", delay: float = 0.0) -> None:
        self.name = name
        self.delay = delay
        self.calls = 0

    def run(
        self,
        img: np.ndarray,
        region: tuple[float, float, float, float],
    ) -> list[OcrResult]:
        self.calls += 1
        if self.delay > 0:
            time.sleep(self.delay)
        return [
            OcrResult(
                text="1 | Brass | Haryana | Jagadhari",
                bbox=region,
                confidence=0.97,
            )
        ]


def test_ocr_cache_key_and_warm_hit_skips_engine(tmp_path: Path) -> None:
    img = np.full((80, 120, 3), 255, dtype=np.uint8)
    region = (10.0, 10.0, 110.0, 70.0)

    k1 = compute_ocr_cache_key(img, region, "rapidocr")
    k2 = compute_ocr_cache_key(img, region, "rapidocr")
    k_diff_engine = compute_ocr_cache_key(img, region, "paddle-ppstructure-v3")
    k_diff_region = compute_ocr_cache_key(img, (10.0, 10.0, 100.0, 70.0), "rapidocr")

    assert len(k1) == 64
    assert k1 == k2
    assert k1 != k_diff_engine
    assert k1 != k_diff_region

    cache = OcrCache(cache_dir=tmp_path / "ocr_cache")
    primary = _CountingEngine("rapidocr")
    fallback = _CountingEngine("paddle-ppstructure-v3")
    cascade = OcrCascade(primary=primary, fallback=fallback, cache=cache)

    res1, eng1 = cascade.run(img, region)
    assert eng1 == "rapidocr"
    assert primary.calls == 1
    assert len(list((tmp_path / "ocr_cache").glob("*.json"))) == 1

    # Second identical call hits disk cache with zero engine invocations.
    res2, eng2 = cascade.run(img, region)
    assert eng2 == "rapidocr"
    assert res2 == res1
    assert primary.calls == 1


def test_per_page_watchdog_skips_slow_page_and_continues(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pdf_path = tmp_path / "two_page_scan.pdf"
    doc = pymupdf.open()
    for pno in range(2):
        page = doc.new_page(width=400, height=400)
        if pno == 1:
            page.insert_text((40, 60), "Clean born digital second page text with enough words")
        else:
            # Draw >= 15 thin vector lines with 0 chars -> outlined text -> OCR_NEEDED
            for i in range(15):
                page.draw_line((20, 20 + i * 10), (300, 20 + i * 10), width=1.0)
    doc.save(pdf_path)
    doc.close()

    slow_cascade = OcrCascade(
        primary=_CountingEngine("rapidocr", delay=0.5),
        fallback=_CountingEngine("paddle-ppstructure-v3"),
    )
    monkeypatch.setattr("src.docintel.api.create_cascade", lambda: slow_cascade)
    monkeypatch.setattr("src.docintel.api.should_preprocess", lambda _d, _s: False)

    events: list[PipelineEvent] = []
    artifacts = run_layer2_pipeline(
        pdf_path,
        DocType.CIRCULAR,
        on_event=events.append,
        page_timeout_seconds=0.05,
        raise_on_ocr_escalation=False,
    )

    assert artifacts.record.page_count == 2
    assert artifacts.record.failed_page_count == 1
    assert artifacts.record.failed_pages == [1]
    assert any(
        e.stage == "ocr" and e.status == "skipped" and "watchdog" in e.detail.lower()
        for e in events
    )
    assert "Clean born digital second page text" in artifacts.registry.full_text


def test_large_document_processes_page_by_page() -> None:
    # 161-page RBI 170MD fixture processes cleanly without retaining per-page pixmaps.
    artifacts = run_layer2_pipeline(FIXTURE_RBI, DocType.CIRCULAR, page_timeout_seconds=10.0)
    assert artifacts.record.page_count == 161
    assert artifacts.record.ocr_page_count == 0
    assert artifacts.record.is_scanned_doc is False
    assert len(artifacts.registry.clauses) > 500
