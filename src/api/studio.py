"""Studio read models: developer-grade, technical views over the backend's own artefacts.

Nothing here decides anything about a circular. Every value is read from the run artefact, the
RunStore record, the C6 audit log, or recomputed with the backend's own deterministic functions
(``docintel.signals.measure``, ``docintel.router.route``,
``docintel.inspector.render_page_png_bytes``).
A value the backend does not report is ``None`` and the UI shows "not reported by backend".
"""

from __future__ import annotations

import json
import statistics
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel

from src.api import jobs, readmodels
from src.api.auth import SessionCtx, current_session, require
from src.api.config import get_settings
from src.api.normalise import clause_label
from src.api.sanitize import clean_obj, clean_text, key_alias
from src.api.storage import ChainedLog, RunPaths, data_path, read_json, write_json_atomic

router = APIRouter(prefix="/api/studio", tags=["studio"])

# ----------------------------------------------------------------------------- schemas


class Pair(BaseModel):
    compared: int
    not_compared: int
    differences: int
    statuses: dict[str, int]


class SlotStat(BaseModel):
    slot: str
    calls: int
    live_calls: int
    cache_hits: int
    median_latency_ms: float | None
    p95_latency_ms: float | None
    tokens: int | None  # None: the provider reported no token usage for any call of this slot
    http_429_retries: int
    fallbacks: int
    model_id: str | None = None  # only when SHOW_MODEL_IDS=true


class AliasStat(BaseModel):
    alias: str
    calls: int
    live_calls: int
    cache_hits: int
    http_429_retries: int
    fallbacks: int
    median_latency_ms: float | None


class StageSpan(BaseModel):
    stage: str
    start_s: float
    end_s: float | None
    status: str


class Metrics(BaseModel):
    run_id: str
    trace_id: str | None
    status: str
    display_name: str
    document_id: str | None
    circular_no: str | None
    created_at: str
    duration_s: float | None
    # obligations
    obligations: int | None
    verified: int | None
    disputed: int | None
    quarantined: int | None
    a1_a2_agreement_rate: float | None
    obligations_compared: int | None
    # checks
    c1_grounded: int | None
    c1_total: int | None
    c2_agree: int | None
    c2_total: int | None
    c2_no_threshold: int | None
    c3_agree: bool | None
    c3_summary: str | None
    coverage_flags: int | None
    coverage_total_clauses: int | None
    # comparisons
    comparisons: dict[str, Pair]
    drift_count: int | None
    # change intents
    change_intents_by_type: dict[str, int]
    change_intents_by_state: dict[str, int]
    # pages / OCR
    pages_total: int | None
    ocr_pages: int | None
    mean_ocr_confidence: float | None
    ocr_confidences: list[float]
    page_routes: list[str]
    ocr_fallback_used: bool | None
    # timing
    startup_s: float | None
    ingestion_s: float | None
    llm_s: float | None
    stages: list[StageSpan]
    # calls
    calls_total: int | None
    calls_live: int | None
    cache_hit_rate: float | None
    retries_total: int | None
    fallbacks_total: int | None
    slots: list[SlotStat]
    aliases: list[AliasStat]
    # audit & independence
    audit_verified: bool | None
    audit_events: int | None
    a1_a2_same_family: bool | None
    a3_a4_same_family: bool | None
    independence_note: str | None
    debate_rulings: dict[str, int]
    show_model_ids: bool


class TrendPoint(BaseModel):
    run_id: str
    display_name: str
    created_at: str
    status: str
    obligations: int | None
    verified: int | None
    disputed: int | None
    duration_s: float | None
    calls_live: int | None


class Threshold(BaseModel):
    name: str
    value: float


class Signals(BaseModel):
    char_count: int
    text_coverage: float
    image_count: int
    image_coverage: float
    garble_ratio: float
    alnum_ratio: float
    thin_vector_count: int
    native_table_count: int
    rotation: int


class Fragment(BaseModel):
    clause_id: str | None
    clause: str | None
    text: str
    bbox: list[float]
    source: Literal["native", "ocr"]
    confidence: float
    block_index: int | None
    low_confidence: bool
    lexical_doubt: bool
    groundable: bool
    warnings: list[str]


class OcrCheck(BaseModel):
    region_index: int | None
    mean_confidence: float | None
    gate_passed: bool | None
    gate_failures: list[str]
    fell_back: bool | None
    quality_warnings: list[str]
    selection_reason: str | None


class PageRow(BaseModel):
    page: int
    width_pt: float
    height_pt: float
    bucket: str
    reason: str
    signals: Signals
    ocr_regions: list[list[float]]
    fragments: int
    clauses: int
    min_confidence: float | None
    reviewed: bool


class PageDetail(PageRow):
    fragment_list: list[Fragment]
    clause_spans: list[dict[str, Any]]
    ocr_checks: list[OcrCheck]
    thresholds: list[Threshold]


class PagesTable(BaseModel):
    ready: bool
    done: int
    total: int
    rows: list[PageRow]


