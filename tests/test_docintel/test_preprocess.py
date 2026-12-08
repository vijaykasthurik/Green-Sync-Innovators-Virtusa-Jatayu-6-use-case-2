from pathlib import Path

import cv2
import numpy as np
import pymupdf
import pytest

from src.contracts.enums import PageBucket
from src.docintel.preprocess import (
    crop_borders,
    denoise,
    deskew,
    detect_rotation,
    estimate_skew_angle,
    prepare,
    render,
    should_preprocess,
)
from src.docintel.router import PageDecision

FIXTURE_KVB = Path("tests/fixtures/track_a/pdfs/kvb_msme_policy.pdf")
FIXTURE_SCANNED = Path("tests/fixtures/track_a/pdfs/scanned_sample.pdf")


def test_detect_rotation_90_on_rotated_fixture_page() -> None:
    doc = pymupdf.open(FIXTURE_KVB)
    try:
        page = doc[1]
        page.set_rotation(90)
        img = render(page, dpi=150)
    finally:
        doc.close()

    assert detect_rotation(img) == 90


@pytest.mark.parametrize("angle", [0, 180, 270])
def test_detect_rotation_other_angles(angle: int) -> None:
    doc = pymupdf.open(FIXTURE_SCANNED)
    try:
        page = doc[0]
        page.set_rotation(angle)
        img = render(page, dpi=150)
    finally:
        doc.close()

    assert detect_rotation(img) == angle


def test_deskew_corrects_small_skew_and_clamps_extreme_angles() -> None:
    # Build synthetic image with clean horizontal text lines skewed by +6 degrees.
    canvas = np.full((500, 700), 255, dtype=np.uint8)
    for y in range(100, 400, 45):
        cv2.putText(
            canvas,
            "RBI PREPAYMENT CONCESSION CLAUSE 9H",
            (60, y),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.8,
            0,
            2,
            cv2.LINE_AA,
        )
    center = (350.0, 250.0)
    mat = cv2.getRotationMatrix2D(center, 6.0, 1.0)
    skewed = cv2.warpAffine(canvas, mat, (700, 500), borderValue=255)

    fixed = deskew(skewed)
    assert fixed.shape == skewed.shape
    # After deskewing, horizontal projection variance should increase toward upright text lines.
    orig_row_var = float(np.var((255 - skewed).mean(axis=1)))
    fixed_row_var = float(np.var((255 - fixed).mean(axis=1)))
    assert fixed_row_var > orig_row_var

    # Extreme 30-degree tilt: deskew clamps to +-15 degrees, leaving ~15 degrees residual tilt.
    mat_30 = cv2.getRotationMatrix2D(center, 30.0, 1.0)
    skewed_30 = cv2.warpAffine(canvas, mat_30, (700, 500), borderValue=255)
    clamped = deskew(skewed_30, max_angle=15.0)
    assert clamped.shape == skewed_30.shape
    assert abs(estimate_skew_angle(clamped)) > 10.0


def test_denoise_and_crop_borders_on_scanned_sample() -> None:
    doc = pymupdf.open(FIXTURE_SCANNED)
    try:
        img = render(doc[0], dpi=150)
    finally:
        doc.close()

    cropped = crop_borders(img)
    assert cropped.shape[0] <= img.shape[0]
    assert cropped.shape[1] <= img.shape[1]
    assert cropped.shape[0] > 100 and cropped.shape[1] > 100

    cleaned = denoise(cropped)
    assert cleaned.ndim == 2
    assert cleaned.dtype == np.uint8
    assert set(np.unique(cleaned)).issubset({0, 255})


def test_prepare_checks_page_rotation_and_skips_clean_born_digital(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Should only run on scanned documents or untrustworthy low-text OCR_NEEDED pages.
    text_dec = PageDecision(
        page=1, bucket=PageBucket.TEXT_ONLY, reason="trustworthy native text", ocr_regions=[]
    )
    hybrid_dec = PageDecision(
        page=2, bucket=PageBucket.HYBRID, reason="good text plus a big image", ocr_regions=[]
    )
    kvb_p25_dec = PageDecision(
        page=25, bucket=PageBucket.OCR_NEEDED, reason="text-poor, image-dominated", ocr_regions=[]
    )
    scan_dec = PageDecision(
        page=1, bucket=PageBucket.OCR_NEEDED, reason="image-only page", ocr_regions=[]
    )

    assert should_preprocess(text_dec, is_scanned_doc=False) is False
    assert should_preprocess(hybrid_dec, is_scanned_doc=False) is False
    assert should_preprocess(kvb_p25_dec, is_scanned_doc=False) is False
    assert should_preprocess(scan_dec, is_scanned_doc=True) is True
    assert should_preprocess(text_dec, is_scanned_doc=True) is True

    # When page.rotation != 0, prepare() must NOT invoke image-based detect_rotation().
    called = False

    def _boom(_img: np.ndarray) -> int:
        nonlocal called
        called = True
        return 0

    monkeypatch.setattr("src.docintel.preprocess.detect_rotation", _boom)

    doc = pymupdf.open(FIXTURE_SCANNED)
    try:
        page = doc[0]
        page.set_rotation(90)
        out = prepare(page, dpi=150)
    finally:
        doc.close()

    assert called is False
    assert out.ndim == 2
    assert out.dtype == np.uint8

    # With rotation == 0 on a scanned page, prepare() runs full chain at 300 dpi cleanly.
    doc0 = pymupdf.open(FIXTURE_SCANNED)
    try:
        out_300 = prepare(doc0[0])
    finally:
        doc0.close()
    assert out_300.ndim == 2
    assert out_300.shape[0] > 1500 and out_300.shape[1] > 1500
