import hashlib
import logging
import os
import re
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pymupdf
from sqlalchemy import create_engine
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.orm import Session

from src.contracts.clause import ClauseRegistry
from src.contracts.context import ContextPack
from src.contracts.document import DatePrecision, DocumentRecord
from src.contracts.enums import DocType, PageBucket, RelationKind, SourceKind
from src.contracts.errors import DocIntelError
from src.contracts.fragment import TextFragment
from src.docintel.events import EventCallback, PipelineEvent, emit_event
from src.docintel.layout import StyleLookup, extract_native_fragments_with_styles
from src.docintel.merge import merge_page, strip_running_headers
from src.docintel.ocr.base import assemble_ocr_table
from src.docintel.ocr.cascade import (
    FALLBACK_CURRENCY_WARNING,
    OCR_BACKEND_LICENCES,
    OcrCascade,
    OcrEscalation,
    create_cascade,
    get_ocr_backend_licence,
    resolve_ocr_backend_name,
    unit_confidence_warnings,
)
from src.docintel.ocr.lexical import validate_ocr_lexically
from src.docintel.pack import build_context_pack as _build_context_pack
from src.docintel.preprocess import preprocess_image, render, should_preprocess
from src.docintel.router import (
    PageDecision,
    RouterConfig,
    is_scanned_document,
    measure_and_route_document,
)
from src.docintel.segment import segment
from src.docintel.signals import PageSignals
from src.docintel.tables import ExtractedTable, extract_clean_tables
from src.ingestion.config import IngestionSettings
from src.ingestion.relation import resolve as resolve_relation
from src.ingestion.store import (
    derive_manual_document_id,
    ensure_documents_schema,
    get_by_sha256,
    list_known_records,
    save_record,
)
from src.ingestion.watcher import _pick_opening_title

logger = logging.getLogger(__name__)
_TRACK_A_AUDIT_VAR: ContextVar[tuple[Any, str] | None] = ContextVar(
    "_TRACK_A_AUDIT_VAR", default=None
)


@contextmanager
def track_a_audit_context(audit_log: Any, trace_id: str) -> Iterator[None]:
    """Bind an AuditLog + trace_id for Track A calls without altering process_document()."""
    token = _TRACK_A_AUDIT_VAR.set((audit_log, trace_id))
    try:
        yield
    finally:
        _TRACK_A_AUDIT_VAR.reset(token)


_UNTRUSTWORTHY_TEXT_REASONS = frozenset(
    {"outlined text", "image-only page", "garbled text layer", "bad encoding"}
)
_CIRCULAR_RE = re.compile(r"\bRBI/(?:[A-Z]+/)?\d{4}-(?:\d{4}|\d{2})/\d+\b")
_DEPT_RE = re.compile(
    r"\b([A-Z]{2,6})(?:\.[A-Z]{2,8}(?:\s*&\s*[A-Z]{2,8})?){1,5}"
    r"(?:\.?No\.?)?\.?\s*\d+/\d{2,4}[.-]\d{2}[.-]\d{2,4}/\d{4}-\d{2,4}\b"
)
_MONTH_NAME = (
    r"(?:January|February|March|April|May|June|July|August|" r"September|October|November|December)"
)
_FULL_DATE_RE = re.compile(rf"\b({_MONTH_NAME})\s*(\d{{1,2}})\s*,\s*(\d{{4}})\b")
_MONTH_YEAR_RE = re.compile(rf"\b({_MONTH_NAME})\s*[-–]\s*(\d{{4}})\b")
_UPDATED_AS_ON_RE = re.compile(
    r"\(?\bUpdated\s+as\s+on\s+([^)\n]+)\)?",
    flags=re.IGNORECASE,
)
_BODY_START_RE = re.compile(
    r"^(?:please\s+refer\s+to\b|table\s+of\s+contents\b|introduction\b|"
    r"chapter\s*[-–—]?\s*[ivx0-9]+|part\s+[a-z0-9]+|1\.\s+|2\.\s+on\s+a\s+review)",
    flags=re.IGNORECASE,
)
_HEADER_ANCHOR_RE = re.compile(
    r"(?:RBI/(?:[A-Z]+/)?\d{4}-(?:\d{4}|\d{2})/\d+|RB[I1l]/\d{4}|"
    r"[A-Z]{2,6}(?:\.[A-Z]{2,8}(?:\s*&\s*[A-Z]{2,8})?){1,5})",
)
_EFFECTIVE_TRIGGER_RE = re.compile(
    r"\b(?:shall\s+come\s+into\s+(?:force|effect)|come\s+into\s+(?:force|effect)|"
    r"shall\s+be\s+effective|effective\s+(?:from|on|date)|with\s+effect\s+from|"
    r"applicable\s+to\b[^.;]{0,100}?\bon\s+or\s+after)\b",
    flags=re.IGNORECASE,
)
_EFFECTIVE_DOC_SUBJECT_RE = re.compile(
    r"\b(?:above\s+amendments?|these\s+(?:amendment\s+)?directions|this\s+circular|"
    r"these\s+guidelines|this\s+policy|amendment\s+directions)\b",
    flags=re.IGNORECASE,
)
_EFFECTIVE_FOOTNOTE_RE = re.compile(
    r"^(?:\d+\s+)?(?:modified|inserted|substituted|deleted|omitted|amended)\s+vide\b|"
    r"\b(?:modified|inserted|substituted|deleted|omitted|amended)\s+vide\b",
    flags=re.IGNORECASE,
)
_CONDITION_CLAUSE_RE = re.compile(
    r"(?:,\s*or\s+an?\s+earlier\s+date[^.]+|(?:,\s*|\s+)(?:unless|subject\s+to)\s+[^.]+|"
    r"\bfor\s+all\s+[^.]+\bon\s+or\s+after\b|\bwhen\s+adopted\b[^.]+)",
    flags=re.IGNORECASE,
)


@dataclass(frozen=True)
class OcrTraceEntry:
    """Recorded OCR cascade decision and output rows for one region."""

    page: int
    region: tuple[float, float, float, float]
    engine: str
    gate_passed: bool
    gate_checks: dict[str, bool]
    gate_failures: list[str]
    fell_back: bool
    table_rows: list[list[str]] | None = None
    mean_confidence: float | None = None
    low_confidence_lines: list[dict[str, object]] = field(default_factory=list)
    identifier_warnings: list[str] = field(default_factory=list)
    lexical_warnings: list[str] = field(default_factory=list)
    selection_reason: str = ""
    ocr_backend: str = ""
    ocr_backend_licence: str = ""
    used_fallback: bool = False
    fallback_reason: str | None = None
    quality_warnings: list[str] = field(default_factory=list)


