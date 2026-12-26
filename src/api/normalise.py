"""Map raw backend audit events to the small, stable UI event schema.

This is the ONLY module that knows backend actor/action names. Anything it does not recognise
passes through as ``kind="other"`` and is shown only in the technical log.

UI event: {seq, ts, stage, kind, role?, page?, clause?, status, message, detail?}
"""

from __future__ import annotations

import re
from typing import Any

from src.api.sanitize import clean_obj, clean_text

# Seven pipeline stages shown in the ribbon, plus "run" for job lifecycle.
STAGES = ("read", "find", "check", "readers", "opinion", "compare", "changes")
STAGE_LABELS = {
    "read": "Read",
    "find": "Find requirements",
    "check": "Check independently",
    "readers": "Compare readers",
    "opinion": "Second opinion",
    "compare": "Compare circular · policy · rule",
    "changes": "Suggested changes",
}
ROLES = (
    "reader",
    "first",
    "second",
    "fact",
    "advocate",
    "challenger",
    "judge",
    "gap",
    "applicability",
    "compare",
    "drafter",
    "audit",
)

_PAGES_RE = re.compile(r"loaded (\d+) pages?")
_CLAUSES_RE = re.compile(r"segmented (\d+) clause")
_SPAN_PAGE_RE = re.compile(r"tracka-(?:ocr-)?p(\d+)")
_DISPUTED_RE = re.compile(r"::disputed-(\d+)$")


def clause_label(clause_id: str | None) -> str | None:
    """'DOC::3-the-amendment-directions::a' -> 'Clause 3(a)'."""
    if not clause_id:
        return None
    parts = clause_id.split("::")[1:]
    if not parts:
        return None
    bits: list[str] = []
    for seg in parts:
        m = re.match(r"^(\d+(?:\.\d+)*)", seg)
        if m:
            bits.append(m.group(1))
        elif re.fullmatch(r"[a-z]{1,3}|[ivx]{1,5}", seg):
            bits.append(f"({seg})")
        elif re.match(r"^para-(\d+(?:\.\d+)*)", seg):
            bits.append(re.match(r"^para-(\d+(?:\.\d+)*)", seg).group(1))  # type: ignore[union-attr]
    if not bits:
        last = parts[-1].replace("-", " ").replace("_", " ").strip()
        return last.capitalize() if last else "Clause"
    out = bits[0]
    for b in bits[1:]:
        out += b if b.startswith("(") else f".{b}"
    return f"Clause {out}"


def requirement_ref(span_id: str | None) -> str | None:
    """Obligation span -> short, stable display key used by the live UI."""
    if not span_id:
        return None
    m = _DISPUTED_RE.search(span_id)
    if m:
        return f"D{m.group(1)}"
    if "::" in span_id or span_id.startswith("ob-") or span_id.startswith("OB"):
        return span_id.rsplit("::", 1)[-1][-12:]
    return None


def _compared_words(pairs: dict[str, dict[str, Any]]) -> str:
    """Which comparisons ran. One that did not run is never described as done."""
    names = {
        "circular_policy": "circular with policy",
        "circular_rule": "circular with rule",
        "policy_rule": "policy with rule",
    }
    ran = [names[k] for k, v in pairs.items() if v["status"] == "compared"]
    missed = [names[k] for k, v in pairs.items() if v["status"] != "compared"]
    if not missed:
        return "Circular, policy and rule compared"
    done = f"Compared {', '.join(ran)}. " if ran else ""
    return f"{done}Not compared: {', '.join(missed)}"


def _route_kind(detail: str) -> str:
    d = detail.lower()
    if d.startswith("text_only"):
        return "digital"
    if d.startswith("ocr_needed"):
        return "scanned"
    if d.startswith("hybrid"):
        return "mixed"
    if d.startswith("empty"):
        return "empty"
    return "unknown"


