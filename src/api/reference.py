"""Stored reference data (bank profile, policy, system rules, active requirements). Read-only."""

from __future__ import annotations

import concurrent.futures
import hashlib
import json
import os
import sqlite3
import time
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.api import schemas
from src.api.config import DEMO_DATA, get_settings
from src.api.sanitize import clean_text
from src.api.storage import write_json_atomic
from src.knowledge.policy_store import PolicyEntry, PolicyStore
from src.rules.live import LiveRules, read_live_rules

NO_POLICY = "none"  # a person chose to compare with no policy
STAGED = "upload"  # a policy that is uploaded and not stored yet

_EMBED_CACHE_TTL_S = 300.0
_EMBED_PROBE_TIMEOUT_S = 2.0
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


def _probe_cloud_embed_chain() -> bool:
    """Run one tiny embed call against the configured cloud embed chain."""
    from src.knowledge.embed import (
        CloudEmbedderChain,
        EmbeddingUnavailableError,
        load_embed_chain,
    )

    chain = load_embed_chain()
    if not chain:
        return False
    has_key = any(
        os.environ.get(f"BEDROCK_API_KEY_{k}", "").strip() for entry in chain for k in entry.keys
    )
    if not has_key:
        return False
    fast_chain = [replace(entry, timeout_s=_EMBED_PROBE_TIMEOUT_S) for entry in chain]
    try:
        CloudEmbedderChain(chain=fast_chain).encode(["ok"])
        return True
    except EmbeddingUnavailableError:
        return False
    except Exception:
        return False


def embed_service_up() -> bool:
    """Check the cloud embed chain (cached 5 min). Timeout > 2 s is treated as unknown (allow)."""
    global _embed_cache
    now = time.time()
    if _embed_cache and now - _embed_cache[0] < _EMBED_CACHE_TTL_S:
        return _embed_cache[1]
    ex = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    fut = ex.submit(_probe_cloud_embed_chain)
    try:
        ok = fut.result(timeout=_EMBED_PROBE_TIMEOUT_S)
    except concurrent.futures.TimeoutError:
        ex.shutdown(wait=False, cancel_futures=True)
        # Unknown due to slow probe (> 2 s): do not block /new and do not show "not running".
        return True
    else:
        ex.shutdown(wait=False)
    _embed_cache = (now, ok)
    return ok


def _active_policy() -> tuple[PolicyEntry | None, Path | None, str | None]:
    """(entry, pdf, reason it cannot be used). Source: Postgres or SQLite policy store."""
    from src.db.stores.factory import get_stores

    s = get_settings()
    root = s.data_dir / "policy_store"
    is_pg = get_stores().backend == "postgres"
    if not is_pg and not (root / "policies.sqlite3").is_file():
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
    if pdf.is_file() or (is_pg and store.has_pg_parse(active.sha256)):
        return active, pdf, None
    return active, None, active.error or "the active stored bank policy file is missing"


def all_active_policies() -> list[tuple[PolicyEntry, Path]]:
    """Return all active policies that can load (Postgres cache or on-disk PDF), newest first."""
    from src.db.stores.factory import get_stores

    s = get_settings()
    root = s.data_dir / "policy_store"
    is_pg = get_stores().backend == "postgres"
    if not is_pg and not (root / "policies.sqlite3").is_file():
        return []
    try:
        store = PolicyStore(root)
        entries = [e for e in store.list_policies() if e.status == "active"]
    except sqlite3.Error:
        return []
    entries.sort(key=lambda e: -e.version)
    out: list[tuple[PolicyEntry, Path]] = []
    for e in entries:
        if e.error:
            continue
        pdf = store.pdf_path(e.sha256)
        if pdf.is_file() or (is_pg and store.has_pg_parse(e.sha256)):
            out.append((e, pdf))
    return out


def live_rules() -> LiveRules:
    return read_live_rules(get_settings().data_dir / "rules.sqlite3")


def _chosen_policy(choice: str | None) -> tuple[PolicyEntry | None, Path | None, str | None]:
    """The policy a person chose for this run: a stored one by its full hash, or none at all.

    ``None`` means nobody chose, and then the active policy is used.
    """
    if choice is None:
        return _active_policy()
    if choice == NO_POLICY:
        return None, None, "this check was started without a bank policy"
    from src.db.stores.factory import get_stores

    s = get_settings()
    root = s.data_dir / "policy_store"
    is_pg = get_stores().backend == "postgres"
    try:
        entry = (
            PolicyStore(root).get(choice)
            if (is_pg or (root / "policies.sqlite3").is_file())
            else None
        )
    except sqlite3.Error:
        return None, None, "the policy store could not be read"
    if entry is None:
        return None, None, "the chosen bank policy is not stored"
    if entry.status == "withdrawn":
        return entry, None, "the chosen bank policy has been withdrawn"
    pdf = PolicyStore(root).pdf_path(entry.sha256)
    if pdf.is_file():
        return entry, pdf, None
    return entry, None, "the chosen bank policy file is missing"


