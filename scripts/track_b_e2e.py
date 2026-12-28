"""Unified Track B end-to-end orchestration entry point.

Supports three mandatory execution modes:
- offline : deterministic test-controlled agent adapters, zero external network
- live    : real NVIDIA NIM models through the shared 35 RPM AccountRateLimiter
- replay  : warm-cache offline replay (LLM_CACHE=1, forbids external network)
"""

import argparse
import json
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace

from config.settings import settings
from src.agents.a1_extractor import A1Extractor
from src.agents.a2_verifier import A2BlindVerifier
from src.agents.a3_advocate import A3Advocate
from src.agents.a4_challenger import A4Challenger
from src.agents.a5_adjudicator import A5Adjudicator
from src.agents.a6_gap_analyst import A6GapAnalyst
from src.agents.base import ModelConfig, load_model_configs
from src.agents.client import AccountRateLimiter, FamilyGuard, LLMClient
from src.audit.c6 import AuditLog
from src.checks.c5_diff import NormalisedForm
from src.contracts.document import DocumentRecord
from src.contracts.enums import DocType, RelationKind
from src.contracts.obligation import ThresholdSpec
from src.knowledge.embed import DeterministicTestEmbedder
from src.knowledge.index import HybridIndex
from src.knowledge.profile import synthetic_kvb_profile
from src.orchestrator.pipeline import TrackBOrchestrator, compute_input_fingerprint
from src.report.demo_workflow import ensure_synthetic_demo_pdf
from src.report.store import (
    RunStore,
    TrackBRunResult,
    resolve_execution_mode,
)
from tests.fixtures import load_registry


class _TestControlledOpenAI:
    """Test-controlled offline adapter for Mode 1 (clearly labelled, never live)."""

    def __init__(self, handler) -> None:
        self._handler = handler
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        user_msg = kwargs["messages"][1]["content"]
        content = self._handler(user_msg)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
            usage=SimpleNamespace(prompt_tokens=90, completion_tokens=45, total_tokens=135),
        )


class _StrictTrackingClient(LLMClient):
    """LLMClient wrapper tracking calls and forbidding network during replay mode."""

    def __init__(
        self,
        *args,
        forbid_network: bool = False,
        records: list[dict] | None = None,
        **kwargs,
    ) -> None:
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
        retry_on_invalid_json: bool = True,
    ):
        primary = self.config.effective_chain()[0]
        key = self._cache_key(
            primary.model,
            system,
            user,
            schema,
            provider=primary.provider,
        )
        if self._forbid_network and self._read_cache(key) is None:
            raise RuntimeError(f"CACHE MISS in replay mode: slot={self.slot} key={key}")
        out, usage = super().complete(
            system,
            user,
            schema=schema,
            idempotency_key=idempotency_key,
            use_cache=use_cache,
            retry_on_invalid_json=retry_on_invalid_json,
        )
        resolved_model = usage.model or primary.model
        resolved_alias = usage.key_alias or primary.key_alias
        resolved_provider = usage.provider or primary.provider
        used_fallback = bool(
            usage.fallback_reason
            or (resolved_alias and resolved_alias != primary.key_alias)
            or (resolved_model != primary.model)
        )
        self._records.append(
            {
                "slot": self.slot,
                "provider": resolved_provider,
                "key_alias": resolved_alias,
                "model": resolved_model,
                "configured_model": primary.model,
                "configured_key_alias": primary.key_alias,
                "attempt_number": usage.attempt_number,
                "http_status": usage.http_status,
                "used_fallback": used_fallback,
                "fallback_reason": usage.fallback_reason,
                "http_429_retries": usage.http_429_retries,
                "attempt_history": usage.attempt_history,
                "cache_key": key,
                "cached": usage.cached,
                "tokens": usage.total_tokens,
                "latency_ms": usage.latency_ms,
            }
        )
        return out, usage


def _synthetic_rbi_record(pdf_path: Path) -> DocumentRecord:
    return DocumentRecord(
        document_id="SYNTHETIC-RBI/2025-26/170",
        doc_type=DocType.CIRCULAR,
        circular_no="SYNTHETIC-RBI/2025-26/170",
        dept_code="DoR",
        title="SYNTHETIC RBI Pre-payment Charges Circular",
        issue_date=date(2025, 10, 1),
        effective_date=date(2026, 1, 1),
        pdf_sha256="synthetic-sha256",
        storage_path=str(pdf_path),
        relation=RelationKind.NEW,
        relates_to=[],
        page_count=1,
        ocr_page_count=0,
        is_scanned_doc=False,
        ingested_at=datetime.now(UTC),
    )


