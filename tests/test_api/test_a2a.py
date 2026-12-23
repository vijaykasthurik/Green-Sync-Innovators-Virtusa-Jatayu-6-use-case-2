"""Tests for the A2A Agent Card and authenticated JSON-RPC 2.0 endpoint."""

from __future__ import annotations

import base64
import json

import pymupdf

from src.api.sanitize import forbidden_terms
from tests.test_api.conftest import login

REQUIRED_CARD_FIELDS = (
    "name",
    "description",
    "supportedInterfaces",
    "version",
    "capabilities",
    "defaultInputModes",
    "defaultOutputModes",
    "skills",
)


def test_agent_card_public_and_json(client):
    r = client.get("/.well-known/agent-card.json")
    assert r.status_code == 200
    ct = r.headers.get("content-type", "")
    assert "application/json" in ct
    assert "text/html" not in ct
    assert "<html" not in r.text.lower()

    card = r.json()
    for field in REQUIRED_CARD_FIELDS:
        assert field in card, f"missing required field: {field}"

    assert isinstance(card["supportedInterfaces"], list) and len(card["supportedInterfaces"]) == 1
    iface = card["supportedInterfaces"][0]
    assert iface["protocolBinding"] == "JSONRPC"
    assert iface["protocolVersion"] == "1.0"
    assert iface["url"].endswith("/a2a")

    skills = card["skills"]
    assert len(skills) == 8
    ids = [s["id"] for s in skills]
    assert len(set(ids)) == 8

    # Honesty rule: streaming is false because message/stream is not implemented
    assert card["capabilities"]["streaming"] is False
    assert card["capabilities"]["pushNotifications"] is False
    assert card["capabilities"]["stateTransitionHistory"] is True


def test_agent_card_no_forbidden_terms(client):
    r = client.get("/.well-known/agent-card.json")
    assert r.status_code == 200
    text = json.dumps(r.json()).lower()
    leaked = [t for t in forbidden_terms() if t.lower() in text]
    assert leaked == [], f"forbidden terms leaked in agent card: {leaked}"


def test_a2a_requires_auth(client):
    r = client.post(
        "/a2a",
        json={"jsonrpc": "2.0", "id": 1, "method": "tasks/get", "params": {"id": "x"}},
    )
    assert r.status_code in (401, 403)


def test_a2a_malformed_json_and_invalid_request(client):
    login(client, "analyst")
    r_parse = client.post(
        "/a2a",
        content="{not valid json",
        headers={"content-type": "application/json"},
    )
    assert r_parse.json()["error"]["code"] == -32700

    r_inv = client.post("/a2a", json={"hello": "world"})
    assert r_inv.json()["error"]["code"] == -32600