def policy_decision(choice: str | None = None) -> tuple[bool, str | None]:
    """Whether this run includes the policy, and the plain reason if not."""
    s = get_settings()
    if s.policy_mode == "off":
        return False, "the bank policy is switched off in settings"
    # A staged upload is stored when the check starts, so only the service can still stop it.
    _, _, reason = _chosen_policy(choice) if choice != STAGED else (None, None, None)
    if reason is not None:
        return False, reason
    if s.policy_mode == "required":
        return True, None
    if not embed_service_up():
        return False, "the policy comparison service was not running"
    return True, None


def comparison_plan(choice: str | None = None) -> schemas.ComparisonPlan:
    """Which comparisons a check started now would make, and why each of the others would not."""
    with_policy, no_policy = policy_decision(choice)
    rules = live_rules()
    no_rules = None if rules.rules else (rules.reason or "the rule store holds no live rule")
    needs = {
        "circular_policy": [no_policy],
        "circular_rule": [no_rules],
        "policy_rule": [no_policy, no_rules],
    }
    return schemas.ComparisonPlan(
        policy_included=with_policy,
        pairs={
            pair: schemas.PlannedPair(
                will_run=not any(why), reason=" and ".join(w for w in why if w) or None
            )
            for pair, why in needs.items()
        },
    )


def snapshot_for_run(rules: LiveRules | None = None, choice: str | None = None) -> dict[str, Any]:
    """What the run will use. Stored in job.json so Reference can show which runs used what.

    Taken when a run is queued, and again when it starts: a rule may have changed in between.
    """
    s = get_settings()
    include_policy, reason = policy_decision(choice)
    entry, pol_path, _ = _chosen_policy(choice)
    active_list = all_active_policies() if include_policy else []
    if include_policy and entry is not None and pol_path is not None:
        if all(e.sha256 != entry.sha256 for e, _ in active_list):
            active_list.insert(0, (entry, pol_path))
    policy_pdfs = [str(p) for _, p in active_list] if include_policy else []
    policy_shas = [e.short_sha for e, _ in active_list] if include_policy else []
    policy_sha256s = [e.sha256 for e, _ in active_list] if include_policy else []
    policy_names = [e.name for e, _ in active_list] if include_policy else []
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
        "policy_name": entry.name if include_policy and entry is not None else None,
        "policy_pdf": str(pol_path) if include_policy and pol_path is not None else None,
        "policy_shas": policy_shas,
        "policy_sha256s": policy_sha256s,
        "policy_names": policy_names,
        "policy_pdfs": policy_pdfs,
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
        "policy_pdfs": (
            snap.get("policy_pdfs") or ([snap["policy_pdf"]] if snap["policy_pdf"] else [])
        ),
        "policy_sha256s": snap.get("policy_sha256s") or [],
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
    snap = snapshot_for_run(rules, job.get("policy_choice"))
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

    entry, pol, active_reason = _active_policy()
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
                unavailable_reason=f"Not used: {active_reason or reason}.",
            )
        )

    # Surface any active policy that genuinely cannot load (missing parse + PDF, or parse error).
    from src.db.stores.factory import get_stores

    p_root = s.data_dir / "policy_store"
    is_pg = get_stores().backend == "postgres"
    if is_pg or (p_root / "policies.sqlite3").is_file():
        try:
            pstore = PolicyStore(p_root)
            for pe in pstore.list_policies():
                if pe.status != "active":
                    continue
                if entry is not None and pe.sha256 == entry.sha256 and pol is not None:
                    continue
                can_load = not pe.error and (
                    pstore.pdf_path(pe.sha256).is_file()
                    or (is_pg and pstore.has_pg_parse(pe.sha256))
                )
                if not can_load:
                    why = pe.error or "neither cached policy clauses nor PDF bytes are available"
                    items.append(
                        schemas.ReferenceItem(
                            kind="policy",
                            name=clean_text(pe.name),
                            version=f"v{pe.version} · {pe.short_sha}",
                            date=datetime.fromisoformat(pe.uploaded_at).strftime("%d %b %Y"),
                            detail="Bank policy (cannot load)",
                            available=False,
                            unavailable_reason=f"Cannot load: {why}",
                            used_by=_used_by(jobs, "policy_sha", pe.short_sha),
                        )
                    )
        except sqlite3.Error:
            pass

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
