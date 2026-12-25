import logging
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel

from src.agents.a3_advocate import A3Advocate
from src.agents.a4_challenger import A4Challenger
from src.agents.base import load_model_configs
from src.agents.client import LLMClient
from src.audit.c6 import AuditEvent, AuditLog
from src.contracts.clause import ClauseRegistry
from src.contracts.errors import AgentError
from src.contracts.obligation import Obligation
from src.orchestrator.broker import ContextBroker, PipelineState

logger = logging.getLogger(__name__)
PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "a5_adjudicator.md"


class DebateResult(BaseModel):
    ruling: Literal["applies", "does_not_apply", "cannot_determine"]
    reasoning: str
    advocate_argument: str
    challenger_argument: str
    confidence: float
    advocate_model: str = ""
    challenger_model: str = ""
    adjudicator_model: str = ""


class _RawAdjudication(BaseModel):
    ruling: Literal["applies", "does_not_apply", "cannot_determine"]
    reasoning: str
    confidence: float = 0.0


class A5Adjudicator:
    """Layer 4 A5 Adjudicator: rules between A3 and A4 (recommendation only, never a decision)."""

    name = "A5 · Adjudicator"
    slot = "a5"

    def __init__(
        self,
        client: LLMClient | None = None,
        *,
        audit_log: AuditLog | None = None,
    ) -> None:
        if client is not None:
            self.client = client
        else:
            configs = load_model_configs()
            self.client = LLMClient(slot="a5", config=configs["a5"])
        self.audit_log = audit_log
        self.adjudication_logs: list[dict[str, Any]] = []
        self._system_prompt = PROMPT_PATH.read_text(encoding="utf-8")

    def _record_attempt(
        self,
        *,
        adjudication_id: str,
        model_used: str,
        attempt_role: Literal["primary", "fallback"],
        status: Literal["success", "failure"],
        fallback_reason: str | None,
        ruling: str | None,
        ob: Obligation,
        trace_id: str,
    ) -> None:
        record = {
            "adjudication_id": adjudication_id,
            "model_used": model_used,
            "attempt_role": attempt_role,
            "status": status,
            "fallback_reason": fallback_reason,
            "ruling": ruling,
            "evidence_refs": {
                "obligation_id": ob.obligation_id,
                "document_id": ob.document_id,
                "clause_id": ob.clause_id,
            },
        }
        self.adjudication_logs.append(record)
        logger.info(
            "A5 adjudication id=%s model=%s role=%s status=%s ruling=%s",
            adjudication_id,
            model_used,
            attempt_role,
            status,
            ruling,
        )
        if self.audit_log is not None:
            self.audit_log.append(
                AuditEvent(
                    trace_id=trace_id,
                    span_id=adjudication_id,
                    actor="A5",
                    action="adjudicate",
                    outcome=status,
                    payload=record,
                )
            )

    def run(
        self,
        ob: Obligation,
        advocate_argument: str,
        challenger_argument: str,
        *,
        adjudication_id: str | None = None,
        trace_id: str = "debate",
    ) -> DebateResult:
        req_id = adjudication_id or f"adj-{uuid4().hex[:12]}"
        # The id can hold the time of the run. It says nothing about the obligation, and with it
        # the same question would never be recognised as already answered.
        user_msg = (
            f"OBLIGATION:\n{ob.model_dump_json(exclude={'obligation_id'})}\n\n"
            f"A3 ADVOCATE:\n{advocate_argument}\n\n"
            f"A4 CHALLENGER:\n{challenger_argument}"
        )
        try:
            parsed, usage = self.client.complete(
                self._system_prompt,
                user_msg,
                schema=_RawAdjudication,
            )
        except AgentError as exc:
            chain = self.client.config.effective_chain()
            last_model = chain[-1].model if chain else self.client.config.model
            used_fb = len(chain) > 1 or bool(self.client.config.fallback)
            self._record_attempt(
                adjudication_id=req_id,
                model_used=last_model if used_fb else self.client.config.model,
                attempt_role="fallback" if used_fb else "primary",
                status="failure",
                fallback_reason=str(exc),
                ruling=None,
                ob=ob,
                trace_id=trace_id,
            )
            raise

        assert isinstance(parsed, _RawAdjudication)
        fb_model = self.client.config.fallback
        distinct_fb_model_hit = (
            fb_model is not None
            and fb_model != self.client.config.model
            and usage.model == fb_model
        )
        used_fallback = (
            bool(getattr(self.client, "last_used_fallback", False))
            or usage.fallback_reason is not None
            or distinct_fb_model_hit
        )
        fallback_reason = (
            getattr(self.client, "last_fallback_reason", None) if used_fallback else None
        )
        self._record_attempt(
            adjudication_id=req_id,
            model_used=usage.model,
            attempt_role="fallback" if used_fallback else "primary",
            status="success",
            fallback_reason=fallback_reason,
            ruling=parsed.ruling,
            ob=ob,
            trace_id=trace_id,
        )
        return DebateResult(
            ruling=parsed.ruling,
            reasoning=parsed.reasoning,
            advocate_argument=advocate_argument,
            challenger_argument=challenger_argument,
            confidence=parsed.confidence,
            adjudicator_model=usage.model or self.client.config.model,
        )


def should_trigger_debate(
    ob: Obligation,
    applicability_value: str,
    *,
    is_high_impact: bool = False,
    has_l3_disagreement: bool = False,
) -> bool:
    return (
        applicability_value == "UNKNOWN"
        or is_high_impact
        or has_l3_disagreement
        or len(ob.exceptions) >= 2
    )


def run_debate(
    ob: Obligation,
    registry: ClauseRegistry,
    profile_values: dict[str, object],
    advocate: A3Advocate,
    challenger: A4Challenger,
    adjudicator: A5Adjudicator,
    *,
    trace_id: str = "debate",
) -> DebateResult:
    """Run A3 -> A4 -> A5 sequentially with ContextBroker scope enforcement."""
    broker = ContextBroker()
    state = PipelineState(trace_id=trace_id)

    broker.assemble(["clauses:raw"], registry, state, target_agent="a3")
    try:
        a3_arg = advocate.run(ob, profile_values, trace_id=trace_id)
    except TypeError:
        a3_arg = advocate.run(ob, profile_values)
    state.spans["a3-1"] = {"argument": a3_arg}
    state.span_owners["a3-1"] = "a3"

    broker.assemble(["clauses:raw", "span:a3-1"], registry, state, target_agent="a4")
    try:
        a4_arg = challenger.run(ob, a3_arg, profile_values, trace_id=trace_id)
    except TypeError:
        a4_arg = challenger.run(ob, a3_arg, profile_values)
    state.spans["a4-1"] = {"argument": a4_arg}
    state.span_owners["a4-1"] = "a4"

    broker.assemble(
        ["clauses:raw", "span:a3-1", "span:a4-1"],
        registry,
        state,
        target_agent="a5",
    )
    res = adjudicator.run(ob, a3_arg, a4_arg, trace_id=trace_id)
    return res.model_copy(
        update={
            "advocate_model": getattr(advocate, "last_model_used", ""),
            "challenger_model": getattr(challenger, "last_model_used", ""),
        }
    )
