from collections import Counter
from pathlib import Path

import pymupdf
import pytest

from src.contracts.enums import PageBucket
from src.docintel.router import (
    PageDecision,
    RouterConfig,
    is_scanned_document,
    route,
    route_document,
)
from src.docintel.signals import PageSignals

FIXTURE_KVB = Path("tests/fixtures/track_a/pdfs/kvb_msme_policy.pdf")
FIXTURE_SCANNED = Path("tests/fixtures/track_a/pdfs/scanned_sample.pdf")


class _StubPage:
    def __init__(
        self,
        width: float = 600.0,
        height: float = 800.0,
        images: list[dict] | None = None,
    ) -> None:
        self.rect = pymupdf.Rect(0.0, 0.0, width, height)
        self._images = images or []

    def get_image_info(self) -> list[dict]:
        return self._images


def _sig(**overrides) -> PageSignals:
    defaults = {
        "page": 1,
        "char_count": 500,
        "text_coverage": 0.40,
        "image_count": 0,
        "image_coverage": 0.0,
        "garble_ratio": 0.0,
        "alnum_ratio": 0.90,
        "thin_vector_count": 0,
        "native_table_count": 0,
        "rotation": 0,
    }
    defaults.update(overrides)
    return PageSignals(**defaults)


def test_kvb_policy_routing() -> None:
    doc = pymupdf.open(FIXTURE_KVB)
    try:
        decisions = route_document(doc)
    finally:
        doc.close()

    buckets = Counter(d.bucket for d in decisions)
    assert buckets[PageBucket.TEXT_ONLY] == 24
    assert buckets[PageBucket.OCR_NEEDED] == 1
    assert buckets[PageBucket.HYBRID] == 0
    assert buckets[PageBucket.EMPTY] == 0

    ocr_page = next(d for d in decisions if d.bucket is PageBucket.OCR_NEEDED)
    assert ocr_page.page == 25
    assert len(ocr_page.ocr_regions) == 1
    assert decisions[0].bucket is PageBucket.TEXT_ONLY
    assert is_scanned_document(decisions) is False
    assert all(d.reason and not d.reason.replace(".", "").isdigit() for d in decisions)


def test_scanned_sample_routing() -> None:
    doc = pymupdf.open(FIXTURE_SCANNED)
    try:
        decisions = route_document(doc)
    finally:
        doc.close()

    assert len(decisions) == 1
    assert decisions[0].bucket is PageBucket.OCR_NEEDED
    assert decisions[0].reason == "image-only page"
    assert len(decisions[0].ocr_regions) == 1
    assert is_scanned_document(decisions) is True


@pytest.mark.parametrize(
    ("overrides", "expected_bucket", "expected_reason"),
    [
        (
            {"char_count": 10, "text_coverage": 0.01, "image_count": 0, "thin_vector_count": 3},
            PageBucket.EMPTY,
            "blank or negligible content",
        ),
        (
            {"char_count": 0, "text_coverage": 0.0, "image_count": 0, "thin_vector_count": 25},
            PageBucket.OCR_NEEDED,
            "outlined text",
        ),
        (
            {"char_count": 0, "text_coverage": 0.0, "image_count": 1, "image_coverage": 0.50},
            PageBucket.OCR_NEEDED,
            "image-only page",
        ),
        (
            {"char_count": 600, "garble_ratio": 0.20, "image_count": 0, "image_coverage": 0.0},
            PageBucket.OCR_NEEDED,
            "garbled text layer",
        ),
        (
            {"char_count": 80, "alnum_ratio": 0.25, "image_count": 0, "image_coverage": 0.0},
            PageBucket.OCR_NEEDED,
            "bad encoding",
        ),
        (
            {"char_count": 90, "text_coverage": 0.04, "image_count": 1, "image_coverage": 0.50},
            PageBucket.OCR_NEEDED,
            "text-poor, image-dominated",
        ),
        (
            {"char_count": 1200, "text_coverage": 0.45, "image_count": 2, "image_coverage": 0.30},
            PageBucket.HYBRID,
            "good text plus a big image",
        ),
        (
            {"char_count": 35, "text_coverage": 0.01, "image_count": 0, "image_coverage": 0.0},
            PageBucket.OCR_NEEDED,
            "almost no text coverage",
        ),
        (
            {"char_count": 183, "text_coverage": 0.08, "image_count": 2, "image_coverage": 0.049},
            PageBucket.TEXT_ONLY,
            "trustworthy native text",
        ),
    ],
)
def test_ladder_rules_in_order(
    overrides: dict,
    expected_bucket: PageBucket,
    expected_reason: str,
) -> None:
    page = _StubPage(
        images=[
            {"bbox": (0.0, 0.0, 60.0, 60.0)},  # 0.75% tiny logo
            {"bbox": (50.0, 100.0, 550.0, 500.0)},  # ~41.7% big image
        ]
        if overrides.get("image_count", 0) > 0
        else []
    )
    decision = route(_sig(**overrides), page)  # type: ignore[arg-type]
    assert decision.bucket is expected_bucket
    assert decision.reason == expected_reason
    if expected_bucket is PageBucket.HYBRID:
        assert decision.ocr_regions == [(50.0, 100.0, 550.0, 500.0)]
    elif expected_bucket in (PageBucket.EMPTY, PageBucket.TEXT_ONLY):
        assert decision.ocr_regions == []
    else:
        assert len(decision.ocr_regions) >= 1


def test_is_scanned_document_boundary_and_custom_config() -> None:
    assert is_scanned_document([]) is False

    # Exactly 80% (4 of 5) must be False (requires > 80%).
    exactly_80 = [
        PageDecision(page=i, bucket=PageBucket.OCR_NEEDED, reason="scan", ocr_regions=[])
        for i in range(1, 5)
    ] + [PageDecision(page=5, bucket=PageBucket.TEXT_ONLY, reason="native", ocr_regions=[])]
    assert is_scanned_document(exactly_80) is False

    over_80 = exactly_80 + [
        PageDecision(page=6, bucket=PageBucket.OCR_NEEDED, reason="scan", ocr_regions=[])
    ]
    assert is_scanned_document(over_80) is True

    strict_cfg = RouterConfig(max_garble_ratio=0.05)
    decision = route(_sig(garble_ratio=0.08), _StubPage(), config=strict_cfg)  # type: ignore[arg-type]
    assert decision.bucket is PageBucket.OCR_NEEDED
    assert decision.reason == "garbled text layer"