class Obligation(BaseModel):
    id: str
    obligation_id: str
    status: Literal["VERIFIED", "DISPUTED", "QUARANTINED"]
    clause_id: str | None
    clause: str | None
    page: int | None
    char_start: int | None
    char_end: int | None
    quote: str
    action: str | None
    subject: str | None
    condition: str | None
    threshold: dict[str, Any] | None
    effective_date: str | None
    source_kind: str | None
    min_confidence: float | None
    requires_review: bool | None
    can_auto_pass: bool | None
    verified_by: str | None
    risk_score: int | None
    c1: Literal["grounded", "rejected", "not_run"]
    c2: Literal["agree", "disagree", "agree_no_threshold", "not_run"]
    c4: str | None
    a5_ruling: str | None
    a5_confidence: float | None
    bboxes: list[dict[str, Any]]
    a1: dict[str, Any] | None
    a2: dict[str, Any] | None
    field_conflicts: list[dict[str, Any]]
    debate: dict[str, Any] | None
    rule_resolution: dict[str, Any] | None
    diff: dict[str, Any] | None
    change_ids: list[str]
    reason: str | None


class CallRecord(BaseModel):
    slot: str
    alias: str
    attempt: int | None
    http_status: int | None
    latency_ms: float | None
    tokens: int | None
    cached: bool
    http_429_retries: int
    used_fallback: bool
    fallback_reason: str | None
    model_id: str | None = None


class ReviewIn(BaseModel):
    page: int
    reviewed: bool


class ReviewState(BaseModel):
    pages: dict[int, bool]
    by: dict[int, str]


# ----------------------------------------------------------------------------- helpers


def _show_ids() -> bool:
    return bool(get_settings().show_model_ids)


def _job(run_id: str) -> dict[str, Any]:
    job = jobs.load_job(run_id)
    if job is None:
        raise HTTPException(404, detail={"code": "not_found", "message": "Run not found."})
    return job


def _ts(s: str | None) -> float | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s).timestamp()
    except ValueError:
        return None


def _store(run_id: str) -> dict[str, Any] | None:
    from src.api.storage import resolve_run_store_file

    art = readmodels.load_artifact(run_id) or {}
    f = resolve_run_store_file(
        run_id,
        trace_id=art.get("trace_id"),
        audit_db_path=art.get("audit_db_path"),
    )
    if f is None:
        return None
    return _store_cached(str(f), f.stat().st_mtime)


@lru_cache(maxsize=16)
def _store_cached(path: str, mtime: float) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _pct(sorted_vals: list[float], q: float) -> float | None:
    if not sorted_vals:
        return None
    idx = min(len(sorted_vals) - 1, max(0, round(q * (len(sorted_vals) - 1))))
    return round(sorted_vals[idx], 1)


def _status(f: dict[str, Any]) -> str:
    return "DISPUTED" if readmodels._is_disputed(f) else "VERIFIED"


# ----------------------------------------------------------------------------- metrics


