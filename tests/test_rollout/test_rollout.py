"""Every test here runs on the real rule store. ``stub_dependency`` marks the ones that use a
stand-in issue list; ``test_issues_adapter.py`` and ``test_lifecycle_api.py`` cover the real one.
"""

from __future__ import annotations

import ast
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from src.contracts.rule import RuleStatus
from src.mockbank import app as bank
from src.rollout import monitors, service
from src.rollout.cohorts import DEMO_COHORTS, STAGES, in_cohort
from src.rollout.ledger import Ledger
from src.rollout.lifecycle_store import RolloutUnavailable, supports_rollout
from src.store.rules import IllegalTransition, NotAuthorised, RuleStore
from tests.lifecycle_helpers import LAKH, RULE_ID, application, connect_issue_desk, rule

CUSTOMERS = [f"CUST-{i:06d}" for i in range(2000)]
LATER = timedelta(hours=1)
GATES = dict.fromkeys(
    ("validators", "backtest", "selftest", "impact", "gate2", "shadow_coverage",
     "no_unexplained_disagreement"), True)  # fmt: skip


# ------------------------------------------------------------------ cohorts


@pytest.mark.parametrize(("low", "high"), list(zip(STAGES, STAGES[1:], strict=False)))
def test_cohorts_are_cumulative(low, high):
    assert set(DEMO_COHORTS[low]) <= set(DEMO_COHORTS[high])
    everyone = CUSTOMERS + DEMO_COHORTS[100]
    inside = {s: {c for c in everyone if in_cohort(c, s)} for s in (low, high)}
    assert inside[low] < inside[high]


def test_cohort_size_follows_the_share():
    assert not any(in_cohort(c, 0) for c in CUSTOMERS)
    assert all(in_cohort(c, 100) for c in CUSTOMERS)
    assert 0.22 < sum(in_cohort(c, 25) for c in CUSTOMERS) / len(CUSTOMERS) < 0.28


def test_cohorts_are_the_same_after_a_restart():
    code = (
        "from src.rollout.cohorts import in_cohort;"
        "print([i for i in range(2000) if in_cohort(f'CUST-{i:06d}', 25)],"
        " [u for u in range(1, 6) if in_cohort(f'user-{u}', 25)])"
    )
    out = {
        subprocess.run(
            [sys.executable, "-c", code], capture_output=True, text=True, check=True,
            env={**__import__("os").environ, "PYTHONHASHSEED": seed},
        ).stdout.strip()
        for seed in ("1", "2")
    }  # fmt: skip
    here = f"{[i for i, c in enumerate(CUSTOMERS) if in_cohort(c, 25)]} [1, 2]"
    assert out == {here}


# ------------------------------------------------------------------ rollout


@pytest.fixture()
def env(tmp_path, monkeypatch):
    """Version 1 live for everyone, version 2 in shadow with every promotion gate satisfied."""
    store, ledger = RuleStore(tmp_path / "rules.db"), Ledger(tmp_path / "life.db")
    for v, limit in ((1, 20 * LAKH), (2, 25 * LAKH)):
        store.create_draft(rule(v, limit), actor="a")
        store.set_status(
            RULE_ID, v, RuleStatus.SHADOW, actor="a", actor_role="admin", gates_passed=GATES
        )
        if v == 1:
            store.set_status(
                RULE_ID, v, RuleStatus.LIVE, actor="a", actor_role="admin", share=100,
                gates_passed=GATES,
            )  # fmt: skip
    monkeypatch.setattr(
        service, "_promotion_blocks", lambda *_: dict.fromkeys(("gate2", "shadow_coverage",
                                                       "no_unexplained_disagreement")))  # fmt: skip
    desk = connect_issue_desk(monkeypatch)
    yield store, ledger, desk
    ledger.close()


def move(env, stage, *, later=LATER, role="admin", who="Admin"):
    return service.change_stage(
        env[0], env[1], RULE_ID, stage, actor=who, actor_role=role, reason="test",
        now=datetime.now(UTC) + later,
    )  # fmt: skip


def back(env, **kw):
    return service.rollback(
        env[0], RULE_ID, **({"reason": "bad", "actor": "Admin", "actor_role": "admin"} | kw)
    )


