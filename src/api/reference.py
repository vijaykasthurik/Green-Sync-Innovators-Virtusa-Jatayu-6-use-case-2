"""Stored reference data (bank profile, policy, system rules, active requirements). Read-only."""

from __future__ import annotations

import concurrent.futures
import hashlib
import json
import os
import time
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.api import schemas
from src.api.config import get_settings
from src.api.sanitize import clean_text

_EMBED_CACHE_TTL_S = 300.0
_EMBED_PROBE_TIMEOUT_S = 2.0
_embed_cache: tuple[float, bool] | None = None


def _sha(path: Path | None) -> str | None:
    if path is None or not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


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
        os.environ.get(f"BEDROCK_API_KEY_{k}", "").strip()
        for entry in chain
        for k in entry.keys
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


def _effective_policy_path() -> tuple[Path | None, str | None]:
    """Return (policy_pdf_path, unavailable_reason).

    Once any policy has been stored in PolicyStore, never fall back silently to the
    test fixture — if all stored policies are withdrawn, return (None, reason).
    """
    from src.db.stores.factory import get_stores
    from src.knowledge.policy_store import PolicyStore

    s = get_settings()
    pstore_dir = s.data_dir / "policy_store"
    is_pg = get_stores().backend == "postgres"
    if is_pg or (pstore_dir / "policies.sqlite3").is_file():
        pstore = PolicyStore(pstore_dir)
        if pstore.has_any():
            active = pstore.get_active()
            if active is None:
                return None, "no active bank policy is stored (all policies withdrawn)"
            pdf = pstore.pdf_path(active.sha256)
            if pdf.is_file():
                return pdf, None
            # When local policy_store was wiped on Postgres, allow reference_policy_pdf
            # ONLY if its SHA-256 matches the active policy recorded in Postgres.
            if (
                is_pg
                and s.reference_policy_pdf is not None
                and s.reference_policy_pdf.is_file()
            ):
                ref_sha = hashlib.sha256(s.reference_policy_pdf.read_bytes()).hexdigest()
                if ref_sha == active.sha256:
                    return s.reference_policy_pdf, None
            return None, "the active stored bank policy file is missing"
    return s.reference_policy_pdf, None


def policy_decision() -> tuple[bool, str | None]:
    """Whether this run includes the policy, and the plain reason if not."""
    s = get_settings()
    if s.policy_mode == "off":
        return False, "the bank policy is switched off in settings"
    pol, store_reason = _effective_policy_path()
    if store_reason is not None:
        return False, store_reason
    if pol is None:
        return False, "not compared, no policy"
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
    pol_path, _ = _effective_policy_path()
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
        "policy_sha": _sha(pol_path) if include_policy else None,
        "policy_pdf": str(pol_path) if include_policy and pol_path is not None else None,
        "rules_included": rules_ok,
        "rules_sha": _sha(s.reference_rules) if rules_ok else None,
        "active_included": act_ok,
        "active_sha": _sha(s.reference_active_obligations) if act_ok else None,
    }


def worker_config(snap: dict[str, Any]) -> dict[str, Any]:
    s = get_settings()
    from src.api.config import REPO_ROOT

    pol_path = snap.get("policy_pdf") or (
        str(s.reference_policy_pdf) if s.reference_policy_pdf is not None else None
    )
    return {
        "repo_root": str(REPO_ROOT),
        "llm_cache_dir": str(s.llm_cache_dir),
        "ocr_cache_dir": str(s.ocr_cache_dir),
        "ingestion_db": str(s.ingestion_db),
        "profile": str(s.reference_profile),
        "policy_pdf": pol_path if snap["policy_included"] else None,
        "policy_store_dir": str(s.data_dir / "policy_store"),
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
