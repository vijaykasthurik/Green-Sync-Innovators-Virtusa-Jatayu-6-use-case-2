"""Approve / reject a suggested change.

Calls the backend's own ``src.report.findings.record_decision_2`` (Gate 1, Decision 2 — "should
work begin on changing live rules"), which seals the decision into the run's C6 audit chain.
The backend function has no note field and no maker-checker, so the API keeps the note and who
decided in its own append-only, hash-chained ``decisions.jsonl``. Nothing here changes a rule.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from src.api import readmodels, schemas
from src.api.jobs import now_iso
from src.api.storage import RunPaths, lock_for


def decide(
    job: dict[str, Any], change_id: str, body: schemas.DecisionIn, user: Any
) -> schemas.DecisionRecord:
    run_id = job["run_id"]
    if not user.can("approver"):
        raise HTTPException(
            403,
            detail={
                "code": "forbidden",
                "message": "Only an approver can decide on suggested changes.",
            },
        )
    if job.get("created_by") == user.id:
        raise HTTPException(
            403,
            detail={
                "code": "maker_checker",
                "message": "You started this check, so another approver must decide (maker-checker).",  # noqa: E501 (user-facing sentence)
            },
        )
    if job.get("status") != "succeeded":
        raise HTTPException(
            409, detail={"code": "not_ready", "message": "The check has not finished."}
        )
    entry = next(
        ((cid, ci, f) for cid, ci, f in readmodels.change_index(run_id) if cid == change_id), None
    )
    if entry is None:
        raise HTTPException(
            404, detail={"code": "not_found", "message": "Suggested change not found."}
        )
    _, intent, finding_json = entry

    with lock_for(f"decide:{run_id}:{change_id}"):
        if readmodels.decision_history(run_id, change_id):
            raise HTTPException(
                409,
                detail={
                    "code": "already_decided",
                    "message": "A decision has already been recorded.",
                },
            )
        paths = RunPaths(run_id)
        db = paths.audit_db()
        store_file = paths.run_store_file()
        trace_id = job.get("trace_id")
        if db is None or store_file is None or not trace_id:
            raise HTTPException(
                409,
                detail={
                    "code": "no_record",
                    "message": "The run's record is missing; the decision was not saved.",
                },
            )

        from src.audit.c6 import AuditLog
        from src.report.findings import record_decision_2
        from src.report.store import RunStore

        result = RunStore(runs_dir=store_file.parent).load(trace_id)
        finding = None
        if result is not None:
            finding = next(
                (
                    f
                    for f in result.findings
                    if f.obligation.obligation_id == finding_json.get("obligation_id")
                ),
                None,
            )
        if finding is None:
            raise HTTPException(
                409,
                detail={
                    "code": "no_finding",
                    "message": "The requirement behind this change could not be loaded.",
                },
            )
        log = AuditLog(db_path=db)
        try:
            audit_hash = record_decision_2(
                finding,
                authorised=body.decision == "approve",
                actor=f"human:{user.id}",
                audit_log=log,
                trace_id=trace_id,
            )
        finally:
            log.close()

        rec = readmodels.decisions_log().append(
            {
                "ts": now_iso(),
                "run_id": run_id,
                "change_id": change_id,
                "intent_id": intent.get("intent_id"),
                "finding_id": finding_json.get("finding_id"),
                "decision": "approved" if body.decision == "approve" else "rejected",
                "note": body.note.strip(),
                "user_id": user.id,
                "user_name": user.name,
                "audit_hash": audit_hash,
            }
        )
    readmodels._audit_cached.cache_clear()
    hist = readmodels.decision_history(run_id, change_id)
    return (
        hist[-1]
        if hist
        else schemas.DecisionRecord(
            decision=rec["decision"],
            by=user.name,
            at=rec["ts"],
            note=rec["note"],
            audit_hash=audit_hash,
            message="Recorded.",
        )
    )