def build_metrics(run_id: str) -> Metrics:
    job = _job(run_id)
    art = readmodels.load_artifact(run_id) if job["status"] == "succeeded" else None
    store = _store(run_id) if art else None
    audit = readmodels.load_audit(run_id)
    events = jobs.read_events(run_id)

    def t(kind: str, last: bool = False) -> float | None:
        xs = [_ts(e["ts"]) for e in events if e["kind"] == kind]
        xs = [x for x in xs if x is not None]
        return (xs[-1] if last else xs[0]) if xs else None

    started = t("run_started") or t("read_started")
    read_start, read_done = t("read_started"), t("read_done")
    find_start, analysis_done = t("find_started"), t("analysis_done")
    stages: list[StageSpan] = []
    if started:
        for st in readmodels.stage_timings(job, events):
            s0, s1 = _ts(st.started_at), _ts(st.finished_at)
            if s0 is not None:
                stages.append(
                    StageSpan(
                        stage=st.stage,
                        start_s=round(s0 - started, 2),
                        end_s=round(s1 - started, 2) if s1 else None,
                        status=st.status,
                    )
                )

    # checks from the audit log
    c1 = [e for e in audit if e["actor"] == "C1"]
    c2 = [e for e in audit if e["actor"] == "C2"]
    rulings = Counter(
        e["outcome"]
        for e in audit
        if e["actor"] == "A5" and e["action"] == "debate_ruling_recommendation"
    )
    region_checks = [
        e["payload"] for e in audit if e["actor"] == "TrackA" and e["action"] == "ocr_region_check"
    ]
    confs = [
        float(p["mean_confidence"])
        for p in region_checks
        if isinstance(p.get("mean_confidence"), int | float)
    ]
    routes: dict[int, str] = {}
    for e in events:
        if e["kind"] == "page_routed" and isinstance(e.get("page"), int):
            routes[e["page"]] = e["detail"].get("route", "unknown")
    pages_total = int(job.get("pages") or 0) or None

    m: dict[str, Any] = dict(
        run_id=run_id,
        trace_id=job.get("trace_id"),
        status=job["status"],
        display_name=job.get("display_name", ""),
        created_at=job["created_at"],
        document_id=None,
        circular_no=None,
        duration_s=round(_ts(job["finished_at"]) - _ts(job["started_at"]), 1)  # type: ignore[operator]
        if job.get("finished_at") and job.get("started_at")
        else None,
        obligations=None,
        verified=None,
        disputed=None,
        quarantined=None,
        a1_a2_agreement_rate=None,
        obligations_compared=None,
        c1_grounded=sum(e["outcome"] == "grounded" for e in c1) if c1 else None,
        c1_total=len(c1) if c1 else None,
        c2_agree=sum(e["outcome"] == "agree" for e in c2) if c2 else None,
        c2_total=len(c2) if c2 else None,
        c2_no_threshold=sum("no_threshold" in str(e["payload"].get("status")) for e in c2)
        if c2
        else None,
        c3_agree=None,
        c3_summary=None,
        coverage_flags=None,
        coverage_total_clauses=None,
        comparisons={},
        drift_count=None,
        change_intents_by_type={},
        change_intents_by_state={},
        pages_total=pages_total,
        ocr_pages=sum(1 for r in routes.values() if r in ("scanned", "mixed")) if routes else None,
        mean_ocr_confidence=round(statistics.fmean(confs), 4) if confs else None,
        ocr_confidences=[],
        page_routes=[routes.get(p, "unknown") for p in range(1, (pages_total or 0) + 1)],
        ocr_fallback_used=None,
        startup_s=round(read_start - started, 2) if started and read_start else None,
        ingestion_s=round(read_done - read_start, 2) if read_start and read_done else None,
        llm_s=round(analysis_done - find_start, 2) if find_start and analysis_done else None,
        stages=stages,
        calls_total=None,
        calls_live=None,
        cache_hit_rate=None,
        retries_total=None,
        fallbacks_total=None,
        slots=[],
        aliases=[],
        audit_verified=None,
        audit_events=len(audit) if audit else None,
        a1_a2_same_family=None,
        a3_a4_same_family=None,
        independence_note=None,
        debate_rulings=dict(rulings),
        show_model_ids=_show_ids(),
    )
    if art:
        findings = art.get("findings") or []
        quarantined = len(art.get("quarantined_obligations") or []) + len(
            art.get("rejected_quotes") or []
        )
        mcd = art.get("maker_checker_deltas") or {}
        cov = art.get("coverage_report") or {}
        rec = art.get("document_record") or {}
        pairs: dict[str, Pair] = {}
        for key, (cnt, st) in {
            "circular_vs_policy": ("circular_vs_policy", "circular_vs_policy_status"),
            "circular_vs_rule": ("circular_vs_rule", "circular_vs_rule_status"),
            "policy_vs_rule": ("policy_vs_rule", "policy_vs_rule_status"),
        }.items():
            sts = Counter(
                (f.get("diff") or {}).get(st) or readmodels.NOT_RECORDED for f in findings
            )
            pairs[key] = Pair(
                compared=sts.get("compared", 0),
                not_compared=sum(v for k, v in sts.items() if k != "compared"),
                differences=sum(
                    len((f.get("diff") or {}).get(cnt) or [])
                    for f in findings
                    if (f.get("diff") or {}).get(st) == "compared"
                ),
                statuses=dict(sts),
            )
        decided = {
            r.get("change_id"): r.get("decision")
            for r in readmodels.decisions_log().iter_raw()
            if r.get("run_id") == run_id
        }
        by_type: Counter[str] = Counter()
        by_state: Counter[str] = Counter()
        for cid, ci, _f in readmodels.change_index(run_id):
            by_type[str(ci.get("gap_type"))] += 1
            by_state[decided.get(cid, "pending")] += 1
        ocr_frag_conf = sorted(
            round(float(fr["confidence"]), 4)
            for c in (art.get("clauses") or {}).values()
            for fr in c.get("fragments") or []
            if fr.get("source") == "ocr" and isinstance(fr.get("confidence"), int | float)
        )
        m.update(
            document_id=rec.get("document_id"),
            circular_no=rec.get("circular_no"),
            obligations=len(findings) + quarantined,
            verified=sum(_status(f) == "VERIFIED" for f in findings),
            disputed=sum(_status(f) == "DISPUTED" for f in findings)
            + sum(
                1
                for k in (art.get("dispute_details") or {})
                if k not in {f["obligation_id"] for f in findings}
            ),
            quarantined=quarantined,
            a1_a2_agreement_rate=mcd.get("obligation_agreement_rate"),
            obligations_compared=mcd.get("total_obligations_compared"),
            c3_agree=art.get("c3_agree"),
            c3_summary=clean_text(art.get("c3_summary")),
            coverage_flags=len(cov.get("flagged_clauses") or [])
            + len(cov.get("partial_flagged_clauses") or [])
            if cov
            else None,
            coverage_total_clauses=cov.get("total_clauses"),
            comparisons=pairs,
            drift_count=sum(
                len((f.get("diff") or {}).get("policy_vs_rule") or []) for f in findings
            ),
            change_intents_by_type=dict(by_type),
            change_intents_by_state=dict(by_state),
            ocr_confidences=ocr_frag_conf,
            pages_total=rec.get("page_count") or pages_total,
            ocr_pages=rec.get("ocr_page_count", m["ocr_pages"]),
            ocr_fallback_used=art.get("used_fallback"),
            audit_verified=art.get("audit_verified"),
            a1_a2_same_family=art.get("a1_a2_same_family"),
            a3_a4_same_family=art.get("a3_a4_same_family"),
            independence_note=clean_text(art.get("independence_note"))
            if not _show_ids()
            else art.get("independence_note"),
        )
        tel = art.get("per_key_telemetry") or {}
        if tel:
            calls = sum(v.get("calls", 0) for v in tel.values())
            live = sum(v.get("live_calls", 0) for v in tel.values())
            m.update(
                calls_total=calls,
                calls_live=live,
                cache_hit_rate=round((calls - live) / calls, 4) if calls else None,
                retries_total=sum(v.get("http_429_retries", 0) for v in tel.values()),
                fallbacks_total=sum(v.get("fallbacks", 0) for v in tel.values()),
                aliases=[
                    AliasStat(
                        alias=key_alias(k),
                        calls=v.get("calls", 0),
                        live_calls=v.get("live_calls", 0),
                        cache_hits=v.get("cache_hits", 0),
                        http_429_retries=v.get("http_429_retries", 0),
                        fallbacks=v.get("fallbacks", 0),
                        median_latency_ms=v.get("median_latency_ms"),
                    )
                    for k, v in sorted(tel.items())
                ],
            )
        if art and art.get("llm_records"):
            m["slots"] = _slot_stats(art)
        elif store:
            m["slots"] = _slot_stats(store)
    return Metrics(**m)


