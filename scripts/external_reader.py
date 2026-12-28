"""Parse a policy PDF without this project's OCR. Text that only OCR could read comes from a
transcription file written outside this project.

Native text, header stripping and the segmenter run exactly as for any upload. Nothing in
src/docintel is changed; two names are swapped for the length of one call, in this process.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from src.contracts.enums import DocType, SourceKind
from src.contracts.fragment import TextFragment
from src.docintel import api

ENGINE = "external:antigravity"
WARNING = "read outside this project; confidence was not measured"


def _no_nul(value: Any) -> Any:
    """Postgres cannot store U+0000, which some PDFs hold in place of a character. It becomes
    U+FFFD, the "unreadable character" sign: one for one, so every clause position still fits."""
    if isinstance(value, str):
        return value.replace("\x00", "\ufffd")
    if isinstance(value, dict):
        return {k: _no_nul(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return type(value)(_no_nul(v) for v in value)
    return value


def parse(pdf_path: str, transcription: Path | None = None) -> tuple[Any, Any, list[int]]:
    """(record, registry, pages with a region that nobody transcribed)."""
    pages: dict[int, list[str]] = {}
    if transcription is not None and transcription.is_file():
        data = json.loads(transcription.read_text(encoding="utf-8"))
        pages = {int(p): lines for p, lines in data["pages"].items()}
    unread: list[int] = []

    def regions(work_img: Any, decision: Any, cascade: Any) -> tuple[list, list, list]:
        if decision.page not in pages:
            unread.append(decision.page)
            return [], [], []
        # An empty list means a reader looked and the picture holds no words, such as a logo.
        lines = [ln.strip() for ln in pages[decision.page] if ln.strip()]
        # The router's box around the whole unread area is the only position that is known.
        x0 = min(r[0] for r in decision.ocr_regions)
        y0 = min(r[1] for r in decision.ocr_regions)
        x1 = max(r[2] for r in decision.ocr_regions)
        y1 = max(r[3] for r in decision.ocr_regions)
        return (
            [
                TextFragment(
                    text=line,
                    page=decision.page,
                    bbox=(x0, y0, x1, y1),
                    source=SourceKind.OCR,
                    confidence=0.0,
                    ocr_engine=ENGINE,
                    block_index=i,
                    warnings=(WARNING,),
                    low_confidence=True,
                )
                for i, line in enumerate(lines)
            ],
            [],
            [],
        )

    kept = api._run_ocr_regions, api.create_cascade
    api._run_ocr_regions = regions
    api.create_cascade = lambda *a, **k: SimpleNamespace(primary=SimpleNamespace(name=ENGINE))
    try:
        record, registry = api.process_document(pdf_path, DocType.POLICY)
    finally:
        api._run_ocr_regions, api.create_cascade = kept
    record = type(record).model_validate(_no_nul(record.model_dump()))
    registry = type(registry).model_validate(_no_nul(registry.model_dump()))
    return record, registry, sorted(set(unread))
