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

    # tasks/get returns the same task with history
    r_get = client.post(
        "/a2a",
        json={"jsonrpc": "2.0", "id": 3, "method": "tasks/get", "params": {"id": task["id"]}},
    )
    assert r_get.status_code == 200
    assert r_get.json()["result"]["id"] == task["id"]
    assert len(r_get.json()["result"]["history"]) >= 1
