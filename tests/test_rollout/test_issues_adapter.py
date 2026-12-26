"""The issue list adapter. The last group runs only when the real ``src.issues`` is present."""

from __future__ import annotations

import sys
from types import ModuleType, SimpleNamespace

import pytest

from src.rollout.issues_adapter import NEVER_USED, IssueStatus, check_issues
from tests.lifecycle_helpers import RULE_ID, connect_issue_desk


@pytest.mark.stub_dependency
@pytest.mark.parametrize(
    ("issue", "status", "blocks"),
    [
        ("ISS-0007", IssueStatus.CRITICAL_OPEN, True),
        (None, IssueStatus.NO_CRITICAL, False),
    ],
)
def test_open_and_none_open(monkeypatch, issue, status, blocks):
    connect_issue_desk(monkeypatch, issue)
    found = check_issues(RULE_ID, 2)
    assert (found.status, found.blocks, found.issue_id) == (status, blocks, issue)


def fake(monkeypatch, store, answer=(False, None)):
    module = ModuleType("src.issues")
    module.get_default_store = lambda: store
    module.has_open_critical = lambda *_a, **_k: answer
    monkeypatch.setitem(sys.modules, "src.issues", module)


def store_with(chain=(True, None), events=1, rows=1):
    return SimpleNamespace(
        verify_chain=lambda: chain,
        iter_events=lambda: [{"event": "issue.reported"}] * events,
        list=lambda: ["row"] * rows,
    )


@pytest.mark.stub_dependency
@pytest.mark.parametrize(
    ("store", "answer", "words"),
    [
        (None, (False, None), "not set up"),
        (store_with(chain=(False, 3)), (False, None), "altered"),
        (store_with(events=2, rows=0), (False, None), "do not match"),
        (store_with(), (None, None), "not clear"),
        (store_with(), (False, "ISS-1"), "not clear"),
        (store_with(), None, "could not be read"),
    ],
)
def test_anything_short_of_a_clear_answer_is_unknown_and_blocks(monkeypatch, store, answer, words):
    fake(monkeypatch, store, answer)
    found = check_issues(RULE_ID, 2)
    assert found.status is IssueStatus.UNKNOWN and found.blocks
    assert found.reason.startswith("issue list unavailable") and words in found.reason


def test_a_missing_issue_package_is_unknown(monkeypatch):
    monkeypatch.setitem(sys.modules, "src.issues", None)
    assert check_issues(RULE_ID, 2).status is IssueStatus.UNKNOWN


# ------------------------------------------------------------------ the real issue list


@pytest.fixture()
def real(tmp_path):
    issues = pytest.importorskip("src.issues", reason="the issue list is not merged yet")
    store = issues.IssueStore(tmp_path / "issues.db")
    issues.set_default_store(store)
    yield issues, store
    issues.set_default_store(None)
    store.close()


def report(issues, store, severity, version=2):
    return store.report(
        issues.IssueCreate(
            user_id="user-3", rule_id=RULE_ID, rule_version=version, stage=25,
            severity=severity, description="Collateral demanded below 25L",
        )
    )  # fmt: skip


def test_real_issue_list_open_then_acknowledged_held_then_resolved(real):
    issues, store = real
    report(issues, store, "low")
    assert check_issues(RULE_ID, 2).status is IssueStatus.NO_CRITICAL
    issue = report(issues, store, "critical")
    found = check_issues(RULE_ID, 2)
    assert (found.status, found.issue_id) == (IssueStatus.CRITICAL_OPEN, issue.issue_id)
    assert check_issues(RULE_ID, 1).status is IssueStatus.NO_CRITICAL
    store.record_action(issue.issue_id, action="acknowledge", reason="seen", actor="admin")
    assert check_issues(RULE_ID, 2).status is IssueStatus.CRITICAL_OPEN
    store.record_action(issue.issue_id, action="hold", reason="keeping open", actor="admin")
    assert check_issues(RULE_ID, 2).status is IssueStatus.CRITICAL_OPEN
    store.record_action(issue.issue_id, action="resolve", reason="closed", actor="admin")
    assert check_issues(RULE_ID, 2).status is IssueStatus.NO_CRITICAL


def test_real_issue_list_not_set_up_is_unknown_though_it_says_none_open(real):
    issues, store = real
    report(issues, store, "critical")
    issues.set_default_store(None)
    assert issues.has_open_critical(RULE_ID, 2) == (False, None)  # the false "all clear"
    found = check_issues(RULE_ID, 2)
    assert found.status is IssueStatus.UNKNOWN and "not set up" in found.reason


def test_real_issue_list_never_used_passes_and_says_so(real):
    found = check_issues(RULE_ID, 2)
    assert found.status is IssueStatus.NO_CRITICAL and not found.blocks
    assert found.reason == NEVER_USED and "nothing was ever reported" in found.reason


def test_real_issue_list_that_lost_its_rows_is_unknown(real):
    issues, store = real
    report(issues, store, "critical")
    store._conn.execute("DELETE FROM issues")
    store._conn.commit()
    found = check_issues(RULE_ID, 2)
    assert found.status is IssueStatus.UNKNOWN and "do not match" in found.reason


def test_real_issue_list_closed_is_unknown(real):
    _, store = real
    store.close()
    assert check_issues(RULE_ID, 2).status is IssueStatus.UNKNOWN
