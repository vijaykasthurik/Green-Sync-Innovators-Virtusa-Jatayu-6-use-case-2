from pydantic import BaseModel, ConfigDict, model_validator

from src.contracts.enums import SourceKind
from src.contracts.fragment import TextFragment


def _normalise_with_map(text: str) -> tuple[str, list[int]]:
    """Collapse whitespace runs to single spaces while mapping indices back to text."""
    chars: list[str] = []
    idx_map: list[int] = []
    in_space = True
    for idx, ch in enumerate(text):
        if ch.isspace():
            if not in_space and chars:
                chars.append(" ")
                idx_map.append(idx)
            in_space = True
        else:
            chars.append(ch)
            idx_map.append(idx)
            in_space = False

    if chars and chars[-1] == " ":
        chars.pop()
        idx_map.pop()

    return "".join(chars), idx_map


class Clause(BaseModel):
    """A legally addressable clause composed of one or more ordered fragments."""

    model_config = ConfigDict(frozen=True)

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
            f for f in self.fragments if not f.groundable or f.low_confidence or bool(f.warnings)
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
        return min(f.confidence for f in self.fragments)

    @property
    def has_ocr(self) -> bool:
        return any(f.source == SourceKind.OCR for f in self.fragments)


def _norm_fragment_spans(clause: Clause) -> list[tuple[int, int, TextFragment]]:
    """Map non-empty clause fragments onto normalised clause text spans."""
    norm_text, _ = _normalise_with_map(clause.text)
    spans: list[tuple[int, int, TextFragment]] = []
    cursor = 0
    for frag in clause.fragments:
        norm_frag, _ = _normalise_with_map(frag.text)
        if not norm_frag:
            continue
        pos = norm_text.find(norm_frag, cursor)
        if pos == -1:
            spans.append((0, len(norm_text), frag))
        else:
            spans.append((pos, pos + len(norm_frag), frag))
            cursor = pos + len(norm_frag)
    return spans


class ClauseRegistry(BaseModel):
    """Indexed collection of segmented clauses and full text for one document."""

    document_id: str
    clauses: list[Clause]
    full_text: str

    def get(self, clause_id: str) -> Clause | None:
        """Return the clause matching clause_id, or None if absent."""
        for clause in self.clauses:
            if clause.clause_id == clause_id:
                return clause
        return None

    def find_quote(self, quote: str) -> list[tuple[str, int]]:
        """Find exact whitespace-normalised quote occurrences across groundable fragments."""
        norm_quote = " ".join(quote.split())
        if not norm_quote:
            return []

        hits: list[tuple[str, int]] = []
        for clause in self.clauses:
            norm_text, idx_map = _normalise_with_map(clause.text)
            if not norm_text:
                continue
            frag_spans = _norm_fragment_spans(clause)
            start = 0
            while True:
                pos = norm_text.find(norm_quote, start)
                if pos == -1:
                    break
                end = pos + len(norm_quote)
                touched = [frag for s, e, frag in frag_spans if s < end and e > pos]
                if not any(not frag.groundable for frag in touched):
                    hits.append((clause.clause_id, idx_map[pos]))
                start = end
        return hits
