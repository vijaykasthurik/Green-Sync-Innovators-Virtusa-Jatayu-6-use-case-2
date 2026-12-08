from pydantic import BaseModel, ConfigDict, model_validator

from src.contracts.enums import SourceKind
from src.contracts.fragment import TextFragment


def _normalise_ws_with_map(raw: str) -> tuple[str, list[int], list[int]]:
    """Return (normalised_text, raw_start_by_norm_idx, raw_end_by_norm_idx)."""
    norm_chars: list[str] = []
    raw_starts: list[int] = []
    raw_ends: list[int] = []
    i = 0
    n = len(raw)
    while i < n and raw[i].isspace():
        i += 1
    while i < n:
        if raw[i].isspace():
            ws_start = i
            while i < n and raw[i].isspace():
                i += 1
            if i < n:
                norm_chars.append(" ")
                raw_starts.append(ws_start)
                raw_ends.append(i)
        else:
            norm_chars.append(raw[i])
            raw_starts.append(i)
            raw_ends.append(i + 1)
            i += 1
    return "".join(norm_chars), raw_starts, raw_ends


class Clause(BaseModel):
    """A legally addressable clause composed of one or more ordered fragments."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    clause_id: str
    document_id: str
    heading_path: tuple[str, ...]
    text: str
    fragments: tuple[TextFragment, ...]
    char_start: int
    char_end: int
    page_start: int
    page_end: int
    requires_review: bool = False
    review_reasons: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _sync_review_flags(self) -> "Clause":
        flagged = [
            f
            for f in self.fragments
            if not f.groundable or f.low_confidence or f.lexical_doubt or bool(f.warnings)
        ]
        if flagged:
            object.__setattr__(self, "requires_review", True)
            derived: list[str] = []
            for frag in flagged:
                if frag.warnings:
                    derived.extend(frag.warnings)
                elif frag.low_confidence:
                    derived.append(f"confidence: {frag.confidence:.4f} below floor")
                else:
                    derived.append("non-groundable fragment")
            merged = tuple(dict.fromkeys([*self.review_reasons, *derived]))
            object.__setattr__(self, "review_reasons", merged)
        return self

    @property
    def min_confidence(self) -> float:
        if not self.fragments:
            return 0.0
        return min(f.confidence for f in self.fragments)

    @property
    def has_ocr(self) -> bool:
        return any(f.source == SourceKind.OCR for f in self.fragments)

    @property
    def has_non_groundable(self) -> bool:
        return any(not f.groundable for f in self.fragments)

    @property
    def has_lexical_doubt(self) -> bool:
        return any(f.lexical_doubt or f.low_confidence for f in self.fragments)

    @property
    def needs_human_review(self) -> bool:
        return self.requires_review or self.has_non_groundable or self.has_lexical_doubt


def _raw_fragment_spans(clause: Clause) -> list[tuple[int, int, TextFragment]]:
    """Map non-empty clause fragments onto raw character offsets inside clause.text."""
    norm_text, raw_starts, raw_ends = _normalise_ws_with_map(clause.text)
    spans: list[tuple[int, int, TextFragment]] = []
    cursor = 0
    for frag in clause.fragments:
        norm_frag, _, _ = _normalise_ws_with_map(frag.text)
        if not norm_frag:
            continue
        pos = norm_text.find(norm_frag, cursor)
        if pos == -1:
            pos = norm_text.find(norm_frag)
        if pos == -1:
            spans.append((0, len(clause.text), frag))
        else:
            raw_s = raw_starts[pos]
            raw_e = raw_ends[pos + len(norm_frag) - 1]
            spans.append((raw_s, raw_e, frag))
            cursor = pos + len(norm_frag)
    return spans


class ClauseRegistry(BaseModel):
    """Indexed collection of segmented clauses and full text for one document."""

    model_config = ConfigDict(extra="forbid")

    document_id: str
    clauses: list[Clause]
    full_text: str

    def get(self, clause_id: str) -> Clause | None:
        """Return the clause matching clause_id, or None if absent."""
        for clause in self.clauses:
            if clause.clause_id == clause_id:
                return clause
        return None

    def find_quote_spans(self, quote: str) -> list[tuple[str, int, int]]:
        """Return [(clause_id, raw_start, raw_end), ...] inside clause.text for EXACT matches."""
        norm_quote, _, _ = _normalise_ws_with_map(quote)
        if not norm_quote:
            return []

        hits: list[tuple[str, int, int]] = []
        for clause in self.clauses:
            norm_text, raw_starts, raw_ends = _normalise_ws_with_map(clause.text)
            start = 0
            while True:
                idx = norm_text.find(norm_quote, start)
                if idx == -1:
                    break
                raw_start = raw_starts[idx]
                raw_end = raw_ends[idx + len(norm_quote) - 1]
                hits.append((clause.clause_id, raw_start, raw_end))
                start = idx + 1
        return hits

    def find_quote(self, quote: str) -> list[tuple[str, int]]:
        """Find exact whitespace-normalised raw quote offsets across groundable fragments."""
        spans = self.find_quote_spans(quote)
        if not spans:
            return []

        clause_map = {c.clause_id: c for c in self.clauses}
        frag_span_cache: dict[str, list[tuple[int, int, TextFragment]]] = {}
        hits: list[tuple[str, int]] = []
        for cid, raw_start, raw_end in spans:
            clause = clause_map[cid]
            if cid not in frag_span_cache:
                frag_span_cache[cid] = _raw_fragment_spans(clause)
            touched = [frag for s, e, frag in frag_span_cache[cid] if s < raw_end and e > raw_start]
            if touched and any(not frag.groundable for frag in touched):
                continue
            if not touched and clause.has_non_groundable:
                continue
            hits.append((cid, raw_start))
        return hits