def _derive_fallback_reason(
    fell_back: bool,
    primary_failures: list[str],
    selection_reason: str,
) -> str | None:
    """Return a non-empty fallback reason whenever OCR fallback ran."""
    if not fell_back:
        return None
    cleaned = [str(f).strip() for f in primary_failures if str(f).strip()]
    if cleaned:
        return "; ".join(dict.fromkeys(cleaned))
    if selection_reason.strip():
        return selection_reason.strip()
    return "fallback_triggered"


def _lookup_licence(backend: str) -> str:
    key = backend.strip().lower()
    if key in OCR_BACKEND_LICENCES:
        return get_ocr_backend_licence(key)
    return "test-stub"


@dataclass(frozen=True)
class FailedPageRecord:
    """Recorded details for a page whose OCR cascade escalated and was excluded."""

    page: int
    status: str
    reason: str
    gate_failures: list[str]
    low_confidence_lines: list[dict[str, object]] = field(default_factory=list)


@dataclass(frozen=True)
class Layer2Artifacts:
    """Full Layer 2 outputs including intermediate signals, traces, and events."""

    record: DocumentRecord
    registry: ClauseRegistry
    signals: list[PageSignals]
    decisions: list[PageDecision]
    page_sizes: dict[int, tuple[float, float]]
    page_fragments: dict[int, list[TextFragment]]
    ocr_traces: dict[int, list[OcrTraceEntry]]
    events: list[PipelineEvent]
    elapsed_seconds: float
    notes: list[str] = field(default_factory=list)
    tables: list[ExtractedTable] = field(default_factory=list)
    failed_pages: list[FailedPageRecord] = field(default_factory=list)
    escalations: list[OcrEscalation] = field(default_factory=list)
    ocr_backend: str = ""
    ocr_backend_licence: str = ""
    used_fallback: bool = False
    fallback_reason: str | None = None


def _parse_calendar_date(text: str) -> date | None:
    m_mdy = re.search(rf"\b({_MONTH_NAME})\s*(\d{{1,2}}),\s*(\d{{4}})\b", text)
    if m_mdy:
        try:
            return datetime.strptime(
                f"{m_mdy.group(1)} {int(m_mdy.group(2))}, {m_mdy.group(3)}",
                "%B %d, %Y",
            ).date()
        except ValueError:
            pass
    m_dmy = re.search(rf"\b(\d{{1,2}})\s*({_MONTH_NAME}),?\s*(\d{{4}})\b", text)
    if m_dmy:
        try:
            return datetime.strptime(
                f"{m_dmy.group(2)} {int(m_dmy.group(1))}, {m_dmy.group(3)}",
                "%B %d, %Y",
            ).date()
        except ValueError:
            pass
    m_num = re.search(r"\b(\d{2})[./-](\d{2})[./-](\d{4})\b", text)
    if m_num:
        try:
            return date(int(m_num.group(3)), int(m_num.group(2)), int(m_num.group(1)))
        except ValueError:
            pass
    return None


def extract_effective_date(text: str) -> tuple[date | None, str | None, str | None]:
    """Extract document-level effective_date, source sentence, and optional condition note."""
    collapsed = " ".join(text.split())
    if not collapsed:
        return None, None, None

    sentences = [s.strip() for s in re.split(r"(?<=[.;])\s+", collapsed) if s.strip()]
    for sent in sentences:
        if _EFFECTIVE_FOOTNOTE_RE.search(sent):
            continue
        trig = _EFFECTIVE_TRIGGER_RE.search(sent)
        if not trig:
            continue
        # Only match document commencement/operative rules, not internal product/scheme w.e.f notes
        # unless the sentence refers to the circular/directions/amendment itself.
        if (
            not _EFFECTIVE_DOC_SUBJECT_RE.search(sent)
            and "with effect from" in trig.group(0).lower()
        ):
            continue
        tail = sent[trig.start() :]
        parsed = _parse_calendar_date(tail) or _parse_calendar_date(sent)
        if parsed is None:
            continue
        cond_match = _CONDITION_CLAUSE_RE.search(sent)
        condition = cond_match.group(0).lstrip(", ").strip() if cond_match else None
        return parsed, sent, condition
    return None, None, None


def _infer_issue_date_precision(value: date | str | None) -> DatePrecision | None:
    if value is None:
        return None
    if isinstance(value, date):
        return "day"
    if re.fullmatch(r"\d{4}-\d{2}", value):
        return "month"
    return "year"


def _parse_issue_date(text: str) -> date | str | None:
    m_full = _FULL_DATE_RE.search(text)
    if m_full:
        try:
            return datetime.strptime(
                f"{m_full.group(1)} {int(m_full.group(2))}, {m_full.group(3)}",
                "%B %d, %Y",
            ).date()
        except ValueError:
            pass
    m_my = _MONTH_YEAR_RE.search(text)
    if m_my:
        try:
            dt = datetime.strptime(f"{m_my.group(1)} 1, {m_my.group(2)}", "%B %d, %Y")
            return f"{dt.year:04d}-{dt.month:02d}"
        except ValueError:
            pass
    return None


def _parse_issue_date_with_source(text: str) -> tuple[date | str | None, str | None]:
    m_full = _FULL_DATE_RE.search(text)
    if m_full:
        try:
            return (
                datetime.strptime(
                    f"{m_full.group(1)} {int(m_full.group(2))}, {m_full.group(3)}",
                    "%B %d, %Y",
                ).date(),
                m_full.group(0),
            )
        except ValueError:
            pass
    m_my = _MONTH_YEAR_RE.search(text)
    if m_my:
        try:
            dt = datetime.strptime(f"{m_my.group(1)} 1, {m_my.group(2)}", "%B %d, %Y")
            return f"{dt.year:04d}-{dt.month:02d}", m_my.group(0)
        except ValueError:
            pass
    return None, None


def extract_issue_and_update_dates(
    page1_lines: list[str],
    opening_blob: str = "",
) -> tuple[date | str | None, str | None, date | str | None, str | None]:
    """Prefer header-block issue date over body dates, tolerating OCR spacing; capture updates."""
    header_lines: list[str] = []
    for raw in page1_lines:
        ln = " ".join(raw.split())
        if not ln:
            continue
        if _BODY_START_RE.match(ln):
            break
        header_lines.append(ln)

    updated_date: date | str | None = None
    updated_line: str | None = None
    non_update_header: list[tuple[int, str]] = []
    for idx, ln in enumerate(header_lines):
        m_upd = _UPDATED_AS_ON_RE.search(ln)
        if m_upd:
            if updated_date is None:
                cand_u = _parse_issue_date(m_upd.group(1))
                if cand_u is not None:
                    updated_date = cand_u
                    updated_line = ln
            # Strip the parenthetical update phrase so any original date on the same line survives.
            stripped = _UPDATED_AS_ON_RE.sub("", ln).strip()
            if stripped:
                non_update_header.append((idx, stripped))
        else:
            non_update_header.append((idx, ln))

    anchor_indices = [idx for idx, ln in header_lines_with_idx(non_update_header)]
    if anchor_indices:
        # Check lines on or within 2 positions of the circular/dept header anchor first.
        anchor_set = {a + offset for a in anchor_indices for offset in range(-1, 3)}
        for idx, ln in non_update_header:
            if idx in anchor_set:
                parsed = _parse_issue_date(ln)
                if parsed is not None:
                    return parsed, ln, updated_date, updated_line

    for _, ln in non_update_header:
        parsed = _parse_issue_date(ln)
        if parsed is not None:
            return parsed, ln, updated_date, updated_line

    fallback_blob = _UPDATED_AS_ON_RE.sub("", opening_blob)
    fallback_date, fallback_src = _parse_issue_date_with_source(fallback_blob)
    return fallback_date, fallback_src, updated_date, updated_line


