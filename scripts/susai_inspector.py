"""Dark-first Track A Stage Inspector subscribing to PipelineEvent stream.

Run with:
    streamlit run scripts/susai_inspector.py
"""

from __future__ import annotations

import base64
import time
from collections import Counter
from html import escape
from pathlib import Path

import streamlit as st

from src.contracts.enums import PageBucket, SourceKind
from src.contracts.fragment import TextFragment
from src.docintel.events import STAGE_ORDER, PipelineEvent
from src.docintel.inspector import (
    InspectionResult,
    assemble_document_extracted_text,
    assemble_page_extracted_text,
    build_page_overlay_svg,
    format_fragment_source_label,
    inspect_document,
    render_page_png_bytes,
)

_FIXTURES_DIR = Path("tests/fixtures/track_a/pdfs")
_UPLOAD_CACHE_DIR = Path("storage/track_a/inspector_uploads")

_BUCKET_META: dict[PageBucket, tuple[str, str, str]] = {
    PageBucket.TEXT_ONLY: ("#2ea043", "T", "■ TXT"),
    PageBucket.HYBRID: ("#d29922", "H", "◧ HYB"),
    PageBucket.OCR_NEEDED: ("#f85149", "O", "▲ OCR"),
    PageBucket.EMPTY: ("#6e7681", "E", "□ EMP"),
}

