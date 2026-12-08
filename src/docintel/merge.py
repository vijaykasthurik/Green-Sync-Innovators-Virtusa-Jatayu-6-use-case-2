import re
import statistics
from collections import Counter, defaultdict
from collections.abc import Iterable

from src.contracts.enums import SourceKind
from src.contracts.fragment import TextFragment
from src.docintel.layout import reindex_fragments, sort_reading_order

_PAGE_NUMBER_TEMPLATE_RE = re.compile(
    r"^(?:page\s*#(?:\s*of\s*#)?|p\.?\s*#|-\s*#\s*-|#)$",
    flags=re.IGNORECASE,
)


def _infer_page_height(page_frags: list[TextFragment]) -> float:
    max_y = max((f.bbox[3] for f in page_frags), default=0.0)
    return max(792.0, max_y + 16.0)


def _in_margin_band(frag: TextFragment, page_height: float, margin_fraction: float) -> bool:
    if page_height <= 0.0:
        return False
    _, y0, _, y1 = frag.bbox
    top_limit = page_height * margin_fraction
    bot_limit = page_height * (1.0 - margin_fraction)
    return y1 <= top_limit or y0 >= bot_limit


def _in_any_table(
    frag: TextFragment,
    rects: list[tuple[float, float, float, float]],
) -> bool:
    if not rects:
        return False
    fx0, fy0, fx1, fy1 = frag.bbox
    cx = (fx0 + fx1) / 2.0
    cy = (fy0 + fy1) / 2.0
    for tx0, ty0, tx1, ty1 in rects:
        if (tx0 - 2.0) <= cx <= (tx1 + 2.0) and (ty0 - 2.0) <= cy <= (ty1 + 2.0):
            return True
    return False


def normalise_for_match(s: str) -> str:
    """Collapse runs of whitespace to one space and strip ends. Nothing else."""
    return " ".join(s.split())


def _cluster_ocr_table_rows(ocr_frags: list[TextFragment]) -> list[list[TextFragment]] | None:
    """Cluster a contiguous same-page OCR cell run into visual table rows if grid-like."""
    if len(ocr_frags) < 6 or any(" | " in f.text for f in ocr_frags):
        return None
    heights = [max(1.0, f.bbox[3] - f.bbox[1]) for f in ocr_frags]
    row_tol = max(4.0, float(statistics.median(heights)) * 0.7)
    ordered = sorted(ocr_frags, key=lambda f: (f.bbox[1] + f.bbox[3]) / 2.0)

    rows: list[list[TextFragment]] = []
    current_row: list[TextFragment] = []
    current_y: float | None = None
    for frag in ordered:
        cy = (frag.bbox[1] + frag.bbox[3]) / 2.0
        if current_y is None or abs(cy - current_y) <= row_tol:
            current_row.append(frag)
            current_y = sum((x.bbox[1] + x.bbox[3]) / 2.0 for x in current_row) / len(current_row)
        else:
            rows.append(sorted(current_row, key=lambda x: x.bbox[0]))
            current_row = [frag]
            current_y = cy
    if current_row:
        rows.append(sorted(current_row, key=lambda x: x.bbox[0]))

    if len(rows) < 3:
        return None
    col_counts = Counter(len(r) for r in rows)
    dominant_cols, dominant_rows = col_counts.most_common(1)[0]
    if dominant_cols < 2 or (dominant_rows / len(rows)) < 0.75:
        return None
    return rows


def join_text(fragments: Iterable[TextFragment]) -> str:
    """THE canonical join keeping OCR table row/column boundaries in Clause.text and full_text."""
    non_empty = [f for f in fragments if f.text.strip()]
    if not non_empty:
        return ""

    parts: list[str] = []
    idx = 0
    n = len(non_empty)
    while idx < n:
        frag = non_empty[idx]
        if frag.source is SourceKind.OCR:
            end = idx + 1
            while (
                end < n
                and non_empty[end].source is SourceKind.OCR
                and non_empty[end].page == frag.page
            ):
                end += 1
            ocr_run = non_empty[idx:end]
            rows = _cluster_ocr_table_rows(ocr_run)
            if rows is not None:
                row_strs = [
                    " | ".join(cell.text.strip() for cell in row if cell.text.strip())
                    for row in rows
                ]
                parts.append("\n".join(s for s in row_strs if s))
                idx = end
                continue
        parts.append(frag.text.strip())
        idx += 1

    return " ".join(parts)


