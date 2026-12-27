"""The administrator's pages: the account list, and delete against withdraw."""

from __future__ import annotations

from src.api import readmodels
from src.api.policies import _store
from tests.test_api.conftest import login

PDF = b"%PDF-1.4\n" + b"specimen " * 40


def _stored(name: str, body: bytes = PDF) -> str:
    entry, _ = _store().register_upload(
        body, name=name, filename=f"{name}.pdf", uploaded_by="test", make_active=True
    )
    return entry.sha256


def test_accounts_are_listed_without_their_password_hashes(client):
    login(client, "admin")
    users = client.get("/api/admin/users").json()["users"]
    assert {"admin@bank.test", "analyst@bank.test"} <= {u["email"] for u in users}
    assert all(set(u) == {"id", "email", "name", "role", "active"} for u in users)


def test_only_an_admin_may_list_accounts(client):
    login(client, "approver")
    assert client.get("/api/admin/users").status_code == 403


def test_withdraw_keeps_the_policy_and_delete_removes_it(client):
    kept = _stored("kept")
    gone = _stored("gone", PDF + b"second")
    login(client, "admin")

    assert client.post(f"/api/admin/policies/{kept}/withdraw").status_code == 200
    assert client.delete(f"/api/admin/policies/{gone}").status_code == 200

    listed = {p["sha256"]: p["status"] for p in client.get("/api/admin/policies").json()["policies"]}
    assert listed == {kept: "withdrawn"}
    assert _store().pdf_path(kept).is_file()
    assert not _store().policy_dir(gone).exists()
    assert client.get(f"/api/admin/policies/{gone}/detail").status_code == 404

    events = [e for e in readmodels.actions_log().iter_raw() if e["action"] == "policy_deleted"]
    assert len(events) == 1 and gone in events[0]["detail"] and events[0]["user_id"]