_BASE_CSS = """
<style>
  :root {
    --bg: #0d1117;
    --panel: #141920;
    --panel-alt: #1a2029;
    --border: #27303d;
    --text: #e6edf3;
    --muted: #8b95a5;
    --accent: #58a6ff;
    --sans: Inter, "Segoe UI", system-ui, sans-serif;
    --mono: "JetBrains Mono", "Cascadia Code", Consolas, monospace;
  }

  html, body, [data-testid="stAppViewContainer"], [data-testid="stHeader"] {
    background-color: var(--bg);
    color: var(--text);
    font-family: var(--sans);
    font-weight: 400;
  }

  [data-testid="stSidebar"] {
    background-color: var(--panel);
    border-right: 1px solid var(--border);
  }

  .block-container {
    padding-top: 1.25rem;
    padding-bottom: 2rem;
    max-width: 1480px;
  }

  h1, h2, h3, .stMarkdown p {
    font-family: var(--sans);
    font-weight: 500;
    letter-spacing: -0.01em;
  }

  .op-header {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    border-bottom: 1px solid var(--border);
    padding-bottom: 0.55rem;
    margin-bottom: 0.75rem;
  }
  .op-title {
    font-size: 1.05rem;
    font-weight: 500;
    color: var(--text);
  }
  .op-meta {
    font-family: var(--mono);
    font-size: 0.78rem;
    color: var(--muted);
    font-variant-numeric: tabular-nums;
  }

  .stage-bar {
    display: grid;
    grid-template-columns: repeat(9, minmax(0, 1fr));
    gap: 4px;
    margin-bottom: 0.75rem;
  }
  .stage-cell {
    background: var(--panel);
    border: 1px solid var(--border);
    border-left: 3px solid var(--border);
    padding: 0.35rem 0.45rem;
    font-family: var(--mono);
    font-size: 0.72rem;
    transition: border-color 180ms ease-out, background-color 180ms ease-out;
  }
  .stage-cell.done {
    border-left-color: #2ea043;
    color: var(--text);
  }
  .stage-cell.active {
    border-left-color: var(--accent);
    background: var(--panel-alt);
    color: var(--text);
    animation: active-pulse 1.2s ease-out infinite;
  }
  .stage-cell.skipped {
    border-left-color: #3a4351;
    color: var(--muted);
  }
  .stage-cell.failed {
    border-left-color: #f85149;
    color: #f85149;
  }
  .stage-name {
    display: block;
    font-weight: 500;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .stage-stat {
    display: block;
    color: var(--muted);
    font-size: 0.68rem;
    font-variant-numeric: tabular-nums;
  }

  @keyframes active-pulse {
    0%, 100% { border-left-color: #58a6ff; }
    50% { border-left-color: #2c5282; }
  }

  .panel-box {
    background: var(--panel);
    border: 1px solid var(--border);
    padding: 0.65rem 0.8rem;
    margin-bottom: 0.75rem;
  }
  .panel-label {
    font-size: 0.74rem;
    font-weight: 500;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: var(--muted);
    margin-bottom: 0.45rem;
  }

  .bucket-legend {
    display: flex;
    gap: 1rem;
    font-family: var(--mono);
    font-size: 0.74rem;
    color: var(--muted);
    margin-bottom: 0.4rem;
    flex-wrap: wrap;
  }
  .legend-item {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
  }
  .legend-swatch {
    width: 10px;
    height: 10px;
    display: inline-block;
  }

  .kv-table, .dense-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 0.78rem;
  }
  .kv-table td, .dense-table th, .dense-table td {
    padding: 0.28rem 0.45rem;
    border-bottom: 1px solid var(--border);
  }
  .kv-table td.k {
    color: var(--muted);
    text-align: left;
    font-weight: 400;
  }
  .kv-table td.v {
    font-family: var(--mono);
    font-variant-numeric: tabular-nums;
    text-align: right;
    color: var(--text);
  }
  .dense-table th {
    text-align: left;
    color: var(--muted);
    font-weight: 500;
    background: var(--panel-alt);
    position: sticky;
    top: 0;
  }
  .dense-table th.num, .dense-table td.num {
    text-align: right;
    font-family: var(--mono);
    font-variant-numeric: tabular-nums;
  }
  .dense-table td.mono {
    font-family: var(--mono);
  }
  .dense-table tr.selected-row {
    background: #1c2533;
  }

  .reason-box {
    font-family: var(--mono);
    font-size: 0.8rem;
    background: var(--bg);
    border: 1px solid var(--border);
    padding: 0.45rem 0.6rem;
    color: var(--text);
    margin-top: 0.35rem;
  }

  div[data-testid="stButton"] button {
    border-radius: 2px;
    font-family: var(--mono);
    font-weight: 500;
    font-size: 0.75rem;
    padding: 0.25rem 0.45rem;
    min-height: 2rem;
    border: 1px solid var(--border);
    background: var(--panel);
    color: var(--text);
    transition: border-color 160ms ease-out, background-color 160ms ease-out;
  }
  div[data-testid="stButton"] button:hover {
    border-color: var(--accent);
  }

  .page-section-hdr {
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.5rem;
    background: var(--panel-alt);
    border: 1px solid var(--border);
    padding: 0.45rem 0.65rem;
    margin: 0.45rem 0;
    font-family: var(--mono);
    font-size: 0.76rem;
    color: var(--text);
  }
  .frag-card {
    background: var(--panel);
    border: 1px solid var(--border);
    padding: 0.5rem 0.65rem;
    margin-bottom: 0.45rem;
  }
  .frag-card-native {
    border-left: 3px solid #2ea043;
  }
  .frag-card-ocr {
    border-left: 3px dashed #f85149;
    background: #18141c;
  }
  .frag-meta-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.55rem;
    font-family: var(--mono);
    font-size: 0.73rem;
    color: var(--muted);
    margin-bottom: 0.35rem;
    font-variant-numeric: tabular-nums;
  }
  .src-badge {
    display: inline-block;
    padding: 0.08rem 0.38rem;
    font-size: 0.7rem;
    font-weight: 600;
    border-radius: 2px;
  }
  .src-badge-native {
    background: rgba(46, 160, 67, 0.16);
    color: #56d364;
    border: 1px solid #2ea043;
  }
  .src-badge-ocr {
    background: rgba(248, 81, 73, 0.16);
    color: #ff7b72;
    border: 1px solid #f85149;
  }
  .frag-raw-text {
    margin: 0;
    padding: 0.45rem 0.55rem;
    background: var(--bg);
    border: 1px solid var(--border);
    font-family: var(--mono);
    font-size: 0.78rem;
    line-height: 1.45;
    white-space: pre-wrap;
    word-break: break-word;
    color: var(--text);
  }

  @media (prefers-reduced-motion: reduce) {
    * {
      animation: none !important;
      transition: none !important;
    }
  }
</style>
"""


