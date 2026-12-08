import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

import pymupdf

_NUMERIC_OR_CURRENCY_RE = re.compile(
    r"(?:₹|\brs\.?\b|\binr\b|\b\d+(?:\.\d+)?\s*%|\b\d+(?:,\d+)*(?:\.\d+)?\b)",
    flags=re.IGNORECASE,
)
_LIST_MARKER_LINE_RE = re.compile(
    r"^(?:\((?:[ivx]{1,5}|[a-z]|\d+)\)|(?:[ivx]{1,5}|[a-z]|\d+)\)|(?:\d+|[ivx]{1,4})\.)(?=\s|[A-Za-z])|[•]\s+",
    flags=re.IGNORECASE,
)
_INLINE_MARKER_SPLIT_RE = re.compile(
    r"\s+(?=(?:\([ivx]{1,5}\)|\([a-z]\)|\(\d+\)|(?:[ivx]{1,5}|[a-z]|\d+)\))\s*[A-Za-z0-9])",
    flags=re.IGNORECASE,
)


@dataclass(frozen=True)
class ExtractedTable:
    """Cleaned logical table spanning one or more consecutive pages."""

    page: int
    end_page: int
    origin: str
    raw_cols: int
    cols: int
    header_row: list[str]
    rows: list[list[str]]
    bbox: tuple[float, float, float, float]
    col_widths: list[float]
    notes: list[str] = field(default_factory=list)
    ambiguities: list[str] = field(default_factory=list)


class _ProjectedCell:
    __slots__ = ("text", "raw_text", "span")

    def __init__(self, text: str, span: tuple[int, ...], raw_text: str | None = None) -> None:
        self.text = text
        self.raw_text = text if raw_text is None else raw_text
        self.span = span


@dataclass
class _ProjectedTable:
    page: int
    end_page: int
    origin: str
    raw_cols: int
    bbox: tuple[float, float, float, float]
    page_height: float
    end_page_height: float
    col_intervals: list[tuple[float, float]]
    projected_rows: list[list[_ProjectedCell]]
    ambiguities: list[tuple[int, str]] = field(default_factory=list)

    @property
    def cols(self) -> int:
        return len(self.col_intervals)

    @property
    def col_widths(self) -> list[float]:
        return [round(max(0.0, x1 - x0), 2) for x0, x1 in self.col_intervals]


class TableLike(Protocol):
    """Minimal duck-type interface shared by PyMuPDF Table objects and test stubs."""

    bbox: tuple[float, float, float, float]

    def extract(self) -> list[list[str | None]]: ...


def _norm_cell(value: object) -> str:
    if value is None:
        return ""
    return " ".join(str(value).split())


def _extract_raw_row_boxes(
    table: TableLike,
    raw_rows: list[list[str | None]],
) -> list[list[tuple[float, float, str] | None]]:
    """Return per-row (x0, x1, text) boxes aligned with table.extract(), or synthetic boxes."""
    raw_cols = max((len(r) for r in raw_rows), default=0)
    rows_attr = getattr(table, "rows", None)
    if rows_attr is not None and len(rows_attr) == len(raw_rows):
        out: list[list[tuple[float, float, str] | None]] = []
        valid = True
        for r_idx, raw_row in enumerate(raw_rows):
            row_obj = rows_attr[r_idx]
            cells = getattr(row_obj, "cells", None)
            if cells is None or len(cells) != len(raw_row):
                valid = False
                break
            row_out: list[tuple[float, float, str] | None] = []
            for c_idx, cell_bbox in enumerate(cells):
                if cell_bbox is None:
                    row_out.append(None)
                else:
                    row_out.append(
                        (
                            float(cell_bbox[0]),
                            float(cell_bbox[2]),
                            "" if raw_row[c_idx] is None else str(raw_row[c_idx]),
                        )
                    )
            out.append(row_out)
        if valid:
            return out

    # Synthetic uniform geometry fallback for unit-test stubs without .rows cell bboxes.
    bbox = getattr(table, "bbox", (0.0, 0.0, float(max(1, raw_cols) * 100), 100.0))
    tx0, _, tx1, _ = (float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3]))
    col_w = max(1.0, (tx1 - tx0) / max(1, raw_cols))
    synth_rows: list[list[tuple[float, float, str] | None]] = []
    for raw_row in raw_rows:
        row_out = []
        c = 0
        n = len(raw_row)
        while c < n:
            if raw_row[c] is None:
                row_out.append(None)
                c += 1
                continue
            end_c = c + 1
            while end_c < n and raw_row[end_c] is None:
                end_c += 1
            row_out.append(
                (
                    tx0 + c * col_w,
                    tx0 + end_c * col_w,
                    "" if raw_row[c] is None else str(raw_row[c]),
                )
            )
            for _ in range(c + 1, end_c):
                row_out.append(None)
            c = end_c
        synth_rows.append(row_out)
    return synth_rows


