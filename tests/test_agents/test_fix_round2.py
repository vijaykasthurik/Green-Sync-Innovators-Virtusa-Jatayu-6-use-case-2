"""Regression tests for Round 2 fixes: Fix A, Fix B, and smaller fixes 4.1-4.5."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.agents.a1_extractor import A1Extractor, AllObligationsInvalidError
from src.agents.a2_verifier import A2BlindVerifier
from src.agents.a3_advocate import A3Advocate
from src.agents.a4_challenger import A4Challenger
from src.agents.a5_adjudicator import A5Adjudicator
from src.agents.a6_gap_analyst import A6GapAnalyst
from src.agents.base import ModelConfig
from src.agents.client import LLMClient
from src.audit.c6 import AuditLog
from src.checks.c3_coverage import evaluate_clause_coverage
from src.checks.c5_diff import NormalisedForm, load_rule_repository, resolve_rule_for_obligation
from src.contracts.clause import Clause, ClauseRegistry
from src.contracts.enums import DocType, SourceKind
from src.contracts.errors import AgentError
from src.contracts.fragment import TextFragment
from src.contracts.obligation import Obligation, ThresholdSpec
from src.docintel.api import process_document, track_a_audit_context
from src.knowledge.loader import extract_policy_forms
from src.knowledge.profile import synthetic_kvb_profile
from src.orchestrator.machine import PipelineMachine
from src.orchestrator.pipeline import TrackBOrchestrator
from src.report.store import RunStore, resolve_execution_mode, resolve_model_ids


class _FakeOpenAI:
    def __init__(self, handler) -> None:
        self._handler = handler
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        user_msg = kwargs["messages"][1]["content"]
        content = self._handler(user_msg, kwargs)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
            usage=SimpleNamespace(prompt_tokens=20, completion_tokens=20, total_tokens=40),
        )


def _clause(cid: str, text: str, heading: tuple[str, ...] = ("Sec",)) -> Clause:
    return Clause(
        clause_id=cid,
        document_id=cid.split("::")[0],
        heading_path=heading,
        text=text,
        fragments=[
            TextFragment(
                text=text,
                page=1,
                bbox=(0.0, 0.0, 100.0, 20.0),
                source=SourceKind.NATIVE,
                confidence=1.0,
                block_index=0,
            )
        ],
        char_start=0,
        char_end=len(text),
        page_start=1,
        page_end=1,
    )


def _client(slot: str, handler, model: str = "typhoon-v2.5-30b-a3b-instruct") -> LLMClient:
    cfg = ModelConfig(provider="typhoon", model=model, fallback=None)
    return LLMClient(slot, cfg, client=_FakeOpenAI(handler), use_cache=False)


# ---------------------------------------------------------------------------
# Fix A — Per-item obligation validation & quarantine
# ---------------------------------------------------------------------------


def test_fix_a_quarantines_bad_verb_preserves_valid_neighbours_and_raises_schema_esc(
    tmp_path: Path,
) -> None:
    c1 = _clause("DOC::1", "Banks shall maintain a 14-day turnaround time for MSE loans.")
    c2 = _clause("DOC::2", "Banks may advise branches to inspect MSE borrowers annually.")
    reg = ClauseRegistry(document_id="DOC", clauses=[c1, c2], full_text=f"{c1.text}\n{c2.text}")

    a1_payload = json.dumps(
        {
            "obligations": [
                {
                    "clause_index": 1,
                    "quote": c1.text,
                    "subject": "MSE turnaround time",
                    "action": "require",
                    "condition": None,
                    "threshold": None,
                    "exceptions": [],
                    "effective_date": None,
                },
                {
                    "clause_index": 2,
                    "quote": c2.text,
                    "subject": "Annual branch inspection",
                    "action": "advise",
                    "condition": None,
                    "threshold": None,
                    "exceptions": [],
                    "effective_date": None,
                },
            ]
        }
    )
    a2_payload = json.dumps(
        {
            "obligations": [
                {
                    "clause_index": 1,
                    "quote": c1.text,
                    "subject": "MSE turnaround time",
                    "action": "require",
                    "condition": None,
                    "threshold": None,
                    "exceptions": [],
                    "effective_date": None,
                },
                {
                    "clause_index": 2,
                    "quote": c2.text,
                    "subject": "Annual branch inspection",
                    "action": "implement",
                    "condition": None,
                    "threshold": None,
                    "exceptions": [],
                    "effective_date": None,
                },
            ]
        }
    )

    audit = AuditLog(db_path=tmp_path / "fix_a.db")
    pm = PipelineMachine(
        A1Extractor(_client("a1", lambda _u, _kw: a1_payload)),
        A2BlindVerifier(_client("a2", lambda _u, _kw: a2_payload)),
        audit_log=audit,
        retry_ceiling=0,
    )
    l3 = pm.run_layer3(reg, trace_id="tr-fix-a-partial")

    assert len(l3.verified_obligations) == 1
    assert l3.verified_obligations[0].action == "require"
    assert l3.verified_obligations[0].clause_id == "DOC::1"
    assert len(l3.quarantined_obligations) == 2
    by_agent = {q.agent: q for q in l3.quarantined_obligations}
    assert by_agent["a1"].clause_id == "DOC::2"
    assert by_agent["a1"].raw_action == "advise"
    assert by_agent["a1"].quote == c2.text
    assert by_agent["a2"].raw_action == "implement"

    schema_escs = [e for e in l3.escalations if e.kind == "schema"]
    assert len(schema_escs) == 2
    assert any("DOC::2" in e.question and "'advise'" in e.question for e in schema_escs)
    assert any("DOC::2" in e.question and "'implement'" in e.question for e in schema_escs)
    assert l3.blocked_spans == []
    audit.close()


def test_fix_a_halts_only_when_every_obligation_in_response_invalid_or_unparseable(
    tmp_path: Path,
) -> None:
    c1 = _clause("DOC::1", "Banks may refer difficult MSE accounts to committees.")
    reg = ClauseRegistry(document_id="DOC", clauses=[c1], full_text=c1.text)
    all_bad_payload = json.dumps(
        {
            "obligations": [
                {
                    "clause_index": 1,
                    "quote": c1.text,
                    "subject": "MSE accounts",
                    "action": "refer",
                    "condition": None,
                    "threshold": None,
                    "exceptions": [],
                    "effective_date": None,
                }
            ]
        }
    )

    a1 = A1Extractor(_client("a1", lambda _u, _kw: all_bad_payload))
    with pytest.raises(AllObligationsInvalidError):
        a1.run(reg.clauses)

    audit = AuditLog(db_path=tmp_path / "fix_a_halt.db")
    orch = TrackBOrchestrator(
        a1=A1Extractor(_client("a1", lambda _u, _kw: all_bad_payload)),
        a2=A2BlindVerifier(_client("a2", lambda _u, _kw: '{"obligations": []}')),
        a3=A3Advocate(_client("a3", lambda _u, _kw: "ok")),
        a4=A4Challenger(_client("a4", lambda _u, _kw: "ok")),
        a5=A5Adjudicator(
            _client("a5", lambda _u, _kw: '{"ruling":"applies","reasoning":"ok","confidence":0.9}')
        ),
        a6=A6GapAnalyst(_client("mid", lambda _u, _kw: '{"summary":"ok"}')),
        audit_log=audit,
    )
    res = orch.run(reg, profile=synthetic_kvb_profile(), trace_id="tr-fix-a-halt")
    assert res.blocked is True
    assert res.findings == []
    assert any(e.kind == "schema" and "'refer'" in e.question for e in res.escalations)
    assert len(res.quarantined_obligations) == 1
    assert res.quarantined_obligations[0]["raw_action"] == "refer"

    # Unparseable JSON still raises AgentError after 1 repair attempt
    bad_json = A1Extractor(_client("a1", lambda _u, _kw: "not-json"))
    with pytest.raises(AgentError):
        bad_json.run(reg.clauses)
    audit.close()


def test_fix_a_policy_extract_quarantines_bad_verb_across_batches(tmp_path: Path) -> None:
    p1 = _clause("POL::1", "Banks shall grant MSE loans without collateral up to Rs 20 lakh.")
    p2 = _clause("POL::2", "Branches shall forward difficult proposals to central office.")
    pol_reg = ClauseRegistry(document_id="POL", clauses=[p1, p2], full_text=f"{p1.text}\n{p2.text}")

    def _pol_handler(user_msg: str, _kw: dict) -> str:
        if "collateral" in user_msg:
            return json.dumps(
                {
                    "obligations": [
                        {
                            "clause_index": 1,
                            "quote": p1.text,
                            "subject": "MSE collateral-free loans",
                            "action": "require",
                        }
                    ]
                }
            )
        return json.dumps(
            {
                "obligations": [
                    {
                        "clause_index": 1,
                        "quote": p2.text,
                        "subject": "Proposals",
                        "action": "forward",
                    }
                ]
            }
        )

    audit = AuditLog(db_path=tmp_path / "pol.db")
    q_out = []
    forms, rejected = extract_policy_forms(
        pol_reg,
        A1Extractor(_client("a1", _pol_handler)),
        audit_log=audit,
        trace_id="tr-pol-q",
        batch_size=1,
        quarantined_out=q_out,
    )
    assert "POL::1" in forms
    assert len(q_out) == 1
    assert q_out[0].raw_action == "forward"
    assert any(
        r.get("raw_action") == "forward" and r.get("reason") == "quarantined_schema"
        for r in rejected
    )
    audit.close()


# ---------------------------------------------------------------------------
# Fix B — Layer 4 applies ruling enters Layer 5; does_not_apply closes; cannot_determine stays out
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("ruling", ["applies", "does_not_apply", "cannot_determine"])
def test_fix_b_layer4_ruling_routing_and_gates(tmp_path: Path, ruling: str) -> None:
    c1 = _clause(
        "RBI::1",
        "Banks are mandated not to accept collateral security in the case of loans "
        "up to Rs 20 lakh extended to units in the MSE sector.",
    )
    mse_subj = (
        "Acceptance of collateral security for loans extended to units in the MSE sector"
    )
    reg = ClauseRegistry(document_id="RBI-1", clauses=[c1], full_text=c1.text)
    a1_payload = json.dumps(
        {
            "obligations": [
                {
                    "clause_index": 1,
                    "quote": c1.text,
                    "subject": mse_subj,
                    "action": "prohibit",
                    "condition": "loans up to Rs 20 lakh to MSE units",
                    "threshold": {"value": 2000000, "unit": "INR", "comparator": "<="},
                    "exceptions": [],
                    "effective_date": "2026-04-01",
                }
            ]
        }
    )
    a2_payload = json.dumps(
        {
            "obligations": [
                {
                    "clause_index": 1,
                    "quote": c1.text,
                    "subject": mse_subj,
                    "action": "prohibit",
                    "condition": "loans up to Rs 25 lakh to MSE units",
                    "threshold": {"value": 2500000, "unit": "INR", "comparator": "<="},
                    "exceptions": [],
                    "effective_date": "2026-04-01",
                }
            ]
        }
    )
    pol_forms = {
        "RBI::1": NormalisedForm(
            subject=mse_subj,
            action="prohibit",
            threshold=ThresholdSpec(value=1000000, unit="INR", comparator="<="),
        )
    }
    rule_forms, rule_records = load_rule_repository(
        "tests/fixtures/standalone/rule_repository.json"
    )

    audit = AuditLog(db_path=tmp_path / f"fix_b_{ruling}.db")
    store = RunStore(runs_dir=tmp_path / f"runs_{ruling}")
    orch = TrackBOrchestrator(
        a1=A1Extractor(_client("a1", lambda _u, _kw: a1_payload, "m-a1")),
        a2=A2BlindVerifier(_client("a2", lambda _u, _kw: a2_payload, "m-a2")),
        a3=A3Advocate(_client("a3", lambda _u, _kw: "Applies.", "m-a3"), audit_log=audit),
        a4=A4Challenger(
            _client("a4", lambda _u, _kw: "Disputed threshold.", "m-a4"), audit_log=audit
        ),
        a5=A5Adjudicator(
            _client(
                "a5",
                lambda _u, _kw: json.dumps(
                    {"ruling": ruling, "reasoning": f"ruling={ruling}", "confidence": 0.87}
                ),
                "m-a5",
            ),
            audit_log=audit,
        ),
        a6=A6GapAnalyst(
            _client("mid", lambda _u, _kw: '{"summary":"Adjust threshold."}', "m-a6"),
            audit_log=audit,
        ),
        audit_log=audit,
        run_store=store,
        retry_ceiling=0,
    )
    res = orch.run(
        reg,
        profile=synthetic_kvb_profile(),
        policy_forms=pol_forms,
        rule_forms=rule_forms,
        rule_records=rule_records,
        mode="live_typhoon",
        trace_id=f"tr-fix-b-{ruling}",
    )

    assert len(res.findings) == 1
    f = res.findings[0]
    assert f.requires_review is True
    assert f.can_auto_pass is False
    assert f.a5_ruling == ruling
    assert f.a5_confidence == pytest.approx(0.87)
    assert f.l3_dispute_detail is not None
    assert len(f.l3_dispute_detail["a1_versions"]) == 1
    assert len(f.l3_dispute_detail["a2_versions"]) == 1
    assert f.l3_dispute_detail["a1_versions"][0]["threshold"]["value"] == 2000000
    assert f.l3_dispute_detail["a2_versions"][0]["threshold"]["value"] == 2500000

    if ruling == "applies":
        assert f.diff.circular_vs_policy_status == "compared"
        assert f.diff.circular_vs_rule_status == "compared"
        assert f.diff.policy_vs_rule_status == "compared"
        assert f.rule_resolution is not None
        assert f.rule_resolution.rule_id == "RULE-MSE-COLLATERAL-01"
        assert len(f.change_intents) >= 1
        assert all(ci.human_review_required is True for ci in f.change_intents)
        assert f.regulatory_conflicts == []
    elif ruling == "does_not_apply":
        assert f.diff.circular_vs_policy_status == "skipped"
        assert f.change_intents == []
        assert any("does_not_apply" in gb for gb in f.gate_blocks)
    else:
        assert f.diff.circular_vs_policy_status == "skipped"
        assert f.change_intents == []
        assert any(
            e.kind == "ambiguous" and e.evidence.check_failed == "A5" for e in res.escalations
        )
    audit.close()


# ---------------------------------------------------------------------------
# 4.1 Rule matching guard against single-token & generic bindings
# ---------------------------------------------------------------------------


def test_rule_matching_blocks_single_sanction_and_gold_silver_carveout() -> None:
    rule_forms, rule_records = load_rule_repository(
        "tests/fixtures/standalone/rule_repository.json"
    )

    ucb_fd_ob = Obligation(
        obligation_id="ucb-fd-1",
        document_id="RBI-UCB-2026",
        clause_id="RBI-UCB::4",
        quote=(
            "UCBs shall not sanction any loan or advance against fixed deposits "
            "held with other banks."
        ),
        subject="Sanction of loans against fixed deposits by UCBs",
        action="prohibit",
    )
    _, _, tat_res = resolve_rule_for_obligation(
        ucb_fd_ob, "unmatched-policy", rule_forms, rule_records
    )
    assert tat_res.matched is False
    assert tat_res.matched_via == "unmatched"

    gold_ob = Obligation(
        obligation_id="gold-1",
        document_id="RBI-MSME-2026",
        clause_id="RBI::para-4::d",
        quote=(
            "Accepting gold and silver as collateral pledged voluntarily by borrowers "
            "for loans sanctioned upto the collateral free limit will not be a violation."
        ),
        subject=(
            "Voluntary pledge of gold and silver ornaments as collateral-free security carve-out"
        ),
        action="permit",
    )
    _, _, gold_res = resolve_rule_for_obligation(
        gold_ob, "unmatched-policy", rule_forms, rule_records
    )
    assert gold_res.matched is False
    assert gold_res.matched_via == "unmatched"

    mse_col_ob = Obligation(
        obligation_id="mse-col-1",
        document_id="RBI-MSME-2026",
        clause_id="RBI::para-4::a",
        quote=(
            "Banks are mandated not to accept collateral security in the case of loans "
            "up to Rs 20 lakh extended to units in the MSE sector."
        ),
        subject="Acceptance of collateral security for loans extended to units in the MSE sector",
        action="prohibit",
    )
    _, rec_ok, mse_res = resolve_rule_for_obligation(
        mse_col_ob, "unmatched-policy", rule_forms, rule_records
    )
    assert mse_res.matched is True
    assert rec_ok is not None and rec_ok.rule_id == "RULE-MSE-COLLATERAL-01"


# ---------------------------------------------------------------------------
# 4.2 Coverage parent lead-in inheritance & enumerated partial-miss flag
# ---------------------------------------------------------------------------


def test_coverage_parent_lead_in_and_partial_miss_detection() -> None:
    parent = _clause(
        "R5::2",
        "3.2 In terms of recommendations of the Task Force, banks are advised to achieve:",
        heading=("2. Targets",),
    )
    child = _clause(
        "R5::2::i",
        "i) 20 per cent growth in credit to micro and small enterprises, "
        "ii) 10 per cent growth in micro enterprise accounts and "
        "iii) 60 per cent of total lending to MSE sector.",
        heading=("2. Targets", "(i)"),
    )
    reg = ClauseRegistry(
        document_id="R5",
        clauses=[parent, child],
        full_text=f"{parent.text}\n{child.text}",
    )

    # Zero obligations extracted -> child inherits parent's "are advised to" cue
    rep0, escs0 = evaluate_clause_coverage(reg, [], trace_id="tr-cov0")
    child_flags0 = [f for f in rep0.flagged_clauses if f.clause_id == "R5::2::i"]
    assert len(child_flags0) == 1
    assert child_flags0[0].inherited_from_parent == "R5::2"
    assert child_flags0[0].enumerated_item_count == 3
    assert any(e.evidence.clause_id == "R5::2::i" for e in escs0)

    # Partial miss: 1 of 3 items extracted -> partial flag raised!
    one_ob = Obligation(
        obligation_id="ob-1",
        document_id="R5",
        clause_id="R5::2::i",
        quote="20 per cent growth in credit to micro and small enterprises",
        subject="YoY growth in MSE credit",
        action="require",
    )
    rep1, escs1 = evaluate_clause_coverage(reg, [one_ob], trace_id="tr-cov1")
    assert rep1.clauses_partial_coverage == 1
    assert len(rep1.partial_flagged_clauses) == 1
    assert rep1.partial_flagged_clauses[0].clause_id == "R5::2::i"
    assert rep1.partial_flagged_clauses[0].coverage_status == "partial"
    assert rep1.partial_flagged_clauses[0].enumerated_item_count == 3
    assert rep1.partial_flagged_clauses[0].extracted_obligation_count == 1
    assert any("3 enumerated sub-items" in e.question for e in escs1)

    # All 3 extracted -> no partial miss on child!
    three_obs = [one_ob.model_copy(update={"obligation_id": f"ob-{k}"}) for k in (1, 2, 3)]
    rep3, _ = evaluate_clause_coverage(reg, three_obs, trace_id="tr-cov3")
    assert rep3.clauses_partial_coverage == 0


# ---------------------------------------------------------------------------
# 4.3-4.5 Dynamic mode/model resolution, unified Track A..L6 AuditLog, provenance
# ---------------------------------------------------------------------------


def test_dynamic_mode_model_ids_unified_audit_and_provenance(tmp_path: Path) -> None:
    cfgs = {
        "a1": ModelConfig(provider="typhoon", model="typhoon-v2.5-30b-a3b-instruct"),
        "a2": ModelConfig(provider="typhoon", model="typhoon-v2.5-30b-a3b-instruct"),
        "a3": ModelConfig(provider="typhoon", model="typhoon-v2.5-30b-a3b-instruct"),
        "a4": ModelConfig(provider="typhoon", model="typhoon-v2.5-30b-a3b-instruct"),
        "a5": ModelConfig(provider="typhoon", model="typhoon-v2.5-30b-a3b-instruct"),
        "mid": ModelConfig(provider="typhoon", model="typhoon-v2.5-30b-a3b-instruct"),
    }
    assert resolve_execution_mode([{"provider": "typhoon", "model": "m1"}], cfgs) == "live_service_a"
    assert (
        resolve_execution_mode(
            [{"provider": "typhoon", "model": "m1"}, {"provider": "nvidia", "model": "m2"}], cfgs
        )
        == "live_hybrid"
    )
    assert resolve_execution_mode([], cfgs, offline=True) == "warm_cache_replay"
    resolved = resolve_model_ids(
        [{"slot": "a1", "model": "nvidia/fallback-model"}],
        cfgs,
    )
    assert resolved["a1"] == "nvidia/fallback-model"
    assert resolved["a2"] == "typhoon-v2.5-30b-a3b-instruct"

    # Unified AuditLog from Track A process_document through Layer 6
    audit = AuditLog(db_path=tmp_path / "unified.db")
    trace_id = "tr-unified-audit"
    sample_pdf = Path("tests/fixtures/pdfs/rbi_prepayment_charges_synthetic.pdf")
    if not sample_pdf.is_file():
        sample_pdf = Path("tests/fixtures/track_a/pdfs/rbi_msme_amendment_2026.pdf")
    with track_a_audit_context(audit, trace_id):
        rec, reg = process_document(str(sample_pdf), DocType.CIRCULAR)

    c0 = reg.clauses[0]
    a1_payload = json.dumps(
        {
            "obligations": [
                {
                    "clause_index": 1,
                    "quote": c0.text,
                    "subject": "MSE collateral security",
                    "action": "prohibit",
                }
            ]
        }
    )
    store = RunStore(runs_dir=tmp_path / "runs")
    orch = TrackBOrchestrator(
        a1=A1Extractor(_client("a1", lambda _u, _kw: a1_payload)),
        a2=A2BlindVerifier(_client("a2", lambda _u, _kw: '{"obligations": []}')),
        a3=A3Advocate(_client("a3", lambda _u, _kw: "Applies.")),
        a4=A4Challenger(_client("a4", lambda _u, _kw: "Disputed.")),
        a5=A5Adjudicator(
            _client(
                "a5",
                lambda _u, _kw: '{"ruling":"applies","reasoning":"ok","confidence":0.9}',
            )
        ),
        a6=A6GapAnalyst(_client("mid", lambda _u, _kw: '{"summary":"update"}')),
        audit_log=audit,
        run_store=store,
        retry_ceiling=0,
    )
    pol_forms = {c0.clause_id: NormalisedForm(subject="MSE collateral security", action="require")}
    res = orch.run(
        reg,
        record=rec,
        profile=synthetic_kvb_profile(),
        policy_forms=pol_forms,
        mode="live_typhoon",
        llm_records=[
            {"slot": "a1", "provider": "typhoon", "model": "typhoon-v2.5-30b-a3b-instruct"}
        ],
        trace_id=trace_id,
    )
    evs = audit.list_events(trace_id)
    actors = {ev["actor"] for ev in evs}
    assert "TrackA" in actors
    assert "A3" in actors
    assert "A4" in actors
    assert "A5" in actors
    assert "A6" in actors
    assert audit.verify_chain() is True
    assert any(
        e.kind == "disagreement" and "initial pass (retry ceiling 0)" in e.question
        for e in res.escalations
    )
    assert res.context_packs
    assert c0.clause_id in res.clauses
    assert res.clauses[c0.clause_id]["char_end"] == c0.char_end
    assert res.registry_full_text == reg.full_text
    assert c0.clause_id in res.disagreed_clauses

    # Verify Track A OCR trace audit logging works cleanly without AttributeError
    kvb_pdf = Path("tests/fixtures/track_a/pdfs/kvb_msme_policy.pdf")
    if kvb_pdf.is_file():
        with track_a_audit_context(audit, "tr-ocr-audit"):
            process_document(str(kvb_pdf), DocType.POLICY)
        ocr_evs = [
            e for e in audit.list_events("tr-ocr-audit") if e["action"] == "ocr_region_check"
        ]
        assert ocr_evs
        assert "gate_passed" in ocr_evs[0]["payload"]
        assert "mean_confidence" in ocr_evs[0]["payload"]
    audit.close()