def traffic(env, n=30, amount=22 * LAKH, start=0, users=("user-1", "user-5")):
    for i in range(start, start + n):
        bank.decide(env[0], env[1], RULE_ID, users[i % len(users)], application(i, amount))


def served(env, user):
    return bank.current_for(env[0], env[1], RULE_ID, user).rule_version


def shadow_traffic(env):
    """Everyone still on version 1; version 2 watches and differs on each application."""
    traffic(env, users=("user-1", "user-2", "user-3", "user-4", "user-5"))


@pytest.mark.stub_dependency
def test_the_full_ladder_reaches_everyone_one_stage_at_a_time(env):
    shadow_traffic(env)
    for stage in (5, 25, 50, 100):
        live = move(env, stage)
        assert (live.version, live.share) == (2, stage)
        for user in DEMO_COHORTS[100]:
            assert served(env, user) == (2 if user in DEMO_COHORTS[stage] else 1)
        traffic(env)
    assert env[0].get_version(RULE_ID, 1).status == RuleStatus.RETIRED


@pytest.mark.stub_dependency
def test_stages_cannot_be_skipped_or_repeated(env):
    with pytest.raises(service.StageRefused, match="5% must come before 25%"):
        move(env, 25)
    move(env, 5)
    with pytest.raises(service.StageRefused, match="already at 5%"):
        move(env, 5)
    with pytest.raises(ValueError):
        move(env, 30)


@pytest.mark.stub_dependency
def test_only_an_admin_changes_the_stage_or_rolls_back(env):
    for role in ("analyst", "approver", "compliance", "risk", "it", "viewer"):
        with pytest.raises(NotAuthorised):
            move(env, 5, role=role)
        with pytest.raises(NotAuthorised):
            back(env, actor_role=role)


@pytest.mark.stub_dependency
def test_promotion_is_refused_until_its_gates_pass(env, monkeypatch):
    monkeypatch.undo()
    connect_issue_desk(monkeypatch)
    with pytest.raises(service.StageRefused, match="Gate 2 is waiting for: compliance, risk, it"):
        move(env, 5)
    assert env[0].get_live(RULE_ID).version == 1


@pytest.mark.stub_dependency
def test_the_minimum_window_refuses_but_never_advances(env):
    shadow_traffic(env)
    move(env, 5)
    traffic(env)
    with pytest.raises(service.StageRefused, match="must run for"):
        move(env, 25, later=timedelta(0))
    # any amount of time later, reading the state changes nothing
    s = service.rollout_state(*env[:2], RULE_ID, now=datetime.now(UTC) + timedelta(days=365))
    assert s.stage == 5 and s.blocked_by is None
    assert env[0].get_live(RULE_ID).share == 5


@pytest.mark.stub_dependency
@pytest.mark.parametrize(
    ("value", "seconds"),
    [("0", 0), ("45", 45), ("", 120), ("-1", 120), ("soon", 120), ("1.5", 120)],
)
def test_a_demonstration_can_shorten_the_window_and_it_shows(env, monkeypatch, value, seconds):
    monkeypatch.setenv(service.STAGE_SECONDS_VAR, value)
    shadow_traffic(env)
    move(env, 5)
    assert service.rollout_state(*env[:2], RULE_ID).min_stage_seconds == seconds
    if seconds == 0:  # only the wait is shortened: there is still nothing to judge
        with pytest.raises(service.StageRefused, match="monitor 'decisions' is unknown"):
            move(env, 25, later=timedelta(0))
        traffic(env)
        assert move(env, 25, later=timedelta(0)).share == 25
    else:
        traffic(env)
        with pytest.raises(service.StageRefused, match="must run for"):
            move(env, 25, later=timedelta(0))


@pytest.mark.stub_dependency
def test_what_was_checked_is_recorded_before_anyone_moves_up(env, monkeypatch):
    monkeypatch.setenv(service.STAGE_SECONDS_VAR, "7")
    shadow_traffic(env)
    move(env, 5)
    checked = [e for e in env[1].list_events() if e["action"] == "rollout.checked"]
    assert len(checked) == 1 and "no open critical issue" in str(checked[0])
    assert "min_stage_seconds" in str(checked[0])
    traffic(env)

    def fail(*_a, **_k):
        raise OSError("disk full")

    monkeypatch.setattr(env[1], "write", fail)
    with pytest.raises(OSError):
        move(env, 25)
    assert env[0].get_live(RULE_ID).share == 5
    assert back(env).version == 1  # a rollback needs no such record