def _render_stage_bar(
    stage_states: dict[str, tuple[str, str]],
    active_stage: str | None,
    elapsed_s: float,
) -> str:
    cells: list[str] = []
    for stage in STAGE_ORDER:
        status, stat_text = stage_states.get(stage, ("pending", "waiting"))
        cls = "stage-cell"
        if stage == active_stage and status == "started":
            cls += " active"
        elif status == "completed":
            cls += " done"
        elif status == "skipped":
            cls += " skipped"
        elif status == "failed":
            cls += " failed"
        cells.append(
            f'<div class="{cls}">'
            f'<span class="stage-name">{escape(stage)}</span>'
            f'<span class="stage-stat">{escape(stat_text)}</span>'
            f"</div>"
        )
    return (
        f'<div class="panel-box">'
        f'<div class="op-header" style="margin-bottom:0.45rem;">'
        f'<span class="panel-label" style="margin:0;">Pipeline Stages (real progress)</span>'
        f'<span class="op-meta">elapsed {elapsed_s:.2f}s</span>'
        f"</div>"
        f'<div class="stage-bar">{"".join(cells)}</div>'
        f"</div>"
    )


def _page_strip_button_css(result: InspectionResult, selected_page: int) -> str:
    rules = ["<style>"]
    for d in result.decisions:
        color, _, _ = _BUCKET_META[d.bucket]
        border = "#58a6ff" if d.page == selected_page else color
        bg = "#1f2937" if d.page == selected_page else "#141920"
        rules.append(
            f".st-key-pg_{d.page} button {{"
            f" border-color: {border} !important;"
            f" border-top: 3px solid {color} !important;"
            f" background-color: {bg} !important;"
            f" padding: 0.15rem 0.1rem !important;"
            f" line-height: 1.15 !important;"
            f"}}"
        )
    rules.append("</style>")
    return "\n".join(rules)


def _sync_selected_page_from_text_tab() -> None:
    picked = st.session_state.get("extracted_text_page")
    if picked is not None:
        st.session_state["selected_page"] = int(picked)


def _render_page_fragments_html(
    page_num: int,
    fragments: list[TextFragment],
    bucket: PageBucket,
) -> str:
    native_count = sum(1 for f in fragments if f.source is SourceKind.NATIVE)
    ocr_count = sum(1 for f in fragments if f.source is SourceKind.OCR)
    total_chars = sum(len(f.text) for f in fragments)
    parts = [
        f'<div class="page-section-hdr">'
        f"<span>Page {page_num} · {escape(bucket.value.upper())}</span>"
        f'<span class="op-meta">native={native_count} | ocr={ocr_count} | '
        f"fragments={len(fragments)} | chars={total_chars}</span>"
        f"</div>"
    ]
    if not fragments:
        parts.append(
            f'<div class="panel-box"><div class="op-meta">'
            f"Page {page_num} has no extracted fragments ({escape(bucket.value)})."
            f"</div></div>"
        )
        return "\n".join(parts)

    for order_idx, frag in enumerate(fragments):
        is_ocr = frag.source is SourceKind.OCR
        card_cls = "frag-card-ocr" if is_ocr else "frag-card-native"
        badge_cls = "src-badge-ocr" if is_ocr else "src-badge-native"
        badge_prefix = "▲" if is_ocr else "■"
        src_label = format_fragment_source_label(frag)
        x0, y0, x1, y1 = frag.bbox
        parts.append(
            f'<div class="frag-card {card_cls}">'
            f'<div class="frag-meta-row">'
            f'<span class="src-badge {badge_cls}">{badge_prefix} {escape(src_label)}</span>'
            f"<span>#{order_idx + 1} (blk={frag.block_index})</span>"
            f"<span>Page {frag.page}</span>"
            f"<span>Source: {escape(frag.source.value)}</span>"
            f"<span>Confidence: {frag.confidence:.2f}</span>"
            f"<span>BBox: ({x0:.1f}, {y0:.1f}, {x1:.1f}, {y1:.1f})</span>"
            f"</div>"
            f'<pre class="frag-raw-text">{escape(frag.text)}</pre>'
            f"</div>"
        )
    return "\n".join(parts)


