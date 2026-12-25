"""API tests against real recorded backend runs. No external calls are made."""

from __future__ import annotations

import io
import json
import re
import time

import pymupdf
import pytest

from tests.test_api.conftest import PASSWORD, PDFS, login

DIGITAL = "r-00000000000000d1"  # started by "approver"
SCANNED = "r-000000000000005c"  # started by "analyst"


# ------------------------------------------------------------------------- health & auth


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["storage_writable"] is True
    assert r.json()["worker_supervisor_alive"] is True


def test_requires_login(client):
    for path in ("/api/runs", f"/api/runs/{DIGITAL}", "/api/reference", "/api/auth/me"):
        assert client.get(path).status_code == 401


def test_login_logout_and_me(client):
    r = client.post("/api/auth/login", json={"email": "analyst@bank.test", "password": PASSWORD})
    assert r.status_code == 200
    body = r.json()
    assert body["user"]["role"] == "analyst"
    assert "password_hash" not in r.text
    sc = r.headers.get("set-cookie", "")
    assert "HttpOnly" in sc and "SameSite=strict" in sc.replace("Strict", "strict")
    client.headers["x-csrf-token"] = body["csrf"]
    assert client.get("/api/auth/me").json()["user"]["email"] == "analyst@bank.test"
    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/auth/me").status_code == 401


def test_bad_password(client):
    r = client.post("/api/auth/login", json={"email": "analyst@bank.test", "password": "nope"})
    assert r.status_code == 401
    assert r.json()["message"] == "That e-mail and password do not match."
    r = client.post("/api/auth/login", json={"email": "ghost@bank.test", "password": "nope"})
    assert r.status_code == 401


def test_login_rate_limited(client):
    codes = [
        client.post(
            "/api/auth/login", json={"email": "analyst@bank.test", "password": "x"}
        ).status_code
        for _ in range(12)
    ]
    assert 429 in codes


def test_login_cross_origin_refused(client):
    r = client.post(
        "/api/auth/login",
        json={"email": "analyst@bank.test", "password": PASSWORD},
        headers={"origin": "https://evil.example"},
    )
    assert r.status_code == 403


def test_csrf_required_on_state_changes(client):
    login(client, "analyst")
    del client.headers["x-csrf-token"]
    assert client.post("/api/auth/logout").status_code == 403
    assert client.post(f"/api/runs/{SCANNED}/cancel").status_code == 403
    client.headers["x-csrf-token"] = "wrong"
    assert client.post(f"/api/runs/{SCANNED}/cancel").status_code == 403


def test_security_headers(client):
    r = client.get("/api/health")
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["referrer-policy"] == "no-referrer"


# ------------------------------------------------------------------------- read models


def test_run_list_and_summary(client):
    login(client)
    r = client.get("/api/runs")
    assert r.status_code == 200
    ids = {i["run_id"] for i in r.json()["items"]}
    assert {DIGITAL, SCANNED} <= ids
    s = client.get(f"/api/runs/{DIGITAL}").json()
    assert s["status"] == "succeeded" and s["status_label"] == "Done"
    assert s["check_id"].startswith("run-")
    c = s["counts"]
    assert c["requirements"] == 6 and c["needs_review"] == 6 and c["confirmed"] == 0
    assert c["changes"] >= 1
    stages = {t["stage"]: t["status"] for t in s["stage_timings"]}
    assert stages["read"] == "done" and stages["find"] == "done" and stages["changes"] == "done"
    codes = {f["code"] for f in s["health_flags"]}
    assert "readers_same_family" in codes and "no_policy" in codes


def test_run_filters(client):
    login(client)
    assert client.get("/api/runs?status=failed").json()["total"] == 0
    assert client.get("/api/runs?q=scanned").json()["total"] == 1
    assert client.get("/api/runs?needs_review=true").json()["total"] == 2


def test_requirements_and_detail(client):
    login(client)
    items = client.get(f"/api/runs/{DIGITAL}/requirements").json()["items"]
    assert len(items) == 6
    assert all(i["status"] == "needs_review" for i in items)
    assert all(i["status_label"] == "Needs your review — readers disagree" for i in items)
    first = items[0]
    d = client.get(f"/api/runs/{DIGITAL}/requirements/{first['id']}").json()
    assert d["quote"] and d["page"] == 1
    assert d["highlights"] and len(d["highlights"][0]["bbox"]) == 4
    assert d["debate"]["ruling"] in ("applies", "does_not_apply", "cannot_determine")
    assert {c["code"] for c in d["checks"]} == {"wording", "numbers", "applies"}
    assert d["differences"], "disputed item shows how the readers differ"
    assert client.get(f"/api/runs/{DIGITAL}/requirements/F-999").status_code == 404


