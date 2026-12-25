import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

from src.agents.a6_gap_analyst import A6GapAnalyst
from src.agents.base import ModelConfig
from src.agents.client import LLMClient
from src.checks.c5_diff import NormalisedForm, check_conflicts, diff_forms, rule_to_normalised
from src.contracts.obligation import Obligation, ThresholdSpec


class _StubClient:
    def __init__(self, summary: str) -> None:
        self._summary = summary
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content=json.dumps({"summary": self._summary}))
                )
            ],
            usage=SimpleNamespace(prompt_tokens=20, completion_tokens=15, total_tokens=35),
        )


def test_c5_detects_policy_vs_rule_drift_separately(tmp_path: Path) -> None:
    circular = NormalisedForm(
        subject="MSE term loans",
        action="prohibit",
        threshold=ThresholdSpec(value=5000000, unit="INR", comparator="<="),
    )
    policy = NormalisedForm(
        subject="MSE term loans",
        action="prohibit",
        threshold=ThresholdSpec(value=5000000, unit="INR", comparator="<="),
    )
    rule = NormalisedForm(
        subject="MSE term loans",
        action="prohibit",
        threshold=ThresholdSpec(value=2000000, unit="INR", comparator="<="),
    )

    report = diff_forms(circular, policy, rule)
    assert report.circular_vs_policy == []
    assert len(report.circular_vs_rule) == 1
    assert len(report.policy_vs_rule) == 1
    assert report.policy_vs_rule[0].kind == "threshold_moved"
    assert report.has_drift is True

    llm = LLMClient(
        "mid",
        ModelConfig(provider="nvidia", model="m", fallback="fb"),
        client=_StubClient("Rule engine caps waiver at 20L instead of policy 50L."),
        cache_dir=tmp_path,
        use_cache=False,
    )
    intents = A6GapAnalyst(client=llm).run(
        "ob-1",
        report,
        policy_clause_id="KVB::para-9::h",
        rule_id="RULE_MSE_PREPAY",
        rule_version="v3",
    )
    drift_intents = [ci for ci in intents if ci.gap_type == "policy_vs_rule_drift"]
    assert len(drift_intents) == 1
    assert drift_intents[0].is_drift is True
    assert drift_intents[0].executable is False
    assert "KVB::para-9::h" in drift_intents[0].evidence


def test_conflict_routes_to_compliance_not_draft_rule(tmp_path: Path) -> None:
    new_ob = Obligation(
        obligation_id="ob-new",
        document_id="doc-2",
        clause_id="c-2",
        quote="Banks shall not levy pre-payment charges.",
        subject="MSE loans",
        action="prohibit",
    )
    in_force = Obligation(
        obligation_id="ob-old",
        document_id="doc-1",
        clause_id="c-1",
        quote="Banks may levy pre-payment charges.",
        subject="MSE loans",
        action="permit",
    )
    conflicts = check_conflicts(new_ob, [in_force])
    assert len(conflicts) == 1

    llm = LLMClient(
        "mid",
        ModelConfig(provider="nvidia", model="m", fallback="fb"),
        client=_StubClient("unused"),
        cache_dir=tmp_path,
        use_cache=False,
    )
    report = diff_forms(None, None, None)
    intents = A6GapAnalyst(client=llm).run("ob-new", report, conflicts=conflicts)
    assert len(intents) == 1
    assert intents[0].gap_type == "conflict"
    assert intents[0].target["kind"] == "compliance"


def test_a_policy_change_names_no_version_and_no_rule_that_did_not_match(tmp_path: Path) -> None:
    def form(amount: int) -> NormalisedForm:
        limit = ThresholdSpec(value=amount, unit="INR", comparator="<=")
        return NormalisedForm(subject="MSE term loans", action="prohibit", threshold=limit)

    llm = LLMClient(
        "mid",
        ModelConfig(provider="nvidia", model="m", fallback="fb"),
        client=_StubClient("The policy has the older limit."),
        cache_dir=tmp_path,
        use_cache=False,
    )
    report = diff_forms(form(2000000), form(1000000), None)
    [change] = A6GapAnalyst(client=llm).run("ob-1", report, policy_clause_id="KVB::9")
    assert change.gap_type == "policy_redraft"
    assert change.target == {"kind": "policy", "id": "KVB::9"}
    assert change.evidence == ["ob-1", "KVB::9"]


def test_the_explainer_is_told_which_side_is_the_rule_of_today(tmp_path: Path) -> None:
    """Sent unnamed, the sides were read backwards: the old rule was explained as the new one."""
    asked: list[str] = []

    class _Asked(LLMClient):
        def complete(self, system, user, **kw):  # type: ignore[no-untyped-def]
            asked.append(user)
            return super().complete(system, user, **kw)

    llm = _Asked(
        "mid",
        ModelConfig(provider="nvidia", model="m", fallback="fb"),
        client=_StubClient("ok"),
        cache_dir=tmp_path,
        use_cache=False,
    )
    circular = NormalisedForm(subject="s", action="prohibit")
    rule = NormalisedForm(subject="s", action="require")
    A6GapAnalyst(client=llm).run("ob-1", diff_forms(circular, rule, rule), rule_id="R")

    [to_policy, to_rule] = asked
    assert "'circular_requires': 'prohibit', 'bank_policy_says_now': 'require'" in to_policy
    assert "'circular_requires': 'prohibit', 'live_rule_does_now': 'require'" in to_rule


def test_the_day_a_rule_was_edited_is_not_its_effective_date() -> None:
    form = rule_to_normalised({"rule_id": "R", "dsl": "require x", "last_changed": "2024-03-11"})
    assert form.effective_date is None
    form = rule_to_normalised({"rule_id": "R", "dsl": "require x", "effective_date": "2025-01-01"})
    assert form.effective_date == date(2025, 1, 1)