def _slot_stats(store: dict[str, Any]) -> list[SlotStat]:
    by: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in store.get("llm_records") or []:
        by[str(r.get("slot"))].append(r)
    out = []
    for slot in ("a1", "a2", "a3", "a4", "a5", "mid"):
        rs = by.get(slot, [])
        if not rs:
            continue
        lat = sorted(
            float(r["latency_ms"])
            for r in rs
            if isinstance(r.get("latency_ms"), int | float) and not r.get("cached")
        )
        toks = [int(r.get("tokens") or 0) for r in rs]
        models = sorted({str(r.get("model")) for r in rs if r.get("model")})
        out.append(
            SlotStat(
                slot=slot,
                calls=len(rs),
                live_calls=sum(not r.get("cached") for r in rs),
                cache_hits=sum(bool(r.get("cached")) for r in rs),
                median_latency_ms=round(statistics.median(lat), 1) if lat else None,
                p95_latency_ms=_pct(lat, 0.95),
                tokens=sum(toks) if any(toks) else None,
                http_429_retries=sum(int(r.get("http_429_retries") or 0) for r in rs),
                fallbacks=sum(bool(r.get("used_fallback")) for r in rs),
                model_id=", ".join(models) if _show_ids() and models else None,
            )
        )
    return out


def build_trend() -> list[TrendPoint]:
    pts = []
    for j in sorted(jobs.list_jobs(), key=lambda j: j.get("created_at", "")):
        art = readmodels.load_artifact(j["run_id"]) if j["status"] == "succeeded" else None
        fs = (art or {}).get("findings") or []
        tel = (art or {}).get("per_key_telemetry") or {}
        dur = None
        if j.get("started_at") and j.get("finished_at"):
            dur = round(_ts(j["finished_at"]) - _ts(j["started_at"]), 1)  # type: ignore[operator]
        pts.append(
            TrendPoint(
                run_id=j["run_id"],
                display_name=j.get("display_name", ""),
                created_at=j["created_at"],
                status=j["status"],
                obligations=len(fs) + len((art or {}).get("quarantined_obligations") or [])
                if art
                else None,
                verified=sum(_status(f) == "VERIFIED" for f in fs) if art else None,
                disputed=sum(_status(f) == "DISPUTED" for f in fs) if art else None,
                duration_s=dur,
                calls_live=sum(v.get("live_calls", 0) for v in tel.values()) if tel else None,
            )
        )
    return pts


# ----------------------------------------------------------------------------- pages


def _thresholds() -> list[Threshold]:
    from src.docintel.router import RouterConfig

    cfg = RouterConfig()
    return [
        Threshold(name=k, value=float(getattr(cfg, k)))
        for k in (
            "empty_max_chars",
            "min_thin_vectors_outlined",
            "max_garble_ratio",
            "min_chars_for_alnum_check",
            "min_alnum_ratio",
            "poor_text_max_chars",
            "min_image_coverage",
            "min_text_coverage",
            "region_min_area_fraction",
        )
    ]


def _compute_pages(pdf: str, out: str) -> None:
    """Child process: the backend's own measure()+route() for every page; progress to disk."""
    import pymupdf

    from src.docintel.router import route
    from src.docintel.signals import measure

    rows: list[dict[str, Any]] = []
    doc = pymupdf.open(pdf)
    try:
        total = doc.page_count
        for page in doc:
            sig = measure(page)
            dec = route(sig, page)
            rows.append(
                {
                    "page": sig.page,
                    "width_pt": round(page.rect.width, 2),
                    "height_pt": round(page.rect.height, 2),
                    "bucket": dec.bucket.value.upper(),
                    "reason": dec.reason,
                    "ocr_regions": [list(map(float, r)) for r in dec.ocr_regions],
                    "signals": {k: getattr(sig, k) for k in Signals.model_fields},
                }
            )
            if len(rows) % 3 == 0 or len(rows) == total:
                write_json_atomic(
                    Path(out),
                    {"done": len(rows), "total": total, "rows": rows, "ready": len(rows) == total},
                )
    finally:
        doc.close()


