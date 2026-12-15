"""Stored reference data (bank profile, policy, system rules, active requirements). Read-only."""

from __future__ import annotations

import hashlib
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from src.api import schemas
from src.api.config import get_settings
from src.api.sanitize import clean_text

_embed_cache: tuple[float, bool] | None = None


def _sha(path: Path | None) -> str | None:
    if path is None or not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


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


def policy_decision() -> tuple[bool, str | None]:
    """Whether this run includes the policy, and the plain reason if not."""
    s = get_settings()
    pol = s.reference_policy_pdf
    if s.policy_mode == "off" or pol is None:
        return False, "the bank policy is switched off in settings"
    if not pol.is_file():
        return False, "the stored bank policy file is missing"
    if s.policy_mode == "required":
        return True, None
    if not embed_service_up():
        return False, "the policy comparison service was not running"
    return True, None


def snapshot_for_run() -> dict[str, Any]:
    """What the run will use. Stored in job.json so Reference can show which runs used what."""
    s = get_settings()
    include_policy, reason = policy_decision()
    rules_ok = s.reference_rules is not None and s.reference_rules.is_file()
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
        "policy_sha": _sha(s.reference_policy_pdf) if include_policy else None,
        "rules_included": rules_ok,
        "rules_sha": _sha(s.reference_rules) if rules_ok else None,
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
        "policy_pdf": str(s.reference_policy_pdf) if snap["policy_included"] else None,
        "rules": str(s.reference_rules) if snap["rules_included"] else None,
        "active_obligations": (
            str(s.reference_active_obligations) if snap["active_included"] else None
        ),
    }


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
    ][:20]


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
                detail=f"{len(fields)} facts about the bank used to decide what applies",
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

    pol = s.reference_policy_pdf
    include, reason = policy_decision()
    if pol is not None and pol.is_file():
        import pymupdf

        with pymupdf.open(pol) as d:
            n_pages = d.page_count
            title = (d.metadata or {}).get("title") or pol.stem.replace("_", " ").upper()
        items.append(
            schemas.ReferenceItem(
                kind="policy",
                name=clean_text(title),
                version=_sha(pol),
                date=_mdate(pol),
                detail=f"Bank policy, {n_pages} pages",
                available=include,
                unavailable_reason=None if include else f"Not used in new checks: {reason}.",
                used_by=_used_by(jobs, "policy_sha", _sha(pol)),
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

    rules = s.reference_rules
    if rules is not None and rules.is_file():
        data = json.loads(rules.read_text(encoding="utf-8"))
        rl = data.get("rules", data if isinstance(data, list) else [])
        for r in rl:
            rules_out.append(
                schemas.RuleOut(
                    rule_id=str(r.get("rule_id")),
                    version=f"v{r.get('version')}",
                    status=str(r.get("status", "")),
                    subject=clean_text(r.get("subject") or r.get("description")),
                    last_changed=r.get("last_changed"),
                )
            )
        latest = max((r.last_changed or "" for r in rules_out), default=None)
        items.append(
            schemas.ReferenceItem(
                kind="rules",
                name="System rules",
                version=_sha(rules),
                date=latest,
                detail=f"{len(rules_out)} live rule{'' if len(rules_out) == 1 else 's'}",
                available=True,
                used_by=_used_by(jobs, "rules_sha", _sha(rules)),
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
                detail=f"{n} requirement{'' if n == 1 else 's'} used to spot conflicts",
                available=True,
                used_by=_used_by(jobs, "active_sha", _sha(act)),
            )
        )
    return schemas.ReferenceOut(items=items, rules=rules_out)