def _canonical_col_intervals(
    row_boxes: list[list[tuple[float, float, str] | None]],
    spacer_max_width: float = 14.0,
) -> list[tuple[float, float]]:
    """Derive leaf column intervals by ignoring thin empty spacers and choosing modal layout."""
    signatures: list[tuple[tuple[float, float], ...]] = []
    for row in row_boxes:
        kept: list[tuple[float, float]] = []
        for cell in row:
            if cell is None:
                continue
            x0, x1, txt = cell
            if not _norm_cell(txt) and (x1 - x0) <= spacer_max_width:
                continue
            kept.append((round(x0, 1), round(x1, 1)))
        if kept:
            signatures.append(tuple(kept))

    if not signatures:
        return []

    counts = Counter(signatures)
    # Prefer the modal column layout; break ties toward more non-spacer columns.
    best_sig = max(counts, key=lambda sig: (counts[sig], len(sig)))
    return list(best_sig)


def _project_rows(
    row_boxes: list[list[tuple[float, float, str] | None]],
    canon_cols: list[tuple[float, float]],
    *,
    page: int = 0,
    ambiguity_tol: float = 6.0,
) -> tuple[list[list[_ProjectedCell]], list[tuple[int, int, str]]]:
    """Map every cell onto canonical columns by center-containment (overlap fallback)."""
    ncols = len(canon_cols)
    projected: list[list[_ProjectedCell]] = []
    raw_ambiguities: list[tuple[int, int, str]] = []
    page_prefix = f"page {page} " if page > 0 else ""

    for row_idx, row in enumerate(row_boxes):
        non_none = [(c_idx, cell) for c_idx, cell in enumerate(row) if cell is not None]
        if not non_none:
            projected.append([_ProjectedCell("", (c,)) for c in range(ncols)])
            continue

        # Assign each canonical column to the cell containing its midpoint, falling back to
        # nearest meaningful overlap only when no cell spans the column midpoint.
        col_to_cell: dict[int, int] = {}
        for c_idx, (cx0, cx1) in enumerate(canon_cols):
            ctr = (cx0 + cx1) / 2.0
            min_req_overlap = min(6.0, 0.25 * max(1.0, cx1 - cx0))

            containing: list[tuple[float, int, str, int]] = []
            overlapping: list[tuple[float, float, int, str, int]] = []
            for cell_id, (x0, x1, txt) in non_none:
                norm_txt = _norm_cell(txt)
                overlap = min(x1, cx1) - max(x0, cx0)
                if x0 - 1e-6 <= ctr <= x1 + 1e-6:
                    containing.append((overlap, 1 if norm_txt else 0, norm_txt, cell_id))
                if overlap >= min_req_overlap:
                    edge_dist = 0.0 if x0 <= ctr <= x1 else min(abs(ctr - x0), abs(ctr - x1))
                    overlapping.append(
                        (edge_dist, -overlap, 0 if norm_txt else 1, norm_txt, cell_id)
                    )

            best_cell_id = -1
            if containing:
                best_cell_id = max(containing, key=lambda item: (item[0], item[1]))[3]
            elif overlapping:
                best_cell_id = min(overlapping, key=lambda item: (item[0], item[1], item[2]))[4]

            if best_cell_id >= 0:
                col_to_cell[c_idx] = best_cell_id
                best_txt = _norm_cell(row[best_cell_id][2]) if row[best_cell_id] is not None else ""
                if best_txt:
                    for cell_id, (x0, x1, txt) in non_none:
                        if cell_id == best_cell_id:
                            continue
                        other_txt = _norm_cell(txt)
                        if not other_txt or other_txt == best_txt:
                            continue
                        other_overlap = min(x1, cx1) - max(x0, cx0)
                        if other_overlap <= 1.0:
                            continue
                        dist = 0.0 if x0 <= ctr <= x1 else min(abs(ctr - x0), abs(ctr - x1))
                        if dist <= ambiguity_tol:
                            raw_ambiguities.append(
                                (
                                    row_idx,
                                    c_idx,
                                    f"{page_prefix}header row {row_idx} col {{col}}: "
                                    f"center {ctr:.1f} within {dist:.1f}pt of adjacent header "
                                    f"{other_txt!r} (assigned {best_txt!r})",
                                )
                            )

        cell_spans: dict[int, list[int]] = {}
        for c_idx, cell_id in col_to_cell.items():
            cell_spans.setdefault(cell_id, []).append(c_idx)

        row_cells: list[_ProjectedCell] = []
        for c_idx in range(ncols):
            cell_id = col_to_cell.get(c_idx)
            if cell_id is None:
                row_cells.append(_ProjectedCell("", (c_idx,)))
            else:
                raw_txt = row[cell_id][2] if row[cell_id] is not None else ""
                span = tuple(cell_spans[cell_id])
                row_cells.append(_ProjectedCell(_norm_cell(raw_txt), span, raw_text=raw_txt))
        projected.append(row_cells)
    return projected, raw_ambiguities


