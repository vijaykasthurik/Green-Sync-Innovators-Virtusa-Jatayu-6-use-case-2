"""From an accepted change to a DRAFT rule version. Two decisions, two requests.

1. An approver accepts the suggested change (``src/api/decisions.py``). The system then asks the
   deterministic writer whether a rule can be written, and seals the answer in the run's audit.
2. A person reads the proposed rule and confirms it here. Only then is a draft created.

The draft goes live only through the existing path: backtest, Gate 2, shadow, staged rollout.
Nothing in this module can change a live rule.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from src.api import readmodels, schemas
from src.api.jobs import now_iso
from src.api.storage import RunPaths, data_path, lock_for
from src.audit.c6 import AuditEvent, AuditLog
from src.contracts.rule import RuleVersion
from src.report.findings import Finding
from src.rules.writer import DraftRefused, draft_from_change_intent
from src.store.open_rules import STORE_ERRORS, open_rule_store
from src.store.rules import RuleStore

_NOT_A_RULE_CHANGE = {
    "policy_redraft": "This change is to the bank's policy document, not to a system rule.",
    "policy_vs_rule_drift": (
        "This change is a difference between the bank's policy and its rule. A rule is drafted "
        "only from what the circular itself says."
    ),
    "conflict": "Two requirements in force conflict. Compliance must resolve that first.",
}


def _store() -> RuleStore:
    return open_rule_store(data_path("rules.sqlite3"))


def _problem(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status, detail={"code": code, "message": message})


def find_change(run_id: str, change_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """(intent, finding) as stored in the run's artefact."""
    for cid, intent, finding in readmodels.change_index(run_id):
        if cid == change_id:
            return intent, finding
    raise _problem(404, "not_found", "Suggested change not found.")


def load_finding(job: dict[str, Any], obligation_id: str | None) -> Finding | None:
    """The full finding, with its typed obligation, from the run's own record."""
    from src.report.store import RunStore

    store_file = RunPaths(job["run_id"]).run_store_file()
    if store_file is None or not job.get("trace_id"):
        return None
    result = RunStore(runs_dir=store_file.parent).load(job["trace_id"])
    if result is None:
        return None
    return next((f for f in result.findings if f.obligation.obligation_id == obligation_id), None)


def _created(store: RuleStore, run_id: str, intent: dict[str, Any]) -> RuleVersion | None:
    """The draft this change already led to. A later revision keeps the link; show the first."""
    rule_id = str((intent.get("target") or {}).get("id") or "")
    for v in store.list_versions(rule_id):
        if v.source_run == run_id and v.change_intent == intent.get("intent_id"):
            return v
    return None


def _write(
    store: RuleStore,
    job: dict[str, Any],
    intent: dict[str, Any],
    finding: Finding | None,
    user_id: str,
) -> tuple[RuleVersion, RuleVersion]:
    """(live rule, proposed draft), or DraftRefused with the reason."""
    gap = str(intent.get("gap_type"))
    if gap != "rule_change":
        raise DraftRefused(
            "not_a_rule_change",
            _NOT_A_RULE_CHANGE.get(gap, "This change is not a change to a system rule."),
        )
    if finding is None:
        raise DraftRefused(
            "no_finding", "The requirement behind this change could not be loaded from the run."
        )
    rule_id = str((intent.get("target") or {}).get("id") or "")
    live = store.get_live(rule_id)
    if live is None:
        raise DraftRefused(
            "rule_not_live", f"{rule_id or 'The rule'} is not a live rule in the rule store."
        )
    intent_id = intent.get("intent_id")
    typed = next((c for c in finding.change_intents if c.intent_id == intent_id), None)
    draft = draft_from_change_intent(
        typed,
        finding.obligation,
        live,
        created_at=now_iso(),
        created_by=user_id,
        version=max(v.version for v in store.list_versions(rule_id)) + 1,
        finding_id=finding.finding_id,
        source_run=job["run_id"],
    )
    return live, draft