def test_scanned_source_and_pages(client):
    login(client)
    items = client.get(f"/api/runs/{SCANNED}/requirements").json()
    assert {i["source"] for i in items["items"] if i["source"]} == {"scanned"}
    assert items["flagged_clauses"], "gap finder flagged one clause in the recorded run"
    pages = client.get(f"/api/runs/{SCANNED}/pages").json()
    assert pages["total"] == 2
    assert all(p["kind"] == "scanned" for p in pages["pages"])
    assert all(p["ocr_confidence"] and p["confidence_band"] == "high" for p in pages["pages"])
    dig = client.get(f"/api/runs/{DIGITAL}/pages").json()
    assert all(p["kind"] == "digital" for p in dig["pages"])


def test_comparisons_never_confuse_not_checked_with_no_differences(client):
    login(client)
    items = {c["key"]: c for c in client.get(f"/api/runs/{DIGITAL}/comparisons").json()["items"]}
    assert items["circular_policy"]["state"] == "not_checked"
    assert "Not checked" in items["circular_policy"]["state_label"]
    assert items["circular_rule"]["state"] == "differences"
    assert items["circular_rule"]["differences"] > 0
    assert items["policy_rule"]["state"] == "not_checked"


def test_changes_listing(client):
    login(client, "approver2")
    ch = client.get(f"/api/runs/{DIGITAL}/changes").json()["items"]
    assert ch and ch[0]["type"] == "rule" and ch[0]["type_label"] == "Update system rule"
    assert ch[0]["needs_approval"] is True
    assert ch[0]["state"] == "pending" and ch[0]["can_decide"] is True
    assert ch[0]["before"] and ch[0]["after"]


def test_document_requires_auth_and_is_pdf(client):
    assert client.get(f"/api/runs/{DIGITAL}/document").status_code == 401
    login(client)
    r = client.get(f"/api/runs/{DIGITAL}/document")
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    assert r.headers["content-type"] == "application/pdf"


def test_reference(client, live_rules):
    login(client)
    r = client.get("/api/reference").json()
    kinds = {i["kind"] for i in r["items"]}
    assert {"profile", "policy", "rules", "active_requirements"} <= kinds
    pol = next(i for i in r["items"] if i["kind"] == "policy")
    assert pol["available"] is False and "switched off" in pol["unavailable_reason"]
    assert any(rule["rule_id"] == "RULE-MSE-COLLATERAL-01" for rule in r["rules"])
    assert next(i for i in r["items"] if i["kind"] == "rules")["available"] is True


def test_unknown_run_404(client):
    login(client)
    assert client.get("/api/runs/r-ffffffffffffffff").status_code == 404
    assert client.get("/api/runs/../../etc").status_code == 404


# ------------------------------------------------------------------------- decisions


def test_analyst_cannot_decide(client):
    login(client, "analyst")
    r = client.post(f"/api/runs/{DIGITAL}/changes/CH-001/decision", json={"decision": "approve"})
    assert r.status_code == 403 and r.json()["code"] == "forbidden"


def test_maker_checker_enforced_in_api(client):
    login(client, "approver")  # started the DIGITAL run
    ch = client.get(f"/api/runs/{DIGITAL}/changes").json()["items"][0]
    assert ch["can_decide"] is False and "maker-checker" in ch["cannot_decide_reason"]
    r = client.post(f"/api/runs/{DIGITAL}/changes/CH-001/decision", json={"decision": "approve"})
    assert r.status_code == 403 and r.json()["code"] == "maker_checker"