def _drop_all_empty_columns(
    canon_cols: list[tuple[float, float]],
    projected: list[list[_ProjectedCell]],
    raw_ambiguities: list[tuple[int, int, str]] | None = None,
) -> tuple[list[tuple[float, float]], list[list[_ProjectedCell]], list[tuple[int, str]]]:
    """Remove any canonical columns that hold empty text across every row."""
    if not canon_cols or not projected:
        return canon_cols, projected, []
    keep = [c for c in range(len(canon_cols)) if any(row[c].text for row in projected)]
    remap = {old_c: new_c for new_c, old_c in enumerate(keep)}
    kept_ambiguities = [
        (r_idx, msg.format(col=remap[old_c]))
        for r_idx, old_c, msg in (raw_ambiguities or [])
        if old_c in remap
    ]
    if len(keep) == len(canon_cols):
        return canon_cols, projected, kept_ambiguities
    new_canon = [canon_cols[c] for c in keep]
    new_proj: list[list[_ProjectedCell]] = []
    for row in projected:
        new_row = [
            _ProjectedCell(
                row[c].text,
                tuple(remap[s] for s in row[c].span if s in remap) or (new_c,),
                raw_text=row[c].raw_text,
            )
            for new_c, c in enumerate(keep)
        ]
        new_proj.append(new_row)
    return new_canon, new_proj, kept_ambiguities


