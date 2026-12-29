"""Tests for the A2A Agent Card and authenticated JSON-RPC 2.0 endpoint."""

from __future__ import annotations

import base64
import json

import pymupdf
import pytest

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
    assert len(skills) == 14
    ids = [s["id"] for s in skills]
    assert len(set(ids)) == 14

    # Streaming is genuinely implemented via message/stream (SSE)
    assert card["capabilities"]["streaming"] is True
    assert card["capabilities"]["pushNotifications"] is False
    assert card["capabilities"]["stateTransitionHistory"] is True

    # Both bearerAuth and sessionCookie are declared side by side
    assert "bearerAuth" in card["securitySchemes"]
    assert card["securitySchemes"]["bearerAuth"]["scheme"] == "bearer"
    assert "sessionCookie" in card["securitySchemes"]

    assert card["version"] == "1.2.1"
    ingest = next(s for s in skills if s["id"] == "document_ingest_ocr")
    examples = [json.loads(ex) for ex in ingest["examples"]]
    assert any(
        ex["params"]["message"]["parts"][0].get("raw") == "<base64-encoded-pdf-bytes>"
        for ex in examples
    )
    assert any(
        "raw.githubusercontent.com" in ex["params"]["message"]["parts"][0].get("url", "")
        for ex in examples
    )
    assert any(
        ex["method"] == "SendStreamingMessage"
        and "github.com" in ex["params"]["message"]["parts"][0].get("text", "")
        for ex in examples
    )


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


def test_duplicate_file_returns_the_earlier_task_unless_allowed(client):
    login(client, "analyst")
    pdf = _sample_pdf_bytes()
    r1 = _send_pdf(client, pdf, req_id=40)
    assert r1.status_code == 200
    first_id = r1.json()["result"]["id"]

    r2 = _send_pdf(client, pdf, req_id=41, allow_duplicate=False)
    assert r2.status_code == 200
    assert r2.json()["result"]["id"] == first_id
    assert r2.json()["result"]["metadata"]["duplicate"] is True

    r3 = _send_pdf(client, pdf, req_id=42, allow_duplicate=True)
    assert r3.status_code == 200
    assert r3.json()["result"]["id"] != first_id


# ---------------------------------------------------------------------- Bearer auth tests