def _offline_a1_a2_json(_: str) -> str:
    return json.dumps(
        {
            "obligations": [
                {
                    "clause_index": 1,
                    "quote": (
                        "Banks shall not levy any pre-payment charges on floating rate "
                        "term loans sanctioned to Micro and Small Enterprises (MSEs) "
                        "up to ₹50 lakh."
                    ),
                    "subject": "MSE floating rate term loans",
                    "action": "prohibit",
                    "condition": "floating rate term loans to MSEs",
                    "threshold": {"value": 5000000, "unit": "INR", "comparator": "<="},
                    "exceptions": [],
                    "effective_date": "2026-01-01",
                },
                {
                    "clause_index": 2,
                    "quote": (
                        "This circular shall come into force with effect from 2026-01-01 "
                        "and shall be disclosed prominently on the bank's website."
                    ),
                    "subject": "Bank website disclosure",
                    "action": "disclose",
                    "condition": None,
                    "threshold": None,
                    "exceptions": [],
                    "effective_date": "2026-01-01",
                },
            ]
        }
    )


def _offline_a6_json(user_msg: str) -> str:
    if "policy_vs_rule_drift" in user_msg:
        return json.dumps(
            {
                "summary": (
                    "DRIFT: policy allows ₹50 lakh waiver while live rule still caps at ₹20 lakh."
                )
            }
        )
    if "circular_vs_rule" in user_msg:
        return json.dumps({"summary": "Live rule threshold (₹20 lakh) must be raised to ₹50 lakh."})
    return json.dumps({"summary": "Policy disclosure effective date needs alignment."})


