"""Stored reference data (bank profile, policy, system rules, active requirements). Read-only."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from src.api import schemas
from src.api.config import DEMO_DATA, get_settings
from src.api.sanitize import clean_text
from src.api.storage import write_json_atomic
from src.knowledge.policy_store import PolicyEntry, PolicyStore
from src.rules.live import LiveRules, read_live_rules

_embed_cache: tuple[float, bool] | None = None


def _sha(path: Path | None) -> str | None:
    if path is None or not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def _demo_note(path: Path) -> str:
    """Said wherever the shipped demonstration file stands in for the bank's own."""
    return " · demonstration data, not a real bank's" if path.parent == DEMO_DATA else ""


def _mdate(path: Path) -> str:
    return datetime.fromtimestamp(path.stat().st_mtime, UTC).strftime("%d %b %Y")


def embed_service_up() -> bool:
    global _embed_cache
    if _embed_cache and time.time() - _embed_cache[0] < 30:
        return _embed_cache[1]
    try:
        ok = httpx.get(get_settings().embed_health_url, timeout=1.5).status_code == 200
    except httpx.HTTPError:
        ok = False
    _embed_cache = (time.time(), ok)
    return ok


def _active_policy() -> tuple[PolicyEntry | None, Path | None, str | None]:
    """(entry, pdf, reason it cannot be used). The policy store is the only source."""
    root = get_settings().data_dir / "policy_store"
    if not (root / "policies.sqlite3").is_file():
        return None, None, "no bank policy has been uploaded"
    try:
        store = PolicyStore(root)
        active, any_stored = store.get_active(), store.has_any()
    except sqlite3.Error:
        return None, None, "the policy store could not be read"
    if active is None:
        if any_stored:
            return None, None, "no active bank policy is stored (all policies withdrawn)"
        return None, None, "no bank policy has been uploaded"
    pdf = store.pdf_path(active.sha256)
    if not pdf.is_file():
        return active, None, "the active stored bank policy file is missing"
    return active, pdf, None


def live_rules() -> LiveRules:
    return read_live_rules(get_settings().data_dir / "rules.sqlite3")


def policy_decision() -> tuple[bool, str | None]:
    """Whether this run includes the policy, and the plain reason if not."""
    s = get_settings()
    if s.policy_mode == "off":
        return False, "the bank policy is switched off in settings"
    _, _, reason = _active_policy()
    if reason is not None:
        return False, reason
    if s.policy_mode == "required":
        return True, None
    if not embed_service_up():
        return False, "the policy comparison service was not running"
    return True, None


def snapshot_for_run(rules: LiveRules | None = None) -> dict[str, Any]:
    """What the run will use. Stored in job.json so Reference can show which runs used what.

    Taken when a run is queued, and again when it starts: a rule may have changed in between.
    """
    s = get_settings()
    include_policy, reason = policy_decision()
    _, pol_path, _ = _active_policy()
    rules = rules or live_rules()
    act_ok = s.reference_active_obligations is not None and s.reference_active_obligations.is_file()
    profile_name = None
    try:
        prof = json.loads(s.reference_profile.read_text(encoding="utf-8"))
        profile_name = (prof.get("fields", {}).get("bank_name") or {}).get("value")
    except (OSError, json.JSONDecodeError):
        pass
    return {
        "profile": str(s.reference_profile),
        "profile_sha": _sha(s.reference_profile),
        "profile_name": profile_name,
        "policy_included": include_policy,
        "policy_reason": reason,
        "policy_sha": _sha(pol_path) if include_policy else None,
        "policy_pdf": str(pol_path) if include_policy and pol_path is not None else None,
        "rules_included": bool(rules.rules),
        "rules_reason": rules.reason,
        "rules_sha": rules.sha,
        "rules_used": rules.used,
        "active_included": act_ok,
        "active_sha": _sha(s.reference_active_obligations) if act_ok else None,
    }


def worker_config(snap: dict[str, Any]) -> dict[str, Any]:
    s = get_settings()
    from src.api.config import REPO_ROOT

    return {
        "repo_root": str(REPO_ROOT),
        "llm_cache_dir": str(s.llm_cache_dir),
        "ocr_cache_dir": str(s.ocr_cache_dir),
        "ingestion_db": str(s.ingestion_db),
        "profile": str(s.reference_profile),
        "policy_pdf": snap["policy_pdf"],
        "policy_store_dir": str(s.data_dir / "policy_store"),
        "rules": None,  # set when the run starts, see use_current_reference
        "active_obligations": (
            str(s.reference_active_obligations) if snap["active_included"] else None
        ),
    }


