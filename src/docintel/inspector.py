import sys
from collections import Counter
from dataclasses import dataclass
from html import escape
from pathlib import Path

import pymupdf

from src.contracts.clause import ClauseRegistry
from src.contracts.enums import DocType, PageBucket, SourceKind
from src.contracts.fragment import TextFragment
from src.docintel.api import OcrTraceEntry, build_context_pack, run_layer2_pipeline
from src.docintel.events import EventCallback, PipelineEvent, emit_event
from src.docintel.router import PageDecision, RouterConfig
from src.docintel.signals import PageSignals


@dataclass(frozen=True)
class InspectionResult:
    """Complete Layer 2 inspection snapshot produced from real pipeline work."""

    pdf_path: str
    page_count: int
    is_scanned_doc: bool
    signals: list[PageSignals]
    decisions: list[PageDecision]
    page_sizes: dict[int, tuple[float, float]]
    page_fragments: dict[int, list[TextFragment]]
    ocr_traces: dict[int, list[OcrTraceEntry]]
    registry: ClauseRegistry | None
    events: list[PipelineEvent]
    elapsed_seconds: float


def inspect_document(
    pdf_path: str | Path,
    config: RouterConfig | None = None,
    on_event: EventCallback | None = None,
) -> InspectionResult:
    """Run the full Layer 2 pipeline and emit real PipelineEvents for CLI and UI."""
    path = Path(pdf_path)
    if not path.is_file():
        emit_event(on_event, "load", "started", f"opening {path.name}")
        emit_event(on_event, "load", "failed", f"missing file: {path}")
        raise FileNotFoundError(f"PDF not found: {path}")

    events: list[PipelineEvent] = []

    def _forward(ev: PipelineEvent) -> None:
        events.append(ev)
        if on_event is not None:
            on_event(ev)

    artifacts = run_layer2_pipeline(
        pdf_path=path,
        doc_type=DocType.POLICY,
        on_event=_forward,
        config=config,
        raise_on_ocr_escalation=False,
    )

    if artifacts.registry.clauses:
        emit_event(_forward, "pack", "started", "building sample ContextPack")
        pack = build_context_pack(artifacts.registry, [artifacts.registry.clauses[0].clause_id])
        emit_event(_forward, "pack", "completed", f"pack={pack.pack_id}")
    else:
        emit_event(_forward, "pack", "skipped", "no clauses segmented")

    return InspectionResult(
        pdf_path=str(path),
        page_count=artifacts.record.page_count,
        is_scanned_doc=artifacts.record.is_scanned_doc,
        signals=artifacts.signals,
        decisions=artifacts.decisions,
        page_sizes=artifacts.page_sizes,
        page_fragments=artifacts.page_fragments,
        ocr_traces=artifacts.ocr_traces,
        registry=artifacts.registry,
        events=events,
        elapsed_seconds=artifacts.elapsed_seconds,
    )


def render_page_png_bytes(pdf_path: str | Path, page_number: int, dpi: int = 120) -> bytes:
    """Render a single 1-based PDF page to PNG bytes without caching whole documents."""
    doc = pymupdf.open(pdf_path)
    try:
        page = doc[page_number - 1]
        pix = page.get_pixmap(dpi=dpi)
        return pix.tobytes("png")
    finally:
        doc.close()


def build_page_overlay_svg(
    width: float,
    height: float,
    fragments: list[TextFragment],
    ocr_regions: list[tuple[float, float, float, float]],
) -> str:
    """Build an SVG overlay in PDF-point top-left coordinates for fragments and OCR regions."""
    parts = [
        f'<svg class="page-overlay" viewBox="0 0 {width:.2f} {height:.2f}" '
        f'preserveAspectRatio="none" xmlns="http://www.w3.org/2000/svg">'
    ]

    for idx, region in enumerate(ocr_regions):
        x0, y0, x1, y1 = region
        w = max(0.5, x1 - x0)
        h = max(0.5, y1 - y0)
        label = escape(f"OCR region #{idx + 1} | bbox=({x0:.1f}, {y0:.1f}, {x1:.1f}, {y1:.1f})")
        parts.append(
            f'<g class="bbox-group ocr-region">'
            f'<rect x="{x0:.2f}" y="{y0:.2f}" width="{w:.2f}" height="{h:.2f}" '
            f'fill="rgba(248, 81, 73, 0.08)" stroke="#f85149" stroke-width="1.6" '
            f'stroke-dasharray="5 3" />'
            f"<title>{label}</title>"
            f"</g>"
        )

    for frag in fragments:
        x0, y0, x1, y1 = frag.bbox
        w = max(0.5, x1 - x0)
        h = max(0.5, y1 - y0)
        is_ocr = frag.source is SourceKind.OCR
        cls = "fragment-ocr" if is_ocr else "fragment-native"
        stroke = "#f85149" if is_ocr else "#2ea043"
        fill = "rgba(248, 81, 73, 0.07)" if is_ocr else "rgba(46, 160, 67, 0.06)"
        dash = ' stroke-dasharray="4 2"' if is_ocr else ""
        preview = frag.text.replace("\n", " ")[:180]
        tip = escape(
            f"[{frag.source.value}] conf={frag.confidence:.2f} blk={frag.block_index} | {preview}"
        )
        parts.append(
            f'<g class="bbox-group {cls}" data-source="{frag.source.value}" '
            f'data-conf="{frag.confidence:.3f}" data-idx="{frag.block_index}">'
            f'<rect x="{x0:.2f}" y="{y0:.2f}" width="{w:.2f}" height="{h:.2f}" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="1.1"{dash} />'
            f"<title>{tip}</title>"
            f"</g>"
        )

    parts.append("</svg>")
    return "\n".join(parts)


