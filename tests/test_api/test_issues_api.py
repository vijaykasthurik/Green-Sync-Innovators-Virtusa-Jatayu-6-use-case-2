"""API auth tests for /api/issues (401 unauthenticated, 403 wrong role, 201/200 authorised)."""

from __future__ import annotations

from pathlib import Path

from src.api import issues as issues_api
from src.audit.c6 import AuditLog
from src.issues import IssueStore, set_default_store
from tests.test_api.conftest import login


def test_issues_api_requires_auth_and_admin_for_actions(client, tmp_path: Path):
    audit = AuditLog(db_path=tmp_path / "audit.db")
    store = IssueStore(
        db_path=tmp_path / "issues.db",
        log_path=tmp_path / "issues_chain.jsonl",
        audit_log=audit,
        trace_id="test-issues-api",
    )
    set_default_store(store)
    issues_api.set_issue_store(store)
    issues_api.set_rollback_caller(None)
    try:
        payload = {
            "user_id": "user-3",
            "rule_id": "RULE-MSE-COLLATERAL-01",
            "rule_version": 8,
            "stage": 25,
            "severity": "critical",
            "description": "Collateral demanded below limit",
        }

        # Unauthenticated calls MUST return 401
        assert client.get("/api/issues").status_code == 401
        assert client.get("/api/issues/ISS-0001").status_code == 401
        assert client.post("/api/issues", json=payload).status_code == 401
        assert (
            client.patch(
                "/api/issues/ISS-0001/action",
                json={"action": "acknowledge", "reason": "nope"},
            ).status_code
            == 401
        )

        # Signed-in analyst CAN report an issue (201) and read queue (200)
        analyst_csrf = login(client, "analyst")
        created = client.post(
            "/api/issues",
            json=payload,
            headers={"X-CSRF-Token": analyst_csrf},
        )
        assert created.status_code == 201
        issue_id = created.json()["issue_id"]
        assert client.get("/api/issues").status_code == 200
        assert client.get(f"/api/issues/{issue_id}").status_code == 200

        # Analyst trying to close/action a critical issue MUST return 403
        forbidden = client.patch(
            f"/api/issues/{issue_id}/action",
            json={"action": "acknowledge", "reason": "unauthorized"},
            headers={"X-CSRF-Token": analyst_csrf},
        )
        assert forbidden.status_code == 403
        assert store.get(issue_id).status == "open"

        # Approver (still not admin) MUST return 403
        approver_csrf = login(client, "approver")
        forbidden_approver = client.patch(
            f"/api/issues/{issue_id}/action",
            json={"action": "acknowledge", "reason": "unauthorized"},
            headers={"X-CSRF-Token": approver_csrf},
        )
        assert forbidden_approver.status_code == 403

        # Admin CAN acknowledge (200)
        admin_csrf = login(client, "admin")
        # A client cannot say who acted: a spoofed actor is refused and nothing changes.
        spoofed = client.patch(
            f"/api/issues/{issue_id}/action",
            json={"action": "acknowledge", "reason": "Investigating", "actor": "someone-else"},
            headers={"X-CSRF-Token": admin_csrf},
        )
        assert spoofed.status_code == 422
        assert store.get(issue_id).status == "open"

        ok = client.patch(
            f"/api/issues/{issue_id}/action",
            json={"action": "acknowledge", "reason": "Investigating"},
            headers={"X-CSRF-Token": admin_csrf},
        )
        assert ok.status_code == 200
        assert ok.json()["status"] == "acknowledged"
        # The user's id, not their email.
        assert ok.json()["actioned_by"] == client.get("/api/auth/me").json()["user"]["id"]
        assert audit.verify_chain() is True
    finally:
        issues_api.set_issue_store(None)
        issues_api.set_rollback_caller(None)
        set_default_store(None)
        store.close()
        audit.close()
