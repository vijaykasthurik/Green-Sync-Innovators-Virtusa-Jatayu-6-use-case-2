"""Integrated end-to-end entry point: Track A (Layers 1-2) -> Track B (Layers 3-6 + C6).

Usage:
    python -m scripts.run_pipeline <pdf_path> --profile <profile.json>
"""

# ruff: noqa: E402  (.env is loaded before the imports that read it)
from __future__ import annotations

import argparse
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

from config.settings import settings
from scripts.track_b_e2e import _StrictTrackingClient
from src.agents.a1_extractor import A1Extractor, QuarantinedObligation
from src.agents.a2_verifier import A2BlindVerifier
from src.agents.a3_advocate import A3Advocate
from src.agents.a4_challenger import A4Challenger
from src.agents.a5_adjudicator import A5Adjudicator
from src.agents.a6_gap_analyst import A6GapAnalyst
from src.agents.base import load_model_configs
from src.agents.client import (
    FamilyGuard,
    build_independence_summary,
    build_maker_checker_deltas,
    summarize_key_telemetry,
)
from src.audit.alias import alias_names
from src.audit.c6 import AuditEvent, AuditLog
from src.checks.c5_diff import NormalisedForm, RuleRecord, load_rule_repository
from src.contracts.clause import Clause, ClauseRegistry
from src.contracts.enums import DocType
from src.docintel.api import process_document, run_layer2_pipeline, track_a_audit_context
from src.knowledge.embed import CloudEmbedderChain, load_embed_chain
from src.knowledge.index import HybridIndex
from src.knowledge.loader import (
    empty_clause_key,
    extract_policy_forms,
    load_active_obligations,
    load_policy,
    prompt_version,
)
from src.knowledge.policy_store import PolicyStore, sha256_file
from src.knowledge.profile import BankProfile
from src.orchestrator.escalation import Escalation, EvidenceBundle, compute_sla_status
from src.orchestrator.machine import C3_RETRY_CEILING
from src.orchestrator.pipeline import TrackBOrchestrator
from src.report.store import RunStore, resolve_execution_mode, resolve_model_ids


def _load_embedder_from_config(config_path: Path | None = None) -> CloudEmbedderChain:
    """Instantiate the cloud embedding chain from [embed] in config/models.toml."""
    return CloudEmbedderChain(load_embed_chain(config_path))


def _fragment_trace_payload(
    clause: Clause | None,
    quote: str,
) -> list[dict[str, Any]]:
    """Return traceable page/bbox/source/confidence fragments backing a grounded quote."""
    if clause is None:
        return []
    norm_q = " ".join(quote.split()).lower()
    matched = [
        frag
        for frag in clause.fragments
        if norm_q
        and (
            " ".join(frag.text.split()).lower() in norm_q
            or norm_q in " ".join(frag.text.split()).lower()
        )
    ]
    selected = matched or list(clause.fragments[:2])
    return [
        {
            "page": f.page,
            "bbox": list(f.bbox),
            "source": f.source.value,
            "confidence": f.confidence,
            "ocr_engine": f.ocr_engine,
            "groundable": f.groundable,
            "warnings": list(f.warnings),
            "text_preview": f.text[:120],
        }
        for f in selected
    ]


def _serialize_models(
    records: list[dict[str, Any]],
    configs: dict[str, Any],
    *,
    family_guard: FamilyGuard | None = None,
) -> dict[str, Any]:
    return build_independence_summary(records, configs, family_guard=family_guard)


class _MultiPolicyIndex:
    """Search across multiple cached per-policy HybridIndex instances without re-embedding."""

    def __init__(self, indexes: list[HybridIndex]) -> None:
        self._indexes = indexes

    @property
    def embedding_backend(self) -> str:
        return self._indexes[0].embedding_backend if self._indexes else ""

    @property
    def last_search_backend(self) -> str | None:
        backends = [
            getattr(idx, "last_search_backend", None)
            for idx in self._indexes
            if getattr(idx, "last_search_backend", None)
        ]
        return ",".join(dict.fromkeys(backends)) if backends else None

    def prefetch_queries(self, queries: list[str]) -> None:
        for idx in self._indexes:
            idx.prefetch_queries(queries)

    def search(self, query: str, k: int = 5, kind: DocType | None = None) -> list[Any]:
        hits: list[Any] = []
        seen: set[str] = set()
        for idx in self._indexes:
            for h in idx.search(query, k=k, kind=kind):
                if h.clause_id not in seen:
                    seen.add(h.clause_id)
                    hits.append(h)
        hits.sort(key=lambda h: float(getattr(h, "score", 0.0)), reverse=True)
        return hits[:k]

    def close(self) -> None:
        for idx in self._indexes:
            idx.close()


