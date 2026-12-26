from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from src.agents.base import load_model_configs
from src.agents.client import LLMClient
from src.audit.c6 import AuditEvent, AuditLog
from src.checks.c5_diff import DiffReport

PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "a6_gap_analyst.md"


class ChangeIntent(BaseModel):
    """Layer 5 output — states what must change and why. NEVER executable."""

    intent_id: str
    obligation_id: str
    gap_type: Literal["policy_redraft", "rule_change", "policy_vs_rule_drift", "conflict"]
    is_drift: bool = False
    target: dict[str, str]
    current_state: str
    required_state: str
    direction: str
    evidence: list[str] = Field(default_factory=list)
    risk_score: int = 0
    executable: Literal[False] = False
    model_used: str = ""
    human_review_required: bool = False
    review_reasons: list[str] = Field(default_factory=list)
    draft_rule_ref: str | None = None


class _GapSummary(BaseModel):
    summary: str


def _structured_narrative(diff) -> str:
    """Build a deterministic change narrative straight from the structured diff.

    Prevents free-text LLM summaries from reversing current_state (right) and
    required_state (left), and avoids saying 'from None' / 'to None'.
    """
    if diff.right is None and diff.left is not None:
        return f"Circular requires {diff.field}={diff.left}; policy has no value ({diff.kind})."
    if diff.left is None and diff.right is not None:
        return f"Policy has {diff.field}={diff.right}; circular sets no value ({diff.kind})."
    return f"Change {diff.field} from {diff.right} to {diff.left} ({diff.kind})."


class A6GapAnalyst:
    """Layer 5 A6 Gap Analyst: explains structural differences already detected by C5."""

    name = "A6 · Gap Analyst"
    slot = "mid"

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
            self.client = LLMClient(slot="mid", config=configs["mid"])
        self.audit_log = audit_log
        self._system_prompt = PROMPT_PATH.read_text(encoding="utf-8")

    def run(
        self,
        obligation_id: str,
        report: DiffReport,
        *,
        policy_clause_id: str = "unknown-policy",
        rule_id: str = "unknown-rule",
        rule_version: str = "v1",
        conflicts: list[str] | None = None,
        trace_id: str = "gap",
    ) -> list[ChangeIntent]:
        evidence = [obligation_id, policy_clause_id, f"{rule_id}@{rule_version}"]
        if conflicts:
            return [
                ChangeIntent(
                    intent_id=f"ci-{obligation_id}-conflict",
                    obligation_id=obligation_id,
                    gap_type="conflict",
                    is_drift=False,
                    target={"kind": "compliance", "id": obligation_id, "version": "1"},
                    current_state="; ".join(conflicts),
                    required_state="Compliance resolution required before drafting any rule",
                    direction="escalate_to_compliance",
                    evidence=evidence,
                )
            ]

        intents: list[ChangeIntent] = []
        categories: list[
            tuple[
                Literal["policy_redraft", "rule_change", "policy_vs_rule_drift"],
                list,
                str,
            ]
        ] = [
            ("policy_redraft", report.circular_vs_policy, "policy"),
            ("rule_change", report.circular_vs_rule, "rule"),
            ("policy_vs_rule_drift", report.policy_vs_rule, "rule"),
        ]

        for gap_type, diffs, target_kind in categories:
            if not diffs:
                continue
            parsed, usage = self.client.complete(
                self._system_prompt,
                f"GAP_TYPE={gap_type}\nDIFFS={[d.model_dump(mode='json') for d in diffs]}",
                schema=_GapSummary,
            )
            assert isinstance(parsed, _GapSummary)
            first = diffs[0]
            intents.append(
                ChangeIntent(
                    intent_id=f"ci-{obligation_id}-{gap_type}",
                    obligation_id=obligation_id,
                    gap_type=gap_type,
                    is_drift=(gap_type == "policy_vs_rule_drift"),
                    target={
                        "kind": target_kind,
                        "id": policy_clause_id if target_kind == "policy" else rule_id,
                        "version": rule_version,
                    },
                    current_state=f"{first.field}={first.right}",
                    required_state=f"{first.field}={first.left} ({_structured_narrative(first)})",
                    direction=first.kind,
                    evidence=evidence,
                    model_used=usage.model or self.client.config.model,
                )
            )
        if self.audit_log is not None:
            self.audit_log.append(
                AuditEvent(
                    trace_id=trace_id,
                    span_id=obligation_id,
                    actor="A6",
                    action="draft_change_intent",
                    outcome="ok",
                    payload={
                        "intent_count": len(intents),
                        "gap_types": [ci.gap_type for ci in intents],
                        "models_used": [ci.model_used for ci in intents if ci.model_used],
                    },
                )
            )
        return intents
