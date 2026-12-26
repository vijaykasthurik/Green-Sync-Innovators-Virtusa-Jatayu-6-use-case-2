from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from src.agents.base import load_model_configs
from src.agents.client import LLMClient
from src.audit.c6 import AuditEvent, AuditLog
from src.checks.c5_diff import Difference, DiffReport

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


def _human_value(val) -> str:
    """Format a structured diff value for humans (no raw Python dicts)."""
    if isinstance(val, dict) and "value" in val and "unit" in val:
        comp_raw = str(val.get("comparator") or "").strip()
        comp_map = {"<=": "≤ ", ">=": "≥ ", "<": "< ", ">": "> ", "==": "", "=": ""}
        comp = comp_map.get(comp_raw, f"{comp_raw} " if comp_raw else "")
        num = val["value"]
        unit = str(val["unit"]).strip()
        if unit.upper() == "INR" and isinstance(num, (int, float)):
            if num >= 10_000_000:
                cr = num / 10_000_000
                fmt = f"{int(cr)}" if cr == int(cr) else f"{cr:.2f}".rstrip("0").rstrip(".")
                return f"{comp}₹{fmt} crore"
            if num >= 100_000:
                lakh = num / 100_000
                fmt = f"{int(lakh)}" if lakh == int(lakh) else f"{lakh:.2f}".rstrip("0").rstrip(".")
                return f"{comp}₹{fmt} lakh"
            return f"{comp}₹{int(num):,}"
        unit_label = unit.replace("_", " ")
        return f"{comp}{num} {unit_label}".strip()
    return str(val)


def _structured_narrative(diff) -> str:
    """Build a deterministic change narrative straight from the structured diff.

    Prevents free-text LLM summaries from reversing current_state (right) and
    required_state (left), avoids saying 'from None' / 'to None', and formats
    thresholds as human-readable values (no raw dicts).
    """
    if diff.right is None and diff.left is not None:
        return (
            f"Circular requires {diff.field} {_human_value(diff.left)}; "
            f"policy has no value ({diff.kind})."
        )
    if diff.left is None and diff.right is not None:
        return (
            f"Policy has {diff.field} {_human_value(diff.right)}; "
            f"circular sets no value ({diff.kind})."
        )
    return (
        f"Change {diff.field} from {_human_value(diff.right)} "
        f"to {_human_value(diff.left)} ({diff.kind})."
    )


# Which document each side of a difference comes from. Unnamed, the sides get read backwards.
_SIDES = {
    "policy_redraft": ("circular_requires", "bank_policy_says_now"),
    "rule_change": ("circular_requires", "live_rule_does_now"),
    "policy_vs_rule_drift": ("bank_policy_says", "live_rule_does_now"),
}


def _named(diffs: list[Difference], gap_type: str) -> list[dict[str, Any]]:
    left, right = _SIDES[gap_type]
    return [{"field": d.field, left: d.left, right: d.right} for d in diffs]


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
        rule_id: str | None = None,  # None: no live rule matched, so there is none to name
        rule_version: str | None = None,
        conflicts: list[str] | None = None,
        texts: dict[str, str] | None = None,  # the wording behind the sides, for the explanation
        trace_id: str = "gap",
    ) -> list[ChangeIntent]:
        evidence = [obligation_id, policy_clause_id]
        if rule_id is not None:
            evidence.append(f"{rule_id}@{rule_version}" if rule_version else rule_id)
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
                f"GAP_TYPE={gap_type}\nTEXTS={texts or {}}\nDIFFS={_named(diffs, gap_type)}",
                schema=_GapSummary,
            )
            assert isinstance(parsed, _GapSummary)
            unique_kinds = list(dict.fromkeys(d.kind for d in diffs))
            # When diffs span multiple distinct kinds (e.g. action_differs + threshold_moved),
            # report "mixed" explicitly instead of silently taking diffs[0].kind.
            direction = unique_kinds[0] if len(unique_kinds) == 1 else "mixed"
            current_state = "; ".join(
                f"{d.field}={_human_value(d.right)}" if d.right is not None else f"{d.field}=None"
                for d in diffs
            )
            required_state = "; ".join(
                (
                    f"{d.field}={_human_value(d.left)} ({_structured_narrative(d)})"
                    if d.left is not None
                    else f"{d.field}=None ({_structured_narrative(d)})"
                )
                for d in diffs
            )
            if target_kind == "policy":  # the rule's version says nothing about the policy
                target = {"kind": "policy", "id": policy_clause_id}
            else:
                target = {"kind": "rule", "id": rule_id or "unknown-rule"}
                if rule_version:
                    target["version"] = rule_version
            intents.append(
                ChangeIntent(
                    intent_id=f"ci-{obligation_id}-{gap_type}",
                    obligation_id=obligation_id,
                    gap_type=gap_type,
                    is_drift=(gap_type == "policy_vs_rule_drift"),
                    target=target,
                    current_state=current_state,
                    required_state=required_state,
                    direction=direction,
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
