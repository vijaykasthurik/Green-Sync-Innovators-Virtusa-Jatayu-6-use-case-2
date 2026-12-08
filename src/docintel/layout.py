import statistics
from dataclasses import dataclass

import pymupdf

from src.contracts.enums import SourceKind
from src.contracts.fragment import TextFragment


@dataclass(frozen=True)
class FragmentStyle:
    """Typographic metadata captured from PDF spans for heading detection."""

    is_bold: bool
    font_size: float
    page_median_size: float


StyleLookup = dict[tuple[int, tuple[float, float, float, float]], FragmentStyle]


def _same_visual_row(a: TextFragment, b: TextFragment) -> bool:
    ax0, ay0, ax1, ay1 = a.bbox
    bx0, by0, bx1, by1 = b.bbox
    # Must be horizontally disjoint to treat two blocks as columns on the same line.
    if ax0 < bx1 - 2.0 and bx0 < ax1 - 2.0:
        return False
    min_h = max(1.0, min(ay1 - ay0, by1 - by0))
    overlap_y = min(ay1, by1) - max(ay0, by0)
    return abs(ay0 - by0) <= 6.0 or (overlap_y / min_h) >= 0.50


def sort_reading_order(fragments: list[TextFragment]) -> list[TextFragment]:
    """Sort fragments top-to-bottom and left-to-right within aligned horizontal bands."""
    if len(fragments) <= 1:
        return list(fragments)

    by_y = sorted(fragments, key=lambda f: (f.bbox[1], f.bbox[0]))
    bands: list[list[TextFragment]] = []
    for frag in by_y:
        if bands and _same_visual_row(bands[-1][-1], frag):
            bands[-1].append(frag)
        else:
            bands.append([frag])

    ordered: list[TextFragment] = []
    for band in bands:
        band.sort(key=lambda f: (f.bbox[0], f.bbox[1]))
        ordered.extend(band)
    return ordered


def reindex_fragments(fragments: list[TextFragment]) -> list[TextFragment]:
    """Return fragments with sequential 0-based block_index values."""
    return [
        frag if frag.block_index == idx else frag.model_copy(update={"block_index": idx})
        for idx, frag in enumerate(fragments)
    ]


def extract_native_fragments_with_styles(
    page: pymupdf.Page,
) -> tuple[list[TextFragment], StyleLookup]:
    """Extract logical-line native fragments in reading order along with span font styles."""
    page_num = int(page.number) + 1
    raw_lines: list[tuple[tuple[float, float, float, float], str, bool, float]] = []
    all_sizes: list[float] = []

    text_dict = page.get_text("dict")
    for block in text_dict.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            spans = [sp for sp in line.get("spans", []) if str(sp.get("text", "")).strip()]
            if not spans:
                continue
            txt = " ".join("".join(str(sp.get("text", "")) for sp in line.get("spans", [])).split())
            if not txt:
                continue
            is_bold = any(bool(int(sp.get("flags", 0)) & 16) for sp in spans)
            sizes = [float(sp.get("size", 0.0)) for sp in spans]
            all_sizes.extend(sizes)
            max_sz = max(sizes) if sizes else 0.0
            bbox_raw = line.get("bbox", (0.0, 0.0, 0.0, 0.0))
            bbox = (
                float(bbox_raw[0]),
                float(bbox_raw[1]),
                float(bbox_raw[2]),
                float(bbox_raw[3]),
            )
            raw_lines.append((bbox, txt, is_bold, max_sz))

    if not raw_lines:
        return [], {}

    page_median = float(statistics.median(all_sizes)) if all_sizes else 0.0
    raw_lines.sort(key=lambda item: (item[0][1], item[0][0]))

    # Merge spans/lines that sit on the exact same horizontal visual baseline.
    grouped: list[list[tuple[tuple[float, float, float, float], str, bool, float]]] = []
    for item in raw_lines:
        if grouped and abs(item[0][1] - grouped[-1][0][0][1]) <= 3.5:
            prev_x1 = max(g[0][2] for g in grouped[-1])
            # Merge if horizontally right of existing pieces (avoids merging overlapping lines).
            if item[0][0] >= prev_x1 - 4.0:
                grouped[-1].append(item)
                continue
        grouped.append([item])

    fragments: list[TextFragment] = []
    styles: StyleLookup = {}
    for grp in grouped:
        grp.sort(key=lambda item: item[0][0])
        merged_txt = " ".join(item[1] for item in grp).strip()
        if not merged_txt:
            continue
        bbox = (
            min(item[0][0] for item in grp),
            min(item[0][1] for item in grp),
            max(item[0][2] for item in grp),
            max(item[0][3] for item in grp),
        )
        # Treat line as bold when its leading/major spans are bold.
        is_bold = grp[0][2] and all(item[2] for item in grp)
        max_sz = max(item[3] for item in grp)
        frag = TextFragment(
            text=merged_txt,
            page=page_num,
            bbox=bbox,
            source=SourceKind.NATIVE,
            confidence=1.0,
            ocr_engine=None,
            block_index=0,
        )
        fragments.append(frag)
        styles[(page_num, bbox)] = FragmentStyle(
            is_bold=is_bold,
            font_size=max_sz,
            page_median_size=page_median,
        )

    ordered = reindex_fragments(sort_reading_order(fragments))
    return ordered, styles


def extract_native_fragments(page: pymupdf.Page) -> list[TextFragment]:
    """Extract native PDF text lines from one page in reading order."""
    fragments, _ = extract_native_fragments_with_styles(page)
    return fragments
