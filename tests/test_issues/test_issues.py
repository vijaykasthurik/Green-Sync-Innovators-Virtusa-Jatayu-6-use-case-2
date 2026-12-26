"""Tests for Milestone D2: issue reporting, ChainedLog integrity, and no auto-rollback."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api import issues as issues_api
from src.api.auth import SessionCtx, User, current_session
from src.audit.c6 import AuditLog
from src.issues import IssueCreate, IssueStore, has_open_critical, set_default_store


@pytest.fixture()
def issue_env(tmp_path):
    audit = AuditLog(db_path=tmp_path / "audit.db")
    store = IssueStore(
        db_path=tmp_path / "issues.db",
        log_path=tmp_path / "issues_chain.jsonl",
        audit_log=audit,
        trace_id="test-issues",
    )
    set_default_store(store)
    issues_api.set_issue_store(store)
    issues_api.set_rollback_caller(None)
    app = FastAPI()
    app.include_router(issues_api.router)
    app.dependency_overrides[current_session] = lambda: SessionCtx(
        user=User(id="u-admin", email="admin@bank.test", name="Admin", role="admin"),
        csrf="test-csrf",
    )
    client = TestClient(app)
    yield client, store, audit
    issues_api.set_issue_store(None)
    issues_api.set_rollback_caller(None)
    set_default_store(None)
    store.close()
    audit.close()


def test_has_open_critical_default_when_unconfigured():
    set_default_store(None)
    assert has_open_critical("RULE-MSE-COLLATERAL-01", 8) == (False, None)


def test_report_issue_arms_without_auto_rollback_and_audits(issue_env):
    client, store, audit = issue_env
    called = []
    issues_api.set_rollback_caller(lambda *a: called.append(a) or {"ok": True})

    r = client.post(
        "/api/issues",
        json={
            "user_id": "user-3",
            "rule_id": "RULE-MSE-COLLATERAL-01",
            "rule_version": 8,
            "stage": 25,
            "severity": "critical",
            "description": "Collateral demanded below updated limit",
        },
    )
    assert r.status_code == 201
    created = r.json()
    assert created["status"] == "open"
    assert created["armed"] is True
    assert created["rule_id"] == "RULE-MSE-COLLATERAL-01"
    assert created["rule_version"] == 8
    assert created["stage"] == 25

    # Critical issue never triggers rollback automatically
    assert called == []

    # Gate helper blocks rollout while open critical exists
    assert has_open_critical("RULE-MSE-COLLATERAL-01", 8) == (True, created["issue_id"])
    assert has_open_critical("RULE-MSE-COLLATERAL-01", 7) == (False, None)

    # Admin queue reports armed=true
    q = client.get("/api/issues?status=open")
    assert q.status_code == 200
    assert q.json()["armed"] is True
    assert q.json()["open_critical_count"] == 1

    # Audit log recorded issue.reported and chain verifies
    events = audit.list_events("test-issues")
    assert any(e["action"] == "issue.reported" for e in events)
    assert audit.verify_chain() is True
    assert store.verify_chain() == (True, None)


def test_acknowledge_keeps_gate_armed_and_audits_actor(issue_env):
    client, store, audit = issue_env
    created = client.post(
        "/api/issues",
        json={
            "user_id": "user-3",
            "rule_id": "RULE-MSE-COLLATERAL-01",
            "rule_version": 8,
            "stage": 25,
            "severity": "critical",
            "description": "Collateral mismatch reported",
        },
    ).json()

    r = client.patch(
        f"/api/issues/{created['issue_id']}/action",
        json={"action": "acknowledge", "reason": "Investigating branch case"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "acknowledged"
    assert body["actioned_by"] == "u-admin"
    assert body["armed"] is True
    assert has_open_critical("RULE-MSE-COLLATERAL-01", 8) == (True, created["issue_id"])

    events = audit.list_events("test-issues")
    actioned = [e for e in events if e["action"] == "issue.actioned"]
    assert len(actioned) == 1
    assert actioned[0]["actor"] == "u-admin"
    assert audit.verify_chain() is True
    assert store.verify_chain() == (True, None)


def test_rollback_action_calls_external_endpoint_and_returns_503_if_missing(issue_env):
    client, store, audit = issue_env
    created = client.post(
        "/api/issues",
        json={
            "user_id": "user-3",
            "rule_id": "RULE-MSE-COLLATERAL-01",
            "rule_version": 8,
            "stage": 25,
            "severity": "critical",
            "description": "Wrong threshold applied",
        },
    ).json()

    # Without Sudharsan's rollback endpoint wired, returns 503 and leaves issue open
    missing = client.patch(
        f"/api/issues/{created['issue_id']}/action",
        json={"action": "roll_back", "reason": "Confirmed defect"},
    )
    assert missing.status_code == 503
    assert store.get(created["issue_id"]).status == "open"

    # With rollback caller wired, delegates to it and marks issue rolled_back
    calls: list[tuple[str, str, str, str]] = []

    def _fake_rollback(rule_id: str, reason: str, actor: str, issue_id: str):
        calls.append((rule_id, reason, actor, issue_id))
        return {"ok": True}

    issues_api.set_rollback_caller(_fake_rollback)
    ok = client.patch(
        f"/api/issues/{created['issue_id']}/action",
        json={"action": "roll_back", "reason": "Confirmed defect"},
    )
    assert ok.status_code == 200
    assert ok.json()["status"] == "rolled_back"
    assert calls == [
        ("RULE-MSE-COLLATERAL-01", "Confirmed defect", "u-admin", created["issue_id"])
    ]
    assert store.verify_chain() == (True, None)
    assert audit.verify_chain() is True


def test_tampering_with_chained_log_is_detected(issue_env):
    _, store, _ = issue_env
    store.report(
        IssueCreate(
            user_id="user-1",
            rule_id="RULE-MSE-COLLATERAL-01",
            rule_version=8,
            stage=5,
            severity="high",
            description="Original description",
        )
    )
    assert store.verify_chain() == (True, None)

    lines = store.log_path.read_text(encoding="utf-8").splitlines()
    rec = json.loads(lines[0])
    rec["description"] = "Tampered description"
    lines[0] = json.dumps(rec)
    store.log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    ok, broken_idx = store.verify_chain()
    assert ok is False
    assert broken_idx == 0


def test_issue_requires_rule_id_version_and_stage(issue_env):
    client, _, _ = issue_env
    r = client.post(
        "/api/issues",
        json={
            "user_id": "user-1",
            "rule_id": "RULE-MSE-COLLATERAL-01",
            "rule_version": 8,
            # missing stage
            "severity": "low",
            "description": "Missing stage must fail validation",
        },
    )
    assert r.status_code == 422


def test_issue_404_on_unknown_id(issue_env):
    client, _, _ = issue_env
    assert client.get("/api/issues/ISS-9999").status_code == 404
    assert (
        client.patch(
            "/api/issues/ISS-9999/action",
            json={"action": "hold", "reason": "N/A"},
        ).status_code
        == 404
    )


def test_no_automatic_rollback_trigger_in_src_issues():
    """Static guard: nothing in src/issues/ invokes a rollback automatically."""
    issues_dir = Path(__file__).resolve().parents[2] / "src" / "issues"
    forbidden = [
        re.compile(r"\btrigger_rollback\b"),
        re.compile(r"\bauto_rollback\b"),
        re.compile(r"/rollback\b"),
        re.compile(r"\bhttpx\."),
        re.compile(r"\brequests\."),
    ]
    for py in issues_dir.rglob("*.py"):
        text = py.read_text(encoding="utf-8")
        for pat in forbidden:
            assert pat.search(text) is None, (
                f"Forbidden auto-rollback pattern {pat.pattern} in {py}"
            )


def test_list_open_issues_summary_returns_open_items_and_raises_when_uninitialised(issue_env):
    from src.issues.store import list_open_issues_summary

    _, store, _ = issue_env

    # Raises when no default store is registered so admin dashboard shows reason, not []
    set_default_store(None)
    with pytest.raises(RuntimeError, match="not initialised"):
        list_open_issues_summary()

    set_default_store(store)
    assert list_open_issues_summary() == []

    store.report(
        IssueCreate(
            user_id="user-1",
            rule_id="RULE-MSE-COLLATERAL-01",
            rule_version=8,
            stage=5,
            severity="low",
            description="Minor UI typo",
        )
    )
    crit = store.report(
        IssueCreate(
            user_id="user-2",
            rule_id="RULE-MSE-COLLATERAL-01",
            rule_version=8,
            stage=25,
            severity="critical",
            description="Collateral demanded below threshold",
        )
    )
    store.record_action(
        crit.issue_id,
        action="acknowledge",
        reason="Investigating",
        actor="admin:me",
    )
    open_items = list_open_issues_summary()
    assert len(open_items) == 2
    by_user = {item["user_id"]: item for item in open_items}
    assert by_user["user-1"]["status"] == "open"
    assert by_user["user-2"]["status"] == "acknowledged"
    assert by_user["user-2"]["armed"] is True
    assert set(open_items[0].keys()) >= {"issue_id", "user_id", "severity", "description", "status"}


def test_held_critical_blocks_stage_and_resolved_releases(issue_env):
    from src.issues.store import has_open_critical

    client, store, audit = issue_env
    set_default_store(store)
    created = client.post(
        "/api/issues",
        json={
            "user_id": "user-9",
            "rule_id": "RULE-MSE-COLLATERAL-01",
            "rule_version": 8,
            "stage": 5,
            "severity": "critical",
            "description": "Critical issue under investigation",
        },
    ).json()
    iid = created["issue_id"]
    assert has_open_critical("RULE-MSE-COLLATERAL-01", 8) == (True, iid)

    # Acknowledge keeps the critical issue armed
    r_ack = client.patch(
        f"/api/issues/{iid}/action",
        json={"action": "acknowledge", "reason": "Seen, investigating"},
    )
    assert r_ack.status_code == 200
    assert r_ack.json()["status"] == "acknowledged"
    assert r_ack.json()["armed"] is True
    assert has_open_critical("RULE-MSE-COLLATERAL-01", 8) == (True, iid)

    # Hold keeps the critical issue open and armed (must NOT lift rollout block)
    r_hold = client.patch(
        f"/api/issues/{iid}/action",
        json={"action": "hold", "reason": "Keeping open pending root cause"},
    )
    assert r_hold.status_code == 200
    assert r_hold.json()["status"] == "held"
    assert r_hold.json()["armed"] is True
    assert has_open_critical("RULE-MSE-COLLATERAL-01", 8) == (True, iid)
    q_held = client.get("/api/issues").json()
    assert q_held["armed"] is True
    assert q_held["open_critical_count"] == 1

    # Resolve explicitly closes the issue and releases the rollout block
    r_res = client.patch(
        f"/api/issues/{iid}/action",
        json={"action": "resolve", "reason": "Root cause fixed and verified"},
    )
    assert r_res.status_code == 200
    assert r_res.json()["status"] == "resolved"
    assert r_res.json()["armed"] is False
    assert has_open_critical("RULE-MSE-COLLATERAL-01", 8) == (False, None)
    q_res = client.get("/api/issues").json()
    assert q_res["armed"] is False
    assert q_res["open_critical_count"] == 0
    assert store.verify_chain() == (True, None)
    assert audit.verify_chain() is True