def _looks_like_subheader_row(
    candidate: list[_ProjectedCell],
    active_spans: list[tuple[int, ...]],
) -> tuple[bool, bool]:
    """Return (should_consume, merge_into_header_labels).

    Returns (True, False) for a 1..N sequential column-numbering banner row.
    Returns (True, True) when `candidate` subdivides at least one multi-column
    parent header span into sub-column header labels.
    """
    ncols = len(candidate)
    texts = [cell.text for cell in candidate]
    if ncols >= 3 and all(texts[i] == str(i + 1) for i in range(ncols)):
        return True, False

    multi_spans = {sp for sp in active_spans if len(sp) >= 2}
    if not multi_spans:
        return False, False

    subdivides_parent = False
    for sp in multi_spans:
        # Either the candidate splits the parent span into finer cells, or fills >= 2 leaf cols.
        sp_child_spans = {candidate[c].span for c in sp}
        filled = [texts[c] for c in sp if texts[c]]
        if len(sp_child_spans) >= 2 and filled:
            subdivides_parent = True
            break
    if not subdivides_parent:
        return False, False

    # Never fold real data values (amounts, percentages, Rs./₹ limits) into headers.
    non_empty = [t for t in texts if t]
    if any(_NUMERIC_OR_CURRENCY_RE.search(t) for t in non_empty):
        return False, False
    return True, True


def _fold_header_rows(
    projected_rows: list[list[_ProjectedCell]],
    *,
    page: int = 0,
    notes: list[str] | None = None,
) -> tuple[list[str], list[list[str]], int]:
    """Fold top multi-level subheader rows into one logical header row per column."""
    if not projected_rows:
        return [], [], 0

    ncols = len(projected_rows[0])
    header_parts: list[list[str]] = [[c.text] if c.text else [] for c in projected_rows[0]]
    active_spans: list[tuple[int, ...]] = [c.span for c in projected_rows[0]]
    data_start = 1

    while data_start < len(projected_rows):
        cand = projected_rows[data_start]
        consume, merge_labels = _looks_like_subheader_row(cand, active_spans)
        if not consume:
            break
        if merge_labels:
            for c_idx in range(ncols):
                txt = cand[c_idx].text
                if txt and (not header_parts[c_idx] or header_parts[c_idx][-1] != txt):
                    header_parts[c_idx].append(txt)
                if txt or len(cand[c_idx].span) < len(active_spans[c_idx]):
                    active_spans[c_idx] = cand[c_idx].span
        data_start += 1

    header_row = [" / ".join(parts) if parts else "" for parts in header_parts]
    data_rows = _materialize_data_rows(
        projected_rows[data_start:],
        page=page,
        notes=notes,
    )
    return header_row, data_rows, data_start


def _extract_packed_parts(raw_text: str) -> tuple[list[str], bool]:
    """Split a cell into discrete list parts when newline- or marker-separated.

    Returns ``(parts, has_markers)`` where ``parts`` contains normalized strings.
    """
    lines = [_norm_cell(ln) for ln in raw_text.splitlines() if _norm_cell(ln)]
    if len(lines) >= 2:
        marker_hits = sum(1 for ln in lines if _LIST_MARKER_LINE_RE.match(ln))
        return lines, marker_hits >= 2

    if len(lines) == 1:
        inline_parts = [
            _norm_cell(p) for p in _INLINE_MARKER_SPLIT_RE.split(lines[0]) if _norm_cell(p)
        ]
        if len(inline_parts) >= 2:
            marker_hits = sum(1 for p in inline_parts if _LIST_MARKER_LINE_RE.match(p))
            if marker_hits == len(inline_parts):
                return inline_parts, True
        return lines, False

    return [], False


