"""An analysis compares with the live rules in the rule store, never with a file from the tests."""

from __future__ import annotations

import json
import subprocess

import pytest

from src.api import jobs, reference
from src.api.config import ApiSettings
from src.api.storage import RunPaths
from src.checks.c5_diff import (
    diff_forms,
    load_rule_repository,
    obligation_to_normalised,
    rule_to_normalised,
)
from src.contracts.obligation import Obligation, ThresholdSpec
from src.contracts.rule import RuleStatus
from src.knowledge.policy_store import PolicyStore
from src.rules.adapt import to_rule_record
from src.rules.live import read_live_rules
from src.rules.writer import DraftRefused, draft_from_change_intent, drop_met_differences
from src.store.rules import RuleStore
from tests.test_api.conftest import PDFS, login

RULE = "RULE-MSE-COLLATERAL-01"
SCANNED = "r-000000000000005c"
MANDATE = Obligation(
    obligation_id="OB-1",
    document_id="RBI-1",
    clause_id="C-1",
    quote="Banks are mandated not to accept collateral security in the case of loans up to "
    "₹20 lakh extended to units in the MSE sector.",
    subject="collateral security",
    action="prohibit",
    threshold=ThresholdSpec(value=2_000_000, unit="INR", comparator="<="),
)


@pytest.fixture()
def launched(api_env, monkeypatch):
    """Start a queued run without a real worker; return what the worker would be given."""

    class Process:
        pid = 4242

    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: Process())

    def start() -> dict:
        job = jobs.load_job(SCANNED) | {"status": "queued"}
        jobs.Supervisor()._launch(job)
        return jobs.load_job(SCANNED)

    return start


def make_live(store: RuleStore) -> None:
    """Put a circular's draft live the way the store itself does, with every gate passed."""
    live = store.get_live(RULE)
    draft = draft_from_change_intent(None, MANDATE, live, created_at="t", created_by="t")
    store.create_draft(draft, actor="t")
    gates = {g: True for g in ("validators", "backtest", "selftest", "impact")}
    store.set_status(RULE, 8, RuleStatus.SHADOW, actor="t", actor_role="admin", gates_passed=gates)
    gates = {g: True for g in ("gate2", "shadow_coverage", "no_unexplained_disagreement")}
    store.promote_candidate(
        RULE, 8, share=5, actor="t", actor_role="admin", gates_passed=gates, reason="test"
    )


def test_the_next_analysis_sees_a_rule_that_changed(live_rules, launched):
    def compared() -> tuple[dict, list[str]]:
        job = launched()
        forms, records = load_rule_repository(job["worker_config"]["rules"])
        circular = obligation_to_normalised(MANDATE)
        report = diff_forms(circular, None, forms[RULE])
        report = drop_met_differences(report, circular, None, records[RULE])
        assert records[RULE].version == job["reference"]["rules_used"][0]["version"]
        return job["reference"]["rules_used"][0], [d.field for d in report.circular_vs_rule]

    used, differences = compared()
    assert used == {"rule_id": RULE, "version": 7, "share": 100}
    assert {"action", "threshold"} <= set(differences)
    make_live(live_rules)
    used, differences = compared()
    assert used == {"rule_id": RULE, "version": 8, "share": 5}
    # "Prohibit up to 20 lakh" and "require above 20 lakh" are different words for one thing. The
    # comparison and the writer must say the same about it: nothing is left to change.
    assert differences == []
    with pytest.raises(DraftRefused, match="already does what the circular says"):
        draft_from_change_intent(
            None, MANDATE, live_rules.get_live(RULE), created_at="t", created_by="t"
        )


def _policy(amount: int, words: str):
    return obligation_to_normalised(
        MANDATE.model_copy(
            update={
                "quote": f"The bank shall not accept collateral security for loans up to {words} "
                "extended to units in the MSE sector.",
                "threshold": ThresholdSpec(value=amount, unit="INR", comparator="<="),
            }
        )
    )


def test_policy_drift_is_kept_when_the_amounts_differ_and_gone_when_they_agree(live_rules):
    make_live(live_rules)
    record = to_rule_record(live_rules.get_live(RULE))
    rule = rule_to_normalised(record)
    assert (rule.action, rule.threshold.comparator) == ("require", ">"), "as the rule's text says"
    for amount, words, left in (
        (1_000_000, "₹10 lakh", ["threshold"]),  # met by the rule, and still not the same policy
        (2_000_000, "₹20 lakh", []),
        (3_000_000, "₹30 lakh", None),  # the rule asks where the policy forbids it
    ):
        policy = _policy(amount, words)
        raw = diff_forms(None, policy, rule)
        got = drop_met_differences(raw, None, policy, record).policy_vs_rule
        assert got == raw.policy_vs_rule and got if left is None else [d.field for d in got] == left


