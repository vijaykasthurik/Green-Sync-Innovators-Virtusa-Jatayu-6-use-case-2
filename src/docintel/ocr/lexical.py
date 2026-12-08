import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field

from src.docintel.ocr.base import OcrResult, OcrTableStructure
from src.docintel.vocabularies import (
    VOCABULARIES,
    detect_best_vocabulary,
    match_vocabulary,
    normalise_vocab_token,
)

_PIPE_IN_WORD_RE = re.compile(r"[A-Za-z]+\|[A-Za-z]*|[A-Za-z]*\|[A-Za-z]+")
_ZERO_IN_WORD_RE = re.compile(r"\b[A-Za-z]+0[A-Za-z]+\b")
_ONE_IN_WORD_RE = re.compile(r"\b(?:[A-Za-z]{2,}1[A-Za-z]*|[A-Za-z]*1[A-Za-z]{2,})\b")
_ORDINAL_RE = re.compile(r"^\d+(?:st|nd|rd|th)$", flags=re.IGNORECASE)
_ALPHA_WORD_RE = re.compile(r"\b[A-Za-z]{3,}\b")

_KNOWN_HEADER_TOKENS: frozenset[str] = frozenset(
    {
        "sr no",
        "s no",
        "si no",
        "sector",
        "state",
        "cluster",
        "district",
        "category",
        "limit",
        "facility",
        "particulars",
        "activity",
        "description",
    }
)

_COMMON_M_WORDS: frozenset[str] = frozenset(
    {
        "amount",
        "amendment",
        "commercial",
        "commission",
        "company",
        "confirm",
        "document",
        "employment",
        "example",
        "firm",
        "form",
        "format",
        "from",
        "limit",
        "make",
        "mandate",
        "mandated",
        "manpower",
        "manufacturing",
        "market",
        "maximum",
        "medium",
        "member",
        "micro",
        "minimum",
        "month",
        "moratorium",
        "msme",
        "name",
        "norm",
        "norms",
        "number",
        "payment",
        "programme",
        "repayment",
        "scheme",
        "sector",
        "small",
        "summary",
        "system",
        "term",
        "terms",
        "time",
        "turnover",
    }
)

_VOCAB_WORDS: frozenset[str] = frozenset(
    word for vocab in VOCABULARIES.values() for entry in vocab for word in entry.split()
)


@dataclass(frozen=True)
class LexicalFinding:
    """Recorded lexical validation warning on one recognised OCR unit."""

    text: str
    confidence: float
    row: int | None
    col: int | None
    checks: tuple[str, ...]
    warnings: tuple[str, ...]
    lexical_doubt: bool = True


@dataclass(frozen=True)
class ColumnVocabSummary:
    """Vocabulary hit summary for a single table column."""

    col: int
    header: str
    vocabulary: str | None
    hits: int
    total: int
    hit_rate: float
    best_vocabulary: str | None = None
    best_hit_rate: float = 0.0


@dataclass(frozen=True)
class LexicalReport:
    """Aggregate summary returned by the lexical OCR validation pass."""

    findings: list[LexicalFinding] = field(default_factory=list)
    column_vocab_summaries: list[ColumnVocabSummary] = field(default_factory=list)