@pytest.mark.stub_dependency
def test_a_critical_issue_on_the_live_version_arms_while_a_candidate_waits(env):
    move(env, 5)
    env[0].set_share(RULE_ID, 2, share=100, expected_share=5, actor="a", actor_role="admin",
                     reason="")  # fmt: skip
    env[0].create_draft(rule(3, 30 * LAKH), actor="a")
    env[0].set_status(RULE_ID, 3, RuleStatus.SHADOW, actor="a", actor_role="admin",
                      gates_passed=GATES)  # fmt: skip
    assert not service.rollout_state(*env[:2], RULE_ID).armed
    env[2]["open"] = "ISS-0007"
    s = service.rollout_state(*env[:2], RULE_ID)
    assert (s.version, s.stage, s.rollback_to, s.armed) == (3, 0, 1, True)


@pytest.mark.stub_dependency
def test_an_open_critical_issue_blocks_going_up_and_only_arms_rollback(env):
    shadow_traffic(env)
    move(env, 5)
    traffic(env)
    env[2]["open"] = "ISS-0007"
    with pytest.raises(service.StageRefused) as err:
        move(env, 25)
    assert err.value.blocked_by == "open critical issue ISS-0007"
    s = service.rollout_state(*env[:2], RULE_ID)
    assert s.armed and s.armed_reason == "open critical issue ISS-0007"
    assert s.monitors_overall == "red"
    assert env[0].get_live(RULE_ID).version == 2  # armed, not pulled


@pytest.mark.stub_dependency
def test_an_unavailable_issue_list_blocks_every_upward_move(env, monkeypatch):
    shadow_traffic(env)
    with monkeypatch.context() as m:
        m.setitem(sys.modules, "src.issues", None)  # makes the import fail
        with pytest.raises(service.StageRefused, match="issue list unavailable"):
            move(env, 5)
    move(env, 5)
    traffic(env)
    monkeypatch.setitem(sys.modules, "src.issues", None)
    with pytest.raises(service.StageRefused, match="issue list unavailable"):
        move(env, 25)
    s = service.rollout_state(*env[:2], RULE_ID)
    assert not s.armed and "issue list unavailable" in s.blocked_by
    assert back(env).version == 1  # coming back never asks the issue list


@pytest.mark.stub_dependency
def test_monitors_with_nothing_to_measure_are_unknown_with_a_reason(env):
    move(env, 5)
    s = service.rollout_state(*env[:2], RULE_ID)
    by_name = {m.name: m for m in s.monitors}
    for name in ("decisions", "error rate", "disagreement"):
        assert by_name[name].status == "unknown" and by_name[name].reason
    assert s.monitors_overall == "unknown"
    with pytest.raises(service.StageRefused, match="unknown"):
        move(env, 25)
    assert monitors.overall([]) == "unknown"


@pytest.mark.stub_dependency
def test_errors_and_rising_disagreement_turn_monitors_red(env):
    traffic(env, 40, amount=5 * LAKH)  # shadow: both versions agree
    move(env, 5)
    traffic(env, 40, amount=22 * LAKH)  # now they differ every time
    for i in range(3):
        bank.decide(env[0], env[1], RULE_ID, "user-1", application(900 + i, 1, borrower_class=None))
    by_name = {m.name: m for m in service.rollout_state(*env[:2], RULE_ID).monitors}
    assert by_name["disagreement"].status == "red" and "up from" in by_name["disagreement"].reason
    assert by_name["error rate"].status == "red"


@pytest.mark.stub_dependency
def test_coming_down_is_never_gated(env):
    shadow_traffic(env)
    move(env, 5)
    traffic(env)
    move(env, 25)
    env[2]["open"] = "ISS-1"
    assert move(env, 5, later=timedelta(0)).share == 5
    assert move(env, 0, later=timedelta(0)).share == 0
    assert served(env, "user-1") == 1


