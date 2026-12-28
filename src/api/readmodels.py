"""Read models: turn the backend's own run artefact + audit log into plain-language views.

Only presentation happens here (labels, grouping, counting what the backend produced). Every
status comes from a backend field; nothing is re-decided.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from src.api import audit_reader, schemas, vocab
from src.api.config import get_settings
from src.api.jobs import queue_position, read_events
from src.api.normalise import STAGE_LABELS, STAGES, clause_label
from src.api.sanitize import clean_obj, clean_text
from src.api.storage import RunPaths, data_path

# ----------------------------------------------------------------------------- loading


@lru_cache(maxsize=32)
def _load_artifact_cached(path: str, mtime: float) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_artifact(run_id: str) -> dict[str, Any] | None:
    from src.db.connection import is_postgres
    if is_postgres():
        from src.db.stores import get_stores
        return get_stores().runs.get_artifact(run_id)
    p = RunPaths(run_id).artifact
    try:
        return _load_artifact_cached(str(p), p.stat().st_mtime)
    except (OSError, json.JSONDecodeError):
        return None


@lru_cache(maxsize=32)
def _audit_cached(path: str, mtime: float) -> list[dict[str, Any]]:
    return audit_reader.read_events(Path(path), 0, limit=1_000_000)


def load_audit(run_id: str) -> list[dict[str, Any]]:
    from src.db.connection import is_postgres
    if is_postgres():
        from src.db.stores import get_stores
        stores = get_stores()
        job = stores.runs.get_job(run_id) or {}
        art = stores.runs.get_artifact(run_id) or {}
        trace_id = job.get("trace_id") or art.get("trace_id")
        if not trace_id:
            return []
        return stores.audit.list_events(trace_id=trace_id, after_seq=0, limit=1_000_000)
    db = RunPaths(run_id).audit_db()
    if db is None:
        return []
    try:
        return _audit_cached(str(db), db.stat().st_mtime)
    except OSError:
        return []


def decisions_log() -> Any:
    from src.db.stores.pg_logs import open_decisions_log

    return open_decisions_log(data_path("decisions.jsonl"))


def reviews_log() -> Any:
    from src.db.stores.pg_logs import open_reviews_log

    return open_reviews_log(data_path("reviews.jsonl"))


def actions_log() -> Any:
    from src.db.stores.pg_logs import open_actions_log

    return open_actions_log(data_path("user_actions.jsonl"))


# ----------------------------------------------------------------------------- formatting


def _indian(n: float) -> str:
    neg = n < 0
    n = abs(n)
    whole = int(round(n))
    s = str(whole)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        s = ",".join(groups) + "," + tail
    return ("-" if neg else "") + s


def fmt_threshold(t: dict[str, Any] | None) -> str | None:
    if not t:
        return None
    comp = {"<=": "up to", "<": "below", ">=": "at least", ">": "above", "==": "exactly"}.get(
        str(t.get("comparator")), str(t.get("comparator") or "")
    )
    val = t.get("value")
    unit = str(t.get("unit") or "")
    if isinstance(val, int | float):
        if unit.upper() == "INR":
            amount = f"₹{_indian(val)}"
        elif unit in ("%", "percent", "pct"):
            amount = f"{val:g}%"
        else:
            amount = f"{val:g} {unit}".strip()
    else:
        amount = f"{val} {unit}".strip()
    return f"{comp} {amount}".strip()


def fmt_date(d: str | None) -> str | None:
    if not d:
        return None
    try:
        return datetime.fromisoformat(str(d)[:10]).strftime("%d %b %Y")
    except ValueError:
        return str(d)


def _cap(s: str) -> str:
    s = s.strip()
    return s[:1].upper() + s[1:] if s else s


def _state_text(raw: str | None) -> str | None:
    """'action=require' -> 'What must be done: Must do'. Free text passes through cleaned."""
    if not raw:
        return None
    m = re.match(r"^\s*([a-z_]+)\s*=\s*(.+?)\s*$", raw.split(" (", 1)[0])
    if not m:
        return clean_text(raw)
    field, value = m.group(1), m.group(2)
    if field == "action":
        return f"What must be done: {vocab.ACTION.get(value, value)}"
    if value == "None":
        value = "not stated"
    elif field == "threshold":
        try:
            return f"Limit: {fmt_threshold(json.loads(value.replace(chr(39), chr(34))))}"
        except (json.JSONDecodeError, TypeError):
            return f"Limit: {clean_text(value)}"
    if field == "effective_date":
        return f"Effective from: {fmt_date(value)}"
    return f"{field.replace('_', ' ').capitalize()}: {clean_text(value)}"


def _why(raw: str | None) -> str | None:
    if raw and " (" in raw and raw.rstrip().endswith(")"):
        return clean_text(raw.split(" (", 1)[1][:-1])
    return None


# ----------------------------------------------------------------------------- stage timings


_DONE_KIND = {
    "read": {"read_done"},
    "find": {"first_reader_done"},
    "check": {"second_reader_done"},
    "readers": {"readers_compared"},
    "opinion": {"analysis_done"},
    "compare": {"analysis_done"},
    "changes": {"analysis_done"},
}


def stage_timings(job: dict[str, Any], events: list[dict[str, Any]]) -> list[schemas.StageTiming]:
    first: dict[str, str] = {}
    last: dict[str, str] = {}
    done: dict[str, str] = {}
    failed: set[str] = set()
    analysis_done = None
    has_debate = any(e["kind"] == "debate_requested" for e in events)
    has_compare = any(e["kind"] == "compared" for e in events)
    for e in events:
        st = e.get("stage")
        if e["kind"] == "analysis_done":
            analysis_done = e["ts"]
        if st in STAGES:
            first.setdefault(st, e["ts"])
            last[st] = e["ts"]
            if e["kind"] in _DONE_KIND.get(st, set()):
                done[st] = e["ts"]
            if e["status"] == "failed":
                failed.add(st)
    # Layers 4-6 interleave per requirement; they finish together at analysis_done.
    for st in ("opinion", "compare", "changes"):
        if analysis_done and st in first:
            done[st] = analysis_done
    status = job.get("status")
    out = []
    reached_end = analysis_done is not None or status == "succeeded"
    for st in STAGES:
        if st in failed:
            s = "failed"
        elif st in done:
            s = "done"
        elif st in first:
            s = "failed" if status in ("failed", "cancelled") else "active"
        elif reached_end and st == "opinion" and not has_debate:
            s = "skipped"
        elif reached_end and st == "compare" and not has_compare:
            s = "skipped"
        elif reached_end:
            s = "skipped"
        else:
            s = "waiting"
        start, end = first.get(st), done.get(st) or (last.get(st) if s == "failed" else None)
        dur = None
        if start and end:
            dur = round(
                datetime.fromisoformat(end).timestamp() - datetime.fromisoformat(start).timestamp(),
                1,
            )
        out.append(
            schemas.StageTiming(
                stage=st,
                label=STAGE_LABELS[st],
                status=s,
                started_at=start,
                finished_at=end,
                duration_s=dur,
            )
        )
    return out


# ----------------------------------------------------------------------------- requirements


def _is_disputed(f: dict[str, Any]) -> bool:
    return bool(f.get("l3_dispute_detail")) or "::disputed-" in str(f.get("obligation_id"))


def _c1_index(audit: list[dict[str, Any]]) -> dict[tuple[str, str], bool]:
    idx: dict[tuple[str, str], bool] = {}
    for e in audit:
        if e["actor"] == "C1" and e["action"] == "quote_grounding":
            p = e["payload"]
            key = (str(p.get("clause_id")), " ".join(str(p.get("quote") or "").split()))
            idx[key] = idx.get(key, False) or e["outcome"] == "grounded"
    return idx


def _span_index(
    audit: list[dict[str, Any]], actor: str, action: str | None = None
) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for e in audit:
        if e["actor"] == actor and (action is None or e["action"] == action) and e["span_id"]:
            out[e["span_id"]] = e
    return out


def _numbers(c2: dict | None) -> str:
    if c2 is None:
        return "not_checked"
    status = str(c2["payload"].get("status") or "")
    if "no_threshold" in status:
        return "no_numbers"
    return "match" if c2["outcome"] == "agree" else "mismatch"


def _reader_version(v: dict[str, Any] | None) -> schemas.ReaderVersion | None:
    if not v:
        return None
    return schemas.ReaderVersion(
        subject=clean_text(v.get("subject")) or None,
        action=vocab.ACTION.get(str(v.get("action")), clean_text(str(v.get("action") or "")))
        or None,
        condition=clean_text(v.get("condition")) or None,
        threshold=fmt_threshold(v.get("threshold")),
        exceptions=[clean_text(x) for x in v.get("exceptions") or []],
        effective_date=fmt_date(v.get("effective_date")),
        quote=clean_text(v.get("quote")) or None,
    )


def diff_value(field: str, val: Any) -> str | None:
    if val in (None, "None", "", []):
        return None
    if field == "threshold" and isinstance(val, dict):
        return fmt_threshold(val)
    if field == "action":
        return vocab.ACTION.get(str(val), str(val))
    if field == "effective_date":
        return fmt_date(str(val))
    return clean_text(str(val))


def _source(f: dict[str, Any]) -> str:
    return "scanned" if f.get("source_kind") == "OCR" else "digital"


def _scanned_check(f: dict[str, Any]) -> bool:
    return f.get("source_kind") == "OCR" and float(f.get("min_confidence") or 1.0) < 0.85


class _Built:
    def __init__(self, rows: list[schemas.RequirementDetail], flagged: list[dict]) -> None:
        self.rows = rows
        self.flagged = flagged


def _build_requirements(run_id: str) -> _Built | None:
    art = load_artifact(run_id)
    if art is None:
        return None
    audit = load_audit(run_id)
    c1 = _c1_index(audit)
    c2 = _span_index(audit, "C2")
    c4 = _span_index(audit, "C4", "applicability_eval")
    rows: list[schemas.RequirementDetail] = []
    change_by_ob: dict[str, list[str]] = {}
    n = 0
    for f in art.get("findings") or []:
        for _ci in f.get("change_intents") or []:
            n += 1
            change_by_ob.setdefault(f["obligation_id"], []).append(f"CH-{n:03d}")

    seen_obs: set[str] = set()
    for f in art.get("findings") or []:
        seen_obs.add(f["obligation_id"])
        disputed = _is_disputed(f)
        status = "needs_review" if disputed else "confirmed"
        label, tip = vocab.STATUS[status]
        quote = clean_text(f.get("quote"))
        key = (str(f.get("clause_id")), " ".join(str(f.get("quote") or "").split()))
        wording = c1.get(key)
        nums = _numbers(c2.get(f["obligation_id"]))
        app = f.get("applicability") or {}
        debate = f.get("debate") or None
        detail = f.get("l3_dispute_detail") or {}
        a1v = (detail.get("a1_versions") or [None])[0]
        a2v = (detail.get("a2_versions") or [None])[0]
        diffs = [
            schemas.FieldDifference(
                field=str(fc.get("field", "")).replace("_", " ").capitalize(),
                first=diff_value(str(fc.get("field")), fc.get("a1_value")),
                second=diff_value(str(fc.get("field")), fc.get("a2_value")),
            )
            for fc in detail.get("field_conflicts") or []
        ]
        ruling = f.get("a5_ruling")
        action_label = vocab.ACTION.get(str(f.get("action")), str(f.get("action") or ""))
        subject = clean_text(f.get("subject"))
        thr = fmt_threshold(f.get("threshold"))
        eff = fmt_date(f.get("effective_date"))
        plain = f"{action_label}: {subject}"
        if thr:
            plain += f" ({thr})"
        if eff:
            plain += f". Effective from {eff}"
        c4e = c4.get(f["obligation_id"])
        checks = [
            schemas.CheckResult(
                code="wording",
                label="Exact wording found",
                state="not_run" if wording is None else ("passed" if wording else "failed"),
                detail=None
                if wording is None
                else (
                    "The quote was found word for word in the circular."
                    if wording
                    else "The quote could not be found in the circular."
                ),
            ),
            schemas.CheckResult(
                code="numbers",
                label="Numbers checked twice",
                state={
                    "match": "passed",
                    "mismatch": "failed",
                    "no_numbers": "not_applicable",
                    "not_checked": "not_run",
                }[nums],
                detail=vocab.NUMBERS[nums],
            ),
            schemas.CheckResult(
                code="applies",
                label="Applies to your bank",
                state="not_run"
                if not app
                else ("passed" if app.get("value") == "TRUE" else "failed"),
                detail=clean_text(app.get("reason")) or None,
            ),
        ]
        highlights = [
            schemas.Highlight(page=int(fr["page"]), bbox=[float(x) for x in fr["bbox"]])
            for fr in f.get("fragments") or []
            if fr.get("page") and fr.get("bbox")
        ]
        rows.append(
            schemas.RequirementDetail(
                id=f["finding_id"],
                status=status,
                status_label=label,
                status_tooltip=tip,
                title=_cap(subject) or quote[:120],
                quote=quote,
                page=f.get("page"),
                clause=clause_label(f.get("clause_id")),
                source=_source(f),
                numbers=nums,
                numbers_label=vocab.NUMBERS[nums],
                wording_found=wording,
                ruling_label=vocab.RULING.get(ruling) if ruling else None,
                needs_approval=bool(f.get("requires_review")),
                scanned_double_check=_scanned_check(f),
                plain=plain,
                action_label=action_label,
                threshold=thr,
                effective_date=eff,
                applies={"TRUE": "Yes", "FALSE": "No", "UNKNOWN": "Cannot tell"}.get(
                    str(app.get("value")), None
                ),
                applies_reason=clean_text(app.get("reason")) or None,
                char_start=f.get("char_start"),
                char_end=f.get("char_end"),
                highlights=highlights,
                first_reader=_reader_version(a1v),
                second_reader=_reader_version(a2v),
                differences=diffs,
                debate=schemas.Debate(
                    advocate=clean_text(debate.get("advocate_argument")) or None,
                    challenger=clean_text(debate.get("challenger_argument")) or None,
                    judge=clean_text(debate.get("reasoning")) or None,
                    ruling=debate.get("ruling"),
                    ruling_label=vocab.RULING.get(str(debate.get("ruling"))),
                    confidence=debate.get("confidence"),
                )
                if debate
                else None,
                checks=checks,
                change_ids=change_by_ob.get(f["obligation_id"], []),
                technical=clean_obj(
                    {
                        "finding_id": f.get("finding_id"),
                        "obligation_id": f.get("obligation_id"),
                        "clause_id": f.get("clause_id"),
                        "char_start": f.get("char_start"),
                        "char_end": f.get("char_end"),
                        "risk_score": f.get("risk_score"),
                        "verified_by": f.get("verified_by"),
                        "requires_review": f.get("requires_review"),
                        "can_auto_pass": f.get("can_auto_pass"),
                        "min_confidence": f.get("min_confidence"),
                        "gate_blocks": f.get("gate_blocks"),
                        "applicability": app.get("value"),
                        "c4_predicate": (c4e or {}).get("payload", {}).get("predicate"),
                        "dispute_origin": detail.get("origin"),
                        "retry_history": detail.get("retry_history"),
                    }
                ),
            )
        )

    # Disputed items the backend closed (Judge: does not apply) — still visible for review.
    for ob_id, d in (art.get("dispute_details") or {}).items():
        if ob_id in seen_obs:
            continue
        a1v = (d.get("a1_versions") or [None])[0]
        a2v = (d.get("a2_versions") or [None])[0]
        v = a1v or a2v or {}
        label, tip = vocab.STATUS["needs_review"]
        m = re.search(r"::disputed-(\d+)$", ob_id)
        rows.append(
            schemas.RequirementDetail(
                id=f"D-{int(m.group(1)):03d}" if m else f"D-{len(rows) + 1:03d}",
                status="needs_review",
                status_label=label,
                status_tooltip=tip,
                title=_cap(clean_text(v.get("subject"))) or "Disputed requirement",
                quote=clean_text(v.get("quote")),
                page=None,
                clause=clause_label(d.get("clause_id")),
                source=None,
                numbers="not_checked",
                numbers_label=vocab.NUMBERS["not_checked"],
                wording_found=None,
                ruling_label="Closed by the Judge — please confirm",
                needs_approval=True,
                plain=clean_text(v.get("subject")) or "",
                first_reader=_reader_version(a1v),
                second_reader=_reader_version(a2v),
                differences=[
                    schemas.FieldDifference(
                        field=str(fc.get("field", "")).replace("_", " ").capitalize(),
                        first=diff_value(str(fc.get("field")), fc.get("a1_value")),
                        second=diff_value(str(fc.get("field")), fc.get("a2_value")),
                    )
                    for fc in d.get("field_conflicts") or []
                ],
                technical=clean_obj({"obligation_id": ob_id, "origin": d.get("origin")}),
            )
        )

    # Set aside: quotes not found (C1 rejected) and answers not in a checkable form.
    s_n = 0
    for rq in art.get("rejected_quotes") or []:
        s_n += 1
        label, tip = vocab.STATUS["set_aside"]
        rows.append(
            schemas.RequirementDetail(
                id=f"S-{s_n:03d}",
                status="set_aside",
                status_label=label,
                status_tooltip=tip,
                title=_cap(clean_text(rq.get("quote")))[:160] or "Set-aside item",
                quote=clean_text(rq.get("quote")),
                clause=clause_label(rq.get("clause_id")),
                numbers="not_checked",
                numbers_label=vocab.NUMBERS["not_checked"],
                wording_found=False,
                plain=clean_text(rq.get("reason")) or tip,
                technical=clean_obj({"clause_id": rq.get("clause_id"), "reason": rq.get("reason")}),
            )
        )
    for q in [
        *(art.get("quarantined_obligations") or []),
        *(art.get("policy_quarantined_obligations") or []),
    ]:
        s_n += 1
        label, tip = vocab.SET_ASIDE_FORMAT
        rows.append(
            schemas.RequirementDetail(
                id=f"S-{s_n:03d}",
                status="set_aside",
                status_label=label,
                status_tooltip=tip,
                title=_cap(clean_text(q.get("quote")))[:160] or "Set-aside item",
                quote=clean_text(q.get("quote")),
                clause=clause_label(q.get("clause_id")),
                numbers="not_checked",
                numbers_label=vocab.NUMBERS["not_checked"],
                wording_found=None,
                plain=tip,
                technical=clean_obj(
                    {
                        "clause_id": q.get("clause_id"),
                        "error": q.get("error"),
                        "raw_action": q.get("raw_action"),
                    }
                ),
            )
        )

    flagged = [
        {
            "clause": clause_label(c.get("clause_id")),
            "page": c.get("page"),
            "quote": clean_text(c.get("trigger_quote"))[:400],
            "kind": "partial" if c.get("coverage_status") == "partial" else "missing",
        }
        for c in ((art.get("coverage_report") or {}).get("flagged_clauses") or [])
        + ((art.get("coverage_report") or {}).get("partial_flagged_clauses") or [])
        if isinstance(c, dict)
    ]
    return _Built(rows, flagged)


def requirements(run_id: str) -> schemas.RequirementList | None:
    b = _build_requirements(run_id)
    if b is None:
        return None
    rows = [
        schemas.RequirementRow(**r.model_dump(include=set(schemas.RequirementRow.model_fields)))
        for r in b.rows
    ]
    return schemas.RequirementList(items=rows, flagged_clauses=b.flagged)


def requirement_detail(run_id: str, rid: str) -> schemas.RequirementDetail | None:
    b = _build_requirements(run_id)
    if b is None:
        return None
    return next((r for r in b.rows if r.id == rid), None)


# ----------------------------------------------------------------------------- comparisons


NOT_RECORDED = "not_recorded"  # an artefact without a status must never read as "compared"


def _stopped_reason(f: dict[str, Any]) -> str:
    """Why the check stopped before comparing, from what it recorded on this finding."""
    if f.get("regulatory_conflicts"):
        return vocab.STOPPED["conflict"]
    if any("failed_pages" in str(b) for b in f.get("gate_blocks") or []):
        return vocab.STOPPED["failed_page"]
    ruling = f.get("a5_ruling")
    if ruling == "does_not_apply":
        return vocab.STOPPED["not_a_requirement"]
    if f.get("l3_disagreements") and ruling != "applies":
        return vocab.STOPPED["undecided"]
    if (f.get("applicability") or {}).get("value") == "FALSE":
        return vocab.STOPPED["not_applicable"]
    return vocab.NOT_COMPARED["skipped"]


def not_compared_reason(status: str, ref: dict[str, Any], finding: dict[str, Any]) -> str:
    """Why one comparison was not made, with the reason the check itself recorded."""
    if status == "skipped":
        return _stopped_reason(finding)
    text = vocab.NOT_COMPARED.get(status, "Not checked — the check did not record this comparison")
    policy, rules = ref.get("policy_reason"), ref.get("rules_reason")
    both = status == "not_compared_missing_both"
    if status == "not_compared_missing_policy" and not policy and ref.get("policy_included"):
        text = "Not checked — no bank policy clause on this subject was found"
    if policy and (both or status == "not_compared_missing_policy"):
        text = f"Not checked — {policy}"
    if rules and (both or status == "not_compared_missing_rule"):
        text = f"{text}; {rules}" if both and policy else f"Not checked — {rules}"
    return text


def comparisons(run_id: str, job: dict[str, Any]) -> schemas.ComparisonsOut | None:
    art = load_artifact(run_id)
    if art is None:
        return None
    ref = job.get("reference") or {}
    items = []
    for key, (cnt_field, st_field) in {
        "circular_policy": ("circular_vs_policy", "circular_vs_policy_status"),
        "circular_rule": ("circular_vs_rule", "circular_vs_rule_status"),
        "policy_rule": ("policy_vs_rule", "policy_vs_rule_status"),
    }.items():
        compared = not_compared = diffs = 0
        reasons: list[str] = []
        for f in art.get("findings") or []:
            d = f.get("diff") or {}
            st = d.get(st_field) or NOT_RECORDED
            if st == "compared":
                compared += 1
                diffs += len(d.get(cnt_field) or [])
            else:
                not_compared += 1
                r = not_compared_reason(st, ref, f)
                if r not in reasons:
                    reasons.append(r)
        if compared == 0:
            state = "not_checked"
            state_label = reasons[0] if reasons else "Not checked — nothing to compare"
            tip = "This comparison was not made, so it says nothing about differences."
        elif diffs > 0:
            state = "differences"
            state_label = f"{vocab.COMPARE_DIFF_TEXT[key]} — {diffs} difference(s)"
            tip = "Differences were found; see the suggested changes."
        elif not_compared > 0:
            state = "partial"
            state_label = f"Checked {compared} — no differences; {not_compared} not checked"
            tip = "Some requirements could be compared and showed no differences; others could not be compared."  # noqa: E501 (user-facing sentence)
        else:
            state = "no_differences"
            state_label = "Checked — no differences"
            tip = "Every requirement was compared and nothing differs."
        items.append(
            schemas.Comparison(
                key=key,
                label=vocab.COMPARE_LABEL[key],
                state=state,
                state_label=state_label,
                tooltip=tip,
                differences=diffs,
                compared=compared,
                not_compared=not_compared,
                reasons=reasons,
            )
        )
    return schemas.ComparisonsOut(items=items)


# ----------------------------------------------------------------------------- changes


def change_index(run_id: str) -> list[tuple[str, dict[str, Any], dict[str, Any]]]:
    """[(change_id, intent, finding)] in stable artefact order."""
    art = load_artifact(run_id) or {}
    out = []
    n = 0
    for f in art.get("findings") or []:
        for ci in f.get("change_intents") or []:
            n += 1
            out.append((f"CH-{n:03d}", ci, f))
    return out


def decision_history(run_id: str, change_id: str) -> list[schemas.DecisionRecord]:
    out = []
    for rec in decisions_log().iter_raw():
        if rec.get("run_id") == run_id and rec.get("change_id") == change_id:
            approved = rec.get("decision") == "approved"
            out.append(
                schemas.DecisionRecord(
                    decision="approved" if approved else "rejected",
                    by=rec.get("user_name") or rec.get("user_id", ""),
                    at=rec.get("ts", ""),
                    note=rec.get("note", ""),
                    audit_hash=rec.get("audit_hash"),
                    message=(
                        "Approved — recorded. The rule is updated through the bank's change "
                        "process."
                    )
                    if approved
                    else "Rejected — recorded. Nothing will change.",
                )
            )
    return out


def changes(run_id: str, job: dict[str, Any], user: Any) -> schemas.ChangesOut | None:
    if load_artifact(run_id) is None:
        return None
    items = []
    for cid, ci, f in change_index(run_id):
        typ, type_label = vocab.CHANGE_TYPE.get(ci.get("gap_type"), ("rule", "Suggested change"))
        tgt = ci.get("target") or {}
        target = (
            f"{'System rule' if tgt.get('kind') == 'rule' else 'Bank policy'} {tgt.get('id', '')}"
        )
        # Only a rule has the version recorded here. Older checks put the rule's version on a
        # policy change too, where it means nothing.
        if tgt.get("version") and tgt.get("kind") == "rule":
            target += f" ({tgt['version']})"
        hist = decision_history(run_id, cid)
        state = hist[-1].decision if hist else "pending"
        can, why = True, None
        if not user.can("approver"):
            can, why = False, "Only an approver can decide on suggested changes."
        elif job.get("created_by") == user.id:
            can, why = (
                False,
                "You started this check, so another approver must decide (maker-checker).",
            )
        elif job.get("status") != "succeeded":
            can, why = False, "The check has not finished."
        elif hist:
            can, why = False, "A decision has already been recorded."
        items.append(
            schemas.ChangeOut(
                id=cid,
                type=typ,
                type_label=type_label,
                title=f"{type_label}: {clean_text(str(tgt.get('id', '')))}".strip(": "),
                target=clean_text(target.strip()),
                before=_state_text(ci.get("current_state")),
                after=_state_text(ci.get("required_state")),
                why=_why(ci.get("required_state")),
                evidence_quote=clean_text(f.get("quote")),
                page=f.get("page"),
                requirement_ids=[f["finding_id"]],
                needs_approval=bool(ci.get("human_review_required", True)),
                review_reasons=[vocab.review_reason(r) for r in ci.get("review_reasons") or []],
                current_state_raw=clean_text((ci.get("current_state") or "").split(" (", 1)[0])
                or None,
                required_state_raw=clean_text((ci.get("required_state") or "").split(" (", 1)[0])
                or None,
                review_codes=[clean_text(str(r)) for r in ci.get("review_reasons") or []],
                state=state,
                history=hist,
                can_decide=can,
                cannot_decide_reason=why,
            )
        )
    return schemas.ChangesOut(items=items)


# ----------------------------------------------------------------------------- pages


def pages(job: dict[str, Any]) -> schemas.PagesOut:
    total = int(job.get("pages") or 0)
    info: dict[int, dict[str, Any]] = {}
    for e in read_events(job["run_id"]):
        pg = e.get("page")
        if not isinstance(pg, int):
            continue
        d = info.setdefault(pg, {})
        if e["kind"] == "page_routed":
            d["kind"] = e["detail"].get("route", "unknown")
        elif e["kind"] == "page_ocr_checked":
            conf = e["detail"].get("confidence")
            if isinstance(conf, int | float):
                d["conf"] = min(d.get("conf", 1.0), float(conf))
            d["warn"] = d.get("warn", False) or e["status"] == "warning"
            d["backup"] = d.get("backup", False) or bool(e["detail"].get("backup_reader_used"))
        elif e["kind"] in ("page_ocr_failed", "page_failed"):
            d["warn"] = True
    labels = {
        "digital": "Digital text",
        "scanned": "Scanned",
        "mixed": "Text with scanned parts",
        "empty": "Blank page",
        "unknown": "Not read yet",
    }
    out = []
    for pg in range(1, total + 1):
        d = info.get(pg, {})
        kind = d.get("kind", "unknown")
        conf = d.get("conf")
        band = None if conf is None else ("low" if conf < 0.85 else "high")
        out.append(
            schemas.PageOut(
                page=pg,
                kind=kind,
                label=labels[kind],
                ocr_confidence=conf,
                confidence_band=band,
                needs_check=bool(d.get("warn")) or band == "low",
                backup_reader_used=bool(d.get("backup")),
            )
        )
    return schemas.PagesOut(total=total, pages=out)


# ----------------------------------------------------------------------------- summary


def health_flags(job: dict[str, Any], art: dict[str, Any] | None) -> list[schemas.HealthFlag]:
    flags = []
    ref = job.get("reference") or {}
    if not ref.get("policy_included"):
        flags.append(
            schemas.HealthFlag(
                code="no_policy",
                message="Bank policy not included — "
                + (ref.get("policy_reason") or "not configured"),
            )
        )
    if ref.get("rules_reason"):
        flags.append(
            schemas.HealthFlag(
                code="no_rules",
                message=f"Compared with no system rule — {ref['rules_reason']}",
            )
        )
    if not art:
        return flags
    if art.get("a1_a2_same_family"):
        flags.append(schemas.HealthFlag(code="readers_same_family", message=vocab.SAME_FAMILY_FLAG))
    if art.get("a3_a4_same_family"):
        flags.append(
            schemas.HealthFlag(code="debate_same_family", message=vocab.DEBATE_SAME_FAMILY_FLAG)
        )
    if art.get("used_fallback"):
        flags.append(
            schemas.HealthFlag(
                code="ocr_backup",
                message="Some scanned pages were read with the backup reader — "
                "please double-check them.",
            )
        )
    n429 = int(art.get("http_429_count") or 0)
    if n429:
        flags.append(
            schemas.HealthFlag(
                code="busy", message=f"The AI service was busy; {n429} retries were needed."
            )
        )
    if any(
        (m or {}).get("used_fallback")
        for m in (art.get("models") or {}).values()
        if isinstance(m, dict)
    ):
        flags.append(
            schemas.HealthFlag(
                code="ai_backup", message="Some AI steps were answered over a backup connection."
            )
        )
    if art.get("blocked"):
        flags.append(
            schemas.HealthFlag(
                code="halted", message="The check stopped after reading; no comparison was made."
            )
        )
    failed_pages = (art.get("document_record") or {}).get("failed_pages") or []
    if failed_pages:
        flags.append(
            schemas.HealthFlag(
                code="failed_pages",
                message=f"{len(failed_pages)} page(s) could not be read: {', '.join(map(str, failed_pages))}.",  # noqa: E501 (user-facing sentence)
            )
        )
    return flags


def counts(run_id: str) -> schemas.Counts | None:
    b = _build_requirements(run_id)
    if b is None:
        return None
    rows = b.rows
    ch = change_index(run_id)
    decided = {
        rec.get("change_id") for rec in decisions_log().iter_raw() if rec.get("run_id") == run_id
    }
    art = load_artifact(run_id) or {}
    mism = sum(
        len((f.get("diff") or {}).get("policy_vs_rule") or []) for f in art.get("findings") or []
    )
    return schemas.Counts(
        requirements=len(rows),
        confirmed=sum(r.status == "confirmed" for r in rows),
        needs_review=sum(r.status == "needs_review" for r in rows),
        set_aside=sum(r.status == "set_aside" for r in rows),
        changes=len(ch),
        changes_pending=sum(1 for cid, _, _ in ch if cid not in decided),
        mismatches=mism,
        flagged_clauses=len(b.flagged),
    )


def run_summary(
    job: dict[str, Any], user: Any, users: dict[str, str] | None = None
) -> schemas.RunSummary:
    run_id = job["run_id"]
    events = read_events(run_id)
    art = load_artifact(run_id) if job.get("status") == "succeeded" else None
    dur = None
    if job.get("started_at"):
        end = job.get("finished_at")
        t0 = datetime.fromisoformat(job["started_at"]).timestamp()
        t1 = datetime.fromisoformat(end).timestamp() if end else datetime.now().timestamp()
        dur = round(t1 - t0, 1)
    err = job.get("error")
    ref = job.get("reference") or {}
    pc = job.get("page_counts") or {}
    return schemas.RunSummary(
        run_id=run_id,
        check_id=job.get("trace_id") or run_id,
        display_name=job.get("display_name", "circular.pdf"),
        status=job["status"],
        status_label=vocab.RUN_STATUS[job["status"]],
        created_at=job["created_at"],
        started_at=job.get("started_at"),
        finished_at=job.get("finished_at"),
        duration_s=dur,
        created_by=(users or {}).get(job.get("created_by", ""), job.get("created_by_name", "")),
        created_by_me=job.get("created_by") == user.id,
        queue_position=queue_position(run_id) if job["status"] == "queued" else None,
        pages=int(job.get("pages") or 0),
        page_counts=schemas.PageCounts(
            **{k: int(pc.get(k, 0)) for k in ("digital", "scanned", "mixed", "empty")}
        ),
        counts=counts(run_id) if art else None,
        stage_timings=stage_timings(job, events),
        error=schemas.RunError(
            message=err.get("message", "The check stopped."),
            technical=clean_text(
                " · ".join(
                    str(x)
                    for x in (err.get("error_type"), err.get("function"), err.get("detail"))
                    if x
                )
            )
            or None,
        )
        if err
        else None,
        health_flags=health_flags(job, art),
        reference=schemas.ReferenceUse(
            policy_included=bool(ref.get("policy_included")),
            policy_reason=ref.get("policy_reason"),
            policy_name=ref.get("policy_name"),
            rules_included=bool(ref.get("rules_included")),
            rules_reason=ref.get("rules_reason"),
            rules_used=ref.get("rules_used"),
            profile_name=ref.get("profile_name"),
        ),
        events_seq=int(job.get("events_seq") or 0),
        rule_versions=list(art.get("rule_versions") or []) if art else [],
        backtest=art.get("backtest") if art else None,
        impact=art.get("impact") if art else None,
        gate2=art.get("gate2") if art else None,
        shadow=art.get("shadow") if art else None,
        rollout=art.get("rollout") if art else None,
        issues=list(art.get("issues") or []) if art else [],
        rulebook_update=art.get("rulebook_update") if art else None,
    )


def _health_flags_from_summary(
    job: dict[str, Any], meta: dict[str, Any] | None
) -> list[schemas.HealthFlag]:
    flags = []
    ref = job.get("reference") or {}
    if not ref.get("policy_included"):
        flags.append(
            schemas.HealthFlag(
                code="no_policy",
                message="Bank policy not included — "
                + (ref.get("policy_reason") or "not configured"),
            )
        )
    if ref.get("rules_reason"):
        flags.append(
            schemas.HealthFlag(
                code="no_rules",
                message=f"Compared with no system rule — {ref['rules_reason']}",
            )
        )
    if not meta:
        return flags
    if meta.get("a1_a2_same_family"):
        flags.append(schemas.HealthFlag(code="readers_same_family", message=vocab.SAME_FAMILY_FLAG))
    if meta.get("a3_a4_same_family"):
        flags.append(
            schemas.HealthFlag(code="debate_same_family", message=vocab.DEBATE_SAME_FAMILY_FLAG)
        )
    if meta.get("used_fallback"):
        flags.append(
            schemas.HealthFlag(
                code="ocr_backup",
                message="Some scanned pages were read with the backup reader — "
                "please double-check them.",
            )
        )
    n429 = int(meta.get("http_429_count") or 0)
    if n429:
        flags.append(
            schemas.HealthFlag(
                code="busy", message=f"The AI service was busy; {n429} retries were needed."
            )
        )
    if meta.get("any_model_fallback"):
        flags.append(
            schemas.HealthFlag(
                code="ai_backup", message="Some AI steps were answered over a backup connection."
            )
        )
    if meta.get("blocked"):
        flags.append(
            schemas.HealthFlag(
                code="halted", message="The check stopped after reading; no comparison was made."
            )
        )
    failed_pages = meta.get("failed_pages") or []
    if failed_pages:
        flags.append(
            schemas.HealthFlag(
                code="failed_pages",
                message=f"{len(failed_pages)} page(s) could not be read: {', '.join(map(str, failed_pages))}.",  # noqa: E501 (user-facing sentence)
            )
        )
    return flags


def list_run_summaries(
    user: Any,
    users: dict[str, str] | None = None,
    *,
    status: str | None = None,
    q: str | None = None,
    run_id: str | None = None,
) -> list[schemas.RunSummary]:
    """Batch-build run summaries on Postgres in 2 SQL queries (file backend unchanged)."""
    from src.db.connection import is_postgres

    if not is_postgres():
        from src.api import jobs

        if run_id is not None:
            j = jobs.load_job(run_id)
            return [run_summary(j, user, users)] if j else []
        all_jobs = jobs.list_jobs()
        if status:
            all_jobs = [j for j in all_jobs if j["status"] == status]
        if q:
            ql = q.lower()
            all_jobs = [
                j
                for j in all_jobs
                if ql in j.get("display_name", "").lower()
                or ql in (j.get("trace_id") or "").lower()
                or ql in j["run_id"]
            ]
        return [run_summary(j, user, users) for j in all_jobs]

    from src.db.stores import get_stores

    rows, events_by_run = get_stores().runs.list_summary_rows(run_id=run_id)
    if status:
        rows = [r for r in rows if r["job"].get("status") == status]
    if q:
        ql = q.lower()
        rows = [
            r
            for r in rows
            if ql in r["job"].get("display_name", "").lower()
            or ql in (r["job"].get("trace_id") or "").lower()
            or ql in r["run_id"]
        ]

    decided_by_run: dict[str, set[str]] = {}
    for rec in decisions_log().iter_raw():
        rid = rec.get("run_id")
        cid = rec.get("change_id")
        if rid and cid:
            decided_by_run.setdefault(rid, set()).add(cid)

    out: list[schemas.RunSummary] = []
    for row in rows:
        run_id = row["run_id"]
        job = row["job"]
        meta = row["meta"] if job.get("status") == "succeeded" else None
        events = events_by_run.get(run_id, [])
        dur = None
        if job.get("started_at"):
            end = job.get("finished_at")
            t0 = datetime.fromisoformat(job["started_at"]).timestamp()
            t1 = datetime.fromisoformat(end).timestamp() if end else datetime.now().timestamp()
            dur = round(t1 - t0, 1)
        err = job.get("error")
        ref = job.get("reference") or {}
        pc = job.get("page_counts") or {}

        c_out = None
        if meta is not None:
            confirmed = int(meta.get("findings_confirmed") or 0)
            needs_review = int(meta.get("findings_disputed") or 0) + int(
                meta.get("extra_disputes") or 0
            )
            set_aside = int(meta.get("set_aside") or 0)
            changes = int(meta.get("changes") or 0)
            decided = decided_by_run.get(run_id, set())
            c_out = schemas.Counts(
                requirements=confirmed + needs_review + set_aside,
                confirmed=confirmed,
                needs_review=needs_review,
                set_aside=set_aside,
                changes=changes,
                changes_pending=sum(
                    1 for i in range(1, changes + 1) if f"CH-{i:03d}" not in decided
                ),
                mismatches=int(meta.get("mismatches") or 0),
                flagged_clauses=int(meta.get("flagged_clauses") or 0),
            )

        out.append(
            schemas.RunSummary(
                run_id=run_id,
                check_id=job.get("trace_id") or run_id,
                display_name=job.get("display_name", "circular.pdf"),
                status=job["status"],
                status_label=vocab.RUN_STATUS[job["status"]],
                created_at=job["created_at"],
                started_at=job.get("started_at"),
                finished_at=job.get("finished_at"),
                duration_s=dur,
                created_by=(users or {}).get(
                    job.get("created_by", ""), job.get("created_by_name", "")
                ),
                created_by_me=job.get("created_by") == user.id,
                queue_position=queue_position(run_id) if job["status"] == "queued" else None,
                pages=int(job.get("pages") or 0),
                page_counts=schemas.PageCounts(
                    **{k: int(pc.get(k, 0)) for k in ("digital", "scanned", "mixed", "empty")}
                ),
                counts=c_out,
                stage_timings=stage_timings(job, events),
                error=schemas.RunError(
                    message=err.get("message", "The check stopped."),
                    technical=clean_text(
                        " · ".join(
                            str(x)
                            for x in (err.get("error_type"), err.get("function"), err.get("detail"))
                            if x
                        )
                    )
                    or None,
                )
                if err
                else None,
                health_flags=_health_flags_from_summary(job, meta),
                reference=schemas.ReferenceUse(
                    policy_included=bool(ref.get("policy_included")),
                    policy_reason=ref.get("policy_reason"),
                    policy_name=ref.get("policy_name"),
                    rules_included=bool(ref.get("rules_included")),
                    rules_reason=ref.get("rules_reason"),
                    rules_used=ref.get("rules_used"),
                    profile_name=ref.get("profile_name"),
                ),
                events_seq=int(job.get("events_seq") or 0),
                rule_versions=list(meta.get("rule_versions") or []) if meta else [],
                backtest=meta.get("backtest") if meta else None,
                impact=meta.get("impact") if meta else None,
                gate2=meta.get("gate2") if meta else None,
                shadow=meta.get("shadow") if meta else None,
                rollout=meta.get("rollout") if meta else None,
                issues=list(meta.get("issues") or []) if meta else [],
                rulebook_update=meta.get("rulebook_update") if meta else None,
            )
        )
    return out


# ----------------------------------------------------------------------------- audit


def audit(run_id: str) -> schemas.AuditOut:
    from src.db.connection import is_postgres
    if is_postgres():
        from src.db.stores import get_stores
        stores = get_stores()
        all_acts = stores.auth.list_user_actions()
        acts = [
            schemas.UserAction(
                ts=r.get("ts", ""),
                user=r.get("user_name") or r.get("user_id", ""),
                action=r.get("action", ""),
                detail=clean_text(r.get("detail", "")),
            )
            for r in all_acts
            if r.get("run_id") == run_id
        ]
        # Verify user_actions chain across all entries
        import hashlib
        prev = "GENESIS"
        acts_ok = True
        for rec in all_acts:
            h = rec.get("hash")
            body = {k: v for k, v in rec.items() if k != "hash"}
            if rec.get("prev_hash") != prev or hashlib.sha256(
                json.dumps(body, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
            ).hexdigest() != h:
                acts_ok = False
                break
            prev = h
        job = stores.runs.get_job(run_id) or {}
        trace_id = job.get("trace_id")
        if not trace_id:
            art = stores.runs.get_artifact(run_id) or {}
            trace_id = art.get("trace_id")
        if not trace_id:
            return schemas.AuditOut(
                available=False,
                verified=None,
                verified_label="No record yet — the check has not started reading.",
                event_count=0,
                events=[],
                user_actions=acts,
                user_actions_verified=acts_ok,
            )
        raw = stores.audit.list_events(trace_id=trace_id, after_seq=0, limit=1_000_000)
        v = stores.audit.verify_events(raw)
    else:
        db = RunPaths(run_id).audit_db()
        acts = [
            schemas.UserAction(
                ts=r.get("ts", ""),
                user=r.get("user_name") or r.get("user_id", ""),
                action=r.get("action", ""),
                detail=clean_text(r.get("detail", "")),
            )
            for r in actions_log().iter_raw()
            if r.get("run_id") == run_id
        ]
        acts_ok, _ = actions_log().verify()
        if db is None:
            return schemas.AuditOut(
                available=False,
                verified=None,
                verified_label="No record yet — the check has not started reading.",
                event_count=0,
                events=[],
                user_actions=acts,
                user_actions_verified=acts_ok,
            )
        v = audit_reader.verify(db)
        raw = audit_reader.read_events(db, 0, limit=1_000_000)
    from src.api.normalise import normalise

    events = []
    for r in raw:
        n = normalise(r)
        who = vocab.ROLE_WHO.get(
            r["actor"], "Person" if str(r["actor"]).startswith("human") else "System"
        )
        if str(r["actor"]).startswith("human:"):
            who = f"Person ({r['actor'].split(':', 1)[1]})"
        events.append(
            schemas.AuditEventOut(
                seq=r["seq"],
                ts=r["created_at"],
                who=who,
                what=n["message"],
                outcome=clean_text(str(r["outcome"])),
                seal=r["event_hash"][:12],
                actor=clean_text(str(r["actor"])),
                action=clean_text(str(r["action"])),
                span_id=clean_text(str(r["span_id"])) if r["span_id"] else None,
            )
        )
    if v["verified"]:
        label = vocab.AUDIT_VERIFIED
    else:
        label = f"Record broken at entry {v['break_at_seq']}: {v['break_reason']}"
    return schemas.AuditOut(
        available=True,
        verified=v["verified"],
        verified_label=label,
        event_count=v["event_count"],
        break_at_seq=v["break_at_seq"],
        break_reason=v["break_reason"],
        events=events,
        user_actions=acts,
        user_actions_verified=acts_ok,
    )


def settings_summary() -> dict[str, Any]:
    s = get_settings()
    return {"max_upload_mb": s.max_upload_mb, "max_pages": s.max_pages}