def _materialize_data_rows(
    projected_rows: Sequence[list[_ProjectedCell]],
    *,
    page: int = 0,
    notes: list[str] | None = None,
) -> list[list[str]]:
    """Convert projected rows into plain strings, splitting 1-to-1 packed list rows."""
    rows_out: list[list[str]] = []
    for row_idx, row in enumerate(projected_rows):
        ncols = len(row)
        base_row = [cell.text if c_idx == cell.span[0] else "" for c_idx, cell in enumerate(row)]

        parts_by_col: dict[int, list[str]] = {}
        marker_cols: set[int] = set()
        for c_idx, cell in enumerate(row):
            if c_idx != cell.span[0] or not cell.text:
                continue
            parts, has_markers = _extract_packed_parts(cell.raw_text)
            parts_by_col[c_idx] = parts if parts else [cell.text]
            if has_markers:
                marker_cols.add(c_idx)

        populated = sorted(parts_by_col.keys())
        multi_cols = [c for c in populated if len(parts_by_col[c]) >= 2]
        if len(multi_cols) >= 2:
            all_populated_multi = len(multi_cols) == len(populated)
            has_marker_list = any(c in marker_cols for c in multi_cols)
            if all_populated_multi or has_marker_list:
                counts = {c: len(parts_by_col[c]) for c in multi_cols}
                unique_counts = set(counts.values())
                if len(unique_counts) == 1:
                    n_split = next(iter(unique_counts))
                    for item_i in range(n_split):
                        split_row = [""] * ncols
                        for c in populated:
                            if c in counts:
                                split_row[c] = parts_by_col[c][item_i]
                            elif item_i == 0:
                                split_row[c] = parts_by_col[c][0]
                        rows_out.append(split_row)
                    continue

                if notes is not None:
                    counts_desc = ", ".join(f"col {c}={cnt}" for c, cnt in counts.items())
                    page_prefix = f"page {page} " if page > 0 else ""
                    notes.append(
                        f"{page_prefix}table row {row_idx}: packed list cell counts differ "
                        f"({counts_desc}); left packed without guessing split"
                    )

        rows_out.append(base_row)
    return rows_out


def _project_native_table(
    table: TableLike,
    *,
    page: int,
    page_height: float,
) -> _ProjectedTable | None:
    raw_rows = table.extract()
    if not raw_rows:
        return None
    raw_cols = max((len(r) for r in raw_rows), default=0)
    if raw_cols == 0:
        return None

    row_boxes = _extract_raw_row_boxes(table, raw_rows)
    canon_cols = _canonical_col_intervals(row_boxes)
    if not canon_cols:
        return None

    projected, raw_ambiguities = _project_rows(row_boxes, canon_cols, page=page)
    canon_cols, projected, kept_ambiguities = _drop_all_empty_columns(
        canon_cols, projected, raw_ambiguities
    )
    if not canon_cols or not projected:
        return None

    bbox_raw = getattr(table, "bbox", (0.0, 0.0, 0.0, 0.0))
    bbox = (
        round(float(bbox_raw[0]), 2),
        round(float(bbox_raw[1]), 2),
        round(float(bbox_raw[2]), 2),
        round(float(bbox_raw[3]), 2),
    )
    return _ProjectedTable(
        page=page,
        end_page=page,
        origin="native",
        raw_cols=raw_cols,
        bbox=bbox,
        page_height=page_height,
        end_page_height=page_height,
        col_intervals=canon_cols,
        projected_rows=projected,
        ambiguities=kept_ambiguities,
    )


def clean_pymupdf_table(
    table: TableLike,
    *,
    page: int,
    page_height: float = 792.0,
) -> ExtractedTable | None:
    """Clean one PyMuPDF table by removing spacer columns and folding subheader rows."""
    proj = _project_native_table(table, page=page, page_height=page_height)
    if proj is None:
        return None
    table_notes: list[str] = []
    header_row, data_rows, data_start = _fold_header_rows(
        proj.projected_rows,
        page=proj.page,
        notes=table_notes,
    )
    header_ambiguities = [msg for r_idx, msg in proj.ambiguities if r_idx < data_start]
    return ExtractedTable(
        page=proj.page,
        end_page=proj.end_page,
        origin=proj.origin,
        raw_cols=proj.raw_cols,
        cols=proj.cols,
        header_row=header_row,
        rows=data_rows,
        bbox=proj.bbox,
        col_widths=proj.col_widths,
        notes=table_notes,
        ambiguities=header_ambiguities,
    )


