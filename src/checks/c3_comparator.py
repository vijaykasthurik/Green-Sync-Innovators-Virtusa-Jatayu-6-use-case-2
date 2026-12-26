import re
from datetime import date
from difflib import SequenceMatcher
from typing import Any

from pydantic import BaseModel, Field

from src.agents.a1_extractor import ExtractedObligation
from src.contracts.obligation import ThresholdSpec

_NUM_RE = re.compile(r"[-+]?\d[\d,]*(?:\.\d+)?")


class FieldConflict(BaseModel):
    a1_index: int
    a2_index: int
    field: str
    a1_value: Any
    a2_value: Any
    detail: str


class ComparisonResult(BaseModel):
    agree: bool
    matched: list[tuple[int, int]] = Field(default_factory=list)
    only_in_a1: list[int] = Field(default_factory=list)
    only_in_a2: list[int] = Field(default_factory=list)
    field_conflicts: list[FieldConflict] = Field(default_factory=list)


_ACTOR_SUBJECTS = frozenset(
    {
        "bank",
        "banks",
        "re",
        "res",
        "regulated entity",
        "regulated entities",
        "lender",
        "lenders",
        "financial institution",
        "financial institutions",
        "this circular",
        "circular",
    }
)

_COMPARATOR_ALIASES = {"exact": "==", "max": "<=", "min": ">="}


_ACTOR_SUBJECT_RE = re.compile(
    r"^(?:"
    r"(?:(?:scheduled\s+commercial|urban\s+co-?operative|co-?operative|regional\s+rural|"
    r"small\s+finance|payment|commercial|all)\s+)*banks?"
    r"|(?:tier\s+\d+(?:\s+or\s+tier\s+\d+)?\s+)?ucbs?"
    r"|rrbs?|nbfcs?|res?|regulated\s+entit(?:y|ies)|lenders?|financial\s+institutions?"
    r"|(?:this\s+)?circular"
    r")(?:\s*\([^)]*\))?$"
)


def _norm_ws_case(val: str | None) -> str:
    if not val:
        return ""
    return " ".join(val.lower().split())


def _is_actor_subject(val: str | None) -> bool:
    norm = _norm_ws_case(val).strip(".,;:")
    return norm in _ACTOR_SUBJECTS or bool(_ACTOR_SUBJECT_RE.fullmatch(norm))


def _token_jaccard(a: str | None, b: str | None) -> float:
    ta = set(_norm_ws_case(a).split())
    tb = set(_norm_ws_case(b).split())
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def normalise_amount(value: float | int | str, unit: str | None = None) -> float | str:
    """Normalise Indian & standard amounts/percentages to a canonical float where numeric."""
    if isinstance(value, (int, float)):
        num = float(value)
        u = (unit or "").lower()
        if "crore" in u or u == "cr":
            return num * 10_000_000.0
        if "lakh" in u or "lac" in u:
            return num * 100_000.0
        return num

    raw = str(value).strip()
    m = _NUM_RE.search(raw)
    if not m:
        return _norm_ws_case(raw)
    num = float(m.group(0).replace(",", ""))
    combined = f"{raw} {unit or ''}".lower()
    if "crore" in combined or re.search(r"\bcr\b", combined):
        return num * 10_000_000.0
    if "lakh" in combined or "lac" in combined:
        return num * 100_000.0
    if "%" in combined or "percent" in combined:
        return num
    return num


def _normalise_threshold(spec: ThresholdSpec | None) -> tuple[Any, str, str] | None:
    if spec is None:
        return None
    val = normalise_amount(spec.value, spec.unit)
    u = _norm_ws_case(spec.unit)
    # Collapse INR / rupee / lakh / crore unit labels once scaled into rupees
    if any(k in u for k in ("inr", "rs", "₹", "rupee", "lakh", "lac", "crore", "cr")):
        u = "inr"
    elif "%" in u or "percent" in u:
        u = "percent"
    comp = _COMPARATOR_ALIASES.get(spec.comparator, spec.comparator)
    return (val, u, comp)


def _normalise_date(d: date | str | None) -> str | None:
    if d is None:
        return None
    if isinstance(d, date):
        return d.isoformat()
    return str(d).strip()


def _subject_similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, _norm_ws_case(a), _norm_ws_case(b)).ratio()


def _quote_evidence_similarity(a: str | None, b: str | None) -> float:
    na = _norm_ws_case(a)
    nb = _norm_ws_case(b)
    if not na or not nb:
        return 0.0
    if na in nb or nb in na:
        # Substring containment when one quote is a sub-clause and the other is the full sentence
        ta = set(na.split())
        tb = set(nb.split())
        return len(ta & tb) / min(len(ta), len(tb))
    return _token_jaccard(a, b)


