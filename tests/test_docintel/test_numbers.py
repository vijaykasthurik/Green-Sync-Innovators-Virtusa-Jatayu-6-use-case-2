from pathlib import Path

import cv2
import numpy as np
import pymupdf
import pytest

from src.docintel.numbers import (
    DoubleReadStatus,
    double_read,
    find_numeric_spans,
    parse_indian_number,
    sanity_check,
    verify_ocr_numbers,
)
from src.docintel.ocr.base import OcrResult

FIXTURE_KVB = Path("tests/fixtures/track_a/pdfs/kvb_msme_policy.pdf")


class _StubNumEngine:
    def __init__(self, name: str, text: str, confidence: float) -> None:
        self.name = name
        self._text = text
        self._confidence = confidence
        self.calls = 0

    def run(
        self,
        img: np.ndarray,
        region: tuple[float, float, float, float],
    ) -> list[OcrResult]:
        self.calls += 1
        return [
            OcrResult(
                text=self._text,
                bbox=region,
                confidence=self._confidence,
            )
        ]


def _make_amount_img(label: str = "Rs 20 lakh") -> np.ndarray:
    img = np.full((80, 260, 3), 255, dtype=np.uint8)
    cv2.putText(img, label, (12, 50), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 0), 2)
    return img


def test_find_numeric_spans_matches_kvb_page_6_and_categories() -> None:
    sample = "Cap ₹20 lakh at 0.20% valid till 31.003.2028 for 1,00,000 units across 60 rows"
    spans = find_numeric_spans(sample)
    extracted = [text for _, _, text in spans]
    assert "₹20 lakh" in extracted
    assert "0.20%" in extracted
    assert "31.003.2028" in extracted
    assert "1,00,000" in extracted
    assert "60" in extracted

    doc = pymupdf.open(FIXTURE_KVB)
    try:
        p6_text = doc[5].get_text()
    finally:
        doc.close()

    p6_spans = [text for _, _, text in find_numeric_spans(p6_text)]
    assert "₹10 lakh" in p6_spans
    assert "₹15 crore" in p6_spans
    assert "31.003.2028" in p6_spans


def test_double_read_disagree_routes_to_human_regardless_of_confidence() -> None:
    img = _make_amount_img()
    a = _StubNumEngine("paddle-ppstructure-v3", "₹20 lakh", confidence=0.99)
    b = _StubNumEngine("rapidocr", "₹20 crore", confidence=0.65)

    res = double_read(img, a, b)
    assert res.status is DoubleReadStatus.DISAGREE
    assert res.status.name == "DISAGREE"
    assert res.requires_human is True
    assert res.route_to == "human_queue"
    assert res.resolved_value is None

    # Reverse confidence dominance — still DISAGREE, never resolved by confidence.
    a2 = _StubNumEngine("paddle-ppstructure-v3", "₹20 lakh", confidence=0.60)
    b2 = _StubNumEngine("rapidocr", "₹20 crore", confidence=0.99)
    res2 = double_read(img, a2, b2)
    assert res2.status is DoubleReadStatus.DISAGREE
    assert res2.requires_human is True
    assert res2.resolved_value is None


def test_double_read_agree_checks_sanity() -> None:
    img = _make_amount_img()
    good_a = _StubNumEngine("a", "₹20 lakh", confidence=0.95)
    good_b = _StubNumEngine("b", "₹ 20 lakh", confidence=0.93)
    ok = double_read(img, good_a, good_b)
    assert ok.status is DoubleReadStatus.AGREE
    assert ok.sanity_problems == []
    assert ok.requires_human is False
    assert ok.route_to == "accepted"
    assert ok.resolved_value is not None

    bad_a = _StubNumEngine("a", "31.003.2028", confidence=0.97)
    bad_b = _StubNumEngine("b", "31.003.2028", confidence=0.96)
    flagged = double_read(img, bad_a, bad_b)
    assert flagged.status is DoubleReadStatus.AGREE
    assert len(flagged.sanity_problems) >= 1
    assert flagged.requires_human is True
    assert flagged.route_to == "human_queue"
    assert flagged.resolved_value is None


def test_sanity_check_rules_and_indian_grouping() -> None:
    assert sanity_check("₹20 lakh") == []
    assert sanity_check("₹15 crore") == []
    assert sanity_check("₹1,00,000") == []
    assert sanity_check("60") == []
    assert sanity_check("0.20%") == []
    assert sanity_check("100%") == []
    assert sanity_check("31.03.2028") == []
    assert sanity_check("1,00,000") == []

    assert parse_indian_number("1,00,000") == pytest.approx(100000.0)
    assert parse_indian_number("12,34,567.50") == pytest.approx(1234567.5)

    assert len(sanity_check("₹20")) >= 1
    assert len(sanity_check("125%")) >= 1
    assert len(sanity_check("-1%")) >= 1
    assert len(sanity_check("0.2O%")) >= 1
    assert len(sanity_check("31.003.2028")) >= 1
    assert len(sanity_check("31.02.2028")) >= 1
    assert len(sanity_check("1,00,00")) >= 1


def test_only_numeric_spans_go_through_two_engines() -> None:
    img = np.full((120, 400, 3), 255, dtype=np.uint8)
    prose_only = [
        OcrResult(
            text="Collateral free loan to MSE units", bbox=(0.0, 0.0, 400.0, 40.0), confidence=0.95
        )
    ]
    a = _StubNumEngine("a", "unused", 0.99)
    b = _StubNumEngine("b", "unused", 0.99)
    verifications = verify_ocr_numbers(img, prose_only, a, b)
    assert verifications == []
    assert a.calls == 0
    assert b.calls == 0

    with_number = [
        OcrResult(text="Limit up to ₹20 lakh", bbox=(0.0, 40.0, 400.0, 80.0), confidence=0.95)
    ]
    a2 = _StubNumEngine("a", "₹20 lakh", 0.96)
    b2 = _StubNumEngine("b", "₹20 crore", 0.94)
    verifications2 = verify_ocr_numbers(img, with_number, a2, b2)
    assert len(verifications2) == 1
    assert verifications2[0].result.status is DoubleReadStatus.DISAGREE
    assert a2.calls == 1
    assert b2.calls == 1