_started: dict[str, subprocess.Popen[bytes]] = {}


def _pages_raw(run_id: str) -> dict[str, Any]:
    """Cached per-page diagnostics; computed once per run in a child process (CPU-bound)."""
    from src.api.config import REPO_ROOT

    paths = RunPaths(run_id)
    out = paths.root / "studio_pages.json"
    cached = read_json(out)
    if cached and cached.get("ready"):
        return cached
    proc = _started.get(str(out))
    if (proc is None or proc.poll() not in (None, 0)) and paths.upload.is_file():
        py = get_settings().python_executable or sys.executable
        _started[str(out)] = subprocess.Popen(
            [py, "-m", "src.api.pagediag", str(paths.upload), str(out)],
            cwd=str(REPO_ROOT),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    return cached or {
        "done": 0,
        "total": int((jobs.load_job(run_id) or {}).get("pages") or 0),
        "rows": [],
        "ready": False,
    }


def _fragments_by_page(run_id: str) -> dict[int, list[Fragment]]:
    art = readmodels.load_artifact(run_id) or {}
    seen: set[tuple] = set()
    out: dict[int, list[Fragment]] = defaultdict(list)
    for cid, c in (art.get("clauses") or {}).items():
        for fr in c.get("fragments") or []:
            key = (fr.get("page"), tuple(fr.get("bbox") or []), fr.get("text"))
            if key in seen or not fr.get("page") or not fr.get("bbox"):
                continue
            seen.add(key)
            out[int(fr["page"])].append(
                Fragment(
                    clause_id=cid,
                    clause=clause_label(cid),
                    text=clean_text(fr.get("text"))[:600],
                    bbox=[round(float(x), 2) for x in fr["bbox"]],
                    source="ocr" if fr.get("source") == "ocr" else "native",
                    confidence=round(float(fr.get("confidence") or 0), 4),
                    block_index=fr.get("block_index"),
                    low_confidence=bool(fr.get("low_confidence")),
                    lexical_doubt=bool(fr.get("lexical_doubt")),
                    groundable=bool(fr.get("groundable", True)),
                    warnings=[clean_text(str(w)) for w in fr.get("warnings") or []],
                )
            )
    return out


def _reviews(run_id: str) -> ReviewState:
    pages: dict[int, bool] = {}
    by: dict[int, str] = {}
    for r in ChainedLog(data_path("reviews.jsonl")).iter_raw():
        if r.get("run_id") == run_id:
            pages[int(r["page"])] = bool(r["reviewed"])
            by[int(r["page"])] = r.get("user_name", "")
    return ReviewState(pages=pages, by=by)


def _row(raw: dict[str, Any], frags: list[Fragment], reviewed: bool) -> PageRow:
    confs = [f.confidence for f in frags]
    return PageRow(
        page=raw["page"],
        width_pt=raw["width_pt"],
        height_pt=raw["height_pt"],
        bucket=raw["bucket"],
        reason=raw["reason"],
        signals=Signals(**raw["signals"]),
        ocr_regions=raw["ocr_regions"],
        fragments=len(frags),
        clauses=len({f.clause_id for f in frags}),
        min_confidence=min(confs) if confs else None,
        reviewed=reviewed,
    )


# ----------------------------------------------------------------------------- routes


@router.get("/runs/{run_id}/events")
def run_events_history(run_id: str, ctx: SessionCtx = Depends(current_session)):  # noqa: B008
    _job(run_id)
    return jobs.read_events(run_id)


@router.get("/runs/{run_id}/metrics", response_model=Metrics)
def metrics(run_id: str, ctx: SessionCtx = Depends(current_session)):  # noqa: B008
    return build_metrics(run_id)


@router.get("/trend", response_model=list[TrendPoint])
def trend(ctx: SessionCtx = Depends(current_session)):  # noqa: B008
    return build_trend()


@router.get("/runs/{run_id}/pages", response_model=PagesTable)
def pages_table(run_id: str, ctx: SessionCtx = Depends(current_session)):  # noqa: B008
    _job(run_id)
    raw = _pages_raw(run_id)
    frags = _fragments_by_page(run_id)
    rev = _reviews(run_id).pages
    return PagesTable(
        ready=bool(raw.get("ready")),
        done=int(raw.get("done", 0)),
        total=int(raw.get("total", 0)),
        rows=[
            _row(r, frags.get(r["page"], []), rev.get(r["page"], False))
            for r in raw.get("rows", [])
        ],
    )


@router.get("/runs/{run_id}/pages/{page}", response_model=PageDetail)
def page_detail(run_id: str, page: int, ctx: SessionCtx = Depends(current_session)):  # noqa: B008
    _job(run_id)
    raw = _pages_raw(run_id)
    row = next((r for r in raw.get("rows", []) if r["page"] == page), None)
    if row is None:
        raise HTTPException(
            409 if not raw.get("ready") else 404,
            detail={
                "code": "not_ready" if not raw.get("ready") else "not_found",
                "message": "Page diagnostics are being computed."
                if not raw.get("ready")
                else "No such page.",
            },
        )
    frags = _fragments_by_page(run_id).get(page, [])
    art = readmodels.load_artifact(run_id) or {}
    spans = []
    for cid, c in (art.get("clauses") or {}).items():
        if c.get("page_start") and c["page_start"] <= page <= (
            c.get("page_end") or c["page_start"]
        ):
            spans.append(
                {
                    "clause_id": cid,
                    "clause": clause_label(cid),
                    "char_start": c.get("char_start"),
                    "char_end": c.get("char_end"),
                    "has_ocr": c.get("has_ocr"),
                    "min_confidence": c.get("min_confidence"),
                    "requires_review": c.get("requires_review"),
                    "review_reasons": [clean_text(str(r)) for r in c.get("review_reasons") or []],
                }
            )
    checks = [
        OcrCheck(
            region_index=e["payload"].get("region_index"),
            mean_confidence=e["payload"].get("mean_confidence"),
            gate_passed=e["payload"].get("gate_passed"),
            gate_failures=[clean_text(str(x)) for x in e["payload"].get("gate_failures") or []],
            fell_back=e["payload"].get("fell_back"),
            quality_warnings=[
                clean_text(str(x)) for x in e["payload"].get("quality_warnings") or []
            ],
            selection_reason=clean_text(str(e["payload"].get("selection_reason") or "")) or None,
        )
        for e in readmodels.load_audit(run_id)
        if e["actor"] == "TrackA"
        and e["action"] == "ocr_region_check"
        and e["payload"].get("page") == page
    ]
    base = _row(row, frags, _reviews(run_id).pages.get(page, False))
    return PageDetail(
        **base.model_dump(),
        fragment_list=frags,
        clause_spans=spans,
        ocr_checks=checks,
        thresholds=_thresholds(),
    )


_SESSION_DEP = Depends(current_session)


@router.get(
    "/runs/{run_id}/pages/{page}/image",
    response_class=Response,
    responses={200: {"content": {"image/png": {}}}},
)
def page_image(
    run_id: str,
    page: int,
    dpi: int = Query(110, ge=24, le=200),
    ctx: SessionCtx = _SESSION_DEP,
):
    job = _job(run_id)
    paths = RunPaths(run_id)
    cache = paths.root / "studio_png" / f"p{page}-{dpi}.png"
    if not cache.is_file():
        from src.docintel.inspector import render_page_png_bytes

        try:
            png = render_page_png_bytes(str(paths.upload), page, dpi=dpi)
        except (IndexError, ValueError) as exc:
            # While Track A reads the reference bank policy PDF during live ingest,
            # page events exceed upload page count (e.g. page 20/25). Fall back to
            # rendering the matching page of the run's reference policy PDF so the
            # live preview never shows a broken image.
            policy_pdf = (job.get("worker_config") or {}).get("policy_pdf")
            if not policy_pdf or not Path(policy_pdf).is_file():
                raise HTTPException(
                    404, detail={"code": "not_found", "message": "No such page."}
                ) from exc
            cache = paths.root / "studio_png" / f"policy-p{page}-{dpi}.png"
            if cache.is_file():
                return Response(
                    cache.read_bytes(),
                    media_type="image/png",
                    headers={"Cache-Control": "private, max-age=3600"},
                )
            try:
                png = render_page_png_bytes(str(policy_pdf), page, dpi=dpi)
            except (IndexError, ValueError) as exc2:
                raise HTTPException(
                    404, detail={"code": "not_found", "message": "No such page."}
                ) from exc2
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(png)
    return Response(
        cache.read_bytes(),
        media_type="image/png",
        headers={"Cache-Control": "private, max-age=3600"},
    )


@router.get("/runs/{run_id}/obligations", response_model=list[Obligation])
def obligations(run_id: str, ctx: SessionCtx = Depends(current_session)):  # noqa: B008
    job = _job(run_id)
    art = readmodels.load_artifact(run_id) if job["status"] == "succeeded" else None
    if art is None:
        raise HTTPException(
            409, detail={"code": "not_ready", "message": "Results are not ready yet."}
        )
    audit = readmodels.load_audit(run_id)
    c1 = readmodels._c1_index(audit)
    c2 = readmodels._span_index(audit, "C2")
    changes_by_ob: dict[str, list[str]] = defaultdict(list)
    for cid, _ci, f in readmodels.change_index(run_id):
        changes_by_ob[f["obligation_id"]].append(cid)
    out: list[Obligation] = []
    for f in art.get("findings") or []:
        d = f.get("l3_dispute_detail") or {}
        key = (str(f.get("clause_id")), " ".join(str(f.get("quote") or "").split()))
        g = c1.get(key)
        c2e = c2.get(f["obligation_id"])
        c2s = "not_run"
        if c2e:
            st = str(c2e["payload"].get("status") or "")
            c2s = "agree_no_threshold" if "no_threshold" in st else c2e["outcome"]
        out.append(
            Obligation(
                id=f["finding_id"],
                obligation_id=f["obligation_id"],
                status=_status(f),  # type: ignore[arg-type]
                clause_id=f.get("clause_id"),
                clause=clause_label(f.get("clause_id")),
                page=f.get("page"),
                char_start=f.get("char_start"),
                char_end=f.get("char_end"),
                quote=clean_text(f.get("quote")),
                action=f.get("action"),
                subject=clean_text(f.get("subject")),
                condition=clean_text((d.get("a1_versions") or [{}])[0].get("condition")) or None,
                threshold=f.get("threshold"),
                effective_date=f.get("effective_date"),
                source_kind=f.get("source_kind"),
                min_confidence=f.get("min_confidence"),
                requires_review=f.get("requires_review"),
                can_auto_pass=f.get("can_auto_pass"),
                verified_by=f.get("verified_by"),
                risk_score=f.get("risk_score"),
                c1="not_run" if g is None else ("grounded" if g else "rejected"),
                c2=c2s,  # type: ignore[arg-type]
                c4=(f.get("applicability") or {}).get("value"),
                a5_ruling=f.get("a5_ruling"),
                a5_confidence=f.get("a5_confidence"),
                bboxes=[
                    {"page": fr["page"], "bbox": fr["bbox"], "source": fr.get("source")}
                    for fr in f.get("fragments") or []
                    if fr.get("page") and fr.get("bbox")
                ],
                a1=clean_obj((d.get("a1_versions") or [None])[0])
                if not _show_ids()
                else (d.get("a1_versions") or [None])[0],
                a2=clean_obj((d.get("a2_versions") or [None])[0])
                if not _show_ids()
                else (d.get("a2_versions") or [None])[0],
                field_conflicts=clean_obj(d.get("field_conflicts") or []),
                debate=clean_obj(f.get("debate")) if f.get("debate") else None,
                rule_resolution=clean_obj(f.get("rule_resolution"))
                if f.get("rule_resolution")
                else None,
                diff=clean_obj(f.get("diff")) if f.get("diff") else None,
                change_ids=changes_by_ob.get(f["obligation_id"], []),
                reason=None,
            )
        )
    n = 0
    for rq in art.get("rejected_quotes") or []:
        n += 1
        out.append(_quarantined(f"Q-{n:03d}", rq, "C1 rejected: quote not found in circular"))
    for q in [
        *(art.get("quarantined_obligations") or []),
        *(art.get("policy_quarantined_obligations") or []),
    ]:
        n += 1
        out.append(
            _quarantined(f"Q-{n:03d}", q, clean_text(str(q.get("error") or "schema quarantine")))
        )
    return out


def _quarantined(qid: str, q: dict[str, Any], reason: str) -> Obligation:
    return Obligation(
        id=qid,
        obligation_id=qid,
        status="QUARANTINED",
        clause_id=q.get("clause_id"),
        clause=clause_label(q.get("clause_id")),
        page=None,
        char_start=None,
        char_end=None,
        quote=clean_text(q.get("quote")),
        action=clean_text(str(q.get("raw_action") or "")) or None,
        subject=None,
        condition=None,
        threshold=None,
        effective_date=None,
        source_kind=None,
        min_confidence=None,
        requires_review=True,
        can_auto_pass=False,
        verified_by=None,
        risk_score=None,
        c1="rejected" if "C1" in reason else "not_run",
        c2="not_run",
        c4=None,
        a5_ruling=None,
        a5_confidence=None,
        bboxes=[],
        a1=None,
        a2=None,
        field_conflicts=[],
        debate=None,
        rule_resolution=None,
        diff=None,
        change_ids=[],
        reason=reason,
    )


class AnnexSummaryLink(BaseModel):
    annex_obligation_id: str
    annex_clause_id: str
    linked_body_obligation_id: str
    linked_body_clause_id: str
    subject: str
    match_method: str | None = None
    match_score: str | None = None


@router.get("/runs/{run_id}/annex-links", response_model=list[AnnexSummaryLink])
def annex_links(run_id: str, ctx: SessionCtx = Depends(current_session)):  # noqa: B008
    job = _job(run_id)
    art = readmodels.load_artifact(run_id) if job["status"] == "succeeded" else None
    if art is None:
        raise HTTPException(
            409, detail={"code": "not_ready", "message": "Results are not ready yet."}
        )
    raw = art.get("annex_summary_links")
    if isinstance(raw, list) and raw:
        items = raw
    else:
        items = [
            ev.get("payload") or {}
            for ev in readmodels.load_audit(run_id)
            if ev.get("action") == "annex_summary_deduplicated"
            and isinstance(ev.get("payload"), dict)
        ]
    return [
        AnnexSummaryLink(
            annex_obligation_id=str(it.get("annex_obligation_id") or ""),
            annex_clause_id=str(it.get("annex_clause_id") or ""),
            linked_body_obligation_id=str(it.get("linked_body_obligation_id") or ""),
            linked_body_clause_id=str(it.get("linked_body_clause_id") or ""),
            subject=clean_text(str(it.get("subject") or "")),
            match_method=str(it.get("match_method")) if it.get("match_method") else None,
            match_score=str(it.get("match_score")) if it.get("match_score") else None,
        )
        for it in items
        if it.get("annex_obligation_id") and it.get("linked_body_obligation_id")
    ]


@router.get("/runs/{run_id}/calls", response_model=list[CallRecord])
def calls(run_id: str, ctx: SessionCtx = Depends(current_session)):  # noqa: B008
    job = _job(run_id)
    art = readmodels.load_artifact(run_id) if job["status"] == "succeeded" else None
    source_records = (art or {}).get("llm_records")
    if source_records is None:
        store = _store(run_id)
        if store is None:
            return []
        source_records = store.get("llm_records") or []
    show = _show_ids()
    return [
        CallRecord(
            slot=str(r.get("slot")),
            alias=key_alias(r.get("key_alias")),
            attempt=r.get("attempt_number"),
            http_status=r.get("http_status"),
            latency_ms=r.get("latency_ms"),
            tokens=int(r["tokens"]) if r.get("tokens") else None,
            cached=bool(r.get("cached")),
            http_429_retries=int(r.get("http_429_retries") or 0),
            used_fallback=bool(r.get("used_fallback")),
            fallback_reason=(
                "timeout"
                if any(k in str(r.get("fallback_reason")).lower() for k in ("timeout", "timed out"))
                else "rate_limited"
                if any(
                    k in str(r.get("fallback_reason")).lower() for k in ("429", "rate", "throttl")
                )
                else "auth_error"
                if any(
                    k in str(r.get("fallback_reason")).lower()
                    for k in ("401", "403", "auth", "denied")
                )
                else "bad_response"
                if any(
                    k in str(r.get("fallback_reason")).lower()
                    for k in ("json", "parse", "schema", "invalid", "bad")
                )
                else "provider_error"
            )
            if r.get("fallback_reason")
            else None,
            model_id=str(r.get("model")) if show and r.get("model") else None,
        )
        for r in source_records
    ]


@router.get("/runs/{run_id}/costs")
def run_costs(run_id: str, ctx: SessionCtx = Depends(current_session)):  # noqa: B008
    from src.agents.client import estimate_call_cost_usd, load_slot_pricing

    _job(run_id)
    art = readmodels.load_artifact(run_id) or {}
    records = art.get("llm_records") or []
    pricing = load_slot_pricing()
    by_slot: dict[str, dict[str, Any]] = {}
    total = 0.0
    calls_with_cost = 0
    for r in records:
        slot = str(r.get("slot") or "")
        tok = int(r["tokens"]) if r.get("tokens") else None
        cached = bool(r.get("cached"))
        cost = r.get("estimated_cost_usd")
        if cost is None:
            cost = estimate_call_cost_usd(slot, tok, cached=cached, pricing=pricing)
        if cost is not None:
            calls_with_cost += 1
            total += float(cost)
        bucket = by_slot.setdefault(slot, {"calls": 0, "tokens": 0, "estimated_cost_usd": 0.0})
        bucket["calls"] += 1
        bucket["tokens"] += tok or 0
        if cost is not None:
            bucket["estimated_cost_usd"] = round(bucket["estimated_cost_usd"] + float(cost), 8)
    return {
        "run_id": run_id,
        "currency": "USD",
        "is_estimate": True,
        "label": "estimate",
        "pricing_source": "config/models.toml [pricing] (placeholder estimate, 2026-12-26)",
        "calls_total": len(records),
        "calls_with_cost": calls_with_cost,
        "total_cost_usd": round(total, 8) if calls_with_cost else None,
        "by_slot": by_slot,
    }


@router.get("/runs/{run_id}/reviews", response_model=ReviewState)
def get_reviews(run_id: str, ctx: SessionCtx = Depends(current_session)):  # noqa: B008
    _job(run_id)
    return _reviews(run_id)


@router.post("/runs/{run_id}/reviews", response_model=ReviewState)
def set_review(
    run_id: str,
    body: ReviewIn,
    ctx: SessionCtx = Depends(require("analyst")),  # noqa: B008
):
    job = _job(run_id)
    if body.page < 1 or body.page > int(job.get("pages") or 0):
        raise HTTPException(422, detail={"code": "invalid", "message": "No such page."})
    ChainedLog(data_path("reviews.jsonl")).append(
        {
            "ts": jobs.now_iso(),
            "run_id": run_id,
            "page": body.page,
            "reviewed": body.reviewed,
            "user_id": ctx.user.id,
            "user_name": ctx.user.name,
        }
    )
    readmodels.actions_log().append(
        {
            "ts": jobs.now_iso(),
            "user_id": ctx.user.id,
            "user_name": ctx.user.name,
            "action": "page_reviewed" if body.reviewed else "page_unreviewed",
            "detail": f"page {body.page}",
            "run_id": run_id,
        }
    )
    return _reviews(run_id)