def _candidate_score(ob1: ExtractedObligation, ob2: ExtractedObligation) -> float | None:
    """Compute structured identity score for (ob1, ob2) in the same (clause_id, action)."""
    q_sim = _quote_evidence_similarity(ob1.quote, ob2.quote)
    s_sim = _subject_similarity(ob1.subject, ob2.subject)
    s_tok = _token_jaccard(ob1.subject, ob2.subject)
    sub_score = max(s_sim, s_tok)
    both_specific_subjects = not _is_actor_subject(ob1.subject) and not _is_actor_subject(
        ob2.subject
    )

    # Guard against pairing genuinely different regulated subjects on the same clause/action
    if both_specific_subjects and s_sim < 0.45 and s_tok < 0.35:
        return None

    t1 = _normalise_threshold(ob1.threshold)
    t2 = _normalise_threshold(ob2.threshold)
    t_match = 1.0 if (t1 is not None and t1 == t2) else 0.0
    c_sim = _token_jaccard(ob1.condition, ob2.condition)
    d_match = (
        1.0
        if (ob1.effective_date is not None and ob1.effective_date == ob2.effective_date)
        else 0.0
    )

    # Evidence-weighted score: quote + subject/actor equivalence + threshold + condition + date
    actor_bridge = (
        0.35 if (_is_actor_subject(ob1.subject) or _is_actor_subject(ob2.subject)) else 0.0
    )
    score = (
        (0.45 * q_sim)
        + (0.25 * max(sub_score, actor_bridge))
        + (0.15 * t_match)
        + (0.10 * c_sim)
        + (0.05 * d_match)
    )
    if score < 0.35:
        return None
    return score


def compare(
    a1: list[ExtractedObligation],
    a2: list[ExtractedObligation],
    *,
    doc_effective_date: Any = None,
) -> ComparisonResult:
    """Normalise A1 and A2 obligations and diff them field by field."""
    candidates: list[tuple[float, int, int]] = []
    for i, ob1 in enumerate(a1):
        for j, ob2 in enumerate(a2):
            if ob1.clause_id != ob2.clause_id or ob1.action != ob2.action:
                continue
            score = _candidate_score(ob1, ob2)
            if score is not None:
                candidates.append((score, i, j))

    # Deterministic one-to-one assignment ranked by highest evidence score
    candidates.sort(key=lambda x: (x[0], -x[1], -x[2]), reverse=True)
    matched: list[tuple[int, int]] = []
    used_a1: set[int] = set()
    used_a2: set[int] = set()
    field_conflicts: list[FieldConflict] = []

    for _score, i, best_j in candidates:
        if i in used_a1 or best_j in used_a2:
            continue
        used_a1.add(i)
        used_a2.add(best_j)
        matched.append((i, best_j))

    matched.sort(key=lambda pair: pair[0])

    for i, best_j in matched:
        ob1 = a1[i]
        ob2 = a2[best_j]

        if (
            not _is_actor_subject(ob1.subject)
            and not _is_actor_subject(ob2.subject)
            and _subject_similarity(ob1.subject, ob2.subject) < 0.45
            and _token_jaccard(ob1.subject, ob2.subject) < 0.45
        ):
            field_conflicts.append(
                FieldConflict(
                    a1_index=i,
                    a2_index=best_j,
                    field="subject",
                    a1_value=ob1.subject,
                    a2_value=ob2.subject,
                    detail=f"Subjects differ: {ob1.subject!r} vs {ob2.subject!r}",
                )
            )

        t1 = _normalise_threshold(ob1.threshold)
        t2 = _normalise_threshold(ob2.threshold)
        if t1 != t2:
            field_conflicts.append(
                FieldConflict(
                    a1_index=i,
                    a2_index=best_j,
                    field="threshold",
                    a1_value=ob1.threshold.model_dump() if ob1.threshold else None,
                    a2_value=ob2.threshold.model_dump() if ob2.threshold else None,
                    detail=f"Normalised thresholds differ: {t1} vs {t2}",
                )
            )

        d1 = _normalise_date(ob1.effective_date)
        d2 = _normalise_date(ob2.effective_date)
        doc_d = _normalise_date(doc_effective_date)
        one_matches_doc = doc_d is not None and (
            (d1 is None and d2 == doc_d) or (d2 is None and d1 == doc_d)
        )
        if d1 != d2 and not one_matches_doc:
            field_conflicts.append(
                FieldConflict(
                    a1_index=i,
                    a2_index=best_j,
                    field="effective_date",
                    a1_value=d1,
                    a2_value=d2,
                    detail=f"Effective dates differ: {d1} vs {d2}",
                )
            )

        e1 = sorted(_norm_ws_case(e) for e in ob1.exceptions)
        e2 = sorted(_norm_ws_case(e) for e in ob2.exceptions)
        if e1 != e2:
            field_conflicts.append(
                FieldConflict(
                    a1_index=i,
                    a2_index=best_j,
                    field="exceptions",
                    a1_value=ob1.exceptions,
                    a2_value=ob2.exceptions,
                    detail=f"Exceptions differ: {e1} vs {e2}",
                )
            )

    matched_a1 = {i for i, _ in matched}
    only_in_a1 = [i for i in range(len(a1)) if i not in matched_a1]
    only_in_a2 = [j for j in range(len(a2)) if j not in used_a2]

    agree = not only_in_a1 and not only_in_a2 and not field_conflicts
    return ComparisonResult(
        agree=agree,
        matched=matched,
        only_in_a1=only_in_a1,
        only_in_a2=only_in_a2,
        field_conflicts=field_conflicts,
    )