def test_a_difference_that_cannot_be_proven_harmless_stays(live_rules):
    make_live(live_rules)
    record = to_rule_record(live_rules.get_live(RULE))
    unclear = _policy(2_000_000, "₹20 lakh under a guarantee scheme")
    no_quote = unclear.model_copy(update={"quote": ""})
    for policy in (unclear, no_quote):
        raw = diff_forms(policy, policy, rule_to_normalised(record))
        kept = drop_met_differences(raw, policy, policy, record)
        assert kept == raw and kept.policy_vs_rule and kept.circular_vs_rule


def test_a_run_uses_the_rules_live_when_it_starts_and_keeps_its_own_copy(live_rules, launched):
    queued_with = reference.snapshot_for_run()
    make_live(live_rules)
    job = launched()
    assert queued_with["rules_used"][0]["version"] == 7
    assert job["reference"]["rules_used"][0]["version"] == 8
    assert job["reference"]["rules_sha"] != queued_with["rules_sha"]
    copy = RunPaths(SCANNED).root / "live_rules.json"
    assert job["worker_config"]["rules"] == str(copy)
    assert json.loads(copy.read_text("utf-8"))["rules"][0]["version"] == 8


def test_an_empty_store_is_said_plainly_and_nothing_stands_in(client, api_env, launched):
    job = launched()
    assert job["worker_config"]["rules"] is None and job["worker_config"]["policy_pdf"] is None
    assert not (api_env["data"] / "rules.sqlite3").exists(), "looking must not create a store"
    login(client)
    ref = client.get(f"/api/runs/{SCANNED}").json()
    assert ref["reference"]["rules_included"] is False and ref["reference"]["rules_used"] == []
    assert "no live rules in the rule store" in ref["reference"]["rules_reason"]
    assert any(f["code"] == "no_rules" for f in ref["health_flags"])
    page = client.get("/api/reference").json()
    rules = next(i for i in page["items"] if i["kind"] == "rules")
    assert page["rules"] == [] and rules["available"] is False
    assert "no live rules" in rules["unavailable_reason"]


def test_empty_and_unreadable_are_different(api_env):
    path = api_env["data"] / "rules.sqlite3"
    RuleStore(path)
    assert "no live rules" in read_live_rules(path).reason
    path.write_bytes(b"damaged" * 500)
    assert "could not be read" in read_live_rules(path).reason


def test_damaged_stores_never_leave_a_run_stuck_in_the_queue(api_env, launched, monkeypatch):
    folder = api_env["data"] / "policy_store"
    folder.mkdir()
    (folder / "policies.sqlite3").write_bytes(b"damaged" * 500)
    assert reference._active_policy()[2] == "the policy store could not be read"

    def unexpected():
        raise OSError("disk gone")

    monkeypatch.setattr(reference, "live_rules", unexpected)
    job = launched()
    assert job["status"] == "failed" and "could not be read" in job["error"]["message"]


def test_the_comparison_says_why_there_was_no_rule(client, api_env):
    jf = api_env["data"] / "runs" / SCANNED / "job.json"
    job = json.loads(jf.read_text("utf-8"))
    job["reference"] |= {"rules_reason": "there are no live rules in the rule store"}
    jf.write_text(json.dumps(job), encoding="utf-8")
    login(client)
    items = client.get(f"/api/runs/{SCANNED}/comparisons").json()["items"]
    reasons = " ".join(next(i for i in items if i["key"] == "circular_rule")["reasons"])
    assert "no live rules in the rule store" in reasons


def test_the_policy_comes_from_the_policy_store_only(client, api_env, monkeypatch):
    from src.api import config

    monkeypatch.setenv("API_POLICY_MODE", "required")
    config.get_settings.cache_clear()
    assert reference.policy_decision() == (False, "no bank policy has been uploaded")
    store = PolicyStore(api_env["data"] / "policy_store")
    entry, _ = store.register_upload(
        (PDFS / "kvb_msme_policy.pdf").read_bytes(),
        name="Our MSME policy", filename="p.pdf", uploaded_by="admin",
    )  # fmt: skip
    snap = reference.snapshot_for_run()
    assert snap["policy_pdf"] == str(store.pdf_path(entry.sha256)) and snap["policy_included"]
    login(client)
    item = next(
        i for i in client.get("/api/reference").json()["items"] if i["kind"] == "policy"
    )
    assert item["name"] == "Our MSME policy" and "not read yet" in item["detail"]


def test_no_setting_points_an_analysis_at_a_rule_or_policy_file():
    assert not {"reference_rules", "reference_policy_pdf"} & set(ApiSettings.model_fields)
