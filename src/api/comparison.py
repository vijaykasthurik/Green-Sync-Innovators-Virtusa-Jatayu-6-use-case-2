"""The newest circular / policy / live rule comparison, for the dashboard. Read only.

Nothing is compared here. This reads what a finished check recorded. When a side or a comparison
is missing, the answer carries which one and why, in the words the check itself recorded.
"""

from __future__ import annotations

from typing import Any

from src.api import jobs, readmodels, vocab
from src.api.sanitize import clean_text
from src.api.storage import data_path
from src.contracts.rule import RuleVersion
from src.rollout.summary import shown_rule_id
from src.store.open_rules import open_rule_store
from src.store.rules import RuleStore

PAIRS = {
    "circular_policy": "circular_vs_policy",
    "circular_rule": "circular_vs_rule",
    "policy_rule": "policy_vs_rule",
}


def _side(value: str | None, source: str | None = None, reason: str | None = None) -> dict:
    return {"value": value, "source": source, "reason": None if value else reason}


def _pair(f: dict[str, Any], field: str, ref: dict[str, Any]) -> dict[str, Any]:
    diff = f.get("diff") or {}
    status = diff.get(f"{field}_status") or readmodels.NOT_RECORDED
    if status != "compared":
        reason = readmodels.not_compared_reason(status, ref, f)
        return {"status": status, "reason": reason, "differences": None}
    return {
        "status": status,
        "reason": None,
        "differences": [
            {
                "field": str(d.get("field")),
                "left": readmodels.diff_value(d.get("field"), d.get("left")),
                "right": readmodels.diff_value(d.get("field"), d.get("right")),
            }
            for d in diff.get(field) or []
        ],
    }


def _matched_rule(finding: dict[str, Any]) -> str | None:
    found = finding.get("rule_resolution") or {}
    return found.get("rule_id") if found.get("matched") else None


def _version_used(f: dict[str, Any], rule_id: str | None, ref: dict[str, Any]) -> int | None:
    """The rule version this check read. Older checks recorded it only on the suggested change."""
    for used in ref.get("rules_used") or []:
        if used.get("rule_id") == rule_id:
            return used.get("version")
    for intent in f.get("change_intents") or []:
        target = intent.get("target") or {}
        text = str(target.get("version") or "").removeprefix("v")
        if target.get("kind") == "rule" and target.get("id") == rule_id and text.isdigit():
            return int(text)
    return None


def _best(findings: list[dict[str, Any]], rule_id: str | None) -> dict[str, Any] | None:
    """The finding about this rule for which most of the three comparisons were made."""
    mine = [f for f in findings if rule_id is None or _matched_rule(f) == rule_id]

    def made(f: dict[str, Any]) -> int:
        d = f.get("diff") or {}
        return sum(d.get(f"{p}_status") == "compared" for p in PAIRS.values())

    return max(mine, key=made, default=None)


def _rule_side(rule_id: str | None, version: int | None, store: RuleStore) -> dict[str, Any]:
    if rule_id is None:
        return _side(None, reason="No system rule matched this requirement")
    live = store.get_live(rule_id)
    rule: RuleVersion | None = store.get_version(rule_id, version) if version else None
    if version is None:
        return _side(None, rule_id, "The check did not record which version of the rule it used")
    if rule is None:
        return _side(None, f"{rule_id} v{version}", "This version is not in the rule store")
    note = "" if live and live.version == version else " · not the live version now"
    return _side(clean_text(rule.dsl), f"{rule_id} v{version}{note}")


def _not_checked(rule_id: str, store: RuleStore) -> dict[str, Any]:
    """A rule is being rolled out, and no finished check has looked at it."""
    why = f"No finished check has compared a circular with {rule_id}"
    live = store.get_live(rule_id)
    rule = _side(
        clean_text(live.dsl) if live else None,
        f"{rule_id} v{live.version}" if live else rule_id,
        "No version of this rule is live",
    )
    missing = "not_compared_missing_circular"
    return {
        "run_id": None,
        "run_name": None,
        "checked_at": None,
        "finding_id": None,
        "rule_id": rule_id,
        "circular": _side(None, reason=why),
        "policy": _side(None, reason=why),
        "rule": rule,
        "pairs": {k: {"status": missing, "reason": why, "differences": None} for k in PAIRS},
    }


def latest_comparison() -> dict[str, Any]:
    """A dashboard section: ``{"value": ..., "reason": ...}``."""
    rule_id = shown_rule_id()
    store = open_rule_store(data_path("rules.sqlite3"))
    for job in jobs.list_jobs():
        if job.get("status") != "succeeded":
            continue
        art = readmodels.load_artifact(job["run_id"])
        finding = _best((art or {}).get("findings") or [], rule_id)
        if finding is None:
            continue
        return {"value": _from_finding(job, finding, store), "reason": None}
    if rule_id is not None:
        return {"value": _not_checked(rule_id, store), "reason": None}
    return {"value": None, "reason": "No finished check has a comparison to show"}


def _from_finding(job: dict[str, Any], f: dict[str, Any], store: RuleStore) -> dict[str, Any]:
    ref = job.get("reference") or {}
    pairs = {key: _pair(f, field, ref) for key, field in PAIRS.items()}
    rule_id = _matched_rule(f)
    page = f" · p.{f['page']}" if f.get("page") else ""

    to_policy = pairs["circular_policy"]
    if to_policy["status"] == "compared":
        changed = [f"{d['field']}: {d['right'] or 'not stated'}" for d in to_policy["differences"]]
        policy = _side(
            clean_text("; ".join(changed)) or "Says the same as the circular",
            "Bank policy, where it differs from the circular" if changed else "Bank policy",
        )
    else:
        policy = _side(None, reason=to_policy["reason"])

    return {
        "run_id": job["run_id"],
        "run_name": job.get("display_name"),
        "checked_at": job.get("finished_at"),
        "finding_id": f.get("finding_id"),
        "rule_id": rule_id,
        "circular": _side(
            clean_text(f.get("quote")) or None,
            f"{job.get('display_name') or 'Circular'}{page}",
            vocab.NOT_COMPARED["not_compared_missing_circular"],
        ),
        "policy": policy,
        "rule": _rule_side(rule_id, _version_used(f, rule_id, ref), store),
        "pairs": pairs,
    }