def format_fragment_source_label(fragment: TextFragment) -> str:
    """Format human-readable source type (distinguishing NATIVE vs OCR engine)."""
    if fragment.source is SourceKind.OCR:
        return f"OCR ({fragment.ocr_engine})" if fragment.ocr_engine else "OCR"
    return "NATIVE"


def format_fragment_metadata(fragment: TextFragment, order_index: int | None = None) -> str:
    """Format page, source, confidence, and bbox provenance for one fragment."""
    idx = fragment.block_index if order_index is None else order_index
    x0, y0, x1, y1 = fragment.bbox
    return (
        f"#{idx + 1} | page {fragment.page} | {format_fragment_source_label(fragment)} | "
        f"conf={fragment.confidence:.2f} | bbox=({x0:.1f}, {y0:.1f}, {x1:.1f}, {y1:.1f})"
    )


def assemble_page_extracted_text(
    fragments: list[TextFragment],
    include_metadata: bool = False,
) -> str:
    """Join one page's fragments in original reading order with optional provenance headers."""
    if not fragments:
        return ""
    if not include_metadata:
        return "\n".join(frag.text for frag in fragments)
    blocks = [
        f"[{format_fragment_metadata(frag, idx)}]\n{frag.text}"
        for idx, frag in enumerate(fragments)
    ]
    return "\n\n".join(blocks)


def assemble_document_extracted_text(
    page_fragments: dict[int, list[TextFragment]],
    page_count: int,
    include_metadata: bool = False,
) -> str:
    """Assemble complete extracted raw text across all PDF pages in ascending page order."""
    sections: list[str] = []
    for pno in range(1, page_count + 1):
        frags = page_fragments.get(pno, [])
        header = f"=== Page {pno} ({len(frags)} fragment(s)) ==="
        body = assemble_page_extracted_text(frags, include_metadata=include_metadata)
        sections.append(f"{header}\n{body}" if body else f"{header}\n(no extracted text)")
    return "\n\n".join(sections)


def format_cli_summary(result: InspectionResult) -> str:
    """Format a compact monospace summary of routing buckets and OCR pages."""
    counts = Counter(d.bucket for d in result.decisions)
    ocr_pages = [d for d in result.decisions if d.bucket is PageBucket.OCR_NEEDED]
    hybrid_pages = [d for d in result.decisions if d.bucket is PageBucket.HYBRID]
    lines = [
        f"Document : {result.pdf_path}",
        f"Summary  : {result.page_count} pages | scanned_doc={result.is_scanned_doc} "
        f"| elapsed={result.elapsed_seconds:.2f}s",
        (
            "Buckets  : "
            f"TEXT_ONLY={counts[PageBucket.TEXT_ONLY]} "
            f"HYBRID={counts[PageBucket.HYBRID]} "
            f"OCR_NEEDED={counts[PageBucket.OCR_NEEDED]} "
            f"EMPTY={counts[PageBucket.EMPTY]}"
        ),
    ]
    if ocr_pages:
        lines.append("OCR pages:")
        for d in ocr_pages:
            traces = result.ocr_traces.get(d.page, [])
            trace_info = (
                f" engines={[t.engine for t in traces]} gate={[t.gate_passed for t in traces]}"
                if traces
                else ""
            )
            lines.append(f"  - page {d.page}: {d.reason} regions={len(d.ocr_regions)}{trace_info}")
    if hybrid_pages:
        lines.append("Hybrid pages:")
        for d in hybrid_pages:
            lines.append(f"  - page {d.page}: {d.reason} regions={len(d.ocr_regions)}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint subscribing directly to PipelineEvent stream."""
    args = argv if argv is not None else sys.argv[1:]
    if not args:
        print("Usage: python -m src.docintel.inspector <pdf_path>", file=sys.stderr)
        return 2

    def _on_event(ev: PipelineEvent) -> None:
        if ev.status in ("completed", "failed") and ev.stage in (
            "load",
            "route",
            "ocr",
            "segment",
            "pack",
        ):
            page_tag = f"p{ev.page:02d}" if ev.page is not None else "doc"
            ts = ev.timestamp.strftime("%H:%M:%S")
            print(f"[{ts}] {ev.stage:<13} {page_tag:<4} {ev.status:<9} {ev.detail}")

    result = inspect_document(args[0], on_event=_on_event)
    print()
    print(format_cli_summary(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
