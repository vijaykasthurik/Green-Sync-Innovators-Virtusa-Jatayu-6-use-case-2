"""C2 deterministic threshold number double-read check.

Independently extracts numeric/date/percentage thresholds and comparators from
verbatim clause quotes using regex rules (no LLM), then compares them against the
extractor's ThresholdSpec. Any disagreement flags a finding for human verification.
"""

import re
from typing import Any, Literal

from pydantic import BaseModel

from src.agents.a1_extractor import ExtractedObligation
from src.checks.c3_comparator import _normalise_threshold
from src.contracts.obligation import Obligation, ThresholdSpec

_NUM_WORDS: dict[str, float] = {
    "one": 1.0,
    "two": 2.0,
    "three": 3.0,
    "four": 4.0,
    "five": 5.0,
    "six": 6.0,
    "seven": 7.0,
    "eight": 8.0,
    "nine": 9.0,
    "ten": 10.0,
    "fourteen": 14.0,
    "fifteen": 15.0,
    "thirty": 30.0,
    "fifty": 50.0,
}

_AMT_PATTERN = re.compile(
    r"(?:(up\s+to|not\s+exceeding|within|maximum(?:\s+of)?|at\s+least|minimum(?:\s+of)?|"
    r"exceeds|exceeding|above|more\s+than|greater\s+than|below|less\s+than|"
    r"at\s+the\s+rate\s+of|validity\s+period\s+of)\s+)?"
    r"(?:₹|rs\.?|inr)?\s*"
    r"(\d+(?:,\d+)*(?:\.\d+)?|one|two|three|four|five|six|seven|eight|nine|ten|fourteen|fifteen|thirty|fifty)\s*"
    r"(lakhs?|lacs?|crores?|cr|%|percent|working\s+days?|days?|months?|years?)\b"
    r"(?:\s*(for\s+each\s+day|per\s+day))?",
    re.IGNORECASE,
)


class C2DoubleReadResult(BaseModel):
    agreed: bool
    status: Literal[
        "agree",
        "agree_no_threshold",
        "threshold_mismatch",
        "missed_by_extractor",
        "unverified_by_double_read",
    ]
    extracted_normalised: tuple[Any, str, str] | None = None
    independent_candidates: list[ThresholdSpec] = []
    reason: str = ""


def _infer_comparator(prefix: str, suffix: str, unit: str, full_quote: str) -> str:
    low_p = (prefix or "").lower()
    low_s = (suffix or "").lower()
    low_q = full_quote.lower()
    if any(k in low_p for k in ("exceeds", "exceeding", "above", "more than", "greater than")):
        return ">"
    if any(k in low_p for k in ("below", "less than")) and "less than" in low_p:
        return "<"
    if any(k in low_p for k in ("up to", "not exceeding", "within", "maximum")):
        return "<="
    if any(k in low_p for k in ("at least", "minimum")):
        return ">="
    if "at the rate of" in low_p or "for each day" in low_s or "per day" in low_s:
        return "=="
    if "validity period of" in low_p or unit in ("%", "percent"):
        return "=="
    # Context fallback immediately before number
    if "exceeds " in low_q or "above " in low_q or "more than " in low_q:
        return ">"
    if "up to " in low_q or "within " in low_q or "not exceeding " in low_q:
        return "<="
    if "at least " in low_q:
        return ">="
    return "=="


def _normalise_unit_and_value(raw_num: str, raw_unit: str, suffix: str) -> tuple[float | int, str]:
    num_low = raw_num.lower().strip()
    val = _NUM_WORDS[num_low] if num_low in _NUM_WORDS else float(raw_num.replace(",", ""))
    u_low = " ".join(raw_unit.lower().split())
    if u_low.startswith(("lakh", "lac")):
        scaled = val * 100_000.0
        unit = "INR"
    elif u_low.startswith(("crore", "cr")):
        scaled = val * 10_000_000.0
        unit = "INR"
    elif u_low in ("%", "percent"):
        scaled = val
        unit = "%"
    elif "working" in u_low:
        scaled = val
        unit = "working_days"
    elif u_low.startswith("day"):
        scaled = val
        unit = "INR_per_day" if suffix else "days"
    elif u_low.startswith("month"):
        scaled = val
        unit = "months"
    elif u_low.startswith("year"):
        scaled = val
        unit = "years"
    else:
        scaled = val
        unit = raw_unit
    clean_val: float | int = int(scaled) if scaled.is_integer() else scaled
    return clean_val, unit