def run_end_to_end(
    pdf_path: str | Path,
    profile_path: str | Path,
    *,
    doc_type: DocType = DocType.CIRCULAR,
    policy_pdf_path: str | Path | None = None,
    policy_pdf_paths: list[str | Path] | None = None,
    policy_sha256s: list[str] | None = None,
    policy_store_dir: str | Path | None = None,
    rules_path: str | Path | None = None,
    active_obligations_path: str | Path | None = None,
    out_path: str | Path | None = None,
    offline: bool = False,
    retry_ceiling: int | None = None,
    seed: int | None = None,
    use_cache: bool | None = None,
) -> dict[str, Any]:
    """Run Layer 1/2 Track A ingestion + Layer 3-6 Track B analysis on a real PDF."""
    pdf = Path(pdf_path)
    if not pdf.is_file():
        raise FileNotFoundError(f"PDF not found: {pdf}")
    prof_file = Path(profile_path)
    if not prof_file.is_file():
        raise FileNotFoundError(f"BankProfile JSON not found: {prof_file}")

    profile = BankProfile.model_validate_json(prof_file.read_text(encoding="utf-8"))
    trace_id = f"run-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}"
    storage_root = Path(os.environ.get("STORAGE_DIR") or settings.storage_dir)
    audit_db = storage_root / "audit" / f"{trace_id}.db"
    audit = AuditLog(db_path=audit_db)
    store = RunStore(runs_dir=storage_root / "runs")

    with track_a_audit_context(audit, trace_id):
        layer2 = run_layer2_pipeline(str(pdf), doc_type)
    record, registry = layer2.record, layer2.registry
    _ = process_document  # Contract surface kept imported.

    configs = load_model_configs()
    llm_records: list[dict[str, Any]] = []
    cache_dir = settings.llm_cache_dir
    family_guard = FamilyGuard()

    effective_use_cache = settings.llm_cache if use_cache is None else use_cache

    def _client(slot: str) -> _StrictTrackingClient:
        cfg = configs[slot]
        paired_cfg = configs.get(cfg.paired_with or "")
        return _StrictTrackingClient(
            slot=slot,
            config=cfg,
            cache_dir=cache_dir,
            use_cache=effective_use_cache,
            forbid_network=offline,
            records=llm_records,
            family_guard=family_guard,
            paired_config=paired_cfg,
            seed=seed,
        )

    a1 = A1Extractor(_client("a1"))
    a2 = A2BlindVerifier(_client("a2"))
    a3 = A3Advocate(_client("a3"), audit_log=audit)
    a4 = A4Challenger(_client("a4"), audit_log=audit)
    a5 = A5Adjudicator(_client("a5"), audit_log=audit)
    a6 = A6GapAnalyst(_client("mid"), audit_log=audit)

    policy_index: HybridIndex | None = None
    policy_forms: dict[str, NormalisedForm] = {}
    policy_record_dict: dict[str, Any] | None = None
    policy_quarantined: list[QuarantinedObligation] = []
    policy_sha256: str | None = None
    policy_cache_hit = False
    policy_clause_count: int | None = None
    policy_model_calls = 0
    policy_elapsed_ms: float | None = None
    _pol_candidates: list[tuple[str | None, Path | None]] = []
    _seen_pol_shas: set[str] = set()
    for _raw_sha in policy_sha256s or []:
        _s = str(_raw_sha).strip()
        if _s and _s not in _seen_pol_shas:
            _seen_pol_shas.add(_s)
            _pol_candidates.append((_s, None))
    for _raw_p in (
        policy_pdf_paths
        if policy_pdf_paths
        else ([policy_pdf_path] if policy_pdf_path is not None else [])
    ):
        if _raw_p is None:
            continue
        _p = Path(_raw_p)
        if not _p.is_file():
            continue
        _sha = sha256_file(_p)
        if _sha not in _seen_pol_shas:
            _seen_pol_shas.add(_sha)
            _pol_candidates.append((_sha, _p))

    if _pol_candidates:
        import time as _time

        t_pol0 = _time.perf_counter()
        pstore_root = (
            Path(policy_store_dir)
            if policy_store_dir is not None
            else (settings.storage_dir / "policy_store")
        )
        pstore = PolicyStore(pstore_root)
        embedder = _load_embedder_from_config()

        from src.db.stores.factory import get_stores as _get_stores

        _stores = _get_stores()
        _pg_parses: dict[str, tuple[Any, ClauseRegistry]] = {}
        _pg_alias_by_cid: dict[str, set[str]] = {}
        _pg_forms_raw: dict[str, dict[str, Any]] = {}
        if _stores.backend == "postgres" and _stores.policies is not None:
            from src.contracts.document import DocumentRecord as _DocRec

            _all_shas = [ps for ps, _ in _pol_candidates if ps]
            _raw_parses = _stores.policies.load_all_parses(_all_shas)
            _all_cids: list[str] = []
            for _s, (_rec_d, _reg_d) in _raw_parses.items():
                _parsed_rec = _DocRec.model_validate(_rec_d)
                _parsed_reg = ClauseRegistry.model_validate(_reg_d)
                _pg_parses[_s] = (_parsed_rec, _parsed_reg)
                _all_cids.extend(c.clause_id for c in _parsed_reg.clauses)
            _pg_alias_by_cid = _stores.embeddings.aliases_by_source("policy", _all_cids)
            _pg_forms_raw = _stores.policies.load_all_forms(_all_shas)

        def _load_one_policy(
            pol_sha: str | None, pol_file: Path | None
        ) -> tuple[str, Any, ClauseRegistry, HybridIndex, bool]:
            sha = pol_sha or (sha256_file(pol_file) if pol_file is not None else "")
            if pol_file is not None and sha not in _pg_parses and pstore.get(sha) is None:
                pstore.register_local_file(
                    pol_file, uploaded_by="pipeline", make_active=(pstore.get_active() is None)
                )
            _used_pgvector = False
            cache_hit = False
            p_rec: Any = None
            p_reg: ClauseRegistry | None = None
            p_idx: HybridIndex | None = None
            if _stores.backend == "postgres" and (sha in _pg_parses or pstore.has_pg_parse(sha)):
                if sha in _pg_parses:
                    p_rec, p_reg = _pg_parses[sha]
                    cids = [c.clause_id for c in p_reg.clauses]
                    alias_counts: dict[str, int] = {}
                    for _cid in cids:
                        for _al in _pg_alias_by_cid.get(_cid, ()):
                            alias_counts[_al] = alias_counts.get(_al, 0) + 1
                else:
                    p_rec, p_reg = pstore.load_parse(sha)
                    cids = [c.clause_id for c in p_reg.clauses]
                    alias_counts = _stores.embeddings.model_aliases_for_sources("policy", cids)
                matched_entry = None
                for _entry in getattr(embedder, "chain", []):
                    if alias_counts.get(_entry.alias, 0) >= len(cids) and cids:
                        matched_entry = _entry
                        break
                if matched_entry is not None:
                    embedder.active_alias = matched_entry.alias
                    embedder.active_dim = matched_entry.dim
                    actual_backend = f"cloud:{matched_entry.alias}:dim={matched_entry.dim}"
                    p_idx = HybridIndex(db_path=":memory:", embedder=embedder)
                    p_idx.hydrate_from_registry(
                        p_reg, DocType.POLICY, embedding_backend=actual_backend
                    )
                    cache_hit = True
                    _used_pgvector = True

            idx_path = pstore.index_path(sha, embedding_backend=embedder.backend_id)
            if not _used_pgvector and not idx_path.is_file():
                for _entry in getattr(embedder, "chain", []):
                    _cand_backend = f"cloud:{_entry.alias}:dim={_entry.dim}"
                    _cand_path = pstore.index_path(sha, embedding_backend=_cand_backend)
                    if _cand_path.is_file():
                        embedder.active_alias = _entry.alias
                        embedder.active_dim = _entry.dim
                        idx_path = _cand_path
                        break
            legacy_idx_path = pstore.index_path(sha)
            if not _used_pgvector and not idx_path.is_file() and legacy_idx_path.is_file():
                try:
                    _probe = HybridIndex(db_path=legacy_idx_path, embedder=embedder)
                    _probe.close()
                    idx_path = legacy_idx_path
                except ValueError:
                    pass

            if _used_pgvector:
                pass
            elif (
                pstore.record_path(sha).is_file()
                and pstore.clauses_path(sha).is_file()
                and idx_path.is_file()
            ):
                p_rec, p_reg = pstore.load_parse(sha)
                try:
                    p_idx = HybridIndex(db_path=idx_path, embedder=embedder)
                    cache_hit = True
                except ValueError:
                    p_idx = HybridIndex(db_path=idx_path, embedder=embedder, rebuild=True)
                    p_idx.add(p_reg, DocType.POLICY)
                    cache_hit = False
            elif pstore.record_path(sha).is_file() and pstore.clauses_path(sha).is_file():
                p_rec, p_reg = pstore.load_parse(sha)
                p_idx = HybridIndex(db_path=idx_path, embedder=embedder, rebuild=True)
                p_idx.add(p_reg, DocType.POLICY)
                actual_path = pstore.index_path(sha, embedding_backend=p_idx.embedding_backend)
                if actual_path != idx_path:
                    import shutil as _shutil

                    p_idx.close()
                    _shutil.copy2(idx_path, actual_path)
                    idx_path.unlink(missing_ok=True)
                    p_idx = HybridIndex(db_path=actual_path, embedder=embedder)
                cache_hit = False
            elif pol_file is not None and pol_file.is_file():
                p_rec, p_reg = load_policy(str(pol_file), audit_log=audit, trace_id=trace_id)
                p_idx = HybridIndex(db_path=idx_path, embedder=embedder, rebuild=True)
                p_idx.add(p_reg, DocType.POLICY)
                pstore.save_parse(
                    sha,
                    p_rec,
                    p_reg,
                    embedding_backend=p_idx.embedding_backend,
                )
                cache_hit = False
            else:
                raise FileNotFoundError(
                    f"Policy {sha[:12]} has neither cached clauses nor an on-disk PDF."
                )
            assert p_reg is not None and p_idx is not None
            return sha, p_rec, p_reg, p_idx, cache_hit

        _loaded_policies = [_load_one_policy(_ps, _pf) for _ps, _pf in _pol_candidates]
        policy_sha256 = _loaded_policies[0][0]
        pol_rec = _loaded_policies[0][1]
        policy_cache_hit = all(item[4] for item in _loaded_policies)

        _clause_owner: dict[str, str] = {}
        _all_pol_clauses: list[Clause] = []
        for _sha, _, _preg, _, _ in _loaded_policies:
            for _c in _preg.clauses:
                _all_pol_clauses.append(_c)
                _clause_owner[_c.clause_id] = _sha
        if len(_loaded_policies) == 1:
            pol_reg = _loaded_policies[0][2]
            policy_index = _loaded_policies[0][3]
        else:
            pol_reg = ClauseRegistry(
                document_id="ACTIVE-POLICIES",
                clauses=_all_pol_clauses,
                full_text="\n\n".join(_preg.full_text for _, _, _preg, _, _ in _loaded_policies),
            )
            policy_index = _MultiPolicyIndex([item[3] for item in _loaded_policies])  # type: ignore[assignment]

        policy_record_dict = pol_rec.model_dump(mode="json")
        policy_clause_count = len(pol_reg.clauses)

        # Select candidate policy clauses relevant to the circular from every active policy.
        target_clauses: list[Clause] = []
        seen_cids: set[str] = set()
        _query_texts = [c.text[:800] for c in registry.clauses]
        for _, _, _preg, _pidx, _ in _loaded_policies:
            if len(_preg.clauses) <= 16:
                for _c in _preg.clauses:
                    if _c.clause_id not in seen_cids:
                        seen_cids.add(_c.clause_id)
                        target_clauses.append(_c)
            else:
                _pidx.prefetch_queries(_query_texts)
                for _qt in _query_texts:
                    hits = _pidx.search(_qt, k=4, kind=DocType.POLICY)
                    for h in hits:
                        if h.clause_id not in seen_cids:
                            c_obj = _preg.get(h.clause_id)
                            if c_obj is not None:
                                seen_cids.add(h.clause_id)
                                target_clauses.append(c_obj)
        if not target_clauses:
            target_clauses = list(pol_reg.clauses)

        # Reuse cached A1 policy forms keyed by content hash + clause_id per policy.
        _prompt_ver = prompt_version(a1)

        def _empty_clause_key(c: Clause) -> str:
            return empty_clause_key(c.text, _prompt_ver)

        _cached_by_sha: dict[str, dict[str, NormalisedForm]] = {}
        _empty_by_sha: dict[str, set[str]] = {}
        for _sha, _, _, _, _ in _loaded_policies:
            if _stores.backend == "postgres" and _sha in _pg_forms_raw:
                _raw_f = _pg_forms_raw[_sha]
                _cached_by_sha[_sha] = {
                    cid: NormalisedForm.model_validate(data)
                    for cid, data in _raw_f.items()
                    if not cid.startswith("__") and data is not None
                }
                _ek_raw = _raw_f.get("__empty_clause_keys__")
                _empty_by_sha[_sha] = (
                    {str(v) for v in _ek_raw} if isinstance(_ek_raw, list) else set()
                )
            else:
                _cached_by_sha[_sha] = pstore.load_cached_forms(_sha)
                _empty_by_sha[_sha] = pstore.load_cached_empty_keys(_sha)
        cached_forms: dict[str, NormalisedForm] = {}
        cached_empty_keys: set[str] = set()
        for _cf in _cached_by_sha.values():
            cached_forms.update(_cf)
        for _ek in _empty_by_sha.values():
            cached_empty_keys.update(_ek)

        policy_forms = {
            c.clause_id: cached_forms[c.clause_id]
            for c in target_clauses
            if c.clause_id in cached_forms
        }
        missing_clauses = [
            c
            for c in target_clauses
            if c.clause_id not in cached_forms and _empty_clause_key(c) not in cached_empty_keys
        ]
        llm_before = len(llm_records)
        if missing_clauses:
            missing_reg = ClauseRegistry(
                document_id=pol_reg.document_id,
                clauses=missing_clauses,
                full_text="\n".join(c.text for c in missing_clauses),
            )
            _failed_pol: list[dict[str, Any]] = []
            new_forms, _ = extract_policy_forms(
                missing_reg,
                a1,
                audit_log=audit,
                trace_id=trace_id,
                quarantined_out=policy_quarantined,
                failed_out=_failed_pol,
            )
            _failed_ids = {f["clause_id"] for f in _failed_pol}
            policy_forms.update(new_forms)
            for _sha, _, _, _, _ in _loaded_policies:
                _pol_new_forms = {
                    cid: form for cid, form in new_forms.items() if _clause_owner.get(cid) == _sha
                }
                _pol_new_empty = {
                    _empty_clause_key(c)
                    for c in missing_clauses
                    if _clause_owner.get(c.clause_id) == _sha
                    and c.clause_id not in new_forms
                    and c.clause_id not in _failed_ids
                }
                if _pol_new_forms or _pol_new_empty:
                    pstore.save_cached_forms(
                        _sha,
                        {**_cached_by_sha[_sha], **_pol_new_forms},
                        empty_keys=_empty_by_sha[_sha] | _pol_new_empty,
                    )
        policy_model_calls = len(llm_records) - llm_before
        policy_elapsed_ms = round((_time.perf_counter() - t_pol0) * 1000, 2)

        audit.append(
            AuditEvent(
                trace_id=trace_id,
                span_id="policy_cache",
                actor="PolicyStore",
                action="policy_cache_hit" if policy_cache_hit else "policy_cache_stored",
                outcome="reused" if policy_cache_hit else "stored",
                payload={
                    "policy_sha256": policy_sha256,
                    "policy_count": len(_loaded_policies),
                    "policy_sha256s": [_sha for _sha, _, _, _, _ in _loaded_policies],
                    "clause_count": policy_clause_count,
                    "cached_forms_reused": sum(
                        1 for c in target_clauses if c.clause_id in cached_forms
                    ),
                    "missing_clauses_extracted": len(missing_clauses),
                    "policy_model_calls": policy_model_calls,
                    "policy_elapsed_ms": policy_elapsed_ms,
                    "policy_search_backend": getattr(policy_index, "last_search_backend", None),
                },
            )
        )

    rule_forms: dict[str, NormalisedForm] = {}
    rule_records: dict[str, RuleRecord] = {}
    if rules_path is not None:
        rule_forms, rule_records = load_rule_repository(Path(rules_path))
    rules_used = [
        {"rule_id": rule_id, "version": version}
        for rule_id, version in sorted({(r.rule_id, r.version) for r in rule_records.values()})
    ]
    audit.append(
        AuditEvent(
            trace_id=trace_id,
            span_id="live_rules",
            actor="RuleStore",
            action="live_rules_read",
            outcome="read" if rules_used else "none",
            payload={"rules": rules_used},
        )
    )

    active_obs = (
        load_active_obligations(Path(active_obligations_path))
        if active_obligations_path is not None
        else []
    )

    eff_retry_ceiling = C3_RETRY_CEILING if retry_ceiling is None else max(0, retry_ceiling)
    orch = TrackBOrchestrator(
        a1=a1,
        a2=a2,
        a3=a3,
        a4=a4,
        a5=a5,
        a6=a6,
        audit_log=audit,
        run_store=store,
        retry_ceiling=eff_retry_ceiling,
    )
    initial_mode = resolve_execution_mode(llm_records, configs, offline=offline)
    res = orch.run(
        registry,
        record=record,
        profile=profile,
        policy_index=policy_index,
        policy_forms=policy_forms,
        rule_forms=rule_forms,
        rule_records=rule_records,
        active_obligations=active_obs,
        mode=initial_mode,
        model_ids=resolve_model_ids(llm_records, configs),
        llm_records=llm_records,
        pdf_path=pdf,
        trace_id=trace_id,
    )

    if policy_index is not None:
        policy_index.close()
    audit_verified = audit.verify_chain()
    audit_events = audit.list_events(trace_id)
    audit.close()

    all_escalations = list(res.escalations)
    for pq in policy_quarantined:
        pq_verb = f"rejected verb {pq.raw_action!r}" if pq.raw_action is not None else pq.error
        all_escalations.append(
            Escalation(
                span_id=f"policy-{pq.clause_id}",
                trace_id=trace_id,
                kind="schema",
                question=(
                    f"Quarantined POLICY obligation in clause {pq.clause_id}: {pq_verb}; "
                    "verify and map manually."
                ),
                evidence=EvidenceBundle(
                    quote=pq.quote,
                    clause_id=pq.clause_id,
                    a1_answer=[pq.raw_item],
                    check_failed="schema_action_enum",
                    reason=f"Policy extraction quarantined invalid item: {pq_verb}",
                ),
                blocking=["gate_1"],
            )
        )

    serialized_findings: list[dict[str, Any]] = []
    for f in res.findings:
        clause = registry.get(f.obligation.clause_id)
        sla_tier = compute_sla_status(f.obligation.effective_date)
        serialized_findings.append(
            {
                "finding_id": f.finding_id,
                "obligation_id": f.obligation.obligation_id,
                "clause_id": f.obligation.clause_id,
                "char_start": clause.char_start if clause else None,
                "char_end": clause.char_end if clause else None,
                "quote": f.obligation.quote,
                "action": f.obligation.action,
                "subject": f.obligation.subject,
                "threshold": f.obligation.threshold.model_dump(mode="json")
                if f.obligation.threshold
                else None,
                "effective_date": f.obligation.effective_date.isoformat()
                if f.obligation.effective_date
                else None,
                "sla_tier": sla_tier if f.obligation.effective_date else None,
                "page": f.page,
                "bbox": list(f.bbox) if f.bbox else None,
                "fragments": _fragment_trace_payload(clause, f.obligation.quote),
                "source_kind": f.source_kind,
                "min_confidence": f.min_confidence,
                "verified_by": f.verified_by,
                "requires_review": f.requires_review,
                "can_auto_pass": f.can_auto_pass,
                "decision_1": f.decision_1,
                "decision_2": f.decision_2,
                "risk_score": f.risk_score,
                "is_drift": f.is_drift,
                "applicability": f.applicability.model_dump(mode="json")
                if f.applicability
                else None,
                "a5_ruling": f.a5_ruling,
                "a5_confidence": f.a5_confidence,
                "debate": f.debate.model_dump(mode="json") if f.debate else None,
                "l3_dispute_detail": f.l3_dispute_detail,
                "conflicts": f.conflicts,
                "regulatory_conflicts": f.regulatory_conflicts,
                "l3_disagreements": f.l3_disagreements,
                "gate_blocks": f.gate_blocks,
                "rule_resolution": f.rule_resolution.model_dump(mode="json")
                if f.rule_resolution
                else None,
                "diff": f.diff.model_dump(mode="json"),
                "change_intents": [ci.model_dump(mode="json") for ci in f.change_intents],
            }
        )

    models_summary = _serialize_models(llm_records, configs, family_guard=family_guard)
    per_key_tel, http_429_by_key, total_429 = summarize_key_telemetry(llm_records)
    a1_a2_same = bool(models_summary.get("a1_a2_same_family"))
    a3_a4_same = bool(models_summary.get("a3_a4_same_family"))
    mc_deltas = build_maker_checker_deltas(
        verified_count=len(res.verified_obligations),
        disputed_count=res.disputed_count,
        a1_a2_same_family=a1_a2_same,
    )
    resolved_mode = resolve_execution_mode(llm_records, configs, offline=offline)
    resolved_models = resolve_model_ids(llm_records, configs)

    from src.agents.client import estimate_call_cost_usd as _estimate_call_cost_usd
    from src.agents.client import load_slot_pricing as _load_slot_pricing
    from src.api.sanitize import key_alias as _key_alias

    _slot_pricing = _load_slot_pricing()

    def _safe_fallback_code(reason: Any) -> str | None:
        if not reason:
            return None
        lo = str(reason).lower()
        if "timeout" in lo or "timed out" in lo:
            return "timeout"
        if "429" in lo or "rate" in lo or "throttl" in lo:
            return "rate_limited"
        if "401" in lo or "403" in lo or "auth" in lo or "denied" in lo or "credential" in lo:
            return "auth_error"
        if "json" in lo or "parse" in lo or "schema" in lo or "invalid" in lo or "bad" in lo:
            return "bad_response"
        return "provider_error"

    sanitized_llm_records = []
    for r in llm_records:
        _slot = str(r.get("slot") or "")
        _tok = int(r["tokens"]) if r.get("tokens") else None
        _cached = bool(r.get("cached"))
        _cost = r.get("estimated_cost_usd")
        if _cost is None:
            _cost = _estimate_call_cost_usd(_slot, _tok, cached=_cached, pricing=_slot_pricing)
        sanitized_llm_records.append(
            {
                "slot": _slot,
                "key_alias": _key_alias(r.get("key_alias")),
                "attempt_number": r.get("attempt_number"),
                "http_status": r.get("http_status"),
                "latency_ms": r.get("latency_ms"),
                "tokens": _tok,
                "cached": _cached,
                "http_429_retries": int(r.get("http_429_retries") or 0),
                "used_fallback": bool(r.get("used_fallback")),
                "fallback_reason": _safe_fallback_code(r.get("fallback_reason")),
                "estimated_cost_usd": _cost,
            }
        )
    _reported_costs = [
        float(rec["estimated_cost_usd"])
        for rec in sanitized_llm_records
        if isinstance(rec.get("estimated_cost_usd"), (int, float))
    ]
    _total_cost_usd = round(sum(_reported_costs), 8) if _reported_costs else None

    artifact: dict[str, Any] = {
        "trace_id": trace_id,
        "mode": resolved_mode,
        "model_ids": resolved_models,
        "llm_records": sanitized_llm_records,
        "estimated_cost_usd_total": _total_cost_usd,
        "retry_ceiling": eff_retry_ceiling,
        "seed": seed,
        "pdf_path": str(pdf),
        "profile_path": str(prof_file),
        "policy_pdf_path": str(policy_pdf_path) if policy_pdf_path else None,
        "policy_sha256": policy_sha256,
        "policy_cache_hit": policy_cache_hit,
        "policy_clause_count": policy_clause_count,
        "policy_model_calls": policy_model_calls,
        "policy_elapsed_ms": policy_elapsed_ms,
        "rules_path": str(rules_path) if rules_path else None,
        "rules_used": rules_used,
        "document_record": record.model_dump(mode="json"),
        "ocr_backend": layer2.ocr_backend,
        "ocr_backend_licence": layer2.ocr_backend_licence,
        "used_fallback": layer2.used_fallback,
        "ocr_pages": [
            {
                "page": pno,
                "ocr_backend": tr.ocr_backend or tr.engine,
                "ocr_backend_licence": tr.ocr_backend_licence,
                "used_fallback": tr.used_fallback,
                "quality_warnings": list(tr.quality_warnings),
                "gate_failures": list(tr.gate_failures),
                "selection_reason": tr.selection_reason,
            }
            for pno, tr_list in sorted(layer2.ocr_traces.items())
            for tr in tr_list
        ],
        "policy_record": policy_record_dict,
        "clause_count": len(registry.clauses),
        "registry_full_text": res.registry_full_text,
        "clauses": res.clauses,
        "context_packs": res.context_packs,
        "disagreed_clauses": res.disagreed_clauses,
        "dispute_details": res.dispute_details,
        "quarantined_obligations": res.quarantined_obligations,
        "annex_summary_links": res.annex_summary_links,
        "policy_quarantined_obligations": [q.model_dump(mode="json") for q in policy_quarantined],
        "blocked": res.blocked,
        "c3_agree": res.c3_agree,
        "c3_summary": res.c3_summary,
        "coverage_report": res.coverage_report.model_dump(mode="json")
        if res.coverage_report
        else None,
        "conflicts_found": res.conflicts_found,
        "l3_disagreements_count": res.l3_disagreements_count,
        "gate_blocks_count": res.gate_blocks_count,
        "disputed_count": res.disputed_count,
        "audit_verified": audit_verified,
        "audit_event_count": len(audit_events),
        "audit_actors": sorted({str(ev.get("actor")) for ev in audit_events}),
        "audit_db_path": str(audit_db),
        "elapsed_ms": res.elapsed_ms,
        "models": models_summary,
        "a1_a2_same_family": a1_a2_same,
        "a3_a4_same_family": a3_a4_same,
        "independence_note": models_summary.get("independence_note"),
        "maker_checker_deltas": mc_deltas,
        "per_key_telemetry": per_key_tel,
        "http_429_count": total_429,
        "http_429_by_key": http_429_by_key,
        "verified_obligations": [ob.model_dump(mode="json") for ob in res.verified_obligations],
        "findings": serialized_findings,
        "escalations": [esc.model_dump(mode="json") for esc in all_escalations],
        "rejected_quotes": res.rejected_quotes,
        # VINCARA OS Milestone 0a reserved keys (populated by downstream modules)
        "rule_versions": [],
        "backtest": None,
        "impact": None,
        "gate2": None,
        "shadow": None,
        "rollout": None,
        "issues": [],
        "rulebook_update": None,
    }

    dest = (
        Path(out_path)
        if out_path
        else (settings.storage_dir / "runs" / f"{trace_id}_artifact.json")
    )
    artifact = alias_names(artifact)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(artifact, indent=2), encoding="utf-8")
    artifact["artifact_path"] = str(dest)
    return artifact


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run full Track A -> Track B compliance pipeline from a real PDF."
    )
    parser.add_argument("pdf_path", help="Path to the regulatory circular PDF")
    parser.add_argument("--profile", required=True, help="Path to BankProfile JSON file")
    parser.add_argument("--doc-type", choices=("circular", "policy"), default="circular")
    parser.add_argument("--policy-pdf", default=None, help="Optional bank policy PDF path")
    parser.add_argument("--rules", default=None, help="Optional live rule repository JSON path")
    parser.add_argument(
        "--active-obligations", default=None, help="Optional active obligations JSON"
    )
    parser.add_argument("--out", default=None, help="Output JSON artifact path")
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Replay strictly from warm LLM cache without external network calls",
    )
    parser.add_argument(
        "--retry-ceiling",
        type=int,
        default=None,
        help="Override C3_RETRY_CEILING for this run",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Optional seed parameter forwarded to OpenAI-compatible chat calls",
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="Bypass LLM response cache (forces fresh live requests)",
    )
    args = parser.parse_args()

    out = run_end_to_end(
        args.pdf_path,
        args.profile,
        doc_type=DocType.CIRCULAR if args.doc_type == "circular" else DocType.POLICY,
        policy_pdf_path=args.policy_pdf,
        rules_path=args.rules,
        active_obligations_path=args.active_obligations,
        out_path=args.out,
        offline=args.offline,
        retry_ceiling=args.retry_ceiling,
        seed=args.seed,
        use_cache=not args.no_cache,
    )
    print(
        f"trace_id={out['trace_id']} doc={out['document_record']['document_id']} "
        f"clauses={out['clause_count']} findings={len(out['findings'])} "
        f"escalations={len(out['escalations'])} audit_verified={out['audit_verified']} "
        f"artifact={out['artifact_path']}"
    )


if __name__ == "__main__":
    main()