def test_approve_records_in_backend_audit_chain(client):
    login(client, "approver2")
    before = client.get(f"/api/runs/{DIGITAL}/audit").json()
    r = client.post(
        f"/api/runs/{DIGITAL}/changes/CH-001/decision",
        json={"decision": "approve", "note": "Matches the circular."},
    )
    assert r.status_code == 200, r.text
    rec = r.json()
    assert rec["decision"] == "approved" and rec["audit_hash"]
    assert "updated through the bank's change process" in rec["message"]
    assert "rule changed" not in rec["message"].lower()
    after = client.get(f"/api/runs/{DIGITAL}/audit").json()
    # Exactly two: the decision, then whether a rule draft can be made from it. Nothing else.
    assert after["event_count"] == before["event_count"] + 2
    new = [e for e in after["events"] if e["seq"] > max(b["seq"] for b in before["events"])]
    assert [(e["action"], e["outcome"]) for e in sorted(new, key=lambda e: e["seq"])] == [
        ("gate1_decision_2_authorise_phase2", "authorised"),
        ("rule_draft_proposed", "refused"),
    ]
    assert after["verified"] is True and after["verified_label"] == "Record complete and untampered"
    assert any(a["action"] == "decision" for a in after["user_actions"])
    again = client.post(f"/api/runs/{DIGITAL}/changes/CH-001/decision", json={"decision": "reject"})
    assert again.status_code == 409
    ch = client.get(f"/api/runs/{DIGITAL}/changes").json()["items"][0]
    assert ch["state"] == "approved" and ch["history"][0]["note"] == "Matches the circular."


def test_tampered_audit_shows_break_point(client, api_env):
    import sqlite3

    login(client)
    db = next((api_env["data"] / "runs" / SCANNED / "backend" / "audit").glob("*.db"))
    con = sqlite3.connect(db)
    con.execute("DROP TRIGGER trg_audit_no_update")
    con.execute("UPDATE audit_events SET outcome='tampered' WHERE seq=5")
    con.commit()
    con.close()
    a = client.get(f"/api/runs/{SCANNED}/audit").json()
    assert a["verified"] is False and a["break_at_seq"] == 5
    assert "broken at entry 5" in a["verified_label"]


# ------------------------------------------------------------------------- SSE


def _sse(text: str) -> list[dict]:
    out = []
    for block in text.split("\n\n"):
        ev = {"event": None, "id": None, "data": None}
        for line in block.splitlines():
            if line.startswith("event: "):
                ev["event"] = line[7:]
            elif line.startswith("id: "):
                ev["id"] = int(line[4:])
            elif line.startswith("data: "):
                ev["data"] = json.loads(line[6:])
        if ev["event"]:
            out.append(ev)
    return out


def test_sse_replays_from_start_and_ends(client):
    login(client)
    r = client.get(f"/api/runs/{DIGITAL}/events")
    assert r.headers["content-type"].startswith("text/event-stream")
    evs = _sse(r.text)
    ui = [e for e in evs if e["event"] == "ui"]
    assert ui[0]["id"] == 1 and [e["id"] for e in ui] == sorted(e["id"] for e in ui)
    assert evs[-1]["event"] == "end" and evs[-1]["data"]["status"] == "succeeded"
    kinds = [e["data"]["kind"] for e in ui]
    assert (
        kinds.index("read_done")
        < kinds.index("first_reader_done")
        < kinds.index("readers_compared")
        < kinds.index("analysis_done")
    )


def test_sse_resumes_with_last_event_id(client):
    login(client)
    full = [e for e in _sse(client.get(f"/api/runs/{DIGITAL}/events").text) if e["event"] == "ui"]
    r = client.get(f"/api/runs/{DIGITAL}/events", headers={"last-event-id": "50"})
    rest = [e for e in _sse(r.text) if e["event"] == "ui"]
    assert rest[0]["id"] == 51
    assert [e["id"] for e in rest] == [e["id"] for e in full if e["id"] > 50]


# ------------------------------------------------------------------------- normaliser


@pytest.mark.parametrize("name", ["digital", "scanned"])
def test_normaliser_on_recorded_streams(name):
    from src.api.normalise import ROLES, STAGES, normalise
    from tests.test_api.conftest import REC

    raw = json.loads((REC / name / "events.json").read_text(encoding="utf-8"))
    out = [normalise({**e, "span_id": e.get("span"), "payload": e["payload"]}) for e in raw]
    assert not [o for o in out if o["kind"] == "other"], "every recorded event is understood"
    assert all(o["stage"] in STAGES for o in out)
    assert all(o["role"] in (None, *ROLES) for o in out)
    for o in out:
        assert not re.search(r"[a-z]+_[a-z]+", o["message"]), o["message"]  # no snake_case
    if name == "scanned":
        ocr = [o for o in out if o["kind"] == "page_ocr_done"]
        assert [o["page"] for o in ocr] == [1, 2]
        routed = {o["page"]: o["detail"]["route"] for o in out if o["kind"] == "page_routed"}
        assert routed == {1: "scanned", 2: "scanned"}