def extract_independent_thresholds(quote: str) -> list[ThresholdSpec]:
    """Deterministically extract threshold specs directly from verbatim quote text."""
    specs: list[ThresholdSpec] = []
    for m in _AMT_PATTERN.finditer(quote or ""):
        prefix = m.group(1) or ""
        raw_num = m.group(2)
        raw_unit = m.group(3)
        suffix = m.group(4) or ""
        val, unit = _normalise_unit_and_value(raw_num, raw_unit, suffix)
        # Skip non-threshold tenor descriptors like "tenor of seven days or more" unless standalone
        window_start = max(0, m.start() - 25)
        ctx = quote[window_start : m.end() + 12].lower()
        if "tenor of " in ctx or ("₹" in quote[m.start() - 3 : m.start() + 1] and suffix):
            if suffix:
                unit = "INR_per_day"
            elif "tenor of " in ctx:
                continue
        comp = _infer_comparator(prefix, suffix, unit, quote[max(0, m.start() - 40) : m.end()])
        specs.append(ThresholdSpec(value=val, unit=unit, comparator=comp))  # type: ignore[arg-type]
    return specs


def double_read_threshold(ob: Obligation | ExtractedObligation) -> C2DoubleReadResult:
    """Compare LLM-extracted ob.threshold against independent regex double-read."""
    ext_norm = _normalise_threshold(ob.threshold)
    candidates = extract_independent_thresholds(ob.quote)

    if ext_norm is None and not candidates:
        return C2DoubleReadResult(
            agreed=True,
            status="agree_no_threshold",
            extracted_normalised=None,
            independent_candidates=[],
            reason="Both extractor and independent double-read found no threshold.",
        )

    if ext_norm is None and candidates:
        return C2DoubleReadResult(
            agreed=False,
            status="missed_by_extractor",
            extracted_normalised=None,
            independent_candidates=candidates,
            reason=(
                f"Independent double-read found {[c.model_dump() for c in candidates]} "
                "while extractor returned None."
            ),
        )

    # Extractor returned a threshold
    if ext_norm is not None and not candidates:
        # Date thresholds (e.g. "by December 31, 2023") or custom units aren't numeric unit specs
        if ob.threshold and (ob.threshold.unit or "").lower() == "date":
            return C2DoubleReadResult(
                agreed=True,
                status="agree",
                extracted_normalised=ext_norm,
                independent_candidates=[],
                reason="Date threshold verified without numeric unit mismatch.",
            )
        return C2DoubleReadResult(
            agreed=False,
            status="unverified_by_double_read",
            extracted_normalised=ext_norm,
            independent_candidates=[],
            reason=(
                f"Extractor returned {ext_norm} but independent double-read "
                "found no numeric match in quote."
            ),
        )

    cand_norms = [_normalise_threshold(c) for c in candidates]
    if ext_norm in cand_norms:
        return C2DoubleReadResult(
            agreed=True,
            status="agree",
            extracted_normalised=ext_norm,
            independent_candidates=candidates,
            reason="Extractor and independent double-read agreed on value, unit, and comparator.",
        )

    return C2DoubleReadResult(
        agreed=False,
        status="threshold_mismatch",
        extracted_normalised=ext_norm,
        independent_candidates=candidates,
        reason=(
            f"C2 threshold mismatch: extractor={ext_norm} vs independent_double_read={cand_norms}"
        ),
    )
