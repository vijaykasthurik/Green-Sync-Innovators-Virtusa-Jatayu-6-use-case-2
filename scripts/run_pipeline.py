"""Integrated end-to-end entry point: Track A (Layers 1-2) -> Track B (Layers 3-6 + C6).

Usage:
    python -m scripts.run_pipeline <pdf_path> --profile <profile.json>
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from config.settings import settings
from scripts.track_b_e2e import _StrictTrackingClient
from src.agents.a1_extractor import A1Extractor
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
from src.audit.c6 import AuditLog
from src.checks.c5_diff import NormalisedForm, RuleRecord, load_rule_repository
from src.contracts.clause import Clause, ClauseRegistry
from src.contracts.enums import DocType
from src.docintel.api import process_document
from src.knowledge.embed import OllamaLocalEmbedder
from src.knowledge.index import HybridIndex
from src.knowledge.loader import extract_policy_forms, load_active_obligations, load_policy
from src.knowledge.profile import BankProfile
from src.orchestrator.escalation import compute_sla_status
from src.orchestrator.pipeline import TrackBOrchestrator
from src.report.store import RunStore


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


def run_end_to_end(
    pdf_path: str | Path,
    profile_path: str | Path,
    *,
    doc_type: DocType = DocType.CIRCULAR,
    policy_pdf_path: str | Path | None = None,
    rules_path: str | Path | None = None,
    active_obligations_path: str | Path | None = None,
    out_path: str | Path | None = None,
    offline: bool = False,
) -> dict[str, Any]:
    """Run Layer 1/2 Track A ingestion + Layer 3-6 Track B analysis on a real PDF."""
    pdf = Path(pdf_path)
    if not pdf.is_file():
        raise FileNotFoundError(f"PDF not found: {pdf}")
    prof_file = Path(profile_path)
    if not prof_file.is_file():
        raise FileNotFoundError(f"BankProfile JSON not found: {prof_file}")

    profile = BankProfile.model_validate_json(prof_file.read_text(encoding="utf-8"))
    record, registry = process_document(str(pdf), doc_type)

    configs = load_model_configs()
    llm_records: list[dict[str, Any]] = []
    cache_dir = settings.llm_cache_dir
    family_guard = FamilyGuard()

    def _client(slot: str) -> _StrictTrackingClient:
        cfg = configs[slot]
        paired_cfg = configs.get(cfg.paired_with or "")
        return _StrictTrackingClient(
            slot=slot,
            config=cfg,
            cache_dir=cache_dir,
            use_cache=True,
            forbid_network=offline,
            records=llm_records,
            family_guard=family_guard,
            paired_config=paired_cfg,
        )

    trace_id = f"run-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}"
    audit_db = settings.storage_dir / "audit" / f"{trace_id}.db"
    audit = AuditLog(db_path=audit_db)
    store = RunStore(runs_dir=settings.storage_dir / "runs")

    a1 = A1Extractor(_client("a1"))
    a2 = A2BlindVerifier(_client("a2"))
    a3 = A3Advocate(_client("a3"))
    a4 = A4Challenger(_client("a4"))
    a5 = A5Adjudicator(_client("a5"), audit_log=audit)
    a6 = A6GapAnalyst(_client("mid"))

    policy_index: HybridIndex | None = None
    policy_forms: dict[str, NormalisedForm] = {}
    policy_record_dict: dict[str, Any] | None = None
    if policy_pdf_path is not None:
        pol_rec, pol_reg = load_policy(str(policy_pdf_path))
        policy_record_dict = pol_rec.model_dump(mode="json")
        policy_index = HybridIndex(embedder=OllamaLocalEmbedder("bge-m3"))
        policy_index.add(pol_reg, DocType.POLICY)
        target_pol_reg = pol_reg
        if len(pol_reg.clauses) > 16:
            # Index locally first, then run A1 policy extraction on top candidate policy clauses
            # relevant to the incoming circular so multi-page policy annexures never stall NIM.
            seen_cids: set[str] = set()
            cand_clauses: list[Clause] = []
            for circ_clause in registry.clauses:
                hits = policy_index.search(circ_clause.text[:800], k=4, kind=DocType.POLICY)
                for h in hits:
                    if h.clause_id not in seen_cids:
                        c_obj = pol_reg.get(h.clause_id)
                        if c_obj is not None:
                            seen_cids.add(h.clause_id)
                            cand_clauses.append(c_obj)
            if cand_clauses:
                target_pol_reg = ClauseRegistry(
                    document_id=pol_reg.document_id,
                    clauses=cand_clauses,
                    full_text="\n".join(c.text for c in cand_clauses),
                )
        policy_forms, _ = extract_policy_forms(
            target_pol_reg,
            a1,
            audit_log=audit,
            trace_id=f"{trace_id}-policy",
        )

    rule_forms: dict[str, NormalisedForm] = {}
    rule_records: dict[str, RuleRecord] = {}
    if rules_path is not None:
        rule_forms, rule_records = load_rule_repository(Path(rules_path))

    active_obs = (
        load_active_obligations(Path(active_obligations_path))
        if active_obligations_path is not None
        else []
    )

    orch = TrackBOrchestrator(
        a1=a1,
        a2=a2,
        a3=a3,
        a4=a4,
        a5=a5,
        a6=a6,
        audit_log=audit,
        run_store=store,
    )
    run_mode = "warm_cache_replay" if offline else "live_nim"
    res = orch.run(
        registry,
        record=record,
        profile=profile,
        policy_index=policy_index,
        policy_forms=policy_forms,
        rule_forms=rule_forms,
        rule_records=rule_records,
        active_obligations=active_obs,
        mode=run_mode,
        model_ids={s: configs[s].model for s in ("a1", "a2", "a3", "a4", "a5", "mid")},
        llm_records=llm_records,
        pdf_path=pdf,
        trace_id=trace_id,
    )

    if policy_index is not None:
        policy_index.close()
    audit_verified = audit.verify_chain()
    audit.close()

    serialized_findings: list[dict[str, Any]] = []
    for f in res.findings:
        clause = registry.get(f.obligation.clause_id)
        sla_tier = compute_sla_status(f.obligation.effective_date)
        serialized_findings.append(
            {
                "finding_id": f.finding_id,
                "clause_id": f.obligation.clause_id,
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
                "risk_score": f.risk_score,
                "is_drift": f.is_drift,
                "applicability": f.applicability.model_dump(mode="json")
                if f.applicability
                else None,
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

    artifact: dict[str, Any] = {
        "trace_id": trace_id,
        "mode": run_mode,
        "pdf_path": str(pdf),
        "profile_path": str(prof_file),
        "policy_pdf_path": str(policy_pdf_path) if policy_pdf_path else None,
        "rules_path": str(rules_path) if rules_path else None,
        "document_record": record.model_dump(mode="json"),
        "policy_record": policy_record_dict,
        "clause_count": len(registry.clauses),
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
        "escalations": [esc.model_dump(mode="json") for esc in res.escalations],
        "rejected_quotes": res.rejected_quotes,
    }

    dest = (
        Path(out_path)
        if out_path
        else (settings.storage_dir / "runs" / f"{trace_id}_artifact.json")
    )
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
    )
    print(
        f"trace_id={out['trace_id']} doc={out['document_record']['document_id']} "
        f"clauses={out['clause_count']} findings={len(out['findings'])} "
        f"escalations={len(out['escalations'])} audit_verified={out['audit_verified']} "
        f"artifact={out['artifact_path']}"
    )


if __name__ == "__main__":
    main()