def _should_merge_adjacent(
    prev_end_page: int,
    prev_end_bbox: tuple[float, float, float, float],
    prev_end_height: float,
    prev_cols: int,
    prev_widths: list[float],
    curr_page: int,
    curr_bbox: tuple[float, float, float, float],
    curr_height: float,
    curr_cols: int,
    curr_widths: list[float],
    *,
    width_tol: float = 8.0,
) -> bool:
    if curr_page != prev_end_page + 1:
        return False
    if prev_cols != curr_cols or prev_cols == 0:
        return False
    if len(prev_widths) != len(curr_widths):
        return False
    if any(abs(w1 - w2) > width_tol for w1, w2 in zip(prev_widths, curr_widths, strict=True)):
        return False
    if abs(prev_end_bbox[0] - curr_bbox[0]) > 12.0 or abs(prev_end_bbox[2] - curr_bbox[2]) > 12.0:
        return False
    prev_bottom_ratio = prev_end_bbox[3] / max(1.0, prev_end_height)
    curr_top_ratio = curr_bbox[1] / max(1.0, curr_height)
    return prev_bottom_ratio >= 0.65 and curr_top_ratio <= 0.25


def merge_cross_page_tables(
    tables: list[ExtractedTable],
    page_heights: dict[int, float] | None = None,
) -> list[ExtractedTable]:
    """Merge consecutive single-page tables that continue seamlessly across a page break."""
    if len(tables) <= 1:
        return list(tables)

    heights = page_heights or {}
    merged: list[ExtractedTable] = [tables[0]]
    last_end_bbox = tables[0].bbox

    for curr in tables[1:]:
        prev = merged[-1]
        can_merge = (
            prev.origin == "native"
            and curr.origin == "native"
            and _should_merge_adjacent(
                prev_end_page=prev.end_page,
                prev_end_bbox=last_end_bbox,
                prev_end_height=heights.get(prev.end_page, 792.0),
                prev_cols=prev.cols,
                prev_widths=prev.col_widths,
                curr_page=curr.page,
                curr_bbox=curr.bbox,
                curr_height=heights.get(curr.page, 792.0),
                curr_cols=curr.cols,
                curr_widths=curr.col_widths,
            )
        )
        if not can_merge:
            merged.append(curr)
            last_end_bbox = curr.bbox
            continue

        prev_head_norm = [_norm_cell(c).lower() for c in prev.header_row]
        curr_head_norm = [_norm_cell(c).lower() for c in curr.header_row]
        if curr_head_norm == prev_head_norm:
            added_rows = list(curr.rows)
        else:
            added_rows = [list(curr.header_row), *curr.rows]

        merged[-1] = ExtractedTable(
            page=prev.page,
            end_page=curr.end_page,
            origin=prev.origin,
            raw_cols=max(prev.raw_cols, curr.raw_cols),
            cols=prev.cols,
            header_row=list(prev.header_row),
            rows=[*prev.rows, *added_rows],
            bbox=prev.bbox,
            col_widths=list(prev.col_widths),
            notes=[*prev.notes, *curr.notes],
            ambiguities=[*prev.ambiguities, *curr.ambiguities],
        )
        last_end_bbox = curr.bbox

    return merged


