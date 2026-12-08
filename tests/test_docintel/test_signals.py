from dataclasses import FrozenInstanceError
from pathlib import Path
from types import SimpleNamespace

import pymupdf
import pytest

from src.docintel.signals import PageSignals, measure

FIXTURE_KVB = Path("tests/fixtures/track_a/pdfs/kvb_msme_policy.pdf")
FIXTURE_SCANNED = Path("tests/fixtures/track_a/pdfs/scanned_sample.pdf")


def test_kvb_page_25_and_page_1_signals() -> None:
    doc = pymupdf.open(FIXTURE_KVB)
    try:
        p1 = measure(doc[0])
        p24 = measure(doc[23])
        p25 = measure(doc[24])
    finally:
        doc.close()

    assert isinstance(p1, PageSignals)
    assert p1.page == 1
    assert p1.text_coverage == pytest.approx(0.08, abs=0.02)
    assert p1.image_count == 2
    assert p1.image_coverage == pytest.approx(0.05, abs=0.02)
    assert p1.garble_ratio == 0.0
    assert p1.alnum_ratio > 0.80

    assert p24.page == 24
    assert p24.native_table_count >= 1

    assert p25.page == 25
    assert p25.char_count == pytest.approx(105, abs=10)
    assert p25.text_coverage == pytest.approx(0.04, abs=0.015)
    assert p25.image_count == 1
    assert p25.image_coverage == pytest.approx(0.60, abs=0.05)
    assert p25.native_table_count == 0


def test_scanned_sample_signals() -> None:
    doc = pymupdf.open(FIXTURE_SCANNED)
    try:
        p1 = measure(doc[0])
    finally:
        doc.close()

    assert p1.page == 1
    assert p1.char_count == 0
    assert p1.text_coverage == 0.0
    assert p1.image_count == 1
    assert p1.image_coverage > 0.50
    assert p1.garble_ratio == 0.0
    assert p1.alnum_ratio == 0.0


def test_page_signals_is_frozen() -> None:
    doc = pymupdf.open(FIXTURE_SCANNED)
    try:
        sig = measure(doc[0])
    finally:
        doc.close()

    with pytest.raises(FrozenInstanceError):
        sig.char_count = 999  # type: ignore[misc]


def test_offpage_image_clipped_and_image_blocks_excluded_from_text() -> None:
    page_rect = pymupdf.Rect(0, 0, 100, 100)

    class StubPage:
        number = 0
        rect = page_rect
        rotation = 0

        def get_text(self, mode: str = "text"):
            if mode == "blocks":
                # (x0, y0, x1, y1, text, block_no, block_type)
                return [
                    (0, 0, 50, 20, "Hello", 0, 0),
                    (0, 20, 100, 100, "<image>", 1, 1),
                ]
            return "Hello\n"

        def get_image_info(self):
            # Extends outside page bounds (-100..200) -> clipped area must be 100x100 = 1.0
            return [{"bbox": (-100, -100, 200, 200)}]

        def get_drawings(self):
            return [{"rect": pymupdf.Rect(10, 10, 90, 11)}]

        def find_tables(self):
            raise RuntimeError("malformed table stream")

    sig = measure(StubPage())  # type: ignore[arg-type]
    assert sig.page == 1
    assert sig.char_count == 5
    assert sig.text_coverage == pytest.approx(0.10)
    assert sig.image_count == 1
    assert sig.image_coverage == pytest.approx(1.0)
    assert sig.thin_vector_count == 1
    assert sig.native_table_count == 0


def test_garble_and_mojibake_ratios() -> None:
    page_rect = pymupdf.Rect(0, 0, 200, 200)

    class BadTextPage:
        number = 2
        rect = page_rect
        rotation = 90

        def get_text(self, mode: str = "text"):
            if mode == "blocks":
                return [(0, 0, 100, 40, "\ufffd\ufffd\ufffd\ufffd$$$$!!!!@@@@####", 0, 0)]
            return "\ufffd\ufffd\ufffd\ufffd$$$$!!!!@@@@####"

        def get_image_info(self):
            return []

        def get_drawings(self):
            return [{"rect": pymupdf.Rect(0, 0, 1, 50)}]

        def find_tables(self):
            return SimpleNamespace(tables=[])

    sig = measure(BadTextPage())  # type: ignore[arg-type]
    assert sig.page == 3
    assert sig.garble_ratio == pytest.approx(4 / 20)
    assert sig.alnum_ratio == 0.0
    assert sig.thin_vector_count == 1
    assert sig.rotation == 90