def _render_extracted_text_tab(result: InspectionResult, selected_page: int) -> None:
    ctrl_page, ctrl_scope, ctrl_meta, ctrl_dl = st.columns([1.3, 1.3, 1.5, 1.0])
    with ctrl_page:
        st.selectbox(
            "Page",
            options=list(range(1, result.page_count + 1)),
            key="extracted_text_page",
            on_change=_sync_selected_page_from_text_tab,
            format_func=lambda p: (
                f"Page {p} · {result.decisions[p - 1].bucket.value} "
                f"({len(result.page_fragments.get(p, []))} frags)"
            ),
        )
    with ctrl_scope:
        scope = st.radio(
            "View scope",
            options=["Selected page", "All pages"],
            horizontal=True,
            key="extracted_text_scope",
        )
    with ctrl_meta:
        include_meta = st.checkbox(
            "Include provenance tags in copy text",
            value=False,
            key="extracted_text_with_meta",
        )

    if scope == "All pages":
        copy_text = assemble_document_extracted_text(
            result.page_fragments,
            result.page_count,
            include_metadata=include_meta,
        )
        dl_suffix = "all_pages"
    else:
        copy_text = assemble_page_extracted_text(
            result.page_fragments.get(selected_page, []),
            include_metadata=include_meta,
        )
        dl_suffix = f"page_{selected_page}"

    with ctrl_dl:
        st.download_button(
            "Download .txt",
            data=copy_text or "",
            file_name=f"{Path(result.pdf_path).stem}_{dl_suffix}_extracted.txt",
            mime="text/plain",
            disabled=not bool(copy_text),
            use_container_width=True,
            key="extracted_text_download",
        )

    st.markdown(
        '<div class="panel-box" style="margin-bottom:0.4rem;">'
        '<div class="op-header" style="margin-bottom:0;">'
        '<span class="panel-label" style="margin:0;">Copy Raw Extracted Text</span>'
        '<span class="op-meta">Click the top-right copy icon on the block below '
        "or download .txt</span>"
        "</div></div>",
        unsafe_allow_html=True,
    )
    if copy_text:
        st.code(copy_text, language="text")
    else:
        st.info(f"No extracted text on page {selected_page}.")

    st.markdown(
        '<div class="panel-box" style="margin-top:0.5rem; margin-bottom:0.35rem;">'
        '<div class="op-header" style="margin-bottom:0;">'
        '<span class="panel-label" style="margin:0;">Fragments in Original Reading Order</span>'
        '<span class="op-meta">solid green = NATIVE | dashed red = OCR</span>'
        "</div></div>",
        unsafe_allow_html=True,
    )
    if scope == "All pages":
        sections = [
            _render_page_fragments_html(
                pno,
                result.page_fragments.get(pno, []),
                result.decisions[pno - 1].bucket,
            )
            for pno in range(1, result.page_count + 1)
        ]
        st.markdown(
            f'<div style="max-height: 760px; overflow-y: auto;">{"".join(sections)}</div>',
            unsafe_allow_html=True,
        )
    else:
        html = _render_page_fragments_html(
            selected_page,
            result.page_fragments.get(selected_page, []),
            result.decisions[selected_page - 1].bucket,
        )
        st.markdown(html, unsafe_allow_html=True)


