import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

import numpy as np

from src.docintel.ocr.base import OcrEngine, OcrResult, extract_region_crop

NUMERIC_SPAN = re.compile(
    r"(?:₹|Rs\.?)\s?[\d,]+(?:\.\d+)?(?:\s*(?:lakh|lakhs|lac|lacs|crore|crores|cr)\b)?"
    r"|-?\d+(?:\.\d+)?\s?%"
    r"|\d{1,2}[./-]\d{1,3}[./-]\d{2,4}"
    r"|\b\d{1,3}(?:,\d{2,3})+(?:\.\d+)?\b"
    r"|\b\d+(?:\.\d+)?\b",
    flags=re.IGNORECASE,
)

_AMOUNT_UNITS = frozenset({"lakh", "lakhs", "lac", "lacs", "crore", "crores", "cr"})
_INDIAN_GROUP_RE = re.compile(r"^\d{1,2}(?:,\d{2})*,\d{3}$")
_WESTERN_GROUP_RE = re.compile(r"^\d{1,3}(?:,\d{3})+$")
_DATE_RE = re.compile(r"^(\d{1,4})[./-](\d{1,4})[./-](\d{1,4})$")
_CURRENCY_RE = re.compile(
    r"^(?:₹|Rs\.?)\s*([\d,]+(?:\.\d+)?)(?:\s+([A-Za-z]+))?$",
    flags=re.IGNORECASE,
)


class DoubleReadStatus(StrEnum):
    """Comparison verdict between primary and secondary numeric span engines."""

    AGREE = "agree"
    DISAGREE = "disagree"


@dataclass(frozen=True)
class DoubleReadResult:
    """Result of running two independent OCR engines on one numeric span."""

    status: DoubleReadStatus
    value_a: str
    value_b: str
    conf_a: float
    conf_b: float
    sanity_problems: list[str]
    requires_human: bool
    resolved_value: str | None

    @property
    def route_to(self) -> str:
        return "human_queue" if self.requires_human else "accepted"


@dataclass(frozen=True)
class SpanVerification:
    """Audit outcome for one numeric span extracted from an OCR result."""

    raw_span: str
    bbox: tuple[float, float, float, float]
    result: DoubleReadResult


def find_numeric_spans(text: str) -> list[tuple[int, int, str]]:
    """Return (start, end, matched_text) for all numeric, date, %, and currency spans."""
    return [(m.start(), m.end(), m.group(0)) for m in NUMERIC_SPAN.finditer(text)]


def _has_valid_comma_grouping(num_str: str) -> bool:
    if "," not in num_str:
        return True
    int_part, *rest = num_str.split(".")
    if len(rest) > 1 or any("," in part for part in rest):
        return False
    return bool(_INDIAN_GROUP_RE.match(int_part) or _WESTERN_GROUP_RE.match(int_part))


def parse_indian_number(value: str) -> float:
    """Parse an Indian- or Western-grouped numeric string to float (e.g. 1,00,000 -> 100000.0)."""
    cleaned = value.strip()
    if not _has_valid_comma_grouping(cleaned):
        raise ValueError(f"invalid comma grouping: {value!r}")
    return float(cleaned.replace(",", ""))


def _normalize_numeric_for_compare(value: str) -> str:
    collapsed = " ".join(value.split())
    collapsed = re.sub(r"^(₹|Rs\.?)\s+", r"\1", collapsed, flags=re.IGNORECASE)
    collapsed = re.sub(r"\s+%", "%", collapsed)
    return collapsed.casefold()


