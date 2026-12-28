"""Precompute A1 NormalisedForms (+ negative cache) into policy_cache once per policy.

Usage:
    python -m scripts.precompute_policy_forms                # all active policies, resumable
    python -m scripts.precompute_policy_forms --sha <sha>    # single policy (used by upload)
    python -m scripts.precompute_policy_forms --workers 4    # parallel policies (resumable)
"""

from __future__ import annotations

import argparse
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

from src.agents.a1_extractor import A1Extractor  # noqa: E402
from src.agents.base import load_model_configs  # noqa: E402
from src.agents.client import LLMClient  # noqa: E402
from src.api.config import get_settings  # noqa: E402
from src.contracts.clause import ClauseRegistry  # noqa: E402
from src.knowledge.loader import empty_clause_key, extract_policy_forms, prompt_version  # noqa: E402
from src.knowledge.policy_store import PolicyStore  # noqa: E402


def _make_extractor() -> A1Extractor:
    configs = load_model_configs()
    cfg = configs["a1"]
    return A1Extractor(LLMClient(slot="a1", config=cfg, use_cache=False))


def precompute_one_policy(
    pstore: PolicyStore,
    sha256: str,
    extractor: A1Extractor | None = None,
    *,
    batch_size: int = 4,
    checkpoint_every: int = 8,
    log_prefix: str = "",
) -> dict[str, Any]:
    """Fill policy_cache forms + negative cache for one policy. Resumable per chunk."""
    entry = pstore.get(sha256)
    if entry is None:
        raise KeyError(f"Policy {sha256} not found")
    _, pol_reg = pstore.load_parse(entry.sha256)
    ext = extractor or _make_extractor()
    pver = prompt_version(ext)

    cached_forms = pstore.load_cached_forms(entry.sha256)
    cached_empty = pstore.load_cached_empty_keys(entry.sha256)

    missing = [
        c
        for c in pol_reg.clauses
        if c.clause_id not in cached_forms and empty_clause_key(c.text, pver) not in cached_empty
    ]
    if not missing:
        return {
            "sha256": entry.sha256,
            "name": entry.name,
            "clauses": len(pol_reg.clauses),
            "cached_before": len(cached_forms),
            "empty_before": len(cached_empty),
            "processed": 0,
            "new_forms": 0,
            "new_empty": 0,
            "failed": [],
            "elapsed_s": 0.0,
        }

    t0 = time.perf_counter()
    new_forms_total = 0
    new_empty_total = 0
    all_failed: list[dict[str, Any]] = []
    step = max(1, checkpoint_every)

    for i in range(0, len(missing), step):
        chunk = missing[i : i + step]
        chunk_reg = ClauseRegistry(
            document_id=pol_reg.document_id,
            clauses=chunk,
            full_text="\n".join(c.text for c in chunk),
        )
        chunk_failed: list[dict[str, Any]] = []
        chunk_forms, _ = extract_policy_forms(
            chunk_reg,
            ext,
            trace_id=f"polform-{entry.short_sha}",
            batch_size=batch_size,
            failed_out=chunk_failed,
        )
        failed_ids = {f["clause_id"] for f in chunk_failed}
        chunk_empty = {
            empty_clause_key(c.text, pver)
            for c in chunk
            if c.clause_id not in chunk_forms and c.clause_id not in failed_ids
        }
        cached_forms.update(chunk_forms)
        cached_empty |= chunk_empty
        pstore.save_cached_forms(entry.sha256, cached_forms, empty_keys=cached_empty)
        new_forms_total += len(chunk_forms)
        new_empty_total += len(chunk_empty)
        all_failed.extend(chunk_failed)
        if log_prefix:
            print(
                f"{log_prefix} {entry.short_sha}: {min(i + step, len(missing))}/{len(missing)} "
                f"clauses (+{len(chunk_forms)} forms, +{len(chunk_empty)} empty, "
                f"{len(chunk_failed)} failed)",
                flush=True,
            )

    return {
        "sha256": entry.sha256,
        "name": entry.name,
        "clauses": len(pol_reg.clauses),
        "processed": len(missing),
        "new_forms": new_forms_total,
        "new_empty": new_empty_total,
        "forms_total": len(cached_forms),
        "empty_total": len(cached_empty),
        "failed": all_failed,
        "elapsed_s": round(time.perf_counter() - t0, 1),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sha", help="Precompute a single policy by sha256 or short_sha")
    ap.add_argument("--batch-size", type=int, default=4)
    ap.add_argument("--checkpoint-every", type=int, default=8)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0, help="Optional max active policies (0=all)")
    args = ap.parse_args()

    pstore = PolicyStore(get_settings().data_dir / "policy_store")
    if args.sha:
        targets = [pstore.get(args.sha)]
        if targets[0] is None:
            print(f"STOP: policy not found: {args.sha}")
            return 1
    else:
        targets = [e for e in pstore.list_policies() if e.status == "active" and not e.error]
        targets.sort(key=lambda e: e.version)
        if args.limit > 0:
            targets = targets[: args.limit]

    print(f"PRECOMPUTE targets={len(targets)} workers={args.workers}", flush=True)
    tl = threading.local()

    def _worker(entry: Any) -> dict[str, Any]:
        ext = getattr(tl, "ext", None)
        if ext is None:
            ext = _make_extractor()
            tl.ext = ext
        return precompute_one_policy(
            pstore,
            entry.sha256,
            ext,
            batch_size=args.batch_size,
            checkpoint_every=args.checkpoint_every,
            log_prefix="[precompute]",
        )

    total_new_forms = 0
    total_new_empty = 0
    total_failed = 0
    errors = 0
    t_all = time.perf_counter()
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
        futs = {ex.submit(_worker, e): e for e in targets}
        for idx, fut in enumerate(as_completed(futs), start=1):
            e = futs[fut]
            try:
                res = fut.result()
                total_new_forms += res["new_forms"]
                total_new_empty += res["new_empty"]
                total_failed += len(res["failed"])
                print(
                    f"[{idx}/{len(targets)}] {e.short_sha} {res['name'][:48]!r}: "
                    f"proc={res['processed']}/{res['clauses']} "
                    f"+forms={res['new_forms']} +empty={res['new_empty']} "
                    f"failed={len(res['failed'])} ({res['elapsed_s']}s)",
                    flush=True,
                )
            except Exception as exc:
                errors += 1
                print(f"[{idx}/{len(targets)}] ERROR {e.short_sha}: {type(exc).__name__}: {exc}")

    elapsed = time.perf_counter() - t_all
    print(
        f"DONE targets={len(targets)} new_forms={total_new_forms} new_empty={total_new_empty} "
        f"failed_clauses={total_failed} policy_errors={errors} elapsed_s={elapsed:.1f}",
        flush=True,
    )
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