def header_lines_with_idx(lines: list[tuple[int, str]]) -> list[tuple[int, str]]:
    return [(idx, ln) for idx, ln in lines if _HEADER_ANCHOR_RE.search(ln)]


def _derive_metadata(
    pdf_path: Path,
    doc: pymupdf.Document,
    per_page_frags: dict[int, list[TextFragment]],
) -> tuple[
    str | None,
    str | None,
    str | None,
    str,
    date | str | None,
    str | None,
    date | str | None,
    str | None,
]:
    opening_lines: list[str] = []
    groundable_opening_lines: list[str] = []
    for pno in range(1, min(3, doc.page_count + 1)):
        for frag in per_page_frags.get(pno, []):
            stripped = frag.text.strip()
            if not stripped:
                continue
            opening_lines.append(stripped)
            if frag.groundable:
                groundable_opening_lines.append(stripped)
    opening_blob = "\n".join(opening_lines)[:4000]
    page1_lines = [f.text.strip() for f in per_page_frags.get(1, []) if f.text.strip()]

    circ_match = _CIRCULAR_RE.search(opening_blob)
    circular_no = circ_match.group(0) if circ_match else None

    dept_match = _DEPT_RE.search(opening_blob)
    dept_ref: str | None = " ".join(dept_match.group(0).split()) if dept_match else None
    dept_code: str | None = None
    if circular_no and circular_no.count("/") >= 3:
        dept_code = circular_no.split("/")[1]
    elif dept_match:
        dept_code = dept_match.group(1)

    issue_date, issue_source, updated_date, updated_source = extract_issue_and_update_dates(
        page1_lines,
        opening_blob=opening_blob,
    )

    meta_title = str((doc.metadata or {}).get("title", "")).strip()
    title = meta_title
    if not title:
        title_source = "\n".join(groundable_opening_lines or opening_lines)
        title = _pick_opening_title(title_source) or ""
    if not title:
        for line in opening_lines:
            if (
                len(line) >= 12
                and "RESERVE BANK" not in line.upper()
                and not _CIRCULAR_RE.search(line)
                and not _FULL_DATE_RE.search(line)
                and not _MONTH_YEAR_RE.search(line)
                and any(ch.isascii() and ch.isalpha() for ch in line)
            ):
                title = line
                break
    if not title:
        title = pdf_path.stem

    return (
        circular_no,
        dept_code,
        dept_ref,
        title,
        issue_date,
        issue_source,
        updated_date,
        updated_source,
    )


def _open_existing_store_session() -> tuple[Session, object] | None:
    """Open the Layer 1 store session if a persisted database with documents already exists."""
    cfg = IngestionSettings()
    if cfg.database_url.startswith("sqlite:///"):
        db_file = Path(cfg.database_url.removeprefix("sqlite:///"))
        if not db_file.is_file():
            return None
    engine = create_engine(cfg.database_url)
    try:
        if not sa_inspect(engine).has_table("documents"):
            engine.dispose()
            return None
        ensure_documents_schema(engine)
        return Session(engine), engine
    except Exception:
        engine.dispose()
        return None


def _run_with_watchdog(
    fn,
    *args,
    timeout_seconds: float | None,
    pool: ThreadPoolExecutor | None = None,
):
    """Run CPU work on a worker thread with non-blocking timeout cleanup."""
    if timeout_seconds is None:
        return fn(*args)
    if pool is not None:
        future = pool.submit(fn, *args)
        try:
            return future.result(timeout=timeout_seconds)
        except FuturesTimeoutError:
            future.cancel()
            raise
    own_pool = ThreadPoolExecutor(max_workers=1)
    future = own_pool.submit(fn, *args)
    try:
        result = future.result(timeout=timeout_seconds)
        own_pool.shutdown(wait=True)
        return result
    except FuturesTimeoutError:
        own_pool.shutdown(wait=False, cancel_futures=True)
        raise