_ROUTE_WORDS = {
    "digital": "digital text",
    "scanned": "scanned image — will be read with OCR",
    "mixed": "text with scanned parts — parts will be read with OCR",
    "empty": "blank page",
    "unknown": "page type not recognised",
}


def _ev(
    stage: str,
    kind: str,
    status: str,
    message: str,
    *,
    role: str | None = None,
    page: int | None = None,
    clause: str | None = None,
    detail: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "stage": stage,
        "kind": kind,
        "status": status,
        "message": message,
        "role": role,
        "page": page,
        "clause": clause,
        "detail": detail or {},
    }


def _track_a(action: str, outcome: str, span: str | None, p: dict[str, Any]) -> dict[str, Any]:
    detail_txt = str(p.get("detail") or "")
    page = p.get("page") if isinstance(p.get("page"), int) else None
    if page is None and span:
        m = _SPAN_PAGE_RE.match(span)
        if m:
            page = int(m.group(1))
    failed = outcome == "failed"
    if action == "load":
        if outcome == "started":
            return _ev("read", "read_started", "started", "Opening the circular", role="reader")
        if failed:
            return _ev(
                "read",
                "read_failed",
                "failed",
                "The circular could not be opened.",
                role="reader",
                detail={"reason": clean_text(detail_txt)},
            )
        m = _PAGES_RE.search(detail_txt)
        n = int(m.group(1)) if m else None
        return _ev(
            "read",
            "pages_total",
            "progress",
            f"The circular has {n} pages" if n else "Circular opened",
            role="reader",
            detail={"pages": n},
        )
    if action == "measure":
        if outcome == "completed":
            return _ev(
                "read", "page_read", "progress", f"Page {page} read", role="reader", page=page
            )
        if failed:
            return _ev(
                "read",
                "page_failed",
                "failed",
                f"Page {page} could not be read",
                role="reader",
                page=page,
                detail={"reason": clean_text(detail_txt)},
            )
        return _ev(
            "read", "page_reading", "started", f"Reading page {page}", role="reader", page=page
        )
    if action == "route":
        if outcome == "completed":
            kind = _route_kind(detail_txt)
            return _ev(
                "read",
                "page_routed",
                "progress",
                f"Page {page}: {_ROUTE_WORDS[kind]}",
                role="reader",
                page=page,
                detail={"route": kind},
            )
        if failed:
            return _ev(
                "read",
                "page_failed",
                "failed",
                f"Page {page} could not be classified",
                role="reader",
                page=page,
            )
        return _ev(
            "read", "page_routing", "started", f"Classifying page {page}", role="reader", page=page
        )
    if action == "preprocess":
        if outcome == "skipped":
            return _ev("read", "read_step", "skipped", "No scanned pages to prepare", role="reader")
        if outcome == "started":
            return _ev(
                "read",
                "page_ocr_prep",
                "started",
                f"Preparing scanned page {page}",
                role="reader",
                page=page,
            )
        if failed:
            return _ev(
                "read",
                "page_failed",
                "failed",
                f"Scanned page {page} could not be prepared",
                role="reader",
                page=page,
            )
        return _ev(
            "read",
            "page_ocr_prep",
            "progress",
            f"Scanned page {page} prepared",
            role="reader",
            page=page,
        )
    if action == "ocr":
        if outcome == "skipped":
            return _ev(
                "read", "ocr_skipped", "skipped", "No scanned pages — OCR not needed", role="reader"
            )
        if outcome == "started":
            return _ev(
                "read",
                "page_ocr_started",
                "started",
                f"Reading scanned page {page} (OCR)",
                role="reader",
                page=page,
            )
        if failed:
            return _ev(
                "read",
                "page_ocr_failed",
                "failed",
                f"OCR failed on page {page}",
                role="reader",
                page=page,
                detail={"reason": clean_text(detail_txt)},
            )
        return _ev(
            "read",
            "page_ocr_done",
            "progress",
            f"Scanned page {page} read",
            role="reader",
            page=page,
        )
    if action == "ocr_region_check":
        conf = p.get("mean_confidence")
        warn = (
            bool(p.get("fell_back"))
            or not bool(p.get("gate_passed", True))
            or bool(p.get("quality_warnings"))
        )
        pg = p.get("page") if isinstance(p.get("page"), int) else page
        return _ev(
            "read",
            "page_ocr_checked",
            "warning" if warn else "progress",
            f"Scanned page {pg} — please double-check"
            if warn
            else f"Scanned page {pg} passed the reading quality check",
            role="reader",
            page=pg,
            detail={
                "confidence": round(float(conf), 4) if isinstance(conf, int | float) else None,
                "backup_reader_used": bool(p.get("fell_back") or p.get("used_fallback")),
                "gate_passed": bool(p.get("gate_passed", True)),
                "quality_warnings": [clean_text(str(w)) for w in p.get("quality_warnings") or []],
            },
        )
    if action in ("merge", "strip_headers", "segment", "pack"):
        if failed:
            return _ev(
                "read",
                "read_failed",
                "failed",
                "The circular text could not be assembled.",
                role="reader",
                detail={"reason": clean_text(detail_txt)},
            )
        if action == "segment" and outcome == "completed":
            m = _CLAUSES_RE.search(detail_txt)
            n = int(m.group(1)) if m else None
            return _ev(
                "read",
                "clauses_found",
                "progress",
                f"Split into {n} clauses" if n is not None else "Split into clauses",
                role="reader",
                detail={"clauses": n},
            )
        words = {
            "merge": "Putting the text in reading order",
            "strip_headers": "Removing repeated headers and footers",
            "segment": "Splitting the text into clauses",
            "pack": "Preparing clauses for the readers",
        }
        return _ev(
            "read",
            "read_step",
            "progress" if outcome == "completed" else "started",
            words[action],
            role="reader",
        )
    if action == "ocr_routing":
        return _ev(
            "read",
            "read_summary",
            "progress",
            "Scanned document" if p.get("is_scanned_doc") else "Digital document",
            role="reader",
            detail={
                "pages": p.get("page_count"),
                "scanned_pages": p.get("ocr_page_count"),
                "failed_pages": p.get("failed_pages") or [],
                "backup_reader_used": bool(p.get("used_fallback")),
            },
        )
    if action == "process_document":
        n = p.get("clause_count")
        return _ev(
            "read",
            "read_done",
            "done" if outcome == "ok" else "failed",
            f"Circular read — {n} clauses ready" if outcome == "ok" else "Reading failed",
            role="reader",
            detail={
                "clauses": n,
                "clauses_needing_review": p.get("review_clause_count"),
                "backup_reader_used": bool(p.get("used_fallback")),
                "warnings": p.get("warnings_count"),
            },
        )
    return _ev("read", "other", "info", "Reading step", role="reader")