def _merge_projected_tables(groups: list[_ProjectedTable]) -> list[ExtractedTable]:
    if not groups:
        return []

    stitched: list[list[_ProjectedTable]] = [[groups[0]]]
    for curr in groups[1:]:
        prev_tail = stitched[-1][-1]
        if _should_merge_adjacent(
            prev_end_page=prev_tail.end_page,
            prev_end_bbox=prev_tail.bbox,
            prev_end_height=prev_tail.end_page_height,
            prev_cols=prev_tail.cols,
            prev_widths=prev_tail.col_widths,
            curr_page=curr.page,
            curr_bbox=curr.bbox,
            curr_height=curr.page_height,
            curr_cols=curr.cols,
            curr_widths=curr.col_widths,
        ):
            stitched[-1].append(curr)
        else:
            stitched.append([curr])

    out: list[ExtractedTable] = []
    for chain in stitched:
        head_tbl = chain[0]
        chain_notes: list[str] = []
        header_row, head_data_rows, head_data_start = _fold_header_rows(
            head_tbl.projected_rows,
            page=head_tbl.page,
            notes=chain_notes,
        )
        chain_ambiguities = [msg for r_idx, msg in head_tbl.ambiguities if r_idx < head_data_start]
        prev_head_norm = [_norm_cell(c).lower() for c in header_row]
        all_rows = list(head_data_rows)
        raw_cols_max = head_tbl.raw_cols

        for cont in chain[1:]:
            raw_cols_max = max(raw_cols_max, cont.raw_cols)
            cont_notes: list[str] = []
            cont_header, cont_data, _ = _fold_header_rows(
                cont.projected_rows,
                page=cont.page,
                notes=cont_notes,
            )
            if [_norm_cell(c).lower() for c in cont_header] == prev_head_norm:
                all_rows.extend(cont_data)
                chain_notes.extend(cont_notes)
            else:
                all_rows.extend(
                    _materialize_data_rows(
                        cont.projected_rows,
                        page=cont.page,
                        notes=chain_notes,
                    )
                )

        out.append(
            ExtractedTable(
                page=chain[0].page,
                end_page=chain[-1].end_page,
                origin="native",
                raw_cols=raw_cols_max,
                cols=head_tbl.cols,
                header_row=header_row,
                rows=all_rows,
                bbox=head_tbl.bbox,
                col_widths=head_tbl.col_widths,
                notes=chain_notes,
                ambiguities=chain_ambiguities,
            )
        )
    return out


def _clean_ocr_table(
    page: int,
    engine: str,
    region: tuple[float, float, float, float],
    raw_rows: list[list[str]],
) -> ExtractedTable | None:
    cleaned = [[_norm_cell(c) for c in row] for row in raw_rows]
    cleaned = [r for r in cleaned if any(r)]
    if not cleaned:
        return None
    raw_cols = max(len(r) for r in cleaned)
    padded = [r + [""] * (raw_cols - len(r)) for r in cleaned]
    keep = [c for c in range(raw_cols) if any(r[c] for r in padded)]
    if not keep:
        return None
    compact = [[r[c] for c in keep] for r in padded]
    cols = len(compact[0])
    total_w = max(0.0, region[2] - region[0])
    col_w = round(total_w / max(1, cols), 2)
    return ExtractedTable(
        page=page,
        end_page=page,
        origin=f"ocr:{engine}",
        raw_cols=raw_cols,
        cols=cols,
        header_row=compact[0],
        rows=compact[1:],
        bbox=(round(region[0], 2), round(region[1], 2), round(region[2], 2), round(region[3], 2)),
        col_widths=[col_w] * cols,
    )


def extract_clean_tables(
    doc: pymupdf.Document,
    ocr_traces: dict[int, list] | None = None,
) -> list[ExtractedTable]:
    """Extract cleaned native tables (with cross-page merging) and OCR tables across doc."""
    projected_native: list[_ProjectedTable] = []
    ocr_tables: list[ExtractedTable] = []

    for page in doc:
        pno = int(page.number) + 1
        ph = float(page.rect.height)
        try:
            native_found = page.find_tables().tables
        except Exception:
            native_found = []
        for tbl in native_found:
            proj = _project_native_table(tbl, page=pno, page_height=ph)
            if proj is not None:
                projected_native.append(proj)

        if ocr_traces and pno in ocr_traces:
            for tr in ocr_traces[pno]:
                rows = getattr(tr, "table_rows", None)
                if not rows:
                    continue
                cleaned_ocr = _clean_ocr_table(
                    page=pno,
                    engine=str(getattr(tr, "engine", "ocr")),
                    region=tuple(getattr(tr, "region", (0.0, 0.0, 0.0, 0.0))),
                    raw_rows=rows,
                )
                if cleaned_ocr is not None:
                    ocr_tables.append(cleaned_ocr)

    native_tables = _merge_projected_tables(projected_native)
    combined = [*native_tables, *ocr_tables]
    combined.sort(key=lambda t: (t.page, t.bbox[1], t.bbox[0]))
    return combined
