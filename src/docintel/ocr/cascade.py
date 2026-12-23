import os
import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np
from pydantic_settings import BaseSettings, SettingsConfigDict

from src.contracts.errors import DocIntelError
from src.docintel.ocr.base import OcrEngine, OcrResult, assemble_ocr_table
from src.docintel.ocr.cache import OcrCache
from src.docintel.ocr.doctr import DoctrEngine
from src.docintel.ocr.ocria import OcriaEngine
from src.docintel.ocr.rapid import RapidEngine

_MIN_CONFIDENCE = 0.85
_MAX_JUNK_RATIO = 0.25
_ALLOWED_SYMBOLS = frozenset("₹$€£%")
_CIRCULAR_SHAPE_RE = re.compile(
    r"\b([A-Za-z0-9]{2,6}/(?:[A-Za-z0-9]{2,6}/)?\d{4}-(?:\d{4}|\d{2})/\d+)\b"
)
_DEPT_CODE_SHAPE_RE = re.compile(
    r"\b([A-Za-z0-9]{2,8}(?:\.[A-Za-z0-9]{1,8}|(?:\s*&\s*)[A-Za-z0-9]{1,8}){1,5}"
    r"(?:\.No)?\.?\d+/\d{2}[.-]\d{2}[.-]\d{2,3}/\d{2,4})\b"
)
_AMOUNT_SCALE_RE = re.compile(
    r"(?:^|[\s(\"'“‘/:-])"
    r"(?P<prefix>(?:₹|\$|€|£|Rs\.?|INR|USD)\s*|[A-Za-z?])?"
    r"(?P<num>\d+(?:,\d+)*(?:\.\d+)?)\s*"
    r"(?P<unit>lakhs?|lacs?|crores?)\b"
    r"(?:\s+(?P<after>[A-Za-z]+))?",
    flags=re.IGNORECASE,
)
_VALID_CURRENCY_PREFIXES = frozenset({"₹", "$", "€", "£", "rs", "inr", "usd"})
_NON_MONETARY_COUNT_NOUNS = frozenset(
    {
        "unit",
        "units",
        "borrower",
        "borrowers",
        "enterprise",
        "enterprises",
        "msme",
        "msmes",
        "account",
        "accounts",
        "beneficiary",
        "beneficiaries",
        "applicant",
        "applicants",
        "worker",
        "workers",
        "job",
        "jobs",
        "person",
        "persons",
        "people",
        "member",
        "members",
        "family",
        "families",
        "household",
        "households",
        "application",
        "applications",
    }
)
_RECOVERABLE_FAILURE_CHECKS = ("identifier_sanity", "junk", "cell_grid", "sequence")
_KNOWN_CIRCULAR_ROOTS = frozenset({"RBI"})
_KNOWN_DEPT_ABBREVS = frozenset(
    {
        "DOR",
        "DBR",
        "DNBR",
        "DCBR",
        "FIDD",
        "FMRD",
        "FED",
        "DGBA",
        "DPSS",
        "CSD",
        "IDMD",
        "MSME",
        "NFS",
        "CRE",
        "REC",
        "MCS",
    }
)


OCR_BACKEND_LICENCES: dict[str, str] = {
    "ocria-nano": "modified-OpenRAIL-M",
    "rapidocr": "Apache-2.0",
    "doctr": "Apache-2.0",
}

FALLBACK_CURRENCY_WARNING = (
    "fallback OCR path has known currency-symbol corruption on scanned content; "
    "amounts on this page are lower confidence"
)


def get_ocr_backend_licence(backend: str) -> str:
    """Return declared licence identifier from OCR_BACKEND_LICENCES."""
    key = backend.strip().lower()
    if key not in OCR_BACKEND_LICENCES:
        raise KeyError(
            f"Unknown OCR backend {backend!r}; expected one of {sorted(OCR_BACKEND_LICENCES)}"
        )
    return OCR_BACKEND_LICENCES[key]