@pytest.mark.stub_dependency
def test_a_full_rollout_can_come_down_but_not_without_an_earlier_version(env, tmp_path):
    with pytest.raises(service.NothingToRollBack):
        store = RuleStore(tmp_path / "solo.db")
        store.create_draft(rule(1), actor="a")
        for status in (RuleStatus.SHADOW, RuleStatus.LIVE):
            store.set_status(RULE_ID, 1, status, actor="a", actor_role="admin", gates_passed=GATES)
        move((store, env[1]), 50)


@pytest.mark.stub_dependency
def test_rollback_succeeds_when_everything_tries_to_block_it(env, monkeypatch):
    shadow_traffic(env)
    move(env, 5)
    traffic(env)
    assert served(env, "user-1") == 2
    env[2]["open"] = "ISS-0007"

    def refuse(*_a, **_k):
        raise RuntimeError("a gate tried to block rollback")

    for name in ("check_issues", "read_monitors", "_why_not_up", "_promotion_blocks",
                 "shadow_result", "gate2_state"):  # fmt: skip
        monkeypatch.setattr(service, name, refuse)
    restored = back(env, issue_id="ISS-0007")
    assert (restored.version, restored.status, restored.share) == (1, RuleStatus.LIVE, 100)
    assert env[0].get_version(RULE_ID, 2).status == RuleStatus.RETIRED
    assert served(env, "user-1") == 1


@pytest.mark.stub_dependency
def test_rollback_writes_one_event_with_who_why_and_the_issue(env):
    move(env, 5)
    before = len(env[0].list_audit(RULE_ID))
    back(env, issue_id="ISS-0007", reason="Collateral demanded below 25L")
    new = env[0].list_audit(RULE_ID)[before:]
    assert [e["action"] for e in new] == ["rollout.rollback"]
    assert new[0]["actor"] == "Admin"
    assert "ISS-0007" in new[0]["detail"] and "Collateral demanded" in new[0]["detail"]
    assert env[0].verify_audit_chain() == (True, None)


@pytest.mark.stub_dependency
@pytest.mark.parametrize("operation", ["promote", "rollback"])
def test_promotion_and_rollback_are_one_transaction(env, monkeypatch, operation):
    if operation == "rollback":
        move(env, 5)
    before = [(v.version, v.status, v.share) for v in env[0].list_versions(RULE_ID)]

    def fail(*_a, **_k):
        raise RuntimeError("audit write failed")

    monkeypatch.setattr(env[0], "_append_audit", fail)
    with pytest.raises(RuntimeError):
        move(env, 5) if operation == "promote" else back(env)
    assert [(v.version, v.status, v.share) for v in env[0].list_versions(RULE_ID)] == before


@pytest.mark.stub_dependency
def test_rollback_without_an_earlier_version_says_so(env):
    with pytest.raises(service.NothingToRollBack):
        back(env)


@pytest.mark.stub_dependency
def test_a_stale_stage_change_is_refused(env):
    move(env, 5)
    with pytest.raises(IllegalTransition, match="in the meantime"):
        env[0].set_share(
            RULE_ID, 2, share=50, expected_share=25, actor="a", actor_role="admin", reason=""
        )


@pytest.mark.stub_dependency
def test_a_store_that_cannot_roll_back_cannot_start_a_rollout(env, monkeypatch):
    monkeypatch.delattr(RuleStore, "rollback_live")
    with pytest.raises(RolloutUnavailable):
        move(env, 5)
    assert env[0].get_live(RULE_ID).version == 1


@pytest.mark.stub_dependency
def test_a_store_with_the_right_names_but_other_inputs_is_not_trusted(env, tmp_path, monkeypatch):
    store = RuleStore(tmp_path / "rules.db")
    assert supports_rollout(store)
    monkeypatch.setattr(type(store), "rollback_live", lambda self, rule_id: None)
    assert not supports_rollout(store)


def test_nothing_in_the_package_can_advance_by_itself():
    """No timers, schedulers or threads that could change a stage."""
    banned = {"sched", "asyncio", "time", "signal", "apscheduler", "celery"}
    names = {"sleep", "Timer", "Thread", "schedule", "cron", "call_later"}
    for path in Path(service.__file__).parent.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                assert not banned & {a.name for a in node.names}, path
            if isinstance(node, ast.ImportFrom):
                assert node.module not in banned, path
            word = getattr(node, "attr", None) or getattr(node, "id", None)
            assert word not in names, path