def _run_ocr_regions(
    work_img,
    decision: PageDecision,
    cascade: OcrCascade,
) -> tuple[list[TextFragment], list[OcrTraceEntry], list[OcrEscalation]]:
    """Pure CPU OCR cascade step returning fragments, traces, and unusable-region escalations."""
    ocr_frags: list[TextFragment] = []
    traces: list[OcrTraceEntry] = []
    unusable_escalations: list[OcrEscalation] = []

    for region in decision.ocr_regions:
        run_out = cascade.run(work_img, region)
        ocr_results, engine_name = run_out
        trace = cascade.last_trace
        gate_for_diag = run_out.gate_result
        gate_passed = gate_for_diag.passed
        gate_checks = dict(gate_for_diag.checks)
        fell_back = trace.fell_back if trace is not None else False
        selection_reason = trace.selection_reason if trace is not None else ""
        if trace is not None:
            gate_failures = list(dict.fromkeys([*trace.primary_failures, *trace.fallback_failures]))
        else:
            gate_failures = [f"[{engine_name}] {msg}" for msg in gate_for_diag.failures]

        low_lines = [
            {
                "text": ln.text,
                "confidence": ln.confidence,
                "bbox": ln.bbox,
            }
            for ln in gate_for_diag.low_confidence_lines
        ]

        if not ocr_results and not any("empty" in g.lower() for g in gate_failures):
            gate_failures.append(f"[{engine_name}] empty OCR result")
        # A region is usable iff it returned non-empty OCR units and passed the junk check.
        usable = bool(ocr_results) and gate_checks.get("junk", True)
        page_quality_warnings = (
            [FALLBACK_CURRENCY_WARNING] if (fell_back and engine_name == "rapidocr") else []
        )
        page_licence = _lookup_licence(engine_name)
        primary_fails = list(trace.primary_failures) if trace is not None else gate_failures
        page_fallback_reason = _derive_fallback_reason(fell_back, primary_fails, selection_reason)
        if not usable:
            traces.append(
                OcrTraceEntry(
                    page=decision.page,
                    region=region,
                    engine=engine_name,
                    gate_passed=False,
                    gate_checks=gate_checks,
                    gate_failures=gate_failures,
                    fell_back=fell_back,
                    table_rows=None,
                    mean_confidence=gate_for_diag.mean_confidence,
                    low_confidence_lines=low_lines,
                    identifier_warnings=list(gate_for_diag.identifier_warnings),
                    lexical_warnings=[],
                    selection_reason=selection_reason,
                    ocr_backend=engine_name,
                    ocr_backend_licence=page_licence,
                    used_fallback=fell_back,
                    fallback_reason=page_fallback_reason,
                    quality_warnings=list(page_quality_warnings),
                )
            )
            unusable_escalations.append(
                OcrEscalation(
                    region=region,
                    primary_failures=list(trace.primary_failures) if trace else gate_failures,
                    fallback_failures=list(trace.fallback_failures) if trace else [],
                )
            )
            continue

        assembled_table = assemble_ocr_table(ocr_results)
        table_rows = assembled_table.to_text_grid() if assembled_table is not None else None
        lex_updates, lex_report = validate_ocr_lexically(ocr_results, table=assembled_table)
        lex_warn_msgs = [w for finding in lex_report.findings for w in finding.warnings]
        traces.append(
            OcrTraceEntry(
                page=decision.page,
                region=region,
                engine=engine_name,
                gate_passed=gate_passed,
                gate_checks=gate_checks,
                gate_failures=gate_failures,
                fell_back=fell_back,
                table_rows=table_rows,
                mean_confidence=gate_for_diag.mean_confidence,
                low_confidence_lines=low_lines,
                identifier_warnings=list(gate_for_diag.identifier_warnings),
                lexical_warnings=lex_warn_msgs,
                selection_reason=selection_reason,
                ocr_backend=engine_name,
                ocr_backend_licence=page_licence,
                used_fallback=fell_back,
                fallback_reason=page_fallback_reason,
                quality_warnings=list(page_quality_warnings),
            )
        )
        for idx, res in enumerate(ocr_results):
            unit_low, unit_warns = unit_confidence_warnings(res)
            lex_warns, lex_checks = lex_updates.get(idx, ([], ()))
            combined_warns = list(dict.fromkeys([*unit_warns, *lex_warns]))
            has_lex_doubt = bool(lex_warns)
            ocr_frags.append(
                TextFragment(
                    text=res.text,
                    page=decision.page,
                    bbox=res.bbox,
                    source=SourceKind.OCR,
                    confidence=min(1.0, max(0.0, res.confidence)),
                    ocr_engine=engine_name,
                    block_index=0,
                    warnings=combined_warns,
                    low_confidence=unit_low,
                    lexical_doubt=has_lex_doubt,
                    lexical_checks=lex_checks,
                    groundable=not (unit_low or has_lex_doubt or bool(combined_warns)),
                )
            )
    return ocr_frags, traces, unusable_escalations


def _extract_ocr_page(
    *,
    decision: PageDecision,
    scanned_doc: bool,
    native: list[TextFragment],
    styles: StyleLookup,
    work_img: Any,
    declared_rot: int,
    cascade: OcrCascade,
    emit: EventCallback,
    page_timeout_seconds: float | None = 120.0,
    watchdog_pool: ThreadPoolExecutor | None = None,
) -> tuple[list[TextFragment], StyleLookup, list[OcrTraceEntry], list[OcrEscalation], str | None]:
    """Run preprocess + OCR cascade for one pre-rendered page with its own watchdog budget."""
    needs_prep = should_preprocess(decision, scanned_doc)
    t_page_start = time.perf_counter()

    if needs_prep:
        emit(
            PipelineEvent(
                stage="preprocess",
                page=decision.page,
                status="started",
                detail="deskew & denoise",
            )
        )
        try:
            work_img = _run_with_watchdog(
                preprocess_image,
                work_img,
                declared_rot,
                timeout_seconds=page_timeout_seconds,
                pool=watchdog_pool,
            )
        except FuturesTimeoutError:
            reason = f"watchdog timeout after {page_timeout_seconds:.2f}s; page skipped"
            logger.warning("Page %d skipped by watchdog: %s", decision.page, reason)
            emit(
                PipelineEvent(
                    stage="preprocess",
                    page=decision.page,
                    status="skipped",
                    detail=reason,
                )
            )
            return merge_page(native, []), styles, [], [], reason
        emit(
            PipelineEvent(
                stage="preprocess",
                page=decision.page,
                status="completed",
                detail="prepared 300dpi",
            )
        )

    remaining = (
        max(0.001, page_timeout_seconds - (time.perf_counter() - t_page_start))
        if page_timeout_seconds is not None
        else None
    )
    emit(
        PipelineEvent(
            stage="ocr",
            page=decision.page,
            status="started",
            detail=f"{len(decision.ocr_regions)} region(s)",
        )
    )
    try:
        ocr_frags, traces, unusable_escalations = _run_with_watchdog(
            _run_ocr_regions,
            work_img,
            decision,
            cascade,
            timeout_seconds=remaining,
            pool=watchdog_pool,
        )
    except FuturesTimeoutError:
        reason = f"watchdog timeout after {page_timeout_seconds:.2f}s; page skipped"
        logger.warning("Page %d skipped by watchdog: %s", decision.page, reason)
        emit(
            PipelineEvent(
                stage="ocr",
                page=decision.page,
                status="skipped",
                detail=reason,
            )
        )
        return merge_page(native, []), styles, [], [], reason

    if unusable_escalations:
        emit(
            PipelineEvent(
                stage="ocr",
                page=decision.page,
                status="failed",
                detail=unusable_escalations[0].detail,
            )
        )
        return merge_page(native, ocr_frags), styles, traces, unusable_escalations, None

    engines = ",".join(sorted({t.engine for t in traces}))
    emit(
        PipelineEvent(
            stage="ocr",
            page=decision.page,
            status="completed",
            detail=f"engine={engines} regions={len(traces)}",
        )
    )
    return merge_page(native, ocr_frags), styles, traces, [], None


def _extract_page_fragments(
    page: pymupdf.Page,
    decision: PageDecision,
    scanned_doc: bool,
    cascade: OcrCascade | None,
    emit: EventCallback,
    page_timeout_seconds: float | None = 120.0,
) -> tuple[list[TextFragment], StyleLookup, list[OcrTraceEntry], list[OcrEscalation]]:
    if decision.bucket is PageBucket.EMPTY:
        return [], {}, [], []

    native: list[TextFragment] = []
    styles: StyleLookup = {}
    if decision.reason not in _UNTRUSTWORTHY_TEXT_REASONS:
        native, styles = extract_native_fragments_with_styles(page)

    if decision.ocr_regions:
        active_cascade = cascade or create_cascade()
        # Render on main thread so PyMuPDF doc is never touched across threads.
        work_img = render(page, dpi=300)
        declared_rot = int(page.rotation)
        merged, styles, traces, unusable_escalations, _ = _extract_ocr_page(
            decision=decision,
            scanned_doc=scanned_doc,
            native=native,
            styles=styles,
            work_img=work_img,
            declared_rot=declared_rot,
            cascade=active_cascade,
            emit=emit,
            page_timeout_seconds=page_timeout_seconds,
        )
        return merged, styles, traces, unusable_escalations

    return merge_page(native, []), styles, [], []