def use_current_reference(job: dict[str, Any], run_dir: Path) -> None:
    """Fix what a run compares with, at the moment it starts.

    The live rules are copied into the run's folder. The result can then always be explained by
    the exact rules it used, whatever happens to the rule store later.
    """
    rules = live_rules()
    snap = snapshot_for_run(rules)
    config = worker_config(snap)
    if rules.rules:
        path = run_dir / "live_rules.json"
        write_json_atomic(path, rules.to_repository())
        config["rules"] = str(path)
    job["reference"], job["worker_config"] = snap, config


def _used_by(jobs: list[dict[str, Any]], key: str, sha: str | None) -> list[schemas.RunRef]:
    if not sha:
        return []
    return [
        schemas.RunRef(
            run_id=j["run_id"],
            display_name=j.get("display_name", ""),
            created_at=j["created_at"],
            status=j["status"],
        )
        for j in jobs
        if (j.get("reference") or {}).get(key) == sha
    ]


def reference(jobs: list[dict[str, Any]]) -> schemas.ReferenceOut:
    s = get_settings()
    items: list[schemas.ReferenceItem] = []
    rules_out: list[schemas.RuleOut] = []

    prof = s.reference_profile
    if prof.is_file():
        data = json.loads(prof.read_text(encoding="utf-8"))
        fields = data.get("fields", {})
        name = (fields.get("bank_name") or {}).get("value") or "Bank profile"
        as_of = max((str(f.get("as_of")) for f in fields.values() if f.get("as_of")), default=None)
        items.append(
            schemas.ReferenceItem(
                kind="profile",
                name=f"{name} — bank profile",
                version=_sha(prof),
                date=as_of,
                detail=f"{len(fields)} facts about the bank used to decide what applies"
                + _demo_note(prof),
                available=True,
                used_by=_used_by(jobs, "profile_sha", _sha(prof)),
            )
        )
    else:
        items.append(
            schemas.ReferenceItem(
                kind="profile",
                name="Bank profile",
                detail="",
                available=False,
                unavailable_reason="The stored profile file is missing.",
            )
        )

    entry, pol, _ = _active_policy()
    include, reason = policy_decision()
    if entry is not None and pol is not None:
        pages = f"{entry.page_count} pages" if entry.page_count else "not read yet"
        items.append(
            schemas.ReferenceItem(
                kind="policy",
                name=clean_text(entry.name),
                version=f"v{entry.version} · {entry.short_sha}",
                date=datetime.fromisoformat(entry.uploaded_at).strftime("%d %b %Y"),
                detail=f"Bank policy, {pages}",
                available=include,
                unavailable_reason=None if include else f"Not used in new checks: {reason}.",
                used_by=_used_by(jobs, "policy_sha", entry.short_sha),
            )
        )
    else:
        items.append(
            schemas.ReferenceItem(
                kind="policy",
                name="Bank policy",
                detail="",
                available=False,
                unavailable_reason=f"Not used: {reason}.",
            )
        )

    rules = live_rules()
    for r in rules.rules:
        rules_out.append(
            schemas.RuleOut(
                rule_id=r.rule_id,
                version=f"v{r.version}",
                status=r.status.value,
                subject=clean_text(r.subject or r.description),
                last_changed=r.last_changed.isoformat() if r.last_changed else None,
            )
        )
    items.append(
        schemas.ReferenceItem(
            kind="rules",
            name="System rules",
            version=rules.sha,
            date=max((r.last_changed or "" for r in rules_out), default=None) or None,
            detail=f"{len(rules_out)} live rule{'' if len(rules_out) == 1 else 's'}"
            if rules.rules
            else "",
            available=bool(rules.rules),
            unavailable_reason=None if rules.rules else f"Not used: {rules.reason}.",
            used_by=_used_by(jobs, "rules_sha", rules.sha),
        )
    )
    act = s.reference_active_obligations
    if act is not None and act.is_file():
        data = json.loads(act.read_text(encoding="utf-8"))
        n = len(data if isinstance(data, list) else data.get("obligations", []))
        items.append(
            schemas.ReferenceItem(
                kind="active_requirements",
                name="Requirements already in force",
                version=_sha(act),
                date=_mdate(act),
                detail=f"{n} requirement{'' if n == 1 else 's'} used to spot conflicts"
                + _demo_note(act),
                available=True,
                used_by=_used_by(jobs, "active_sha", _sha(act)),
            )
        )
    return schemas.ReferenceOut(items=items, rules=rules_out)
