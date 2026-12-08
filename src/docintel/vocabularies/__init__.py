from collections.abc import Sequence

from src.docintel.vocabularies.indian_states import (
    INDIAN_STATES_AND_UTS,
    normalise_vocab_token,
)

VOCABULARIES: dict[str, frozenset[str]] = {
    "indian_states_and_uts": INDIAN_STATES_AND_UTS,
}


def match_vocabulary(
    values: Sequence[str],
    vocab_name: str,
) -> tuple[int, int, float]:
    """Return (hit_count, non_empty_count, hit_rate) against a named vocabulary."""
    vocab = VOCABULARIES[vocab_name]
    non_empty = [v for v in values if v.strip()]
    if not non_empty:
        return 0, 0, 0.0
    hits = sum(1 for v in non_empty if normalise_vocab_token(v) in vocab)
    return hits, len(non_empty), hits / len(non_empty)


def detect_best_vocabulary(
    values: Sequence[str],
    min_hit_rate: float = 0.70,
    min_non_empty: int = 3,
) -> tuple[str | None, int, int, float]:
    """Identify the best matching closed-set vocabulary if >= min_hit_rate matches."""
    best_name: str | None = None
    best_hits = 0
    best_total = 0
    best_rate = 0.0

    for name in VOCABULARIES:
        hits, total, rate = match_vocabulary(values, name)
        if rate > best_rate:
            best_name = name
            best_hits = hits
            best_total = total
            best_rate = rate

    if best_total >= min_non_empty and best_rate >= min_hit_rate:
        return best_name, best_hits, best_total, best_rate
    return None, best_hits, best_total, best_rate


__all__ = [
    "INDIAN_STATES_AND_UTS",
    "VOCABULARIES",
    "detect_best_vocabulary",
    "match_vocabulary",
    "normalise_vocab_token",
]
