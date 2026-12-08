from pydantic import BaseModel, ConfigDict

from src.contracts.enums import SourceKind
from src.contracts.fragment import TextFragment


def _normalise_ws(s: str) -> str:
    return " ".join(s.split())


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
    model_config = ConfigDict(extra="forbid")

    clause_id: str  # "RBI-2025-26-170::para-9::h"   stable, deterministic
    document_id: str  # "RBI/2025-26/170" or "KVB-MSME-2026-09"
    heading_path: list[str]  # ["Part A", "9. Concessions to MSMEs", "(h)"]
    text: str  # the clause as one string, fragments joined
    fragments: list[TextFragment]
    char_start: int  # offset of this clause inside the document's full text
    char_end: int
    page_start: int
    page_end: int
    requires_review: bool = False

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


class ClauseRegistry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str
    clauses: list[Clause]
    full_text: str  # the whole document, clause texts joined in order

    def get(self, clause_id: str) -> Clause | None:
        for clause in self.clauses:
            if clause.clause_id == clause_id:
                return clause
        return None

    def find_quote_spans(self, quote: str) -> list[tuple[str, int, int]]:
        """Return [(clause_id, raw_start, raw_end), ...] inside clause.text for EXACT matches."""
        norm_quote = _normalise_ws(quote)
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
        """Return [(clause_id, char_offset_within_clause), ...] for EXACT matches only."""
        return [(cid, raw_start) for cid, raw_start, _raw_end in self.find_quote_spans(quote)]