def _render_page_viewer_html(
    png_bytes: bytes,
    width: float,
    height: float,
    fragments: list[TextFragment],
    ocr_regions: list[tuple[float, float, float, float]],
) -> str:
    b64 = base64.b64encode(png_bytes).decode("ascii")
    svg = build_page_overlay_svg(width, height, fragments, ocr_regions)

    hover_boxes: list[str] = []
    for idx, region in enumerate(ocr_regions):
        x0, y0, x1, y1 = region
        left = (x0 / width) * 100.0
        top = (y0 / height) * 100.0
        w_pct = max(0.3, ((x1 - x0) / width) * 100.0)
        h_pct = max(0.3, ((y1 - y0) / height) * 100.0)
        tip = escape(f"OCR region #{idx + 1} | bbox=({x0:.1f}, {y0:.1f}, {x1:.1f}, {y1:.1f})")
        hover_boxes.append(
            f'<div class="hover-box region-box" '
            f'style="left:{left:.3f}%;top:{top:.3f}%;width:{w_pct:.3f}%;height:{h_pct:.3f}%;">'
            f'<div class="bbox-tip">{tip}</div></div>'
        )

    for frag in fragments:
        x0, y0, x1, y1 = frag.bbox
        left = (x0 / width) * 100.0
        top = (y0 / height) * 100.0
        w_pct = max(0.3, ((x1 - x0) / width) * 100.0)
        h_pct = max(0.3, ((y1 - y0) / height) * 100.0)
        preview = frag.text.replace("\n", " ")[:180]
        tip = escape(
            f"{frag.source.value} | conf={frag.confidence:.2f} | blk={frag.block_index} | {preview}"
        )
        cls = "ocr-box" if frag.source is SourceKind.OCR else "native-box"
        hover_boxes.append(
            f'<div class="hover-box {cls}" '
            f'style="left:{left:.3f}%;top:{top:.3f}%;width:{w_pct:.3f}%;height:{h_pct:.3f}%;">'
            f'<div class="bbox-tip">{tip}</div></div>'
        )

    return f"""<!DOCTYPE html>
<html>
<head>
<style>
  html, body {{
    margin: 0;
    padding: 0;
    background: #0d1117;
    color: #e6edf3;
    font-family: "JetBrains Mono", Consolas, monospace;
  }}
  .canvas-wrap {{
    position: relative;
    width: 100%;
    border: 1px solid #27303d;
    background: #ffffff;
  }}
  .page-img {{
    display: block;
    width: 100%;
    height: auto;
  }}
  .page-overlay {{
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    pointer-events: none;
  }}
  .hover-box {{
    position: absolute;
    box-sizing: border-box;
    cursor: crosshair;
  }}
  .hover-box:hover {{
    outline: 1.5px solid #58a6ff;
    background: rgba(88, 166, 255, 0.10);
    z-index: 10;
  }}
  .bbox-tip {{
    display: none;
    position: absolute;
    left: 0;
    bottom: 100%;
    margin-bottom: 4px;
    min-width: 240px;
    max-width: 420px;
    background: #0d1117;
    color: #e6edf3;
    border: 1px solid #58a6ff;
    padding: 5px 7px;
    font-size: 11px;
    line-height: 1.35;
    white-space: normal;
    word-break: break-word;
    z-index: 20;
    pointer-events: none;
  }}
  .hover-box:hover .bbox-tip {{
    display: block;
  }}
</style>
</head>
<body>
  <div class="canvas-wrap">
    <img class="page-img" src="data:image/png;base64,{b64}" alt="Rendered PDF page" />
    {svg}
    {"".join(hover_boxes)}
  </div>
</body>
</html>"""


def _run_with_live_events(pdf_path: Path) -> InspectionResult:
    stage_slot = st.empty()
    stage_states: dict[str, tuple[str, str]] = {s: ("pending", "waiting") for s in STAGE_ORDER}
    stage_done_counts: Counter[str] = Counter()
    total_pages_box: list[int] = [0]
    t0 = time.perf_counter()
    active_stage: list[str | None] = [None]

    def _on_event(ev: PipelineEvent) -> None:
        if ev.stage == "load" and ev.status == "completed":
            parts = ev.detail.split()
            for token in parts:
                if token.isdigit():
                    total_pages_box[0] = int(token)
                    break

        if ev.status == "started":
            active_stage[0] = ev.stage
            if ev.page is not None and total_pages_box[0] > 0:
                stage_states[ev.stage] = ("started", f"p{ev.page}/{total_pages_box[0]}")
            else:
                stage_states[ev.stage] = ("started", "running")
        elif ev.status == "completed":
            if ev.page is not None:
                stage_done_counts[ev.stage] += 1
                total = total_pages_box[0] or stage_done_counts[ev.stage]
                stage_states[ev.stage] = (
                    "completed" if stage_done_counts[ev.stage] >= total else "started",
                    f"{stage_done_counts[ev.stage]}/{total} pages",
                )
            else:
                stage_states[ev.stage] = ("completed", ev.detail[:18])
        elif ev.status == "skipped":
            stage_states[ev.stage] = ("skipped", "pending step")
        elif ev.status == "failed":
            stage_states[ev.stage] = ("failed", "failed")

        stage_slot.markdown(
            _render_stage_bar(stage_states, active_stage[0], time.perf_counter() - t0),
            unsafe_allow_html=True,
        )

    result = inspect_document(pdf_path, on_event=_on_event)
    stage_slot.empty()
    return result