def run_track_b_e2e(
    mode: str,
    *,
    db_path: Path | None = None,
    runs_dir: Path | None = None,
    cache_dir: Path | None = None,
    trace_id: str | None = None,
) -> TrackBRunResult:
    configs = load_model_configs()
    model_ids = {slot: configs[slot].model for slot in ("a1", "a2", "a3", "a4", "a5", "mid")}
    reg = load_registry("rbi_prepayment_charges_synthetic")
    kvb_reg = load_registry("kvb_msme_policy_synthetic")
    profile = synthetic_kvb_profile()
    pdf_path = ensure_synthetic_demo_pdf()
    record = _synthetic_rbi_record(pdf_path)

    idx = HybridIndex(embedder=DeterministicTestEmbedder())
    idx.add(kvb_reg, DocType.POLICY)

    audit = AuditLog(db_path=db_path)
    store = RunStore(runs_dir=runs_dir)
    llm_records: list[dict] = []
    c_dir = cache_dir or Path(settings.llm_cache_dir)

    if mode == "offline":
        exec_mode = "offline_deterministic"
        off_lim = AccountRateLimiter(rpm=10_000)
        c_a1 = LLMClient(
            "a1",
            ModelConfig(provider="nvidia", model="TEST_CONTROLLED_OFFLINE:a1", fallback=None),
            client=_TestControlledOpenAI(_offline_a1_a2_json),
            limiter=off_lim,
            cache_dir=c_dir,
            use_cache=False,
        )
        c_a2 = LLMClient(
            "a2",
            ModelConfig(provider="nvidia", model="TEST_CONTROLLED_OFFLINE:a2", fallback=None),
            client=_TestControlledOpenAI(_offline_a1_a2_json),
            limiter=off_lim,
            cache_dir=c_dir,
            use_cache=False,
        )
        c_a3 = LLMClient(
            "a3",
            ModelConfig(provider="nvidia", model="TEST_CONTROLLED_OFFLINE:a3", fallback=None),
            client=_TestControlledOpenAI(lambda _: "Circular prohibits MSE pre-payment fees."),
            limiter=off_lim,
            cache_dir=c_dir,
            use_cache=False,
        )
        c_a4 = LLMClient(
            "a4",
            ModelConfig(provider="nvidia", model="TEST_CONTROLLED_OFFLINE:a4", fallback=None),
            client=_TestControlledOpenAI(lambda _: "Verify floating-rate vs fixed-rate scope."),
            limiter=off_lim,
            cache_dir=c_dir,
            use_cache=False,
        )
        c_a5 = LLMClient(
            "a5",
            ModelConfig(provider="nvidia", model="TEST_CONTROLLED_OFFLINE:a5", fallback=None),
            client=_TestControlledOpenAI(
                lambda _: json.dumps(
                    {
                        "ruling": "applies",
                        "reasoning": "Bank offers floating-rate MSE loans.",
                        "confidence": 0.92,
                    }
                )
            ),
            limiter=off_lim,
            cache_dir=c_dir,
            use_cache=False,
        )
        c_a6 = LLMClient(
            "mid",
            ModelConfig(provider="nvidia", model="TEST_CONTROLLED_OFFLINE:a6", fallback=None),
            client=_TestControlledOpenAI(_offline_a6_json),
            limiter=off_lim,
            cache_dir=c_dir,
            use_cache=False,
        )
        model_ids = {k: "TEST_CONTROLLED_OFFLINE" for k in model_ids}
    else:
        forbid = mode == "replay"
        exec_mode = resolve_execution_mode(llm_records, configs, offline=forbid)
        family_guard = FamilyGuard()
        c_a1 = _StrictTrackingClient(
            "a1",
            configs["a1"],
            cache_dir=c_dir,
            use_cache=True,
            forbid_network=forbid,
            records=llm_records,
            family_guard=family_guard,
            paired_config=configs.get(configs["a1"].paired_with or ""),
        )
        c_a2 = _StrictTrackingClient(
            "a2",
            configs["a2"],
            cache_dir=c_dir,
            use_cache=True,
            forbid_network=forbid,
            records=llm_records,
            family_guard=family_guard,
            paired_config=configs.get(configs["a2"].paired_with or ""),
        )
        c_a3 = _StrictTrackingClient(
            "a3",
            configs["a3"],
            cache_dir=c_dir,
            use_cache=True,
            forbid_network=forbid,
            records=llm_records,
            family_guard=family_guard,
            paired_config=configs.get(configs["a3"].paired_with or ""),
        )
        c_a4 = _StrictTrackingClient(
            "a4",
            configs["a4"],
            cache_dir=c_dir,
            use_cache=True,
            forbid_network=forbid,
            records=llm_records,
            family_guard=family_guard,
            paired_config=configs.get(configs["a4"].paired_with or ""),
        )
        c_a5 = _StrictTrackingClient(
            "a5",
            configs["a5"],
            cache_dir=c_dir,
            use_cache=True,
            forbid_network=forbid,
            records=llm_records,
            family_guard=family_guard,
        )
        c_a6 = _StrictTrackingClient(
            "mid",
            configs["mid"],
            cache_dir=c_dir,
            use_cache=True,
            forbid_network=forbid,
            records=llm_records,
            family_guard=family_guard,
        )

    c1_id = reg.clauses[0].clause_id
    c2_id = reg.clauses[1].clause_id
    policy_forms = {
        c1_id: NormalisedForm(
            subject="MSE floating rate term loans",
            action="prohibit",
            condition="floating rate term loans to MSEs",
            threshold=ThresholdSpec(value=5000000, unit="INR", comparator="<="),
            effective_date=date(2026, 1, 1),
        ),
        c2_id: NormalisedForm(
            subject="Bank website disclosure",
            action="disclose",
            effective_date=None,
        ),
    }
    rule_forms = {
        c1_id: NormalisedForm(
            subject="MSE floating rate term loans",
            action="prohibit",
            condition="floating rate term loans to MSEs",
            threshold=ThresholdSpec(value=2000000, unit="INR", comparator="<="),
            effective_date=date(2026, 1, 1),
        ),
        c2_id: NormalisedForm(
            subject="Bank website disclosure",
            action="disclose",
            effective_date=date(2026, 1, 1),
        ),
    }

    orch = TrackBOrchestrator(
        a1=A1Extractor(c_a1),
        a2=A2BlindVerifier(c_a2),
        a3=A3Advocate(c_a3, audit_log=audit),
        a4=A4Challenger(c_a4, audit_log=audit),
        a5=A5Adjudicator(c_a5, audit_log=audit),
        a6=A6GapAnalyst(c_a6, audit_log=audit),
        audit_log=audit,
        run_store=store,
    )
    resolved_trace = trace_id or compute_input_fingerprint(
        reg,
        profile=profile,
        policy_forms=policy_forms,
        rule_forms=rule_forms,
        model_ids=model_ids,
    )
    res = orch.run(
        reg,
        record=record,
        profile=profile,
        policy_index=idx,
        policy_forms=policy_forms,
        rule_forms=rule_forms,
        mode=exec_mode,  # type: ignore[arg-type]
        model_ids=model_ids,
        llm_records=llm_records,
        pdf_path=pdf_path,
        trace_id=resolved_trace,
        high_impact_clauses={c1_id},
    )
    # Record actual resolved model IDs from call-time llm_records without mutating config
    for rec in llm_records:
        slot = rec.get("slot")
        if slot in res.model_ids and rec.get("model"):
            res.model_ids[slot] = rec["model"]
    idx.close()
    audit.close()
    return res


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["offline", "live", "replay"], default="offline")
    args = parser.parse_args()
    res = run_track_b_e2e(args.mode)
    summary = {
        "trace_id": res.trace_id,
        "mode": res.mode,
        "model_ids": res.model_ids,
        "blocked": res.blocked,
        "verified_obligations": len(res.verified_obligations),
        "rejected_quotes": len(res.rejected_quotes),
        "debates": list(res.debates.keys()),
        "findings": len(res.findings),
        "drift_findings": sum(1 for f in res.findings if f.is_drift),
        "llm_calls": len(res.llm_records),
        "external_calls": sum(1 for r in res.llm_records if not r.get("cached")),
        "cache_hits": sum(1 for r in res.llm_records if r.get("cached")),
        "audit_verified": res.audit_verified,
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
