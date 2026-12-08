from dataclasses import dataclass

import pymupdf

from src.contracts.enums import PageBucket
from src.docintel.events import EventCallback, emit_event
from src.docintel.signals import PageSignals, measure


@dataclass(frozen=True)
class RouterConfig:
    """Centralised thresholds for the 9-rule page routing decision ladder."""

    empty_max_chars: int = 20
    min_thin_vectors_outlined: int = 12
    max_garble_ratio: float = 0.15
    min_chars_for_alnum_check: int = 30
    min_alnum_ratio: float = 0.30
    poor_text_max_chars: int = 120
    min_image_coverage: float = 0.08
    min_text_coverage: float = 0.02
    region_min_area_fraction: float = 0.05
    scanned_doc_fraction: float = 0.80


@dataclass(frozen=True)
class PageDecision:
    """Routing outcome and OCR region boxes for a single PDF page."""

    page: int
    bucket: PageBucket
    reason: str
    ocr_regions: list[tuple[float, float, float, float]]


def _full_page_region(page: pymupdf.Page) -> list[tuple[float, float, float, float]]:
    rect = page.rect
    return [(float(rect.x0), float(rect.y0), float(rect.x1), float(rect.y1))]


def _large_image_regions(
    page: pymupdf.Page,
    min_area_fraction: float,
) -> list[tuple[float, float, float, float]]:
    page_rect = page.rect
    page_area = page_rect.width * page_rect.height
    if page_area <= 0:
        return _full_page_region(page)

    regions: list[tuple[float, float, float, float]] = []
    for img in page.get_image_info():
        bbox = img.get("bbox")
        if bbox is None:
            continue
        clipped = pymupdf.Rect(bbox) & page_rect
        if clipped.is_empty:
            continue
        if (clipped.width * clipped.height) / page_area >= min_area_fraction:
            regions.append(
                (float(clipped.x0), float(clipped.y0), float(clipped.x1), float(clipped.y1))
            )

    return regions or _full_page_region(page)


def route(
    signals: PageSignals,
    page: pymupdf.Page,
    config: RouterConfig | None = None,
) -> PageDecision:
    """Classify one page using the ordered 9-rule decision ladder."""
    cfg = config or RouterConfig()

    if (
        signals.char_count < cfg.empty_max_chars
        and signals.image_count == 0
        and signals.thin_vector_count < cfg.min_thin_vectors_outlined
    ):
        return PageDecision(
            page=signals.page,
            bucket=PageBucket.EMPTY,
            reason="blank or negligible content",
            ocr_regions=[],
        )

    if signals.char_count == 0 and signals.thin_vector_count >= cfg.min_thin_vectors_outlined:
        return PageDecision(
            page=signals.page,
            bucket=PageBucket.OCR_NEEDED,
            reason="outlined text",
            ocr_regions=_full_page_region(page),
        )

    if signals.char_count == 0 and signals.image_count > 0:
        return PageDecision(
            page=signals.page,
            bucket=PageBucket.OCR_NEEDED,
            reason="image-only page",
            ocr_regions=_large_image_regions(page, cfg.region_min_area_fraction),
        )

    if signals.garble_ratio > cfg.max_garble_ratio:
        return PageDecision(
            page=signals.page,
            bucket=PageBucket.OCR_NEEDED,
            reason="garbled text layer",
            ocr_regions=_full_page_region(page),
        )

    if (
        signals.char_count > cfg.min_chars_for_alnum_check
        and signals.alnum_ratio < cfg.min_alnum_ratio
    ):
        return PageDecision(
            page=signals.page,
            bucket=PageBucket.OCR_NEEDED,
            reason="bad encoding",
            ocr_regions=_full_page_region(page),
        )

    if (
        signals.char_count < cfg.poor_text_max_chars
        and signals.image_coverage >= cfg.min_image_coverage
    ):
        return PageDecision(
            page=signals.page,
            bucket=PageBucket.OCR_NEEDED,
            reason="text-poor, image-dominated",
            ocr_regions=_large_image_regions(page, cfg.region_min_area_fraction),
        )

    if signals.image_coverage >= cfg.min_image_coverage:
        return PageDecision(
            page=signals.page,
            bucket=PageBucket.HYBRID,
            reason="good text plus a big image",
            ocr_regions=_large_image_regions(page, cfg.region_min_area_fraction),
        )

    if (
        signals.text_coverage < cfg.min_text_coverage
        and signals.char_count < cfg.poor_text_max_chars
    ):
        return PageDecision(
            page=signals.page,
            bucket=PageBucket.OCR_NEEDED,
            reason="almost no text coverage",
            ocr_regions=_full_page_region(page),
        )

    return PageDecision(
        page=signals.page,
        bucket=PageBucket.TEXT_ONLY,
        reason="trustworthy native text",
        ocr_regions=[],
    )


def measure_and_route_document(
    doc: pymupdf.Document,
    config: RouterConfig | None = None,
    on_event: EventCallback | None = None,
) -> tuple[list[PageSignals], list[PageDecision]]:
    """Measure all pages, then classify all pages in stage order."""
    cfg = config or RouterConfig()
    signals_list: list[PageSignals] = []
    for page in doc:
        page_num = int(page.number) + 1
        emit_event(on_event, "measure", "started", "measuring signals", page=page_num)
        sig = measure(page)
        emit_event(
            on_event,
            "measure",
            "completed",
            f"chars={sig.char_count} t_cov={sig.text_coverage:.3f} i_cov={sig.image_coverage:.3f}",
            page=sig.page,
        )
        signals_list.append(sig)

    decisions: list[PageDecision] = []
    for page, sig in zip(doc, signals_list, strict=True):
        emit_event(on_event, "route", "started", "evaluating ladder", page=sig.page)
        decision = route(sig, page, config=cfg)
        emit_event(
            on_event,
            "route",
            "completed",
            f"{decision.bucket.value}: {decision.reason}",
            page=decision.page,
        )
        decisions.append(decision)
    return signals_list, decisions


def route_document(
    doc: pymupdf.Document,
    config: RouterConfig | None = None,
    on_event: EventCallback | None = None,
) -> list[PageDecision]:
    """Measure signals and route every page in a PyMuPDF document."""
    _, decisions = measure_and_route_document(doc, config=config, on_event=on_event)
    return decisions


def is_scanned_document(
    decisions: list[PageDecision],
    config: RouterConfig | None = None,
) -> bool:
    """Return True when strictly more than 80% of pages require full/primary OCR."""
    if not decisions:
        return False
    cfg = config or RouterConfig()
    ocr_pages = sum(1 for d in decisions if d.bucket is PageBucket.OCR_NEEDED)
    return (ocr_pages / len(decisions)) > cfg.scanned_doc_fraction
