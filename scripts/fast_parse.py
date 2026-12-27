"""Parse a born-digital PDF through Layer 2 without the OCR cascade.

Only the router's OCR regions are dropped, in this process. Native extraction, header
stripping and the segmenter run exactly as they do for any upload.
"""

from __future__ import annotations

import dataclasses
from typing import Any

from src.contracts.enums import DocType
from src.docintel import api

_route = api.measure_and_route_document
skipped_pages: list[int] = []


def _without_ocr(doc: Any, **kwargs: Any):
    signals, decisions = _route(doc, **kwargs)
    skipped_pages[:] = [d.page for d in decisions if d.ocr_regions]
    return signals, [dataclasses.replace(d, ocr_regions=[]) for d in decisions]


def parse(pdf_path: str):
    """(record, registry, pages that had a region only OCR could read)."""
    api.measure_and_route_document = _without_ocr
    try:
        record, registry = api.process_document(pdf_path, DocType.POLICY)
    finally:
        api.measure_and_route_document = _route
    return record, registry, list(skipped_pages)
