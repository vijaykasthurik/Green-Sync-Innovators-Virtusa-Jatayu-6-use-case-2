"""B11 Real-LLM Warm-Cache Demo: Online Warm-Up & Zero-Network Offline Replay.

Uses real NVIDIA NIM clients (A1, A2, A6) with LLM_CACHE=1:
- --mode warmup : runs the workflow online to populate storage/llm_cache/*.json
- --mode replay : runs the exact same workflow offline, failing on any cache miss
"""

import argparse
from datetime import date
from pathlib import Path

from config.settings import settings
from src.agents.a1_extractor import A1Extractor
from src.agents.a2_verifier import A2BlindVerifier
from src.agents.a6_gap_analyst import A6GapAnalyst
from src.agents.base import load_model_configs
from src.agents.client import LLMClient
from src.audit.c6 import AuditLog
from src.checks.c4_applicability import Predicate, evaluate
from src.checks.c5_diff import NormalisedForm, diff_forms, obligation_to_normalised
from src.contracts.obligation import ThresholdSpec
from src.knowledge.profile import synthetic_kvb_profile
from src.orchestrator.machine import PipelineMachine
from src.report.findings import assemble_findings, record_decision_1, record_decision_2
from tests.fixtures import load_registry


class _CacheOnlyTrackingClient(LLMClient):
    """Wraps LLMClient to track cache hits and forbid any external network call in replay."""

    def __init__(
        self, *args, forbid_network: bool = False, records: list[dict] | None = None, **kwargs
    ):
        super().__init__(*args, **kwargs)
        self._forbid_network = forbid_network
        self._records = records if records is not None else []

    def complete(
        self,
        system: str,
        user: str,
        *,
        schema=None,
        idempotency_key=None,
        use_cache: bool | None = None,
    ):
        key = self._cache_key(self.config.model, system, user, schema)
        if self._forbid_network and self._read_cache(key) is None:
            raise RuntimeError(f"CACHE MISS during offline replay for slot={self.slot} key={key}")
        out, usage = super().complete(
            system,
            user,
            schema=schema,
            idempotency_key=idempotency_key,
            use_cache=use_cache,
        )
        rec = {
            "slot": self.slot,
            "model": usage.model or self.config.model,
            "cache_key": key,
            "cached": usage.cached,
            "tokens": usage.total_tokens,
            "latency_ms": usage.latency_ms,
        }
        self._records.append(rec)
        print(
            f"[LLM] slot={rec['slot']} model={rec['model']} cached={rec['cached']} "
            f"tokens={rec['tokens']} latency_ms={rec['latency_ms']}",
            flush=True,
        )
        return out, usage


def run_warm_cache_workflow(*, replay_only: bool) -> dict:
    configs = load_model_configs()
    cache_dir = Path(settings.llm_cache_dir)
    records: list[dict] = []

    c_a1 = _CacheOnlyTrackingClient(
        "a1",
        configs["a1"],
        cache_dir=cache_dir,
        use_cache=True,
        forbid_network=replay_only,
        records=records,
    )
    c_a2 = _CacheOnlyTrackingClient(
        "a2",
        configs["a2"],
        cache_dir=cache_dir,
        use_cache=True,
        forbid_network=replay_only,
        records=records,
    )
    c_a6 = _CacheOnlyTrackingClient(
        "mid",
        configs["mid"],
        cache_dir=cache_dir,
        use_cache=True,
        forbid_network=replay_only,
        records=records,
    )

    reg = load_registry("rbi_prepayment_charges_synthetic")
    profile = synthetic_kvb_profile()
    audit = AuditLog(db_path=":memory:")

    machine = PipelineMachine(
        A1Extractor(client=c_a1),
        A2BlindVerifier(client=c_a2),
        audit_log=audit,
    )
    print("[STAGE] Running Layer 3 (A1 -> C1 -> A2 -> C3)...", flush=True)
    l3 = machine.run_layer3(reg, trace_id="b11-warm-cache")
    print(
        f"[STAGE] Layer 3 done: grounded={len(l3.verified_obligations)} "
        f"rejected={len(l3.rejected_quotes)} escalations={len(l3.escalations)}",
        flush=True,
    )

    # Ensure at least one verified/grounded obligation or escalate cleanly
    a6 = A6GapAnalyst(client=c_a6)
    pred = Predicate(
        expression="borrower_class == 'MSE' and offers_floating_rate_mse_loans == True",
        fields=["borrower_class", "offers_floating_rate_mse_loans"],
    )
    app = evaluate(pred, profile)

    finding_inputs = []
    for ob in l3.verified_obligations[:1]:
        circ_form = obligation_to_normalised(ob)
        pol_form = NormalisedForm(
            subject=ob.subject,
            action=ob.action,
            condition=ob.condition,
            threshold=ThresholdSpec(value=5000000, unit="INR", comparator="<="),
            effective_date=date(2026, 1, 1),
        )
        rule_form = NormalisedForm(
            subject=ob.subject,
            action=ob.action,
            condition=ob.condition,
            threshold=ThresholdSpec(value=2000000, unit="INR", comparator="<="),
            effective_date=date(2026, 1, 1),
        )
        diff = diff_forms(circ_form, pol_form, rule_form)
        intents = a6.run(
            ob.obligation_id,
            diff,
            policy_clause_id="SYNTHETIC-KVB-MSME-2026::para-9::h",
            rule_id="RULE_MSE_PREPAY_WAIVER",
            rule_version="v3",
        )
        finding_inputs.append(
            {
                "obligation": ob,
                "diff": diff,
                "change_intents": intents,
                "predicate": pred,
                "applicability": app,
            }
        )

    findings = assemble_findings(finding_inputs, reg)
    if findings:
        record_decision_1(
            findings[0],
            accepted=True,
            actor="human:compliance",
            audit_log=audit,
            trace_id="b11-warm-cache",
        )
        record_decision_2(
            findings[0],
            authorised=True,
            actor="human:compliance",
            audit_log=audit,
            trace_id="b11-warm-cache",
        )

    audit_ok = audit.verify_chain()
    audit.close()

    cache_hits = sum(1 for r in records if r["cached"])
    external_calls = sum(1 for r in records if not r["cached"])
    return {
        "mode": "replay" if replay_only else "warmup",
        "cache_dir": str(cache_dir.resolve()),
        "total_llm_calls": len(records),
        "cache_hits": cache_hits,
        "external_calls": external_calls,
        "grounded_obligations": len(l3.verified_obligations),
        "rejected_quotes": len(l3.rejected_quotes),
        "escalations": len(l3.escalations),
        "findings": len(findings),
        "has_drift": any(f.is_drift for f in findings),
        "audit_verified": audit_ok,
        "records": records,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["warmup", "replay"], required=True)
    args = parser.parse_args()
    result = run_warm_cache_workflow(replay_only=(args.mode == "replay"))
    import json

    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