class _OcrRuntimeConfig(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    ocr_primary: str = "ocria-nano"     # was "rapidocr"
    ocr_backend: str | None = None


def resolve_ocr_backend_name(ocr_primary: str | None = None) -> str:
    """Resolve effective primary OCR backend from arg, OCR_BACKEND, OCR_PRIMARY, or default."""
    cfg = _OcrRuntimeConfig()
    chosen = (
        ocr_primary
        or os.environ.get("OCR_BACKEND")
        or os.environ.get("OCR_PRIMARY")
        or cfg.ocr_backend
        or cfg.ocr_primary
    )
    normalized = chosen.strip().lower()
    if normalized in ("ocria", "ocria-nano"):
        return "ocria-nano"
    if normalized == "doctr":
        return "doctr"
    if normalized == "rapidocr":
        return "rapidocr"
    return "ocria-nano"


@dataclass(frozen=True)
class LowConfidenceLine:
    """Line or fragment falling below the confidence floor, reported unconditionally."""

    text: str
    confidence: float
    bbox: tuple[float, float, float, float]


@dataclass
class GateResult:
    """Outcome of the OCR quality gate and surfaced diagnostics."""

    passed: bool
    failures: list[str]
    checks: dict[str, bool] = field(default_factory=dict)
    mean_confidence: float = 0.0
    low_confidence_lines: list[LowConfidenceLine] = field(default_factory=list)
    identifier_warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class CascadeTrace:
    """Audit trace of which OCR engine ran, gate verdicts, selection rule, and fallback state."""

    primary_engine: str
    fallback_engine: str
    used_engine: str
    fell_back: bool
    gate_result: GateResult
    primary_failures: list[str]
    fallback_failures: list[str] = field(default_factory=list)
    selection_reason: str = ""
    primary_gate: GateResult | None = None
    fallback_gate: GateResult | None = None
    primary_results: list[OcrResult] = field(default_factory=list)
    fallback_results: list[OcrResult] = field(default_factory=list)


class CascadeResult(tuple):
    """2-tuple ``(results, engine_name)`` carrying the gate verdict and cascade trace."""

    def __new__(
        cls,
        results: list[OcrResult],
        engine_name: str,
        *,
        gate_result: GateResult,
        trace: CascadeTrace,
    ) -> "CascadeResult":
        obj = super().__new__(cls, (results, engine_name))
        obj.gate_result = gate_result
        obj.gate_passed = gate_result.passed
        obj.selection_reason = trace.selection_reason
        obj.trace = trace
        return obj

    @property
    def results(self) -> list[OcrResult]:
        return self[0]

    @property
    def engine_name(self) -> str:
        return self[1]


class OcrEscalation(DocIntelError):
    """Carries clause/region OCR gate failures separately from lexical doubt findings."""

    def __init__(
        self,
        region: tuple[float, float, float, float],
        primary_failures: list[str],
        fallback_failures: list[str],
        clause_id: str | None = None,
        lexical_warnings: list[str] | None = None,
    ) -> None:
        self.region = region
        self.primary_failures = primary_failures
        self.fallback_failures = fallback_failures
        self.clause_id = clause_id
        self.lexical_warnings = list(lexical_warnings or [])
        target = f"clause {clause_id} (region {region})" if clause_id else f"region {region}"
        detail = (
            f"OCR escalation for {target}; primary={primary_failures}; fallback={fallback_failures}"
        )
        if self.lexical_warnings:
            detail += f"; lexical={self.lexical_warnings}"
        super().__init__(stage="ocr", detail=detail)


def _is_clean_char(ch: str) -> bool:
    if ch.isalnum() or ch in _ALLOWED_SYMBOLS:
        return True
    return unicodedata.category(ch).startswith("P")


def _check_sequence_column(cells: list[list[str]]) -> str | None:
    if len(cells) < 3:
        return None
    col0 = [row[0].strip() for row in cells if row]
    # Skip header row if it is non-numeric.
    data_col = col0[1:] if col0 and not col0[0].isdigit() else col0
    if len(data_col) < 3:
        return None

    numeric_count = sum(1 for val in data_col if val.isdigit())
    if numeric_count < max(2, len(data_col) // 2):
        return None

    try:
        nums = [int(val) for val in data_col]
    except ValueError:
        return "sequence: non-integer value inside numeric first column"

    if nums[0] in (2, 3):
        return f"sequence: first data row starts at {nums[0]} instead of 1"

    expected = list(range(nums[0], nums[0] + len(nums)))
    if nums != expected:
        return f"sequence: expected consecutive {nums[0]}..{expected[-1]}"
    return None


def _deconfuse_identifier_segment(seg: str) -> str:
    return seg.replace("rn", "m").replace("1", "I").replace("0", "O").replace("5", "S")


def check_identifier_sanity(results: list[OcrResult]) -> list[str]:
    """Flag OCR identifier confusions and scale amounts missing their expected currency marker."""
    warnings: list[str] = []
    seen: set[str] = set()

    for res in results:
        for match in _CIRCULAR_SHAPE_RE.finditer(res.text):
            token = match.group(1)
            prefix = token.split("/")[0]
            if any(ch.isdigit() for ch in prefix) or "rn" in prefix:
                corrected = _deconfuse_identifier_segment(prefix)
                if corrected.upper() in _KNOWN_CIRCULAR_ROOTS or any(ch.isdigit() for ch in prefix):
                    msg = (
                        f"identifier_sanity: circular token {token!r} has OCR confusion "
                        f"(possible {corrected!r})"
                    )
                    if msg not in seen:
                        seen.add(msg)
                        warnings.append(msg)

        for match in _DEPT_CODE_SHAPE_RE.finditer(res.text):
            token = match.group(1)
            head = token.split("/")[0]
            segs = [
                s for s in re.split(r"[.\s&]+", head) if s and not s.isdigit() and s.lower() != "no"
            ]
            if segs and re.fullmatch(r"[A-Za-z]+\d+", segs[-1]):
                segs = segs[:-1]
            for seg in segs:
                if any(ch.isdigit() for ch in seg) or "rn" in seg:
                    corrected = _deconfuse_identifier_segment(seg)
                    if corrected.upper() in _KNOWN_DEPT_ABBREVS or any(ch.isdigit() for ch in seg):
                        msg = (
                            f"identifier_sanity: department token {token!r} segment {seg!r} "
                            f"has OCR confusion (possible {corrected!r})"
                        )
                        if msg not in seen:
                            seen.add(msg)
                            warnings.append(msg)

        for match in _AMOUNT_SCALE_RE.finditer(res.text):
            raw_prefix = match.group("prefix") or ""
            cleaned_prefix = raw_prefix.strip().rstrip(".").lower()
            if cleaned_prefix in _VALID_CURRENCY_PREFIXES:
                continue
            after_word = (match.group("after") or "").lower()
            if not raw_prefix.strip() and after_word in _NON_MONETARY_COUNT_NOUNS:
                continue
            num_tok = match.group("num")
            unit_tok = match.group("unit")
            span_txt = f"{raw_prefix.strip()}{num_tok} {unit_tok}".strip()
            if raw_prefix.strip():
                msg = (
                    f"identifier_sanity: amount {span_txt!r} has corrupted currency prefix "
                    f"(possible '₹'/'Rs.')"
                )
            else:
                msg = (
                    f"identifier_sanity: amount {span_txt!r} missing expected currency marker "
                    f"(possible dropped '₹'/'Rs.')"
                )
            if msg not in seen:
                seen.add(msg)
                warnings.append(msg)
    return warnings


def quality_gate(
    results: list[OcrResult],
    min_line_confidence: float = _MIN_CONFIDENCE,
    max_low_fraction: float = 0.0,
) -> GateResult:
    """Validate OCR output by line-confidence floor, grid, sequence, junk, and identifier check."""
    if not results:
        checks = {
            "confidence": False,
            "cell_grid": False,
            "sequence": False,
            "junk": False,
            "identifier_sanity": True,
        }
        return GateResult(
            passed=False,
            failures=["confidence: empty OCR output"],
            checks=checks,
            mean_confidence=0.0,
        )

    failures: list[str] = []
    checks = {
        "confidence": True,
        "cell_grid": True,
        "sequence": True,
        "junk": True,
        "identifier_sanity": True,
    }

    mean_conf = sum(r.confidence for r in results) / len(results)
    low_lines = [
        LowConfidenceLine(text=r.text, confidence=r.confidence, bbox=r.bbox)
        for r in results
        if r.confidence < min_line_confidence
    ]
    low_ratio = len(low_lines) / len(results)
    if low_lines and (max_low_fraction <= 0.0 or low_ratio > max_low_fraction):
        checks["confidence"] = False
        min_conf = min(line.confidence for line in low_lines)
        failures.append(
            f"confidence: {len(low_lines)}/{len(results)} line(s) below "
            f"{min_line_confidence:.2f} (min={min_conf:.3f}, mean={mean_conf:.3f})"
        )

    identifier_warnings = check_identifier_sanity(results)
    if identifier_warnings:
        checks["identifier_sanity"] = False
        failures.extend(identifier_warnings)

    legacy_tables = [res for res in results if res.is_table]
    for res in legacy_tables:
        if not res.cells:
            checks["cell_grid"] = False
            failures.append("cell_grid: table result has no cells")
            continue
        col_counts = {len(row) for row in res.cells}
        if len(col_counts) > 1:
            checks["cell_grid"] = False
            failures.append(f"cell_grid: inconsistent row column counts {sorted(col_counts)}")
        seq_err = _check_sequence_column(res.cells)
        if seq_err is not None:
            checks["sequence"] = False
            failures.append(seq_err)

    if not legacy_tables:
        assembled = assemble_ocr_table(results)
        if assembled is not None:
            grid = assembled.to_text_grid()
            col_counts = {len(row) for row in grid}
            if len(col_counts) > 1:
                checks["cell_grid"] = False
                failures.append(f"cell_grid: inconsistent row column counts {sorted(col_counts)}")
            seq_err = _check_sequence_column(grid)
            if seq_err is not None:
                checks["sequence"] = False
                failures.append(seq_err)

    non_ws = [ch for r in results for ch in r.text if not ch.isspace()]
    if non_ws:
        junk_count = sum(1 for ch in non_ws if not _is_clean_char(ch))
        junk_ratio = junk_count / len(non_ws)
        if junk_ratio > _MAX_JUNK_RATIO:
            checks["junk"] = False
            failures.append(f"junk: ratio {junk_ratio:.3f} exceeds {_MAX_JUNK_RATIO:.2f}")

    return GateResult(
        passed=len(failures) == 0,
        failures=failures,
        checks=checks,
        mean_confidence=mean_conf,
        low_confidence_lines=low_lines,
        identifier_warnings=identifier_warnings,
    )


def _label_failures(engine_name: str, failures: list[str]) -> list[str]:
    """Prefix every gate failure with the originating OCR engine name."""
    tag = f"[{engine_name}] "
    return [f if f.startswith("[") else f"{tag}{f}" for f in failures]


def should_run_fallback(
    primary_results: list[OcrResult],
    primary_gate: GateResult,
) -> tuple[bool, str]:
    """Decide whether a failed primary gate justifies running the fallback OCR engine.

    Fallback runs only on empty output / engine error or recoverable check failures
    (``identifier_sanity``, ``junk``, ``cell_grid``, ``sequence``). Confidence-only
    failures on non-empty, structurally valid output keep primary directly because
    fragment gating (Fix H) already isolates weak cells without paying a second OCR pass.
    """
    if not primary_results:
        return True, "fallback_triggered: primary_empty_or_error"
    failed_recoverable = [
        chk for chk in _RECOVERABLE_FAILURE_CHECKS if not primary_gate.checks.get(chk, True)
    ]
    if failed_recoverable:
        return True, f"fallback_triggered: recoverable_checks({','.join(failed_recoverable)})"
    return False, "fallback_skipped: confidence_only_failure (kept primary)"


def _selection_rank(
    item: tuple[list[OcrResult], GateResult, str],
) -> tuple[int, int, int, int, int, float]:
    """Explicit 6-tier deterministic cross-engine ranking (lower tuple wins; ties keep primary):

    1. Junk usability (``junk=True`` beats ``junk=False``)
    2. Fewest identifier / missing-currency warnings
    3. Valid uniform table column grid (``cell_grid=True`` beats ``False``)
    4. Continuous numeric row sequence (``sequence=True`` beats ``False``)
    5. Fewest individual lines/cells below the ``0.85`` confidence floor
    6. Highest mean confidence across all units
    """
    _, gate, _ = item
    return (
        0 if gate.checks.get("junk", True) else 1,
        len(gate.identifier_warnings),
        0 if gate.checks.get("cell_grid", True) else 1,
        0 if gate.checks.get("sequence", True) else 1,
        len(gate.low_confidence_lines),
        -gate.mean_confidence,
    )


def select_best_ocr_attempt(trace: CascadeTrace) -> tuple[list[OcrResult], GateResult, str]:
    """Select the better non-empty OCR attempt from a CascadeTrace using ``_selection_rank``."""
    results, gate, engine, _ = select_best_ocr_attempt_with_reason(trace)
    return results, gate, engine


def select_best_ocr_attempt_with_reason(
    trace: CascadeTrace,
) -> tuple[list[OcrResult], GateResult, str, str]:
    """Select the better non-empty OCR attempt and explain which criterion decided it."""
    candidates: list[tuple[list[OcrResult], GateResult, str]] = []
    if trace.primary_results:
        candidates.append(
            (trace.primary_results, trace.primary_gate or trace.gate_result, trace.primary_engine)
        )
    if trace.fallback_results:
        candidates.append(
            (
                trace.fallback_results,
                trace.fallback_gate or trace.gate_result,
                trace.fallback_engine,
            )
        )
    if not candidates:
        return [], trace.gate_result, trace.used_engine, "both_failed: no_ocr_output"

    if len(candidates) == 1:
        res, gate, eng = candidates[0]
        if trace.selection_reason:
            return res, gate, eng, trace.selection_reason
        return res, gate, eng, f"selected_only_non_empty({eng})"

    p_res, p_gate, p_eng = candidates[0]
    f_res, f_gate, f_eng = candidates[1]
    p_rank = _selection_rank((p_res, p_gate, p_eng))
    f_rank = _selection_rank((f_res, f_gate, f_eng))
    if p_rank <= f_rank:
        winner = (p_res, p_gate, p_eng)
        loser_eng, w_rank, l_rank = f_eng, p_rank, f_rank
    else:
        winner = (f_res, f_gate, f_eng)
        loser_eng, w_rank, l_rank = p_eng, f_rank, p_rank

    criteria = (
        "junk_usability",
        "identifier_warnings",
        "cell_grid",
        "sequence",
        "low_confidence_count",
        "mean_confidence",
    )
    deciding = "primary_tie_break"
    for lbl, wv, lv in zip(criteria, w_rank, l_rank, strict=True):
        if wv != lv:
            if lbl == "mean_confidence":
                deciding = f"{lbl} ({-wv:.3f} vs {-lv:.3f})"
            else:
                deciding = f"{lbl} ({wv} vs {lv})"
            break
    reason = f"both_failed: selected {winner[2]} over {loser_eng} on {deciding}"
    return winner[0], winner[1], winner[2], reason


class OcrCascade:
    """Two-engine OCR cascade: primary -> gate -> conditional fallback -> selected result."""

    def __init__(
        self,
        primary: OcrEngine,
        fallback: OcrEngine,
        gate: Callable[[list[OcrResult]], GateResult] = quality_gate,
        cache: OcrCache | None = None,
    ) -> None:
        self.primary = primary
        self.fallback = fallback
        self.gate = gate
        self.cache = cache
        self.last_trace: CascadeTrace | None = None

    def _run_engine(
        self,
        engine: OcrEngine,
        img: np.ndarray,
        region: tuple[float, float, float, float],
    ) -> tuple[list[OcrResult], GateResult]:
        if self.cache is not None:
            cached = self.cache.get(img, region, engine.name)
            if cached is not None:
                return cached, self.gate(cached)

        results = engine.run(img, region)
        gate_res = self.gate(results)
        if self.cache is not None and gate_res.passed:
            self.cache.put(img, region, engine.name, results)
        return results, gate_res

    def run(
        self,
        img: np.ndarray,
        region: tuple[float, float, float, float],
    ) -> CascadeResult:
        """Run primary once; conditionally run fallback once; return results + gate verdict."""
        try:
            primary_results, primary_gate = self._run_engine(self.primary, img, region)
        except Exception as exc:
            primary_results = []
            primary_gate = GateResult(
                passed=False,
                failures=[f"engine_error: {exc}"],
                checks={
                    "confidence": False,
                    "cell_grid": False,
                    "sequence": False,
                    "junk": False,
                    "identifier_sanity": True,
                },
            )

        if primary_gate.passed:
            trace = CascadeTrace(
                primary_engine=self.primary.name,
                fallback_engine=self.fallback.name,
                used_engine=self.primary.name,
                fell_back=False,
                gate_result=primary_gate,
                primary_failures=[],
                fallback_failures=[],
                selection_reason="primary_passed",
                primary_gate=primary_gate,
                fallback_gate=None,
                primary_results=list(primary_results),
            )
            self.last_trace = trace
            return CascadeResult(
                primary_results, self.primary.name, gate_result=primary_gate, trace=trace
            )

        labeled_primary = _label_failures(self.primary.name, primary_gate.failures)
        run_fb, fb_decision = should_run_fallback(primary_results, primary_gate)

        if not run_fb:
            trace = CascadeTrace(
                primary_engine=self.primary.name,
                fallback_engine=self.fallback.name,
                used_engine=self.primary.name,
                fell_back=False,
                gate_result=primary_gate,
                primary_failures=labeled_primary,
                fallback_failures=[],
                selection_reason=fb_decision,
                primary_gate=primary_gate,
                fallback_gate=None,
                primary_results=list(primary_results),
                fallback_results=[],
            )
            self.last_trace = trace
            return CascadeResult(
                primary_results,
                self.primary.name,
                gate_result=primary_gate,
                trace=trace,
            )

        # Never re-run primary after gate failure; run fallback once.
        try:
            fallback_results, fallback_gate = self._run_engine(self.fallback, img, region)
        except Exception as exc:
            fallback_results = []
            fallback_gate = GateResult(
                passed=False,
                failures=[f"engine_error: {exc}"],
                checks={
                    "confidence": False,
                    "cell_grid": False,
                    "sequence": False,
                    "junk": False,
                    "identifier_sanity": True,
                },
            )

        if fallback_gate.passed:
            trace = CascadeTrace(
                primary_engine=self.primary.name,
                fallback_engine=self.fallback.name,
                used_engine=self.fallback.name,
                fell_back=True,
                gate_result=fallback_gate,
                primary_failures=labeled_primary,
                fallback_failures=[],
                selection_reason=f"fallback_passed ({fb_decision})",
                primary_gate=primary_gate,
                fallback_gate=fallback_gate,
                primary_results=list(primary_results),
                fallback_results=list(fallback_results),
            )
            self.last_trace = trace
            return CascadeResult(
                fallback_results,
                self.fallback.name,
                gate_result=fallback_gate,
                trace=trace,
            )

        labeled_fallback = _label_failures(self.fallback.name, fallback_gate.failures)
        provisional_trace = CascadeTrace(
            primary_engine=self.primary.name,
            fallback_engine=self.fallback.name,
            used_engine=self.fallback.name,
            fell_back=True,
            gate_result=fallback_gate,
            primary_failures=labeled_primary,
            fallback_failures=labeled_fallback,
            selection_reason="",
            primary_gate=primary_gate,
            fallback_gate=fallback_gate,
            primary_results=list(primary_results),
            fallback_results=list(fallback_results),
        )
        best_results, best_gate, best_engine, sel_reason = select_best_ocr_attempt_with_reason(
            provisional_trace
        )
        final_trace = CascadeTrace(
            primary_engine=self.primary.name,
            fallback_engine=self.fallback.name,
            used_engine=best_engine,
            fell_back=True,
            gate_result=best_gate,
            primary_failures=labeled_primary,
            fallback_failures=labeled_fallback,
            selection_reason=sel_reason,
            primary_gate=primary_gate,
            fallback_gate=fallback_gate,
            primary_results=list(primary_results),
            fallback_results=list(fallback_results),
        )
        self.last_trace = final_trace
        return CascadeResult(
            best_results,
            best_engine,
            gate_result=best_gate,
            trace=final_trace,
        )


def unit_confidence_warnings(
    result: OcrResult,
    min_line_confidence: float = _MIN_CONFIDENCE,
) -> tuple[bool, list[str]]:
    """Return ``(is_low_confidence, warnings)`` for one recognised OCR unit."""
    warns: list[str] = []
    is_low = result.confidence < min_line_confidence
    if is_low:
        warns.append(f"confidence: {result.confidence:.4f} below {min_line_confidence:.2f}")
    warns.extend(check_identifier_sanity([result]))
    return is_low, warns


def create_cascade(
    ocr_primary: str | None = None,
    use_cache: bool = True,
) -> OcrCascade:
    """Build the configured OCR cascade (ocria-nano -> rapidocr default, or explicit override)."""
    normalized = resolve_ocr_backend_name(ocr_primary)

    cache = OcrCache() if use_cache else None
    if normalized == "rapidocr":
        return OcrCascade(primary=RapidEngine(), fallback=DoctrEngine(), cache=cache)
    if normalized == "doctr":
        return OcrCascade(primary=DoctrEngine(), fallback=RapidEngine(), cache=cache)
    return OcrCascade(primary=OcriaEngine(), fallback=RapidEngine(), cache=cache)
