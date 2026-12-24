"""Fills the reserved lifecycle keys of ``artifact.json``.

The pipeline writes ``backtest``, ``impact``, ``gate2``, ``shadow`` and ``rollout`` as null. A
rule version names the circular it came from, so its results belong to the runs that read that
circular. Only those five keys are ever written, and only in finished runs that have them.

One circular can change several rules, so each key holds one entry per rule version:
``{"versions": {"RULE-1@8": {...}, "RULE-2@3": {...}}}``.

The rule store and the ledger stay the source of truth: this is a copy for the run screens,
taken at ``updated_at``. A failure here never undoes the action that caused it, and is returned
with that action's result.
"""

from __future__ import annotations

import logging
import threading
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from src.api import jobs
from src.api.storage import RunPaths, read_json, write_json_atomic
from src.backtest.service import latest_scoring
from src.contracts.rule import RuleStatus, RuleVersion
from src.gate2.signatures import gate2_state
from src.rollout.ledger import Ledger, now_iso
from src.rollout.service import rollout_state
from src.shadow.service import shadow_result
from src.store.rules import RuleStore

log = logging.getLogger("api.lifecycle")

KEYS = ("backtest", "impact", "gate2", "shadow", "rollout")
_LOCK = threading.Lock()


class ArtifactCopy(BaseModel):
    """What happened to the copy. "Nothing to write" and "could not write" are different."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    status: Literal["written", "nothing_to_write", "failed"]
    reason: str
    runs_written: int = 0
    runs_failed: list[str] = Field(default_factory=list)


def lifecycle_sections(store: RuleStore, ledger: Ledger, rule: RuleVersion) -> dict[str, Any]:
    """The five values for one rule version. None means that step has not happened."""
    rule_id, version = rule.rule_id, rule.version
    out: dict[str, Any] = dict.fromkeys(KEYS)
    scoring = latest_scoring(ledger, rule_id, version)
    if scoring is not None:
        if scoring.backtest is None:  # refused is not the same as not run
            out["backtest"] = {"status": "refused", "reason": scoring.self_test.reason}
        else:
            out["backtest"] = {"status": "completed", **scoring.backtest.model_dump(mode="json")}
        if scoring.impact is not None:
            out["impact"] = scoring.impact.model_dump(mode="json")
    gate = gate2_state(ledger, rule_id, version)
    if gate.signatures:
        out["gate2"] = gate.model_dump(mode="json") | {"blocked_by": gate.blocked_by}
    shadow = shadow_result(store, ledger, rule_id, version)
    if rule.status == RuleStatus.SHADOW or shadow.evaluated:
        # Every difference can be thousands of applications. The API serves them in full.
        out["shadow"] = shadow.model_dump(mode="json", exclude={"differences"}) | {
            "differences_url": f"/api/shadow/{rule_id}/{version}"
        }
    if rule.status == RuleStatus.LIVE:
        out["rollout"] = rollout_state(store, ledger, rule_id).model_dump(mode="json")
    elif rule.status == RuleStatus.RETIRED and any(
        e["version"] == version and e["action"].startswith("rollout.")
        for e in store.list_audit(rule_id)
    ):
        live = store.get_live(rule_id)
        out["rollout"] = {
            "status": rule.status.value,
            "live_version": live.version if live else None,
        }
    stamp = {"rule_id": rule_id, "version": version, "updated_at": now_iso()}
    return {k: None if v is None else stamp | v for k, v in out.items()}


def _add(art: dict[str, Any], key: str, version_key: str, value: dict[str, Any]) -> dict[str, Any]:
    versions = (art[key] or {}).get("versions") or {}
    return {"versions": versions | {version_key: value}}


def publish(store: RuleStore, ledger: Ledger, rule_id: str, version: int) -> ArtifactCopy:
    """Copy this version's results into the runs that read its circular."""
    try:
        rule = store.get_version(rule_id, version)
        if rule is None or not rule.source_circular:
            return ArtifactCopy(status="nothing_to_write", reason="this version names no circular")
        sections = lifecycle_sections(store, ledger, rule)
        found = {k: v for k, v in sections.items() if v is not None}
        finished = [j["run_id"] for j in jobs.list_jobs() if j.get("status") == "succeeded"]
    except Exception:
        log.exception("lifecycle results could not be read for artifact.json")
        return ArtifactCopy(status="failed", reason="the results could not be read")
    written, old, failed = 0, 0, []
    for run_id in finished:
        try:
            with _LOCK:
                path = RunPaths(run_id).artifact
                art = read_json(path)
                if art is None:
                    # Its circular is unknown, so it may be one that should have been updated.
                    raise OSError(f"{path.name} of run {run_id} could not be read")
                record = art.get("document_record") or {}
                if record.get("document_id") != rule.source_circular:
                    continue
                # Runs made before the keys were reserved do not have them; none are added.
                mine = {
                    k: _add(art, k, f"{rule_id}@{version}", v)
                    for k, v in found.items()
                    if k in art
                }
                if not mine:
                    old += 1
                    continue
                write_json_atomic(path, art | mine)
                written += 1
        except Exception:
            log.exception("lifecycle results were not copied to artifact.json")
            failed.append(run_id)
    if failed:
        reason = f"{len(failed)} runs could not be updated; the rule itself was changed as shown"
        return ArtifactCopy(
            status="failed", reason=reason, runs_written=written, runs_failed=failed
        )
    if written:
        return ArtifactCopy(status="written", reason="copied", runs_written=written)
    reason = (
        "the runs that read this circular are older than these keys"
        if old
        else "no finished run has read this circular"
    )
    return ArtifactCopy(status="nothing_to_write", reason=reason)
