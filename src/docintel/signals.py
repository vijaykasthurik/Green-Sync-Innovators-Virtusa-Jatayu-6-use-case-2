from dataclasses import dataclass

import pymupdf


@dataclass(frozen=True)
class PageSignals:
    """Measured text, image, vector, and rotation signals for a single PDF page."""

    page: int
    char_count: int
    text_coverage: float
    image_count: int
    image_coverage: float
    garble_ratio: float
    alnum_ratio: float
    thin_vector_count: int
    native_table_count: int
    rotation: int


def _clipped_union_coverage(rects: list[pymupdf.Rect], page_rect: pymupdf.Rect) -> float:
    """Return exact fraction of page_rect covered by the union of rects."""
    page_area = page_rect.width * page_rect.height
    if page_area <= 0:
        return 0.0

    clipped: list[tuple[float, float, float, float]] = []
    for rect in rects:
        inter = rect & page_rect
        if not inter.is_empty and inter.width > 0 and inter.height > 0:
            clipped.append((inter.x0, inter.y0, inter.x1, inter.y1))

    if not clipped:
        return 0.0

    xs = sorted({x for x0, _, x1, _ in clipped for x in (x0, x1)})
    covered = 0.0
    for i in range(len(xs) - 1):
        dx = xs[i + 1] - xs[i]
        if dx <= 0:
            continue
        mid_x = (xs[i] + xs[i + 1]) / 2.0
        intervals = sorted((y0, y1) for x0, y0, x1, y1 in clipped if x0 <= mid_x <= x1)
        if not intervals:
            continue
        cur_y0, cur_y1 = intervals[0]
        y_sum = 0.0
        for y0, y1 in intervals[1:]:
            if y0 <= cur_y1:
                cur_y1 = max(cur_y1, y1)
            else:
                y_sum += cur_y1 - cur_y0
                cur_y0, cur_y1 = y0, y1
        y_sum += cur_y1 - cur_y0
        covered += dx * y_sum

    return min(1.0, covered / page_area)


def measure(page: pymupdf.Page) -> PageSignals:
    """Measure quality, layout, image, and vector signals on one PDF page."""
    page_rect = page.rect
    stripped_text = page.get_text().strip()
    char_count = len(stripped_text)

    garble_ratio = stripped_text.count("\ufffd") / char_count if char_count else 0.0
    non_ws = [ch for ch in stripped_text if not ch.isspace()]
    alnum_ratio = sum(1 for ch in non_ws if ch.isalnum()) / len(non_ws) if non_ws else 0.0

    # Block index 6 is the block type: 0 = text, 1 = image.
    text_rects = [
        pymupdf.Rect(block[:4])
        for block in page.get_text("blocks")
        if len(block) > 6 and block[6] == 0
    ]
    text_coverage = _clipped_union_coverage(text_rects, page_rect)

    images = page.get_image_info()
    image_rects = [pymupdf.Rect(img["bbox"]) for img in images if "bbox" in img]
    image_coverage = _clipped_union_coverage(image_rects, page_rect)

    thin_vector_count = 0
    for drawing in page.get_drawings():
        rect = drawing.get("rect")
        if rect is not None and (rect.width < 2.0 or rect.height < 2.0):
            thin_vector_count += 1

    try:
        native_table_count = len(page.find_tables().tables)
    except Exception:
        native_table_count = 0

    return PageSignals(
        page=int(page.number) + 1,
        char_count=char_count,
        text_coverage=text_coverage,
        image_count=len(images),
        image_coverage=image_coverage,
        garble_ratio=garble_ratio,
        alnum_ratio=alnum_ratio,
        thin_vector_count=thin_vector_count,
        native_table_count=native_table_count,
        rotation=int(page.rotation),
    )