def test_bearer_auth_good_bad_missing_and_expired(client, monkeypatch):
    monkeypatch.setenv("A2A_BEARER_TOKEN", "test-secret-token-xyz")
    monkeypatch.setenv("A2A_BEARER_TOKEN_EXPIRES_AT", "2027-06-30T23:59:59Z")
    monkeypatch.setenv("A2A_BEARER_ROLE", "analyst")

    # Wrong token -> 401 JSON-RPC error, never echoes secret
    r_bad = client.post(
        "/a2a",
        headers={"Authorization": "Bearer wrong-token"},
        json={"jsonrpc": "2.0", "id": 100, "method": "tasks/get", "params": {"id": "r-nope"}},
    )
    assert r_bad.status_code == 401
    assert r_bad.json()["error"]["code"] == -32001
    assert "test-secret-token-xyz" not in r_bad.text
    assert "wrong-token" not in r_bad.text

    # Malformed header -> 401 JSON-RPC error
    r_mal = client.post(
        "/a2a",
        headers={"Authorization": "Basic abc123"},
        json={"jsonrpc": "2.0", "id": 101, "method": "tasks/get", "params": {"id": "r-nope"}},
    )
    assert r_mal.status_code == 401
    assert r_mal.json()["error"]["code"] == -32001

    # Good token -> 200 JSON-RPC (no cookie or CSRF needed)
    r_ok = client.post(
        "/a2a",
        headers={"Authorization": "Bearer test-secret-token-xyz"},
        json={"jsonrpc": "2.0", "id": 102, "method": "tasks/get", "params": {"id": "r-nope"}},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["error"]["code"] == -32001

    # Expired token -> 401 JSON-RPC error
    monkeypatch.setenv("A2A_BEARER_TOKEN_EXPIRES_AT", "2020-01-01T00:00:00Z")
    r_exp = client.post(
        "/a2a",
        headers={"Authorization": "Bearer test-secret-token-xyz"},
        json={"jsonrpc": "2.0", "id": 103, "method": "tasks/get", "params": {"id": "r-nope"}},
    )
    assert r_exp.status_code == 401
    assert "expired" in r_exp.json()["error"]["message"].lower()


def test_bearer_token_is_not_a_role(client, monkeypatch):
    monkeypatch.setenv("A2A_BEARER_TOKEN", "viewer-token-123")
    monkeypatch.setenv("A2A_BEARER_ROLE", "viewer")
    r = client.post(
        "/a2a",
        headers={"Authorization": "Bearer viewer-token-123"},
        json={"jsonrpc": "2.0", "id": 110, "method": "tasks/cancel", "params": {"id": "r-any"}},
    )
    assert r.status_code == 403
    assert r.json()["error"]["code"] == -32003


def test_bearer_skill_query_returns_json_and_telemetry(client, monkeypatch):
    monkeypatch.setenv("A2A_BEARER_TOKEN", "analyst-token-456")
    monkeypatch.setenv("A2A_BEARER_ROLE", "analyst")
    r = client.post(
        "/a2a",
        headers={"Authorization": "Bearer analyst-token-456"},
        json={
            "jsonrpc": "2.0",
            "id": 120,
            "method": "message/send",
            "params": {"skill": "rule_registry_and_drafts", "action": "list"},
        },
    )
    assert r.status_code == 200
    msg = r.json()["result"]["message"]
    parts = {p["kind"]: p for p in msg["parts"]}
    assert "text" in parts and "data" in parts
    tel = msg["metadata"]["telemetry"]
    assert isinstance(tel["duration_ms"], int) and tel["duration_ms"] >= 0
    # No LLM ran on a read-only registry call -> unavailable fields must be omitted, not 0
    assert "input_tokens" not in tel
    assert "output_tokens" not in tel
    assert "estimated_cost_usd" not in tel


def test_a2a_message_stream_sse(client, monkeypatch):
    monkeypatch.setenv("A2A_BEARER_TOKEN", "stream-token-789")
    monkeypatch.setenv("A2A_BEARER_ROLE", "analyst")
    r = client.post(
        "/a2a",
        headers={"Authorization": "Bearer stream-token-789"},
        json={
            "jsonrpc": "2.0",
            "id": 130,
            "method": "message/stream",
            "params": {"skill": "rulebook_monitoring", "action": "entries"},
        },
    )
    assert r.status_code == 200
    assert "text/event-stream" in r.headers.get("content-type", "")
    frames = [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")]
    assert len(frames) >= 3
    final = frames[-1]["result"]["statusUpdate"]
    assert final["final"] is True
    assert final["state"] == "completed"
    assert isinstance(final["metadata"]["telemetry"]["duration_ms"], int)


def test_a2a_telemetry_uses_aliases_by_default(monkeypatch):
    from src.api import a2a, readmodels

    monkeypatch.setattr(
        readmodels,
        "load_artifact",
        lambda _rid: {
            "llm_records": [
                {
                    "slot": "a1",
                    "provider": "bedrock",
                    "model": "openai.gpt-oss-120b",
                    "input_tokens": 100,
                    "output_tokens": 40,
                    "latency_ms": 250,
                    "estimated_cost_usd": 0.001,
                }
            ]
        },
    )
    monkeypatch.setenv("A2A_EXPOSE_MODEL_NAMES", "0")
    tel = a2a._build_telemetry(0.0, run_id="r-1", include_run_llm=True)
    assert tel["input_tokens"] == 100
    assert tel["output_tokens"] == 40
    assert tel["total_tokens"] == 140
    assert tel["llm_calls"] == 1
    assert tel["agents_invoked"] == 1
    assert all("gpt-oss" not in m and "openai" not in m for m in tel["models_used"])
    assert tel["models_used"][0].startswith("service-c/model-")

    monkeypatch.setenv("A2A_EXPOSE_MODEL_NAMES", "1")
    tel_raw = a2a._build_telemetry(0.0, run_id="r-1", include_run_llm=True)
    assert tel_raw["models_used"] == ["openai.gpt-oss-120b"]


def test_telemetry_emits_total_tokens_without_split(monkeypatch):
    from src.api import a2a, readmodels

    monkeypatch.setattr(
        readmodels,
        "load_artifact",
        lambda _rid: {
            "elapsed_ms": 36500,
            "llm_records": [
                {
                    "slot": "a1",
                    "tokens": 2187,
                    "latency_ms": 1716.12,
                    "estimated_cost_usd": 0.0010935,
                },
                {
                    "slot": "a2",
                    "tokens": 1000,
                    "latency_ms": 950.0,
                    "estimated_cost_usd": 0.0005,
                },
            ],
        },
    )
    tel = a2a._build_telemetry(0.0, run_id="r-tok", include_run_llm=True)
    assert tel["total_tokens"] == 3187
    assert "input_tokens" not in tel
    assert "output_tokens" not in tel
    assert tel["duration_ms"] == 36500
    assert tel["agents"][0]["total_tokens"] == 2187
    assert "input_tokens" not in tel["agents"][0]
    assert "output_tokens" not in tel["agents"][0]
    # No artifact['models'] map and no rec['model'] -> omit models_used (never emit slot names).
    assert "models_used" not in tel


def test_telemetry_resolves_models_from_artifact_models_map(monkeypatch):
    from src.api import a2a, readmodels

    monkeypatch.setenv("A2A_EXPOSE_MODEL_NAMES", "0")

    monkeypatch.setattr(
        readmodels,
        "load_artifact",
        lambda _rid: {
            "elapsed_ms": 12000,
            "models": {
                "a1": {"provider": "service-c", "all_resolved": ["model-1ea3cd"]},
                "a2": {"provider": "service-c", "all_resolved": ["model-bd606a"]},
            },
            "llm_records": [
                {"slot": "a1", "tokens": 500, "latency_ms": 1000},
                {"slot": "a2", "tokens": 400, "latency_ms": 900},
            ],
        },
    )
    tel = a2a._build_telemetry(0.0, run_id="r-m", include_run_llm=True)
    assert tel["models_used"] == ["service-c/model-1ea3cd", "service-c/model-bd606a"]
    assert tel["agents"][0]["models_used"] == ["service-c/model-1ea3cd"]
    assert tel["agents"][1]["models_used"] == ["service-c/model-bd606a"]


def test_telemetry_task_omits_duration_when_unmeasured(monkeypatch):
    from src.api import a2a, jobs, readmodels

    monkeypatch.setattr(readmodels, "load_artifact", lambda _rid: {"llm_records": []})
    monkeypatch.setattr(jobs, "load_job", lambda _rid: {"run_id": _rid, "status": "succeeded"})
    tel = a2a._build_telemetry(0.0, run_id="r-nodur", include_run_llm=True)
    assert "duration_ms" not in tel


def test_sanitize_models_used_aliased_only_in_telemetry(monkeypatch):
    from src.api.sanitize import clean_obj

    monkeypatch.setenv("A2A_EXPOSE_MODEL_NAMES", "0")
    # Aliased models_used inside metadata.telemetry (top-level & agents[]) survives.
    safe = clean_obj(
        {
            "metadata": {
                "telemetry": {
                    "models_used": ["service-c/model-abc123", "service-a/model-def456"],
                    "agents": [{"name": "a1", "models_used": ["service-c/model-abc123"]}],
                }
            }
        }
    )
    assert safe["metadata"]["telemetry"]["models_used"] == [
        "service-c/model-abc123",
        "service-a/model-def456",
    ]
    assert safe["metadata"]["telemetry"]["agents"][0]["models_used"] == ["service-c/model-abc123"]

    # Bare slot name or raw model name inside metadata.telemetry is still dropped when flag is off.
    raw_inside = clean_obj(
        {
            "metadata": {
                "telemetry": {
                    "models_used": ["a1"],
                    "agents": [{"name": "a1", "models_used": ["service-c/model-abc123", "gpt-4o"]}],
                }
            }
        }
    )
    assert "models_used" not in raw_inside["metadata"]["telemetry"]
    assert "models_used" not in raw_inside["metadata"]["telemetry"]["agents"][0]

    # Even aliased models_used outside metadata.telemetry is still dropped.
    outside = clean_obj({"result": {"models_used": ["service-c/model-abc123"]}})
    assert "models_used" not in outside["result"]

    # With flag ON: raw model names pass INSIDE metadata.telemetry only.
    monkeypatch.setenv("A2A_EXPOSE_MODEL_NAMES", "1")
    exposed = clean_obj(
        {
            "metadata": {
                "telemetry": {
                    "models_used": ["openai.gpt-oss-120b"],
                    "agents": [{"name": "a1", "models_used": ["openai.gpt-oss-120b"]}],
                }
            }
        }
    )
    assert exposed["metadata"]["telemetry"]["models_used"] == ["openai.gpt-oss-120b"]
    assert exposed["metadata"]["telemetry"]["agents"][0]["models_used"] == ["openai.gpt-oss-120b"]

    # With flag ON: raw model names under models_used OUTSIDE metadata.telemetry are STILL dropped.
    outside_raw = clean_obj({"result": {"models_used": ["openai.gpt-oss-120b"]}})
    assert "models_used" not in outside_raw["result"]


def test_task_telemetry_mirrored_at_both_paths(client, monkeypatch):
    from src.api import jobs, readmodels

    monkeypatch.setenv("A2A_BEARER_TOKEN", "mirror-tok-123")
    monkeypatch.setenv("A2A_BEARER_ROLE", "analyst")
    monkeypatch.setenv("A2A_EXPOSE_MODEL_NAMES", "1")
    monkeypatch.setattr(
        jobs,
        "load_job",
        lambda rid: {"run_id": rid, "status": "succeeded", "created_at": "2026-12-27T00:00:00Z"},
    )
    monkeypatch.setattr(jobs, "read_events", lambda _rid, after=0: [])
    monkeypatch.setattr(
        readmodels,
        "load_artifact",
        lambda _rid: {
            "elapsed_ms": 1234,
            "models": {"a1": {"provider": "service-c", "all_resolved": ["model-1ea3cd"]}},
            "llm_records": [{"slot": "a1", "tokens": 500, "latency_ms": 1000}],
        },
    )
    monkeypatch.setattr(readmodels, "run_summary", lambda *_a, **_kw: {"ok": True})

    r = client.post(
        "/a2a",
        headers={"Authorization": "Bearer mirror-tok-123"},
        json={"jsonrpc": "2.0", "id": 99, "method": "tasks/get", "params": {"id": "r-mirror"}},
    )
    assert r.status_code == 200
    res = r.json()["result"]
    t1 = res["metadata"]["telemetry"]
    t2 = res["task"]["metadata"]["telemetry"]
    assert t1 == t2
    assert t1["models_used"] == ["openai.gpt-oss-120b"]
    assert t1["duration_ms"] == 1234


def _bearer_call(client, monkeypatch, method: str, params: dict):
    monkeypatch.setenv("A2A_BEARER_TOKEN", "test-token")
    return client.post(
        "/a2a",
        headers={"Authorization": "Bearer test-token"},
        json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
    )


@pytest.mark.parametrize(
    ("skill", "action"),
    [
        ("role_overview_and_metrics", "paths"),
        ("role_overview_and_metrics", "rollouts"),
        ("rulebook_monitoring", "updates"),
    ],
)
def test_advertised_list_actions_answer(client, live_rules, monkeypatch, skill, action):
    r = _bearer_call(client, monkeypatch, "message/send", {"skill": skill, "action": action})
    assert r.status_code == 200
    data = r.json()["result"]["message"]["parts"][1]["data"]
    assert isinstance(data["items"], list)
    if action == "paths":
        assert len(data["items"]) == 3
