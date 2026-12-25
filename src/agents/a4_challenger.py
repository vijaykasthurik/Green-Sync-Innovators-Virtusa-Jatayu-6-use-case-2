import json
from pathlib import Path

from src.agents.base import load_model_configs
from src.agents.client import LLMClient
from src.audit.c6 import AuditEvent, AuditLog
from src.contracts.obligation import Obligation

PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "a4_challenger.md"


class A4Challenger:
    """Layer 4 A4 Challenger: sees A3's argument and argues why it may not apply."""

    name = "A4 · Challenger"
    slot = "a4"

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
            cfg = configs.get("a4") or configs["mid"]
            self.client = LLMClient(slot="a4", config=cfg)
        self.audit_log = audit_log
        self.last_model_used: str = self.client.config.model
        self._system_prompt = PROMPT_PATH.read_text(encoding="utf-8")

    def run(
        self,
        ob: Obligation,
        advocate_argument: str,
        profile_values: dict[str, object],
        *,
        trace_id: str = "debate",
    ) -> str:
        # The id can hold the time of the run. It says nothing about the obligation, and with it
        # the same question would never be recognised as already answered.
        user_msg = (
            f"OBLIGATION:\n{ob.model_dump_json(exclude={'obligation_id'})}\n\n"
            f"A3 ADVOCATE ARGUMENT:\n{advocate_argument}\n\n"
            f"PROFILE VALUES:\n{json.dumps(profile_values, sort_keys=True, default=str)}"
        )
        out, usage = self.client.complete(self._system_prompt, user_msg)
        self.last_model_used = usage.model or self.client.config.model
        text = str(out).strip()
        if self.audit_log is not None:
            self.audit_log.append(
                AuditEvent(
                    trace_id=trace_id,
                    span_id=ob.obligation_id,
                    actor="A4",
                    action="challenger_argument",
                    outcome="ok",
                    payload={
                        "clause_id": ob.clause_id,
                        "model_used": self.last_model_used,
                        "argument_preview": text[:200],
                    },
                )
            )
        return text