def normalise(raw: dict[str, Any]) -> dict[str, Any]:
    """Raw audit event (as listed by AuditLog.list_events) -> UI event (without seq/ts)."""
    actor = str(raw.get("actor") or "")
    action = str(raw.get("action") or "")
    outcome = str(raw.get("outcome") or "")
    span = raw.get("span_id")
    p: dict[str, Any] = raw.get("payload") or {}
    ref = requirement_ref(span)

    if actor == "TrackA":
        ev = _track_a(action, outcome, span, p)
    elif actor == "Orchestrator" and action == "pipeline_started":
        n = p.get("clauses")
        ev = _ev(
            "find",
            "find_started",
            "started",
            f"First reader is listing every requirement in {n} clauses",
            role="first",
            detail={"clauses": n},
        )
    elif actor == "Orchestrator" and action == "pipeline_halted":
        ev = _ev(
            "readers",
            "run_halted",
            "failed",
            "The check stopped after reading: the readers' answers could not be used.",
            detail={"reasons": [clean_text(str(x)) for x in p.get("escalations") or []]},
        )
    elif actor == "A1" and action == "extract":
        if outcome == "BLOCKED":
            ev = _ev(
                "find",
                "first_reader_failed",
                "failed",
                "First reader could not finish.",
                role="first",
                detail={"reason": clean_text(str(p.get("reason") or ""))},
            )
        else:
            n = p.get("count")
            ev = _ev(
                "find",
                "first_reader_done",
                "done",
                f"First reader listed {n} requirements",
                role="first",
                detail={"count": n, "set_aside": p.get("quarantined", 0)},
            )
    elif actor == "A2" and action == "verify":
        if outcome == "BLOCKED":
            ev = _ev(
                "check",
                "second_reader_failed",
                "failed",
                "Second reader could not finish.",
                role="second",
                detail={"reason": clean_text(str(p.get("reason") or ""))},
            )
        else:
            n = p.get("count")
            ev = _ev(
                "check",
                "second_reader_done",
                "done",
                f"Second reader listed {n} requirements",
                role="second",
                detail={"count": n, "set_aside": p.get("quarantined", 0)},
            )
    elif actor == "C1" and action == "quote_grounding":
        agent = str(p.get("agent") or "").lower()
        grounded = outcome == "grounded"
        stage = "find" if agent == "a1" else "check"
        quote = clean_text(str(p.get("quote") or ""))
        ev = _ev(
            stage,
            "quote_checked",
            "progress" if grounded else "warning",
            "Exact wording found"
            if grounded
            else "Set aside — wording could not be found in the circular",
            role="fact",
            clause=clause_label(p.get("clause_id")),
            detail={
                "reader": "first" if agent == "a1" else "second",
                "found": grounded,
                "quote": quote[:400],
                "clause_id": p.get("clause_id"),
            },
        )
    elif actor == "C3" and action == "compare":
        agree = outcome == "agree"
        agreed = p.get("agreed_count")
        ev = _ev(
            "readers",
            "readers_compared",
            "done",
            "The two readers agree"
            if agree
            else f"The readers agree on {agreed} and disagree on the rest",
            detail={
                "agree": agree,
                "agreed": agreed,
                "first_count": p.get("a1_count"),
                "second_count": p.get("a2_count"),
                "conflicts": p.get("conflicts"),
                "attempt": p.get("attempt"),
            },
        )
    elif actor == "C3_coverage":
        flagged = int(p.get("clauses_with_language_no_obligation") or 0) + int(
            p.get("clauses_partial_coverage") or 0
        )
        ev = _ev(
            "readers",
            "coverage_checked",
            "warning" if flagged else "done",
            f"{flagged} clause(s) may contain a requirement nobody listed — flagged for review"
            if flagged
            else "Every clause with requirement language was covered",
            role="gap",
            detail={
                "flagged": flagged,
                "total_clauses": p.get("total_clauses"),
                "clauses": [
                    {
                        "clause": clause_label(c.get("clause_id")),
                        "page": c.get("page"),
                        "quote": clean_text(str(c.get("trigger_quote") or ""))[:300],
                    }
                    for c in (p.get("flagged_clauses") or [])
                    + (p.get("partial_flagged_clauses") or [])
                    if isinstance(c, dict)
                ],
            },
        )
    elif actor == "C4" and action == "applicability_eval":
        words = {
            "TRUE": "Applies to your bank",
            "FALSE": "Does not apply to your bank",
            "UNKNOWN": "Cannot tell if it applies — bank details missing",
        }
        ev = _ev(
            "opinion",
            "applicability",
            "progress",
            words.get(outcome, outcome),
            role="applicability",
            clause=ref,
            detail={"result": outcome, "missing": p.get("missing_fields") or []},
        )
    elif actor == "Gate" and action == "confidence_floor_enforced":
        ev = _ev(
            "opinion",
            "needs_person",
            "info",
            "Marked for a person to confirm",
            role="applicability",
            clause=ref,
        )
    elif actor == "Layer4" and action == "debate_trigger_eval":
        trig = outcome == "triggered"
        ev = _ev(
            "opinion",
            "debate_requested" if trig else "debate_not_needed",
            "started" if trig else "skipped",
            "Second opinion requested — the readers disagreed"
            if trig
            else "No second opinion needed",
            clause=ref,
        )
    elif actor == "A3":
        ev = _ev(
            "opinion",
            "advocate_done",
            "progress",
            "Advocate argued why it applies",
            role="advocate",
            clause=ref,
            detail={"argument": clean_text(str(p.get("argument_preview") or ""))[:600]},
        )
    elif actor == "A4":
        ev = _ev(
            "opinion",
            "challenger_done",
            "progress",
            "Challenger argued why it may not apply",
            role="challenger",
            clause=ref,
            detail={"argument": clean_text(str(p.get("argument_preview") or ""))[:600]},
        )
    elif actor == "A5" and action == "adjudicate":
        refs = p.get("evidence_refs") if isinstance(p.get("evidence_refs"), dict) else {}
        ok = outcome in ("success", "ok")
        ev = _ev(
            "opinion",
            "judge_weighed",
            "progress" if ok else "failed",
            "Judge weighed both sides" if ok else "Judge could not decide",
            role="judge",
            clause=ref,
            detail={"clause": clause_label(refs.get("clause_id"))},
        )
    elif actor == "A5" and action == "debate_ruling_recommendation":
        words = {
            "applies": "Judge's ruling: applies",
            "does_not_apply": "Judge's ruling: does not apply",
            "cannot_determine": "Judge's ruling: cannot decide — needs your review",
        }
        conf = p.get("confidence")
        ev = _ev(
            "opinion",
            "ruling",
            "done",
            words.get(outcome, "Judge's ruling recorded"),
            role="judge",
            clause=ref,
            detail={
                "ruling": outcome,
                "confidence": conf if isinstance(conf, int | float) else None,
                "reasoning": clean_text(str(p.get("reasoning") or ""))[:1200],
            },
        )
    elif actor == "Layer4" and action == "disputed_obligation_admitted_l5":
        ev = _ev(
            "opinion",
            "disputed_continues",
            "info",
            "Kept for comparison — still needs your review",
            clause=ref,
            detail={"clause": clause_label(p.get("clause_id"))},
        )
    elif actor == "Layer4" and action == "disputed_obligation_closed":
        ev = _ev(
            "opinion",
            "disputed_closed",
            "info",
            "Closed — the Judge found it does not apply (still visible for review)",
            clause=ref,
        )
    elif actor == "C2":
        agree = outcome == "agree"
        ev = _ev(
            "compare",
            "numbers_checked",
            "progress" if agree else "warning",
            "Numbers checked twice — they match"
            if agree
            else "Numbers read twice do not match — needs your review",
            role="fact",
            clause=ref,
            detail={"match": agree, "status": clean_text(str(p.get("status") or ""))},
        )
    elif actor == "C5" and action in ("conflict_check", "conflict_detected"):
        hit = outcome == "CONFLICT"
        ev = _ev(
            "compare",
            "conflict_check",
            "warning" if hit else "progress",
            "Conflicts with a requirement already in force"
            if hit
            else "No conflict with requirements already in force",
            role="compare",
            clause=ref,
            detail={"conflicts": len(p.get("conflicts") or [])},
        )
    elif actor == "C5" and action == "rule_resolution":
        matched = outcome == "MATCHED"
        ev = _ev(
            "compare",
            "rule_matched",
            "progress",
            f"System rule found: {p.get('rule_id')}"
            if matched
            else "No matching system rule found",
            role="compare",
            clause=ref,
            detail={"matched": matched, "rule_id": p.get("rule_id") if matched else None},
        )
    elif actor == "C5" and action == "structural_diff":
        pairs = {}
        for key, (cnt, st) in {
            "circular_policy": ("circular_vs_policy", "circular_vs_policy_status"),
            "circular_rule": ("circular_vs_rule", "circular_vs_rule_status"),
            "policy_rule": ("policy_vs_rule", "policy_vs_rule_status"),
        }.items():
            pairs[key] = {"status": str(p.get(st) or ""), "differences": int(p.get(cnt) or 0)}
        ev = _ev(
            "compare",
            "compared",
            "progress",
            _compared_words(pairs),
            role="compare",
            clause=ref,
            detail={"pairs": pairs, "drift": outcome == "DRIFT"},
        )
    elif actor == "A6" and action == "draft_change_intent":
        n = int(p.get("intent_count") or 0)
        ev = _ev(
            "changes",
            "change_drafted",
            "progress",
            f"{n} suggested change(s) drafted" if n else "No change needed for this item",
            role="drafter",
            clause=ref,
            detail={"count": n, "types": list(p.get("gap_types") or [])},
        )
    elif actor == "A6" and action == "explain_gaps":
        ev = _ev(
            "changes",
            "changes_listed",
            "info",
            "Suggested changes recorded",
            role="drafter",
            clause=ref,
        )
    elif actor == "Gate" and action == "failed_pages_gate":
        ev = _ev(
            "changes",
            "change_blocked",
            "warning",
            "Suggested change held back — it relies on a page that could not be read",
            clause=ref,
        )
    elif actor == "POLICY_EXTRACT":
        ev = _ev(
            "read",
            "policy_item_set_aside",
            "warning",
            "A policy item was set aside — it could not be checked",
            detail={},
        )
    elif actor == "Layer6" and action == "assemble_findings":
        ev = _ev(
            "changes",
            "analysis_done",
            "done",
            f"Analysis complete — {p.get('count')} requirements in the results",
            detail={"requirements": p.get("count")},
        )
    elif actor == "watchdog":
        ev = _ev("readers", "step_stuck", "failed", "A step stopped responding and was blocked")
    elif action.startswith("gate1_decision"):
        ev = _ev(
            "changes",
            "decision_recorded",
            "info",
            "A person recorded a decision",
            detail={"outcome": outcome},
        )
    elif action.startswith("rule_draft_"):
        name = f"{p.get('rule_id')} v{p.get('version')}"
        text = {
            ("rule_draft_proposed", "offered"): f"A draft of {name} can be made from this change",
            ("rule_draft_proposed", "created"): f"Draft {name} already exists",
            ("rule_draft_confirmed", "confirmed"): f"A person confirmed the draft {name}",
            ("rule_draft_created", "created"): f"Draft {name} created",
        }.get((action, outcome), f"No rule draft was made: {p.get('reason')}")
        ev = _ev("changes", action, "info", text, detail={"outcome": outcome})
    elif action == "live_rules_read":
        used = p.get("rules") or []
        names = ", ".join(f"{r.get('rule_id')} v{r.get('version')}" for r in used)
        ev = _ev(
            "compare",
            "rules_read",
            "done" if used else "warning",
            f"Live rules read: {names}" if used else "No live rules to compare with",
            detail={"count": len(used)},
        )
    else:
        ev = _ev("run", "other", "info", "Technical event")

    ev["detail"]["raw"] = clean_text(f"{actor} · {action} · {outcome}")
    ev["detail"] = clean_obj(ev["detail"])
    ev["message"] = clean_text(ev["message"])
    if ev.get("clause") is None and ref is not None:
        ev["clause"] = ref
    return ev


def lifecycle(kind: str, message: str, status: str, detail: dict[str, Any] | None = None) -> dict:
    """API/worker lifecycle event (queued, started, finished, failed, cancelled)."""
    return _ev("run", kind, status, message, detail=detail or {})