def run_layer2_pipeline(
    pdf_path: str | Path,
    doc_type: DocType,
    on_event: EventCallback | None = None,
    config: RouterConfig | None = None,
    raise_on_ocr_escalation: bool = True,
    page_timeout_seconds: float | None = 120.0,
    existing_record: DocumentRecord | None = None,
    session: Session | None = None,
    persist_enriched: bool = True,
    ocr_primary: str | None = None,
) -> Layer2Artifacts:
    """Execute the full Layer 2 pipeline page by page and return all artifacts."""
    path = Path(pdf_path)
    events: list[PipelineEvent] = []
    t_start = time.perf_counter()
    bound_audit = _TRACK_A_AUDIT_VAR.get()

    def _audit_emit(
        action: str,
        outcome: str,
        payload: dict[str, Any] | None = None,
        *,
        span_id: str | None = None,
    ) -> None:
        if bound_audit is None:
            return
        from src.audit.c6 import AuditEvent

        a_log, a_tid = bound_audit
        a_log.append(
            AuditEvent(
                trace_id=a_tid,
                span_id=span_id,
                actor="TrackA",
                action=action,
                outcome=outcome,
                payload=payload or {},
            )
        )

    emit_lock = threading.Lock()

    def _emit(event: PipelineEvent) -> None:
        with emit_lock:
            events.append(event)
            if bound_audit is not None:
                _audit_emit(
                    event.stage,
                    event.status,
                    {"detail": event.detail, "page": event.page, "file": path.name},
                    span_id=f"tracka-p{event.page}" if event.page else f"tracka-{event.stage}",
                )
            if on_event is not None:
                on_event(event)

    emit_event(_emit, "load", "started", f"opening {path.name}")
    if not path.is_file():
        emit_event(_emit, "load", "failed", f"missing file: {path}")
        raise DocIntelError("load", f"file not found: {path}")

    pdf_bytes = path.read_bytes()
    if not pdf_bytes.lstrip().startswith(b"%PDF"):
        emit_event(_emit, "load", "failed", "file does not start with %PDF magic bytes")
        raise DocIntelError("load", f"file is not a valid PDF (%PDF header missing): {path}")

    pdf_sha256 = hashlib.sha256(pdf_bytes).hexdigest()

    # Resolve the authoritative Layer 1 DocumentRecord and document_id before reading text.
    store_session: Session | None = None
    store_engine = None
    base_record = existing_record
    active_session = session
    if base_record is None:
        if active_session is not None:
            base_record = get_by_sha256(active_session, pdf_sha256)
        else:
            opened = _open_existing_store_session()
            if opened is not None:
                store_session, store_engine = opened
                candidate = get_by_sha256(store_session, pdf_sha256)
                if candidate is not None:
                    base_record = candidate
                    active_session = store_session
                else:
                    store_session.close()
                    store_engine.dispose()
                    store_session = None
                    store_engine = None

    document_id = (
        base_record.document_id
        if base_record is not None
        else derive_manual_document_id(path, pdf_sha256)
    )

    try:
        doc = pymupdf.open(path)
    except Exception as exc:
        if store_session is not None:
            store_session.close()
        if store_engine is not None:
            store_engine.dispose()
        emit_event(_emit, "load", "failed", str(exc))
        raise DocIntelError("load", f"unusable PDF file: {exc}") from exc

    if not doc.is_pdf or doc.page_count == 0:
        doc.close()
        if store_session is not None:
            store_session.close()
        if store_engine is not None:
            store_engine.dispose()
        emit_event(_emit, "load", "failed", "unusable or 0-page PDF")
        raise DocIntelError("load", "unusable or 0-page PDF")

    try:
        page_count = doc.page_count
        emit_event(_emit, "load", "completed", f"loaded {page_count} pages")

        signals, decisions = measure_and_route_document(doc, config=config, on_event=_emit)
        scanned = is_scanned_document(decisions, config=config)

        page_sizes: dict[int, tuple[float, float]] = {}
        page_fragments: dict[int, list[TextFragment]] = {}
        all_styles: StyleLookup = {}
        ocr_traces: dict[int, list[OcrTraceEntry]] = {}
        table_bboxes_by_page: dict[int, list[tuple[float, float, float, float]]] = {}
        doc_notes: list[str] = []
        doc_warnings: list[str] = []
        failed_page_records: list[FailedPageRecord] = []
        failed_page_numbers: list[int] = []
        escalations: list[OcrEscalation] = []
        cascade: OcrCascade | None = None

        has_ocr_pages = any(d.ocr_regions for d in decisions)
        if has_ocr_pages:
            cascade = (
                create_cascade(ocr_primary=ocr_primary)
                if ocr_primary is not None
                else create_cascade()
            )
        if not any(d.ocr_regions and should_preprocess(d, scanned) for d in decisions):
            emit_event(_emit, "preprocess", "skipped", "born-digital / non-scanned path")
        if not has_ocr_pages:
            emit_event(_emit, "ocr", "skipped", "no OCR regions scheduled")

        # Phase 1 (main thread): extract native text/styles and pre-render OCR pages.
        # PyMuPDF Document/Page objects are never touched across threads.
        ocr_jobs: list[tuple[PageDecision, list[TextFragment], StyleLookup, Any, int]] = []
        page_results: dict[
            int,
            tuple[
                list[TextFragment],
                StyleLookup,
                list[OcrTraceEntry],
                list[OcrEscalation],
                str | None,
            ],
        ] = {}

        for page, sig, decision in zip(doc, signals, decisions, strict=True):
            rect = page.rect
            page_sizes[decision.page] = (float(rect.width), float(rect.height))
            if sig.native_table_count > 0:
                try:
                    native_boxes = [
                        (float(t.bbox[0]), float(t.bbox[1]), float(t.bbox[2]), float(t.bbox[3]))
                        for t in page.find_tables().tables
                    ]
                    if native_boxes:
                        table_bboxes_by_page[decision.page] = native_boxes
                except Exception:
                    pass
            if decision.bucket is PageBucket.EMPTY:
                page_results[decision.page] = ([], {}, [], [], None)
                continue
            native: list[TextFragment] = []
            styles: StyleLookup = {}
            if decision.reason not in _UNTRUSTWORTHY_TEXT_REASONS:
                native, styles = extract_native_fragments_with_styles(page)
            if decision.ocr_regions:
                work_img = render(page, dpi=300)
                declared_rot = int(page.rotation)
                ocr_jobs.append((decision, native, styles, work_img, declared_rot))
            else:
                page_results[decision.page] = (merge_page(native, []), styles, [], [], None)

        # Phase 2 (concurrent across OCR pages, bounded 2-3 workers, shared watchdog pool).
        if ocr_jobs:
            assert cascade is not None
            ocr_workers = min(3, max(1, (os.cpu_count() or 2) // 2), len(ocr_jobs))
            with (
                ThreadPoolExecutor(max_workers=ocr_workers) as page_pool,
                ThreadPoolExecutor(max_workers=ocr_workers) as watchdog_pool,
            ):
                futs = {
                    page_pool.submit(
                        _extract_ocr_page,
                        decision=dec,
                        scanned_doc=scanned,
                        native=nat,
                        styles=sty,
                        work_img=img,
                        declared_rot=rot,
                        cascade=cascade,
                        emit=_emit,
                        page_timeout_seconds=page_timeout_seconds,
                        watchdog_pool=watchdog_pool,
                    ): dec.page
                    for dec, nat, sty, img, rot in ocr_jobs
                }
                for fut, pno in futs.items():
                    page_results[pno] = fut.result()

        # Phase 3 (deterministic page order 1..page_count): merge results & record failures.
        for decision in decisions:
            merged, styles, traces, unusable_escalations, skip_reason = page_results[decision.page]
            if unusable_escalations:
                exc = unusable_escalations[0]
                gate_failures = list(dict.fromkeys([*exc.primary_failures, *exc.fallback_failures]))
                low_lines = [line for tr in traces for line in tr.low_confidence_lines]
                escalations.extend(unusable_escalations)
                failed_page_numbers.append(decision.page)
                failed_page_records.append(
                    FailedPageRecord(
                        page=decision.page,
                        status="failed",
                        reason=exc.detail,
                        gate_failures=gate_failures,
                        low_confidence_lines=low_lines,
                    )
                )
                warn_msg = f"page {decision.page} OCR failed (unusable): {'; '.join(gate_failures)}"
                doc_warnings.append(warn_msg)
                doc_notes.append(warn_msg)
                logger.warning("Human queue OCR failure for %s: %s", path.name, warn_msg)
                if not any(f.source is SourceKind.OCR for f in merged):
                    merged, styles = ([f for f in merged if f.source is SourceKind.NATIVE], styles)
            elif decision.ocr_regions and skip_reason is not None:
                failed_page_numbers.append(decision.page)
                failed_page_records.append(
                    FailedPageRecord(
                        page=decision.page,
                        status="failed",
                        reason=skip_reason,
                        gate_failures=[skip_reason],
                    )
                )
                warn_msg = f"page {decision.page} OCR skipped ({skip_reason})"
                doc_warnings.append(warn_msg)
                doc_notes.append(warn_msg)
                logger.warning("Human queue OCR skipped for %s: %s", path.name, warn_msg)
            page_fragments[decision.page] = merged
            all_styles.update(styles)
            if traces:
                ocr_traces[decision.page] = traces
                ocr_boxes = [t.region for t in traces if t.table_rows]
                if ocr_boxes:
                    table_bboxes_by_page.setdefault(decision.page, []).extend(ocr_boxes)
                for tr in traces:
                    if tr.fell_back:
                        primary_lbl = cascade.primary.name if cascade is not None else "primary"
                        fb_detail = (
                            f"page {decision.page} OCR fallback ({primary_lbl} -> {tr.engine}): "
                            f"{'; '.join(tr.gate_failures)} [{tr.selection_reason}]"
                        )
                        emit_event(_emit, "ocr", "fallback", fb_detail, page=decision.page)
                        doc_notes.append(fb_detail)
                        if any(
                            "engine_error:" in f or "unavailable" in f.lower()
                            for f in tr.gate_failures
                        ):
                            doc_warnings.append(fb_detail)
                        for qw in tr.quality_warnings:
                            if qw not in doc_warnings:
                                doc_warnings.append(qw)
                            doc_notes.append(f"page {decision.page}: {qw}")
                            emit_event(
                                _emit,
                                "ocr",
                                "fallback_quality_warning",
                                qw,
                                page=decision.page,
                            )
                    if not tr.gate_passed:
                        doc_notes.append(
                            f"page {decision.page} OCR gate failed ({tr.engine}); "
                            f"retained fragments for fragment/clause gating: "
                            f"{'; '.join(tr.gate_failures)}"
                        )
                    if tr.low_confidence_lines:
                        doc_notes.append(
                            f"page {decision.page} low-confidence OCR lines: "
                            f"{tr.low_confidence_lines}"
                        )
                    for warn in tr.identifier_warnings:
                        logger.warning("Page %d %s", decision.page, warn)
                        doc_notes.append(f"page {decision.page}: {warn}")
                    for warn in tr.lexical_warnings:
                        pref = f"page {decision.page}: {warn}"
                        doc_warnings.append(pref)
                        doc_notes.append(pref)

        non_empty_pages = sum(1 for d in decisions if d.bucket is not PageBucket.EMPTY)
        if (
            non_empty_pages > 0
            and len(failed_page_numbers) >= non_empty_pages
            and raise_on_ocr_escalation
        ):
            if escalations:
                raise escalations[0]
            raise DocIntelError(
                "ocr", f"all {non_empty_pages} non-empty page(s) failed reading/OCR"
            )

        emit_event(_emit, "merge", "started", "normalising reading order")
        emit_event(_emit, "merge", "completed", f"merged {page_count} pages")

        emit_event(_emit, "strip_headers", "started", "stripping repeated headers/footers")
        ordered_pages = [page_fragments[pno] for pno in range(1, page_count + 1)]
        before_count = sum(len(p) for p in ordered_pages)
        stripped_pages = strip_running_headers(
            ordered_pages,
            page_heights={pno: sz[1] for pno, sz in page_sizes.items()},
            table_bboxes=table_bboxes_by_page,
        )
        for pno, frags in enumerate(stripped_pages, start=1):
            page_fragments[pno] = frags
        after_count = sum(len(p) for p in stripped_pages)
        emit_event(
            _emit,
            "strip_headers",
            "completed",
            f"removed {before_count - after_count} header/footer fragment(s)",
        )

        (
            circular_no,
            dept_code,
            dept_ref,
            title,
            issue_date,
            issue_source,
            updated_date,
            updated_source,
        ) = _derive_metadata(
            path,
            doc,
            page_fragments,
        )
        issue_precision = _infer_issue_date_precision(issue_date)
        if issue_date is not None and issue_source:
            issue_str = issue_date.isoformat() if isinstance(issue_date, date) else issue_date
            doc_notes.append(
                f"issue_date={issue_str} (precision={issue_precision}) from: {issue_source!r}"
            )
        if updated_date is not None:
            upd_str = updated_date.isoformat() if isinstance(updated_date, date) else updated_date
            doc_notes.append(f"updated_as_on={upd_str} from: {updated_source!r}")

        emit_event(_emit, "segment", "started", "segmenting clauses")
        flat_fragments = [f for pno in range(1, page_count + 1) for f in page_fragments[pno]]
        registry = segment(flat_fragments, document_id=document_id, styles=all_styles)
        emit_event(
            _emit,
            "segment",
            "completed",
            f"segmented {len(registry.clauses)} clause(s)",
        )
        for clause in registry.clauses:
            if not clause.requires_review:
                continue
            gate_reasons: list[str] = []
            lex_reasons: list[str] = []
            for frag in clause.fragments:
                eng_tag = f"[{frag.ocr_engine}] " if frag.ocr_engine else ""
                for w in frag.warnings:
                    if w.startswith(("B1:", "B2:", "B3:")):
                        if w not in lex_reasons:
                            lex_reasons.append(w)
                    else:
                        labeled = w if w.startswith("[") else f"{eng_tag}{w}"
                        if labeled not in gate_reasons:
                            gate_reasons.append(labeled)
                if frag.low_confidence and not any("below" in g for g in gate_reasons):
                    labeled = f"{eng_tag}confidence: {frag.confidence:.4f} below 0.85"
                    if labeled not in gate_reasons:
                        gate_reasons.append(labeled)
            clause_region = (0.0, 0.0, 0.0, 0.0)
            for pno in range(clause.page_start, clause.page_end + 1):
                if pno in ocr_traces and ocr_traces[pno]:
                    clause_region = ocr_traces[pno][0].region
                    break
            esc = OcrEscalation(
                region=clause_region,
                primary_failures=gate_reasons,
                fallback_failures=[],
                clause_id=clause.clause_id,
                lexical_warnings=lex_reasons,
            )
            escalations.append(esc)
            detail_parts: list[str] = []
            if gate_reasons:
                detail_parts.append(f"gate_failures=[{'; '.join(gate_reasons)}]")
            if lex_reasons:
                detail_parts.append(f"lexical_warnings=[{'; '.join(lex_reasons)}]")
            msg = (
                f"clause {clause.clause_id} requires review (page {clause.page_start}): "
                + " | ".join(detail_parts or ["requires_review"])
            )
            doc_warnings.append(msg)
            doc_notes.append(msg)
            logger.warning("Clause escalation for %s: %s", path.name, msg)
            emit_event(_emit, "segment", "escalated", msg, page=clause.page_start)

        # Evaluate effective_date across full document sentences in reading order.
        body_for_effective = "\n".join(f.text.strip() for f in flat_fragments if f.text.strip())
        effective_date, eff_sentence, eff_condition = extract_effective_date(body_for_effective)
        if effective_date is not None and eff_sentence is not None:
            eff_note = f"effective_date={effective_date.isoformat()} from: {eff_sentence!r}"
            if eff_condition:
                eff_note += f" (condition: {eff_condition})"
            doc_notes.append(eff_note)

        ocr_page_count = sum(1 for d in decisions if d.bucket is PageBucket.OCR_NEEDED)
        cleaned_tables = extract_clean_tables(doc, ocr_traces=ocr_traces)
        for tbl in cleaned_tables:
            for tbl_note in tbl.notes:
                doc_notes.append(f"table: {tbl_note}")
            for tbl_amb in tbl.ambiguities:
                doc_notes.append(f"table ambiguity: {tbl_amb}")
        if ocr_page_count > 0 and circular_no is None and doc_type is DocType.CIRCULAR:
            note = "circular_no failed to parse on OCR'd circular document (surfaced, not silenced)"
            logger.warning("%s: %s", path.name, note)
            doc_notes.append(note)
        known_records = list_known_records(active_session) if active_session is not None else []
        if base_record is not None:
            storage_stem = Path(base_record.storage_path).stem
            unprefixed_storage_stem = (
                storage_stem.split("_", 1)[1]
                if re.match(r"^[0-9a-f]{12}_", storage_stem)
                else storage_stem
            )
            resolved_title = base_record.title
            if not resolved_title or resolved_title in (
                path.stem,
                storage_stem,
                unprefixed_storage_stem,
            ):
                resolved_title = title
            final_circular_no = circular_no or base_record.circular_no
            final_dept_code = dept_code or base_record.dept_code
            final_dept_ref = dept_ref or base_record.dept_ref
            final_issue_date = issue_date if issue_date is not None else base_record.issue_date
            final_issue_precision = (
                issue_precision if issue_date is not None else base_record.issue_date_precision
            )
            final_issue_source = (
                issue_source if issue_date is not None else base_record.issue_date_source_text
            )
            final_relation = base_record.relation
            final_relates_to = list(base_record.relates_to)
            if base_record.source_url is None or base_record.relation is RelationKind.UNKNOWN:
                subject_snapshot = base_record.model_copy(
                    update={
                        "circular_no": final_circular_no,
                        "dept_code": final_dept_code,
                        "dept_ref": final_dept_ref,
                        "title": resolved_title,
                    }
                )
                l2_rel, l2_targets = resolve_relation(
                    None,
                    known_records,
                    body_text=registry.full_text,
                    subject_record=subject_snapshot,
                )
                if l2_rel is not RelationKind.UNKNOWN or base_record.source_url is None:
                    final_relation = l2_rel
                    final_relates_to = l2_targets
            record = base_record.model_copy(
                update={
                    "circular_no": final_circular_no,
                    "dept_code": final_dept_code,
                    "dept_ref": final_dept_ref,
                    "title": resolved_title,
                    "issue_date": final_issue_date,
                    "issue_date_precision": final_issue_precision,
                    "issue_date_source_text": final_issue_source,
                    "effective_date": effective_date or base_record.effective_date,
                    "relation": final_relation,
                    "relates_to": final_relates_to,
                    "page_count": page_count,
                    "ocr_page_count": ocr_page_count,
                    "is_scanned_doc": scanned,
                    "failed_page_count": len(failed_page_numbers),
                    "failed_pages": sorted(failed_page_numbers),
                    "warnings": list(dict.fromkeys([*base_record.warnings, *doc_warnings])),
                }
            )
            if persist_enriched and active_session is not None:
                save_record(active_session, record)
        else:
            draft_record = DocumentRecord(
                document_id=document_id,
                doc_type=doc_type,
                circular_no=circular_no,
                dept_code=dept_code,
                dept_ref=dept_ref,
                title=title,
                issue_date=issue_date,
                issue_date_precision=issue_precision,
                issue_date_source_text=issue_source,
                effective_date=effective_date,
                source_url=None,
                pdf_sha256=pdf_sha256,
                storage_path=str(path),
                relation=RelationKind.UNKNOWN,
                relates_to=[],
                page_count=page_count,
                ocr_page_count=ocr_page_count,
                is_scanned_doc=scanned,
                ingested_at=datetime.now(UTC),
                failed_page_count=len(failed_page_numbers),
                failed_pages=sorted(failed_page_numbers),
                warnings=doc_warnings,
            )
            l2_rel, l2_targets = resolve_relation(
                None,
                known_records,
                body_text=registry.full_text,
                subject_record=draft_record,
            )
            record = draft_record.model_copy(update={"relation": l2_rel, "relates_to": l2_targets})
    finally:
        doc.close()
        if store_session is not None:
            store_session.close()
        if store_engine is not None:
            store_engine.dispose()

    used_engines = [tr.engine for tr_list in ocr_traces.values() for tr in tr_list]
    if used_engines:
        unique_engines = sorted(set(used_engines))
        if len(unique_engines) == 1:
            run_ocr_backend = unique_engines[0]
        elif "ocria-nano" in unique_engines:
            run_ocr_backend = "ocria-nano"
        else:
            run_ocr_backend = unique_engines[0]
    elif cascade is not None:
        run_ocr_backend = cascade.primary.name
    else:
        run_ocr_backend = resolve_ocr_backend_name(ocr_primary)
    run_ocr_licence = _lookup_licence(run_ocr_backend)
    run_used_fallback = any(tr.fell_back for tr_list in ocr_traces.values() for tr in tr_list)
    if run_used_fallback:
        fb_reasons = [
            tr.fallback_reason or tr.selection_reason or "; ".join(tr.gate_failures)
            for tr_list in ocr_traces.values()
            for tr in tr_list
            if tr.fell_back
        ]
        cleaned_fb = [r.strip() for r in fb_reasons if r and r.strip()]
        run_ocr_fallback_reason: str | None = (
            "; ".join(dict.fromkeys(cleaned_fb)) if cleaned_fb else "fallback_triggered"
        )
    else:
        run_ocr_fallback_reason = None

    if bound_audit is not None:
        _audit_emit(
            "ocr_routing",
            "review_required"
            if (failed_page_numbers or any(c.requires_review for c in registry.clauses))
            else "ok",
            {
                "document_id": record.document_id,
                "doc_type": record.doc_type.value,
                "page_count": record.page_count,
                "ocr_page_count": record.ocr_page_count,
                "is_scanned_doc": record.is_scanned_doc,
                "failed_pages": record.failed_pages,
                "ocr_backend": run_ocr_backend,
                "ocr_backend_licence": run_ocr_licence,
                "used_fallback": run_used_fallback,
                "fallback_reason": run_ocr_fallback_reason,
            },
            span_id=record.document_id,
        )
        for pno, tr_list in sorted(ocr_traces.items()):
            for idx_t, tr in enumerate(tr_list):
                _audit_emit(
                    "ocr_region_check",
                    "ok" if tr.gate_passed else "flagged",
                    {
                        "document_id": record.document_id,
                        "page": pno,
                        "region_index": idx_t,
                        "engine": tr.engine,
                        "ocr_backend": tr.ocr_backend or tr.engine,
                        "ocr_backend_licence": tr.ocr_backend_licence or _lookup_licence(tr.engine),
                        "used_fallback": tr.used_fallback,
                        "fallback_reason": tr.fallback_reason,
                        "quality_warnings": list(tr.quality_warnings),
                        "mean_confidence": tr.mean_confidence,
                        "gate_passed": tr.gate_passed,
                        "gate_failures": list(tr.gate_failures),
                        "fell_back": tr.fell_back,
                        "lexical_warnings": list(tr.lexical_warnings),
                        "selection_reason": tr.selection_reason,
                    },
                    span_id=f"tracka-ocr-p{pno}-r{idx_t}",
                )
        for clause in registry.clauses:
            if clause.requires_review or clause.has_non_groundable or clause.has_lexical_doubt:
                _audit_emit(
                    "review_flag",
                    "requires_review",
                    {
                        "document_id": record.document_id,
                        "clause_id": clause.clause_id,
                        "page_start": clause.page_start,
                        "min_confidence": clause.min_confidence,
                        "review_reasons": list(clause.review_reasons),
                    },
                    span_id=clause.clause_id,
                )
        _audit_emit(
            "process_document",
            "ok",
            {
                "document_id": record.document_id,
                "doc_type": record.doc_type.value,
                "clause_count": len(registry.clauses),
                "review_clause_count": sum(1 for c in registry.clauses if c.needs_human_review),
                "warnings_count": len(record.warnings),
                "ocr_backend": run_ocr_backend,
                "ocr_backend_licence": run_ocr_licence,
                "used_fallback": run_used_fallback,
                "fallback_reason": run_ocr_fallback_reason,
            },
            span_id=record.document_id,
        )

    return Layer2Artifacts(
        record=record,
        registry=registry,
        signals=signals,
        decisions=decisions,
        page_sizes=page_sizes,
        page_fragments=page_fragments,
        ocr_traces=ocr_traces,
        events=events,
        elapsed_seconds=time.perf_counter() - t_start,
        notes=doc_notes,
        tables=cleaned_tables,
        failed_pages=failed_page_records,
        escalations=escalations,
        ocr_backend=run_ocr_backend,
        ocr_backend_licence=run_ocr_licence,
        used_fallback=run_used_fallback,
        fallback_reason=run_ocr_fallback_reason,
    )


def process_ingested_document(
    record: DocumentRecord,
    session: Session | None = None,
    persist: bool = True,
) -> tuple[DocumentRecord, ClauseRegistry]:
    """Run Layer 2 over an existing Layer 1 DocumentRecord, enriching it in place."""
    artifacts = run_layer2_pipeline(
        pdf_path=record.storage_path,
        doc_type=record.doc_type,
        existing_record=record,
        session=session,
        persist_enriched=persist,
    )
    return artifacts.record, artifacts.registry


def process_document(pdf_path: str, doc_type: DocType) -> tuple[DocumentRecord, ClauseRegistry]:
    """Run the full Layer 2 pipeline on one PDF. Deterministic: the same file in,
    the same clause_ids out. Raises DocIntelError on an unusable file."""
    artifacts = run_layer2_pipeline(pdf_path=pdf_path, doc_type=doc_type)
    return artifacts.record, artifacts.registry


def build_context_pack(registry: ClauseRegistry, clause_ids: list[str]) -> ContextPack:
    """Assemble the pack for A2. Pure function over the registry, no I/O."""
    return _build_context_pack(registry, clause_ids)