def main() -> None:
    st.set_page_config(
        page_title="Track A Stage Inspector",
        layout="wide",
        initial_sidebar_state="collapsed",
    )
    st.markdown(_BASE_CSS, unsafe_allow_html=True)

    st.markdown(
        '<div class="op-header">'
        '<span class="op-title">Track A · Layer 2 Stage Inspector</span>'
        '<span class="op-meta">load → measure → route → preprocess → ocr → merge → '
        "strip_headers → segment → pack</span>"
        "</div>",
        unsafe_allow_html=True,
    )

    fixture_pdfs = sorted(_FIXTURES_DIR.glob("*.pdf")) if _FIXTURES_DIR.exists() else []
    fixture_labels = [str(p) for p in fixture_pdfs]

    ctrl_col1, ctrl_col2, ctrl_col3 = st.columns([3, 2, 1])
    with ctrl_col1:
        selected_fixture = st.selectbox(
            "Document path",
            options=fixture_labels if fixture_labels else [""],
            label_visibility="collapsed",
        )
    with ctrl_col2:
        uploaded = st.file_uploader(
            "Or upload PDF",
            type=["pdf"],
            label_visibility="collapsed",
        )
    with ctrl_col3:
        run_clicked = st.button("Run pipeline", use_container_width=True)

    target_path: Path | None = None
    if uploaded is not None:
        _UPLOAD_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        target_path = _UPLOAD_CACHE_DIR / uploaded.name
        target_path.write_bytes(uploaded.getvalue())
    elif selected_fixture:
        target_path = Path(selected_fixture)

    if target_path is not None and (
        run_clicked
        or "inspection" not in st.session_state
        or st.session_state.get("inspected_path") != str(target_path)
    ):
        result = _run_with_live_events(target_path)
        st.session_state["inspection"] = result
        st.session_state["inspected_path"] = str(target_path)
        ocr_first = next(
            (d.page for d in result.decisions if d.bucket is PageBucket.OCR_NEEDED),
            1,
        )
        st.session_state["selected_page"] = ocr_first
        st.session_state["extracted_text_page"] = ocr_first

    result: InspectionResult | None = st.session_state.get("inspection")
    if result is None:
        st.info("Select a fixture PDF or upload a PDF to inspect.")
        return

    # Final stage summary bar from completed InspectionResult.
    final_stages: dict[str, tuple[str, str]] = {}
    for stage in STAGE_ORDER:
        stage_events = [e for e in result.events if e.stage == stage]
        if not stage_events:
            final_stages[stage] = ("pending", "waiting")
            continue
        last = stage_events[-1]
        completed_pages = sum(
            1 for e in stage_events if e.status == "completed" and e.page is not None
        )
        if last.status == "skipped":
            final_stages[stage] = ("skipped", "awaits later step")
        elif completed_pages > 0:
            final_stages[stage] = ("completed", f"{completed_pages}/{result.page_count} pages")
        else:
            final_stages[stage] = (last.status, last.detail[:20])

    st.markdown(
        _render_stage_bar(final_stages, None, result.elapsed_seconds),
        unsafe_allow_html=True,
    )

    selected_page = int(st.session_state.get("selected_page", 1))
    if selected_page < 1 or selected_page > result.page_count:
        selected_page = 1
        st.session_state["selected_page"] = 1
    if st.session_state.get("extracted_text_page") != selected_page:
        st.session_state["extracted_text_page"] = selected_page

    # Page Strip: one cell per page, coloured + shape/letter coded.
    bucket_counts = Counter(d.bucket for d in result.decisions)
    legend_parts = []
    for bucket, (color, code, label) in _BUCKET_META.items():
        legend_parts.append(
            f'<span class="legend-item">'
            f'<span class="legend-swatch" style="background:{color};"></span>'
            f"{escape(label)} ({code}): {bucket_counts[bucket]}</span>"
        )
    st.markdown(
        f'<div class="panel-box" style="margin-bottom:0.45rem;">'
        f'<div class="op-header" style="margin-bottom:0.35rem;">'
        f'<span class="panel-label" style="margin:0;">Page Strip · {result.page_count} pages '
        f"· scanned_doc={result.is_scanned_doc}</span>"
        f'<span class="op-meta">{escape(result.pdf_path)}</span>'
        f"</div>"
        f'<div class="bucket-legend">{"".join(legend_parts)}</div>'
        f"</div>",
        unsafe_allow_html=True,
    )

    st.markdown(_page_strip_button_css(result, selected_page), unsafe_allow_html=True)
    strip_cols = st.columns(min(result.page_count, 25))
    for idx, d in enumerate(result.decisions):
        _, code, _ = _BUCKET_META[d.bucket]
        col = strip_cols[idx % len(strip_cols)]
        if col.button(f"{d.page}\n{code}", key=f"pg_{d.page}", use_container_width=True):
            st.session_state["selected_page"] = d.page
            st.session_state["extracted_text_page"] = d.page
            st.rerun()

    sig = result.signals[selected_page - 1]
    dec = result.decisions[selected_page - 1]
    frags = result.page_fragments.get(selected_page, [])
    page_w, page_h = result.page_sizes[selected_page]
    _, _, badge = _BUCKET_META[dec.bucket]

    left_col, right_col = st.columns([1.05, 1.15], gap="medium")

    with left_col:
        regions_str = (
            ", ".join(f"({r[0]:.1f}, {r[1]:.1f}, {r[2]:.1f}, {r[3]:.1f})" for r in dec.ocr_regions)
            or "none"
        )
        st.markdown(
            f'<div class="panel-box">'
            f'<div class="op-header">'
            f'<span class="panel-label" style="margin:0;">Page {sig.page} · {escape(badge)} '
            f"{escape(dec.bucket.value.upper())}</span>"
            f'<span class="op-meta">{page_w:.0f} × {page_h:.0f} pt</span>'
            f"</div>"
            f'<table class="kv-table">'
            f'<tr><td class="k">char_count</td><td class="v">{sig.char_count}</td></tr>'
            f'<tr><td class="k">text_coverage</td><td class="v">{sig.text_coverage:.4f}</td></tr>'
            f'<tr><td class="k">image_count</td><td class="v">{sig.image_count}</td></tr>'
            f'<tr><td class="k">image_coverage</td><td class="v">{sig.image_coverage:.4f}</td></tr>'
            f'<tr><td class="k">garble_ratio</td><td class="v">{sig.garble_ratio:.4f}</td></tr>'
            f'<tr><td class="k">alnum_ratio</td><td class="v">{sig.alnum_ratio:.4f}</td></tr>'
            f'<tr><td class="k">thin_vector_count</td>'
            f'<td class="v">{sig.thin_vector_count}</td></tr>'
            f'<tr><td class="k">native_table_count</td>'
            f'<td class="v">{sig.native_table_count}</td></tr>'
            f'<tr><td class="k">rotation</td><td class="v">{sig.rotation}°</td></tr>'
            f'<tr><td class="k">fragments (preview)</td><td class="v">{len(frags)}</td></tr>'
            f"</table>"
            f'<div class="reason-box">reason: {escape(dec.reason)}<br/>'
            f"ocr_regions: {escape(regions_str)}</div>"
            f"</div>",
            unsafe_allow_html=True,
        )

        # Dense all-pages signal & routing table.
        rows_html: list[str] = []
        for s, d in zip(result.signals, result.decisions, strict=True):
            _, _, row_badge = _BUCKET_META[d.bucket]
            row_cls = "selected-row" if s.page == selected_page else ""
            rows_html.append(
                f'<tr class="{row_cls}">'
                f'<td class="num">{s.page}</td>'
                f'<td class="mono">{escape(row_badge)}</td>'
                f'<td class="num">{s.char_count}</td>'
                f'<td class="num">{s.text_coverage:.3f}</td>'
                f'<td class="num">{s.image_coverage:.3f}</td>'
                f'<td class="num">{s.garble_ratio:.2f}</td>'
                f'<td class="num">{s.alnum_ratio:.2f}</td>'
                f'<td class="num">{s.thin_vector_count}</td>'
                f'<td class="mono">{escape(d.reason)}</td>'
                f"</tr>"
            )
        st.markdown(
            f'<div class="panel-box">'
            f'<div class="panel-label">All Pages ({result.page_count} rows)</div>'
            f'<div style="max-height: 320px; overflow-y: auto;">'
            f'<table class="dense-table">'
            f"<thead><tr>"
            f'<th class="num">pg</th><th>bucket</th><th class="num">chars</th>'
            f'<th class="num">t_cov</th><th class="num">i_cov</th><th class="num">garb</th>'
            f'<th class="num">alnum</th><th class="num">thin</th><th>reason</th>'
            f"</tr></thead>"
            f"<tbody>{''.join(rows_html)}</tbody>"
            f"</table></div></div>",
            unsafe_allow_html=True,
        )

    with right_col:
        st.markdown(
            '<div class="panel-box" style="margin-bottom:0.35rem;">'
            '<div class="op-header" style="margin-bottom:0;">'
            '<span class="panel-label" style="margin:0;">Rendered Page + BBox Overlay '
            "(hover any box)</span>"
            '<span class="op-meta">solid green = native | dashed red = ocr / ocr_region</span>'
            "</div></div>",
            unsafe_allow_html=True,
        )
        png_bytes = render_page_png_bytes(result.pdf_path, selected_page, dpi=120)
        viewer_html = _render_page_viewer_html(
            png_bytes=png_bytes,
            width=page_w,
            height=page_h,
            fragments=frags,
            ocr_regions=dec.ocr_regions,
        )
        aspect_h = int(680 * (page_h / max(1.0, page_w))) + 24
        st.iframe(viewer_html, height=min(aspect_h, 820))

    tab_ocr, tab_clauses, tab_events, tab_text = st.tabs(
        ["OCR Cascade Trace", "Clause Tree", "PipelineEvent Stream", "Extracted Text"]
    )
    with tab_ocr:
        traces = result.ocr_traces.get(selected_page, [])
        if not traces:
            st.markdown(
                f'<div class="panel-box">'
                f'<div class="op-meta">No OCR trace recorded for page {selected_page} yet '
                f"(OCR cascade runs once step A5 lands; "
                f"scheduled ocr_regions={len(dec.ocr_regions)})."
                f"</div></div>",
                unsafe_allow_html=True,
            )
        else:
            for tr in traces:
                checks_str = ", ".join(
                    f"{k}={'PASS' if v else 'FAIL'}" for k, v in tr.gate_checks.items()
                )
                st.markdown(
                    f'<div class="panel-box"><div class="op-meta">'
                    f"engine={escape(tr.engine)} | fell_back={tr.fell_back} | "
                    f"gate={'PASS' if tr.gate_passed else 'FAIL'} ({escape(checks_str)})"
                    f"</div></div>",
                    unsafe_allow_html=True,
                )
                if tr.table_rows:
                    table_rows_html = "".join(
                        "<tr>" + "".join(f"<td>{escape(c)}</td>" for c in row) + "</tr>"
                        for row in tr.table_rows
                    )
                    st.markdown(
                        f'<table class="dense-table"><tbody>{table_rows_html}</tbody></table>',
                        unsafe_allow_html=True,
                    )

    with tab_clauses:
        if result.registry is None:
            st.markdown(
                '<div class="panel-box"><div class="op-meta">'
                "Clause tree awaits step A8 (clause segmentation & stable deterministic IDs)."
                "</div></div>",
                unsafe_allow_html=True,
            )
        else:
            clause_rows = [
                f"<tr>"
                f'<td class="mono">{escape(c.clause_id)}</td>'
                f"<td>{escape(' › '.join(c.heading_path))}</td>"
                f'<td class="num">{c.min_confidence:.2f}</td>'
                f'<td class="mono">{"OCR" if c.has_ocr else "NATIVE"}</td>'
                f"</tr>"
                for c in result.registry.clauses
            ]
            st.markdown(
                f'<table class="dense-table">'
                f"<thead><tr><th>clause_id</th><th>heading_path</th>"
                f'<th class="num">min_conf</th><th>source</th></tr></thead>'
                f"<tbody>{''.join(clause_rows)}</tbody></table>",
                unsafe_allow_html=True,
            )

    with tab_events:
        ev_lines = [
            f"[{e.timestamp.strftime('%H:%M:%S.%f')[:-3]}] "
            f"{e.stage:<13} {'p' + str(e.page) if e.page else 'doc':<4} "
            f"{e.status:<9} {e.detail}"
            for e in result.events
        ]
        st.code("\n".join(ev_lines), language="text")

    with tab_text:
        _render_extracted_text_tab(result, selected_page)


if __name__ == "__main__":
    main()