def test_a2a_tasks_get_unknown_returns_jsonrpc_error(client):
    login(client, "analyst")
    r = client.post(
        "/a2a",
        json={"jsonrpc": "2.0", "id": 7, "method": "tasks/get", "params": {"id": "r-nonexistent"}},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["id"] == 7
    assert "error" in body and body["error"]["code"] == -32001


def _sample_pdf_bytes() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    for i in range(12):
        page.insert_text(
            (72, 72 + i * 24),
            f"{i + 1}. Sample Reserve Bank of India regulatory circular clause "
            "regarding collateral-free lending limits for MSE borrowers.",
        )
    out = doc.tobytes()
    doc.close()
    return out


def test_a2a_message_send_starts_run_and_returns_task_id(client):
    login(client, "analyst")
    pdf_bytes = _sample_pdf_bytes()
    b64 = base64.b64encode(pdf_bytes).decode("ascii")
    r = client.post(
        "/a2a",
        json={
            "jsonrpc": "2.0",
            "id": 2,
            "method": "message/send",
            "params": {
                "message": {
                    "role": "user",
                    "parts": [
                        {
                            "kind": "file",
                            "file": {
                                "name": "rbi_digital.pdf",
                                "mimeType": "application/pdf",
                                "bytes": b64,
                            },
                        }
                    ],
                }
            },
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert "result" in body, body
    task = body["result"]
    assert task["id"].startswith("r-")
    assert task["status"]["state"] == "submitted"

    # tasks/get returns the same task with full history metadata
    r_get = client.post(
        "/a2a",
        json={"jsonrpc": "2.0", "id": 3, "method": "tasks/get", "params": {"id": task["id"]}},
    )
    assert r_get.status_code == 200
    res = r_get.json()["result"]
    assert res["id"] == task["id"]
    assert len(res["history"]) >= 1
    assert res["historyTotal"] == len(res["history"])
    assert res["historyTruncated"] is False


def _send_pdf(client, pdf_bytes: bytes, req_id: int = 10, allow_duplicate: bool = False):
    b64 = base64.b64encode(pdf_bytes).decode("ascii")
    params = {
        "message": {
            "role": "user",
            "parts": [
                {
                    "kind": "file",
                    "file": {
                        "name": "rbi_test.pdf",
                        "mimeType": "application/pdf",
                        "bytes": b64,
                    },
                }
            ],
        }
    }
    if allow_duplicate:
        params["allowDuplicate"] = True
    return client.post(
        "/a2a",
        json={"jsonrpc": "2.0", "id": req_id, "method": "message/send", "params": params},
    )


def _as_below_analyst(monkeypatch):
    from src.api import auth

    orig_get = auth.PROVIDER.get

    def fake_get(user_id: str):
        u = orig_get(user_id)
        if u is None:
            return None
        return auth.User(id=u.id, email=u.email, name=u.name, role="viewer")  # type: ignore[arg-type]

    monkeypatch.setattr(auth.PROVIDER, "get", fake_get)


def test_below_analyst_denied_on_message_send_new_run(client, monkeypatch):
    login(client, "analyst")
    _as_below_analyst(monkeypatch)
    r = _send_pdf(client, _sample_pdf_bytes())
    assert r.status_code == 403
    assert r.json()["error"]["code"] == -32003


def test_below_analyst_denied_on_tasks_cancel(client, monkeypatch):
    login(client, "analyst")
    _as_below_analyst(monkeypatch)
    r = client.post(
        "/a2a",
        json={"jsonrpc": "2.0", "id": 20, "method": "tasks/cancel", "params": {"id": "r-any"}},
    )
    assert r.status_code == 403
    assert r.json()["error"]["code"] == -32003


def test_below_analyst_can_still_call_tasks_get(client, monkeypatch):
    login(client, "analyst")
    _as_below_analyst(monkeypatch)
    r = client.post(
        "/a2a",
        json={
            "jsonrpc": "2.0",
            "id": 21,
            "method": "tasks/get",
            "params": {"id": "r-nonexistent"},
        },
    )
    assert r.status_code == 200
    assert r.json()["error"]["code"] == -32001


def test_a2a_start_check_writes_actions_log(client):
    from src.api import readmodels

    login(client, "analyst")
    r = _send_pdf(client, _sample_pdf_bytes())
    assert r.status_code == 200
    run_id = r.json()["result"]["id"]
    entries = list(readmodels.actions_log().iter_raw())
    matched = [e for e in entries if e.get("run_id") == run_id and e.get("action") == "start_check"]
    assert len(matched) == 1
    rec = matched[0]
    for key in ("ts", "user_id", "user_name", "action", "detail", "run_id"):
        assert key in rec


def test_unmapped_status_is_not_reported_as_failed(client, monkeypatch):
    from src.api import jobs

    login(client, "analyst")
    monkeypatch.setattr(
        jobs,
        "load_job",
        lambda _rid: {
            "run_id": _rid,
            "status": "mystery_state",
            "created_at": "2026-01-01T00:00:00Z",
        },
    )
    r = client.post(
        "/a2a",
        json={"jsonrpc": "2.0", "id": 30, "method": "tasks/get", "params": {"id": "r-mystery"}},
    )
    assert r.status_code == 200
    body = r.json()
    assert "error" in body
    assert "mystery_state" in body["error"]["message"]
    assert "failed" not in body["error"]["message"].lower()


def test_duplicate_file_rejected_and_allow_duplicate_overrides(client):
    login(client, "analyst")
    pdf = _sample_pdf_bytes()
    r1 = _send_pdf(client, pdf, req_id=40)
    assert r1.status_code == 200
    first_id = r1.json()["result"]["id"]

    r2 = _send_pdf(client, pdf, req_id=41, allow_duplicate=False)
    assert r2.status_code == 409
    err = r2.json()["error"]
    assert err["data"]["code"] == "duplicate"
    assert err["data"]["run_id"] == first_id

    r3 = _send_pdf(client, pdf, req_id=42, allow_duplicate=True)
    assert r3.status_code == 200
    assert r3.json()["result"]["id"] != first_id