def levenshtein_distance(a: str, b: str) -> int:
    """Compute exact character-level Levenshtein edit distance between two strings."""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    if len(a) < len(b):
        a, b = b, a

    prev = list(range(len(b) + 1))
    for i, ch_a in enumerate(a, start=1):
        curr = [i]
        for j, ch_b in enumerate(b, start=1):
            cost = 0 if ch_a == ch_b else 1
            curr.append(min(curr[j - 1] + 1, prev[j] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


def check_closed_set_column(
    values: Sequence[str],
    *,
    min_hit_rate: float = 0.70,
    min_non_empty: int = 3,
) -> tuple[str | None, int, int, float, list[tuple[int, str]]]:
    """B1: Flag cells outside a matched closed-set column vocabulary (>= 70% hit rate)."""
    vocab_name, _, _, _ = detect_best_vocabulary(
        values,
        min_hit_rate=min_hit_rate,
        min_non_empty=min_non_empty,
    )
    if vocab_name is None:
        # Also record best match rate for reporting even when below qualification floor.
        best_hits = 0
        best_total = 0
        best_rate = 0.0
        for name in VOCABULARIES:
            hits, total, rate = match_vocabulary(values, name)
            if rate > best_rate:
                best_hits, best_total, best_rate = hits, total, rate
        return None, best_hits, best_total, best_rate, []

    hits, total, rate = match_vocabulary(values, vocab_name)
    vocab = VOCABULARIES[vocab_name]
    flagged: list[tuple[int, str]] = []
    for idx, val in enumerate(values):
        if not val.strip():
            continue
        if normalise_vocab_token(val) not in vocab:
            flagged.append(
                (
                    idx,
                    f"B1:closed_set({vocab_name}) {val!r} not in vocabulary (hit_rate={rate:.1%})",
                )
            )
    return vocab_name, hits, total, rate, flagged


def check_column_consistency(
    values: Sequence[str],
    *,
    min_peer_count: int = 3,
    max_distance: int = 2,
) -> list[tuple[int, str]]:
    """B2: Flag singletons within edit distance 1-2 of a repeated value in the column."""
    cleaned = [" ".join(v.split()) for v in values]
    counts = Counter(v for v in cleaned if v)
    peers = [val for val, cnt in counts.items() if cnt >= min_peer_count]
    if not peers:
        return []

    flagged: list[tuple[int, str]] = []
    for idx, val in enumerate(cleaned):
        if not val or counts[val] != 1:
            continue
        best_peer: str | None = None
        best_dist = max_distance + 1
        for peer in peers:
            eff_max = 1 if min(len(val), len(peer)) <= 5 else max_distance
            dist = levenshtein_distance(val.lower(), peer.lower())
            if 0 < dist <= eff_max and dist < best_dist:
                best_dist = dist
                best_peer = peer
        if best_peer is not None:
            flagged.append(
                (
                    idx,
                    f"B2:column_consistency singleton {val!r} within edit distance {best_dist} "
                    f"of frequent peer {best_peer!r} (x{counts[best_peer]})",
                )
            )
    return flagged


def check_char_shape_heuristics(
    text: str,
    *,
    peer_words: frozenset[str] = frozenset(),
) -> list[str]:
    """B3: Flag classic OCR glyph confusions (|, 0/1 inside words, rn->m ligatures)."""
    warnings: list[str] = []
    if _PIPE_IN_WORD_RE.search(text):
        warnings.append(f"B3:char_shape(|) pipe inside word in {text!r}")

    if _ZERO_IN_WORD_RE.search(text):
        warnings.append(f"B3:char_shape(0) zero inside alphabetic word in {text!r}")

    for match in _ONE_IN_WORD_RE.finditer(text):
        tok = match.group(0)
        if not _ORDINAL_RE.match(tok):
            warnings.append(f"B3:char_shape(1) digit '1' adjacent to letters in {tok!r}")
            break

    known_bank = _COMMON_M_WORDS | _VOCAB_WORDS | peer_words
    for match in _ALPHA_WORD_RE.finditer(text):
        word = match.group(0)
        low = word.lower()
        if "rn" in low and low not in known_bank:
            cand = low.replace("rn", "m")
            if cand != low and cand in known_bank:
                warnings.append(f"B3:char_shape(rn) possible 'm' ligature confusion in {word!r}")
                break

    return warnings


def _is_header_row(grid: list[list[str]]) -> bool:
    if len(grid) < 2:
        return False
    col0_data = [row[0].strip() for row in grid[1:] if row]
    if col0_data and not grid[0][0].strip().isdigit():
        if sum(1 for v in col0_data if v.isdigit()) >= max(2, len(col0_data) // 2):
            return True
    for cell in grid[0]:
        if normalise_vocab_token(cell) in _KNOWN_HEADER_TOKENS:
            return True
    return False


def validate_ocr_lexically(
    results: list[OcrResult],
    table: OcrTableStructure | None = None,
) -> tuple[dict[int, tuple[list[str], tuple[str, ...]]], LexicalReport]:
    """Run B1/B2/B3 lexical validation without modifying confidence or text; never fails gate."""
    if not results:
        return {}, LexicalReport()

    per_index_warnings: dict[int, list[str]] = {}
    per_index_checks: dict[int, list[str]] = {}
    col_summaries: list[ColumnVocabSummary] = []

    def _add_warning(idx: int, check_code: str, msg: str) -> None:
        wlist = per_index_warnings.setdefault(idx, [])
        if msg not in wlist:
            wlist.append(msg)
        clist = per_index_checks.setdefault(idx, [])
        if check_code not in clist:
            clist.append(check_code)

    # Collect repeated alphabetic tokens across the region to inform B3 rn->m checks.
    word_counts = Counter(w.lower() for res in results for w in _ALPHA_WORD_RE.findall(res.text))
    peer_words = frozenset(w for w, cnt in word_counts.items() if cnt >= 2)

    cell_pos_by_id: dict[int, tuple[int, int]] = {}
    if table is not None and table.rows:
        id_to_idx = {id(res): idx for idx, res in enumerate(results)}
        grid = table.to_text_grid()
        start_row = 1 if _is_header_row(grid) else 0
        ncols = max((len(r) for r in table.rows), default=0)

        for r_idx, row in enumerate(table.rows):
            for c_idx, cell in enumerate(row):
                res_idx = id_to_idx.get(id(cell))
                if res_idx is not None:
                    cell_pos_by_id[res_idx] = (r_idx, c_idx)

        for c_idx in range(ncols):
            col_cells: list[tuple[int, OcrResult]] = []
            for r_idx in range(start_row, len(table.rows)):
                if c_idx < len(table.rows[r_idx]):
                    col_cells.append((r_idx, table.rows[r_idx][c_idx]))
            col_vals = [cell.text for _, cell in col_cells]
            header_lbl = (
                table.rows[0][c_idx].text
                if start_row == 1 and c_idx < len(table.rows[0])
                else f"col_{c_idx}"
            )

            best_name = None
            best_hits = 0
            best_total = sum(1 for v in col_vals if v.strip())
            best_rate = 0.0
            for vname in VOCABULARIES:
                h, t, r = match_vocabulary(col_vals, vname)
                if r > best_rate:
                    best_name, best_hits, best_total, best_rate = vname, h, t, r

            vocab_name, hits, total, rate, b1_flags = check_closed_set_column(col_vals)
            col_summaries.append(
                ColumnVocabSummary(
                    col=c_idx,
                    header=header_lbl,
                    vocabulary=vocab_name,
                    hits=hits if vocab_name else best_hits,
                    total=total if vocab_name else best_total,
                    hit_rate=round(rate if vocab_name else best_rate, 4),
                    best_vocabulary=best_name,
                    best_hit_rate=round(best_rate, 4),
                )
            )
            for local_i, msg in b1_flags:
                res_idx = id_to_idx.get(id(col_cells[local_i][1]))
                if res_idx is not None:
                    _add_warning(res_idx, "B1", msg)

            b2_flags = check_column_consistency(col_vals)
            for local_i, msg in b2_flags:
                res_idx = id_to_idx.get(id(col_cells[local_i][1]))
                if res_idx is not None:
                    _add_warning(res_idx, "B2", msg)

        # B3 across data cells (skip header row if present).
        for r_idx in range(start_row, len(table.rows)):
            for cell in table.rows[r_idx]:
                res_idx = id_to_idx.get(id(cell))
                if res_idx is None:
                    continue
                for msg in check_char_shape_heuristics(cell.text, peer_words=peer_words):
                    _add_warning(res_idx, "B3", msg)
    else:
        for idx, res in enumerate(results):
            for msg in check_char_shape_heuristics(res.text, peer_words=peer_words):
                _add_warning(idx, "B3", msg)

    updates: dict[int, tuple[list[str], tuple[str, ...]]] = {}
    findings: list[LexicalFinding] = []
    for idx in sorted(per_index_warnings):
        res = results[idx]
        warns = per_index_warnings[idx]
        checks = tuple(per_index_checks[idx])
        updates[idx] = (warns, checks)
        pos = cell_pos_by_id.get(idx)
        findings.append(
            LexicalFinding(
                text=res.text,
                confidence=round(res.confidence, 4),
                row=pos[0] if pos else None,
                col=pos[1] if pos else None,
                checks=checks,
                warnings=tuple(warns),
                lexical_doubt=True,
            )
        )

    return updates, LexicalReport(findings=findings, column_vocab_summaries=col_summaries)