def sanity_check(value: str) -> list[str]:
    """Return deterministic sanity problems for one numeric/date/amount/percentage span."""
    s = " ".join(value.split())
    if not s:
        return ["empty numeric value"]

    problems: list[str] = []

    if "%" in s:
        num_part = s.replace("%", "").strip()
        if not re.fullmatch(r"-?[\d,]+(?:\.\d+)?", num_part):
            return [f"malformed percentage: {s!r}"]
        if not _has_valid_comma_grouping(num_part.lstrip("-")):
            problems.append(f"invalid digit grouping in percentage: {s!r}")
        else:
            pct = float(num_part.replace(",", ""))
            if pct < 0.0 or pct > 100.0:
                problems.append(f"percentage {pct} outside [0, 100]")
        return problems

    date_match = _DATE_RE.match(s)
    if date_match:
        p1, p2, p3 = date_match.groups()
        if len(p1) == 4 and len(p2) <= 2 and len(p3) <= 2:
            y_str, m_str, d_str = p1, p2, p3
        else:
            d_str, m_str, y_str = p1, p2, p3

        if len(d_str) > 2 or len(m_str) > 2 or len(y_str) not in (2, 4):
            problems.append(f"malformed date components: {s!r}")
            return problems

        year = int(y_str) if len(y_str) == 4 else 2000 + int(y_str)
        try:
            datetime(year, int(m_str), int(d_str))
        except ValueError:
            problems.append(f"invalid calendar date: {s!r}")
        return problems

    if "₹" in s or re.match(r"^Rs\.?\b", s, flags=re.IGNORECASE):
        cur_match = _CURRENCY_RE.match(s)
        if not cur_match:
            return [f"malformed currency amount: {s!r}"]
        num_part, unit = cur_match.groups()
        if not _has_valid_comma_grouping(num_part):
            problems.append(f"invalid digit grouping in amount: {s!r}")
            return problems
        amount_val = float(num_part.replace(",", ""))
        if unit is not None:
            if unit.lower() not in _AMOUNT_UNITS:
                problems.append(f"unrecognised amount unit {unit!r} in {s!r}")
        elif not ("," in num_part and amount_val >= 1000.0):
            problems.append(f"currency amount missing unit word (lakh/crore): {s!r}")
        return problems

    if not re.fullmatch(r"-?[\d,]+(?:\.\d+)?", s):
        return [f"unparseable numeric value: {s!r}"]

    if not _has_valid_comma_grouping(s.lstrip("-")):
        problems.append(f"invalid digit grouping: {s!r}")

    return problems


def _read_single(
    span_img: np.ndarray,
    engine: OcrEngine,
) -> tuple[str, float]:
    h, w = span_img.shape[:2]
    region = (0.0, 0.0, float(w), float(h))
    try:
        results = engine.run(span_img, region)
    except Exception:
        return "", 0.0
    if not results:
        return "", 0.0
    text = " ".join(r.text.strip() for r in results if r.text.strip())
    conf = sum(r.confidence for r in results) / len(results)
    return text, conf


def double_read(
    span_img: np.ndarray,
    a: OcrEngine,
    b: OcrEngine,
) -> DoubleReadResult:
    """Run two OCR engines on a numeric span crop; any disagreement goes to human queue."""
    val_a, conf_a = _read_single(span_img, a)
    val_b, conf_b = _read_single(span_img, b)

    if not val_a or not val_b:
        return DoubleReadResult(
            status=DoubleReadStatus.DISAGREE,
            value_a=val_a,
            value_b=val_b,
            conf_a=conf_a,
            conf_b=conf_b,
            sanity_problems=["missing output from one or both OCR engines"],
            requires_human=True,
            resolved_value=None,
        )

    if _normalize_numeric_for_compare(val_a) != _normalize_numeric_for_compare(val_b):
        return DoubleReadResult(
            status=DoubleReadStatus.DISAGREE,
            value_a=val_a,
            value_b=val_b,
            conf_a=conf_a,
            conf_b=conf_b,
            sanity_problems=[],
            requires_human=True,
            resolved_value=None,
        )

    problems = sanity_check(val_a)
    requires_human = len(problems) > 0
    return DoubleReadResult(
        status=DoubleReadStatus.AGREE,
        value_a=val_a,
        value_b=val_b,
        conf_a=conf_a,
        conf_b=conf_b,
        sanity_problems=problems,
        requires_human=requires_human,
        resolved_value=None if requires_human else " ".join(val_a.split()),
    )


def verify_ocr_numbers(
    img: np.ndarray,
    ocr_results: list[OcrResult],
    a: OcrEngine,
    b: OcrEngine,
) -> list[SpanVerification]:
    """Double-read ONLY OCR results containing numeric spans; skip pure-prose lines."""
    verifications: list[SpanVerification] = []
    for res in ocr_results:
        spans = find_numeric_spans(res.text)
        if not spans:
            continue

        line_crop, sx, sy = extract_region_crop(img, res.bbox)
        total_len = max(1, len(res.text))
        ch_h, ch_w = line_crop.shape[:2]

        for start, end, span_text in spans:
            if len(spans) == 1 and res.text.strip() == span_text:
                span_crop = line_crop
                span_bbox = res.bbox
            else:
                px0 = max(0, int((start / total_len) * ch_w) - 4)
                px1 = min(ch_w, int((end / total_len) * ch_w) + 4)
                if px1 <= px0:
                    span_crop = line_crop
                else:
                    span_crop = line_crop[:, px0:px1]
                rx0, ry0, _, ry1 = res.bbox
                span_bbox = (rx0 + px0 / sx, ry0, rx0 + px1 / sx, ry1)

            verifications.append(
                SpanVerification(
                    raw_span=span_text,
                    bbox=span_bbox,
                    result=double_read(span_crop, a, b),
                )
            )
    return verifications