def merge_page(
    native: list[TextFragment],
    ocr: list[TextFragment],
) -> list[TextFragment]:
    """Interleave native and OCR fragments in reading order and assign block_index."""
    combined = [*native, *ocr]
    return reindex_fragments(sort_reading_order(combined))


def strip_running_headers(
    pages: list[list[TextFragment]],
    repeat_threshold: float = 0.60,
    *,
    page_heights: list[float] | dict[int, float] | None = None,
    table_bboxes: dict[int, list[tuple[float, float, float, float]]] | None = None,
    margin_fraction: float = 0.10,
) -> list[list[TextFragment]]:
    """Remove repeated headers/footers sitting in top/bottom margin bands outside tables."""
    total_pages = len(pages)
    if total_pages <= 1:
        return [reindex_fragments(list(page)) for page in pages]

    def _page_height(idx: int, page_frags: list[TextFragment]) -> float:
        if isinstance(page_heights, dict):
            val = page_heights.get(idx + 1)
            if val is not None:
                return val
        elif isinstance(page_heights, list) and idx < len(page_heights):
            return page_heights[idx]
        return _infer_page_height(page_frags)

    exact_pages: dict[str, set[int]] = defaultdict(set)
    tmpl_pages: dict[str, set[int]] = defaultdict(set)
    tmpl_y_positions: dict[str, list[float]] = defaultdict(list)

    for page_idx, page_frags in enumerate(pages):
        ph = _page_height(page_idx, page_frags)
        tables = table_bboxes.get(page_idx + 1, []) if table_bboxes else []
        for frag in page_frags:
            if _in_any_table(frag, tables) or not _in_margin_band(frag, ph, margin_fraction):
                continue
            norm = normalise_for_match(frag.text)
            if not norm:
                continue
            exact_pages[norm].add(page_idx)
            if any(ch.isdigit() for ch in norm):
                tmpl = re.sub(r"\d+", "#", norm)
                tmpl_pages[tmpl].add(page_idx)
                tmpl_y_positions[tmpl].append(frag.bbox[1])

    banned_exact = {
        norm: seen
        for norm, seen in exact_pages.items()
        if (len(seen) / total_pages) > repeat_threshold
    }

    banned_templates: dict[str, set[int]] = {}
    for tmpl, seen in tmpl_pages.items():
        if (len(seen) / total_pages) <= repeat_threshold:
            continue
        ys = tmpl_y_positions[tmpl]
        consistent_y = bool(ys) and (max(ys) - min(ys) <= 20.0)
        if _PAGE_NUMBER_TEMPLATE_RE.match(tmpl) or consistent_y:
            banned_templates[tmpl] = seen

    cleaned: list[list[TextFragment]] = []
    for page_idx, page_frags in enumerate(pages):
        ph = _page_height(page_idx, page_frags)
        tables = table_bboxes.get(page_idx + 1, []) if table_bboxes else []
        kept: list[TextFragment] = []
        for frag in page_frags:
            norm = normalise_for_match(frag.text)
            if not norm:
                continue
            in_margin = _in_margin_band(frag, ph, margin_fraction)
            in_table = _in_any_table(frag, tables)
            if in_margin and not in_table:
                if norm in banned_exact:
                    seen_exact = banned_exact[norm]
                    if page_idx > 0 or len(seen_exact - {0}) >= 2:
                        continue
                if any(ch.isdigit() for ch in norm):
                    tmpl = re.sub(r"\d+", "#", norm)
                    if tmpl in banned_templates:
                        seen_tmpl = banned_templates[tmpl]
                        if page_idx > 0 or len(seen_tmpl - {0}) >= 2:
                            continue
            kept.append(frag)
        cleaned.append(reindex_fragments(kept))

    return cleaned