def propose(
    job: dict[str, Any], change_id: str, *, user: Any, accepted: bool | None = None
) -> schemas.RuleDraftOut:
    """What would be drafted, or why nothing can be. Creates nothing."""
    run_id = job["run_id"]
    intent, finding_json = find_change(run_id, change_id)
    out = schemas.RuleDraftOut(
        change_id=change_id, finding_id=str(finding_json.get("finding_id")), state="not_accepted"
    )
    if accepted is None:
        history = readmodels.decision_history(run_id, change_id)
        accepted = bool(history) and history[-1].decision == "approved"
        if history and not accepted:
            out.reason = "This change was rejected, so no rule is drafted from it."
            return out
    if not accepted:
        out.reason = "An approver has to accept this change before a rule can be drafted."
        return out

    try:
        store = _store()
        made = _created(store, run_id, intent)
        if made is not None:
            parent = store.get_version(made.rule_id, made.parent_version or 0)
            return _describe(out, made, parent, "created")
        live, draft = _write(
            store, job, intent, load_finding(job, finding_json.get("obligation_id")), user.id
        )
    except DraftRefused as exc:
        out.state, out.reason_code, out.reason = "refused", exc.code, str(exc)
        return out
    except STORE_ERRORS:
        # Not a refusal: the question was never answered.
        out.state, out.reason_code = "unavailable", "rule_store_unreadable"
        out.reason = (
            "The rule store could not be read, so it is not known whether a rule can be drafted."
        )
        return out

    _describe(out, draft, live, "offered")
    compared = str((intent.get("target") or {}).get("version") or "")
    if compared and compared != f"v{live.version}":
        out.note = (
            f"This check compared the circular with {compared}. The live rule is now "
            f"v{live.version}, and the draft starts from that."
        )
    out.can_create = user.can("analyst")
    if not out.can_create:
        out.cannot_create_reason = "Your role cannot create rule drafts."
    return out


def _describe(
    out: schemas.RuleDraftOut, rule: RuleVersion, parent: RuleVersion | None, state: Any
) -> schemas.RuleDraftOut:
    out.state = state
    out.rule_id, out.version, out.dsl = rule.rule_id, rule.version, rule.dsl
    out.parent_version = rule.parent_version
    out.parent_dsl = parent.dsl if parent else None
    out.source_circular, out.source_quote = rule.source_circular, rule.source_quote
    if state == "created":
        out.rule_status = rule.status.value
        out.created_at, out.created_by = rule.created_at, rule.created_by
    return out


def _seal(
    log: AuditLog, job: dict[str, Any], out: schemas.RuleDraftOut, actor: str, action: str,
    outcome: str,
) -> str:  # fmt: skip
    return log.append(
        AuditEvent(
            trace_id=job["trace_id"],
            span_id=out.finding_id,
            actor=actor,
            action=action,
            outcome=outcome,
            payload={
                k: v
                for k, v in {
                    "change_id": out.change_id,
                    "finding_id": out.finding_id,
                    "rule_id": out.rule_id,
                    "version": out.version,
                    "parent_version": out.parent_version,
                    "dsl": out.dsl,
                    "source_quote": out.source_quote,
                    "reason_code": out.reason_code,
                    "reason": out.reason,
                }.items()
                if v is not None
            },
        )
    )


def seal_proposal(log: AuditLog, job: dict[str, Any], out: schemas.RuleDraftOut) -> None:
    """Record, right after an acceptance, whether a rule could be written and if not, why."""
    _seal(log, job, out, "rule_writer", "rule_draft_proposed", out.state)


def confirm(
    job: dict[str, Any], change_id: str, body: schemas.RuleDraftConfirmIn, user: Any
) -> schemas.RuleDraftOut:
    """A person confirms the rule they were shown. This creates the draft, and only a draft."""
    find_change(job["run_id"], change_id)
    if job.get("status") != "succeeded":
        raise _problem(409, "not_ready", "The check has not finished.")
    with lock_for("rule-drafts"):
        out = propose(job, change_id, user=user)
        if out.state == "created":
            raise _problem(
                409, "already_drafted", f"Draft {out.rule_id} v{out.version} already exists."
            )
        if out.state != "offered":
            raise _problem(409, out.reason_code or out.state, out.reason or "No draft is offered.")
        if (body.dsl, body.parent_version) != (out.dsl, out.parent_version):
            raise _problem(
                409,
                "draft_changed",
                "The live rule changed after this draft was shown. Read the new draft first.",
            )
        db = RunPaths(job["run_id"]).audit_db()
        if db is None or not job.get("trace_id"):
            raise _problem(
                409, "no_record", "The run's record is missing; no draft was created."
            )

        intent, finding_json = find_change(job["run_id"], change_id)
        finding = load_finding(job, finding_json.get("obligation_id"))
        store = _store()
        _, draft = _write(store, job, intent, finding, user.id)
        actor = f"human:{user.id}"
        log = AuditLog(db_path=db)
        try:
            # The person's decision is sealed first: if creating fails, the record says both.
            _seal(log, job, out, actor, "rule_draft_confirmed", "confirmed")
            try:
                saved = store.create_draft(draft, actor=user.id, role=user.role)
            except STORE_ERRORS as exc:
                out.reason_code = "not_saved"
                out.reason = "The rule store did not save the draft."
                _seal(log, job, out, "rule_store", "rule_draft_created", "failed")
                raise _problem(
                    409, "not_saved", "The draft was not saved. Nothing was created. Try again."
                ) from exc
            _seal(log, job, out, actor, "rule_draft_created", "created")
        finally:
            log.close()
            readmodels._audit_cached.cache_clear()
    out = _describe(out, saved, store.get_version(saved.rule_id, saved.parent_version or 0),
                    "created")  # fmt: skip
    out.can_create, out.note = False, None
    return out