def test_unknown_event_passes_through_as_other():
    from src.api.normalise import normalise

    ev = normalise({"actor": "NewThing", "action": "frobnicate", "outcome": "ok", "payload": {}})
    assert ev["kind"] == "other" and ev["stage"] == "run"


# ------------------------------------------------------------------------- forbidden terms


def _walk_strings(obj, out):
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.append(str(k))
            _walk_strings(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _walk_strings(v, out)
    elif isinstance(obj, str):
        out.append(obj)


def test_no_model_provider_library_or_key_names_in_any_response(client):
    from src.api.sanitize import _secret_values, forbidden_terms

    login(client, "approver2")
    texts = []
    paths = ["/api/runs", "/api/reference", "/api/auth/me"]
    for run in (DIGITAL, SCANNED):
        paths += [
            f"/api/runs/{run}",
            f"/api/runs/{run}/pages",
            f"/api/runs/{run}/requirements",
            f"/api/runs/{run}/comparisons",
            f"/api/runs/{run}/changes",
            f"/api/runs/{run}/audit",
        ]
        for item in client.get(f"/api/runs/{run}/requirements").json()["items"]:
            paths.append(f"/api/runs/{run}/requirements/{item['id']}")
    for p in paths:
        r = client.get(p)
        assert r.status_code == 200, p
        texts.append(r.text)
    for run in (DIGITAL, SCANNED):
        texts.append(client.get(f"/api/runs/{run}/events").text)
    blob = "\n".join(texts).lower()
    hits = [
        t
        for t in forbidden_terms()
        if re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", blob)
    ]
    assert not hits, hits
    for secret in _secret_values():
        assert secret.lower() not in blob


# ------------------------------------------------------------------------- uploads


def _up(client, name: str, data: bytes):
    return client.post("/api/uploads", files={"file": (name, io.BytesIO(data), "application/pdf")})


def _pdf(pages: int = 1, password: str | None = None) -> bytes:
    doc = pymupdf.open()
    for i in range(pages):
        p = doc.new_page()
        p.insert_text((72, 72), f"Page {i + 1}. Banks shall comply with this direction." * 3)
    kw = {}
    if password:
        kw = {"encryption": pymupdf.PDF_ENCRYPT_AES_256, "user_pw": password, "owner_pw": password}
    out = doc.tobytes(**kw)
    doc.close()
    return out


@pytest.mark.parametrize(
    "name,data,code",
    [
        ("empty.pdf", b"", "empty"),
        ("tiny.pdf", b"%PDF-1.4\n%%EOF", "too_small"),
        ("letter.docx.pdf", b"PK\x03\x04" + b"\x00" * 4000, "not_pdf"),
        ("page.html", b"<html><body>Access denied</body></html>" + b" " * 3000, "not_pdf"),
        ("corrupt.pdf", b"%PDF-1.7\n" + bytes(range(256)) * 20, "corrupt"),
    ],
)
def test_upload_rejections(client, name, data, code):
    login(client)
    r = _up(client, name, data)
    assert r.status_code in (413, 422), r.text
    assert r.json()["code"] == code
    assert r.json()["message"] and "_" not in r.json()["message"]


def test_upload_encrypted(client):
    login(client)
    r = _up(client, "locked.pdf", _pdf(12, password="secret123"))
    assert r.status_code == 422 and r.json()["code"] == "encrypted"
    assert "password" in r.json()["message"]


def test_upload_page_limit(client, monkeypatch):
    from src.api import config

    monkeypatch.setenv("API_MAX_PAGES", "3")
    config.get_settings.cache_clear()
    login(client)
    r = _up(client, "long.pdf", _pdf(4))
    assert r.status_code == 422 and r.json()["code"] == "too_many_pages"


def test_upload_valid_with_tamil_name_and_classification(client):
    login(client)
    name = "சுற்றறிக்கை_परिपत्र.pdf"
    r = _up(client, name, (PDFS / "rbi_msme_amendment_2026.pdf").read_bytes())
    assert r.status_code == 200, r.text
    meta = r.json()
    assert meta["display_name"] == name and meta["pages"] == 2
    for _ in range(100):
        m = client.get(f"/api/uploads/{meta['token']}").json()
        if m["classify_done"]:
            break
        time.sleep(0.1)
    assert m["counts"]["digital"] == 2 and m["classified"] == 2


def test_upload_token_is_per_user(client):
    login(client, "analyst")
    tok = _up(client, "a.pdf", (PDFS / "rbi_msme_amendment_2026.pdf").read_bytes()).json()["token"]
    client.cookies.clear()
    login(client, "admin")
    assert client.get(f"/api/uploads/{tok}").status_code == 404


def test_duplicate_start_needs_confirmation_and_queue(client, api_env, monkeypatch):
    """Duplicate of a finished run → 409; with allow_duplicate → queued with a position."""
    from src.api import jobs

    monkeypatch.setattr(jobs.Supervisor, "_launch", lambda self, job: None)  # keep it queued
    login(client)
    body = (PDFS / "rbi_msme_amendment_2026.pdf").read_bytes()
    tok = _up(client, "again.pdf", body).json()["token"]
    import hashlib

    sha = hashlib.sha256(body).hexdigest()
    jf = api_env["data"] / "runs" / DIGITAL / "job.json"
    j = json.loads(jf.read_text())
    j["sha256"] = sha
    jf.write_text(json.dumps(j))
    r = client.post("/api/runs", data={"upload_token": tok})
    assert (
        r.status_code == 409 and r.json()["code"] == "duplicate" and r.json()["run_id"] == DIGITAL
    )
    r = client.post("/api/runs", data={"upload_token": tok, "allow_duplicate": "true"})
    assert r.status_code == 201, r.text
    s = r.json()
    assert s["status"] == "queued" and s["queue_position"] == 1
    assert s["reference"]["policy_included"] is False
    c = client.post(f"/api/runs/{s['run_id']}/cancel")
    assert c.json()["status"] == "cancelled"
    evs = [
        e for e in _sse(client.get(f"/api/runs/{s['run_id']}/events").text) if e["event"] == "ui"
    ]
    assert [e["data"]["kind"] for e in evs] == ["run_queued", "run_cancelled"]


# ------------------------------------------------------------------------- supervisor


def test_crashed_worker_marked_failed_never_stuck(api_env):
    from src.api import jobs

    job = jobs.load_job(SCANNED)
    job.update(status="running", pid=999_999, started_at=jobs.now_iso(), finished_at=None)
    jobs.save_job(job)
    sup = jobs.Supervisor()
    sup._recover()
    j = jobs.load_job(SCANNED)
    assert j["status"] == "failed" and "unexpectedly" in j["error"]["message"]
    assert jobs.read_events(SCANNED)[-1]["kind"] == "run_failed"


def test_worker_result_failure_surfaces_plain_message(api_env):
    from src.api import jobs
    from src.api.storage import RunPaths

    job = jobs.load_job(SCANNED)
    job.update(status="running", pid=999_999, started_at=jobs.now_iso(), finished_at=None)
    jobs.save_job(job)
    RunPaths(SCANNED).result.write_text(
        json.dumps(
            {
                "status": "failed",
                "message": "The circular could not be read.",
                "error_type": "DocIntelError",
                "function": "run_layer2_pipeline",
                "file": "src/docintel/api.py",
                "line": 10,
            }
        )
    )
    jobs.Supervisor()._pump(jobs.load_job(SCANNED))
    j = jobs.load_job(SCANNED)
    assert j["status"] == "failed" and j["error"]["message"] == "The circular could not be read."


def test_split_deployment_cancel_handoff(api_env):
    """API without a local supervisor hands a cancel to the worker container's supervisor."""
    import threading

    from src.api import jobs

    job = jobs.load_job(SCANNED)
    job.update(status="queued", started_at=None, finished_at=None, queued_at=jobs.now_iso())
    jobs.save_job(job)
    worker_side = jobs.Supervisor()
    worker_side._launch = lambda job: None  # keep it queued; we only test the hand-off
    t = threading.Timer(0.6, worker_side.tick)
    t.start()
    out = jobs.request_cancel(SCANNED, "u-tester")  # this process runs no supervisor
    t.join()
    assert out["status"] == "cancelled" and out["cancelled_by"] == "u-tester"
