"""Choosing the bank policy for a new analysis, and being told what will not be compared."""

from __future__ import annotations

import io

import pytest

from src.api import jobs, reference
from src.knowledge.policy_store import PolicyStore
from tests.test_api.conftest import PDFS, login

CIRCULAR = (PDFS / "rbi_msme_amendment_2026.pdf").read_bytes()


def pdf(text: str) -> bytes:
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page()
    for line in range(40):  # an upload under 2 KB is refused as too small to be real
        page.insert_text((72, 72 + 15 * line), f"{line}. {text}")
    out = doc.tobytes()
    doc.close()
    return out


@pytest.fixture()
def ready(client, monkeypatch):
    """The policy setting is on, the comparison service answers, and no worker starts."""
    monkeypatch.setenv("API_POLICY_MODE", "auto")
    from src.api import config

    config.get_settings.cache_clear()
    monkeypatch.setattr(reference, "embed_service_up", lambda: True)
    monkeypatch.setattr(jobs.Supervisor, "_launch", lambda self, job: None)
    login(client, "analyst")
    return client


def stage(c, body: bytes, name: str) -> dict:
    r = c.post("/api/uploads", files={"file": (name, io.BytesIO(body), "application/pdf")})
    assert r.status_code == 200, r.text
    return r.json()


def start(c, **data):
    token = stage(c, CIRCULAR, "circular.pdf")["token"]
    return c.post("/api/runs", data={"upload_token": token, "allow_duplicate": "true", **data})


def test_the_plan_names_what_will_not_run_and_why(ready, live_rules):
    plan = ready.get("/api/analysis/plan", params={"policy": "none"}).json()
    assert plan["pairs"]["circular_rule"] == {"will_run": True, "reason": None}
    for pair in ("circular_policy", "policy_rule"):
        assert plan["pairs"][pair]["will_run"] is False
        assert "without a bank policy" in plan["pairs"][pair]["reason"]
    plan = ready.get("/api/analysis/plan", params={"policy": "upload"}).json()
    assert all(p["will_run"] for p in plan["pairs"].values())


def test_with_no_live_rule_and_no_service_nothing_is_promised(ready, monkeypatch):
    monkeypatch.setattr(reference, "embed_service_up", lambda: False)
    pairs = ready.get("/api/analysis/plan", params={"policy": "upload"}).json()["pairs"]
    assert not any(p["will_run"] for p in pairs.values())
    assert "service was not running" in pairs["policy_rule"]["reason"]


def test_an_uploaded_policy_is_stored_once_and_does_not_become_active(ready, api_env):
    policy = pdf("Collateral is not taken for loans up to ten lakh. ")
    first = stage(ready, policy, "lending_policy.pdf")
    assert first["stored_policy"] is None
    r = start(ready, policy_token=first["token"])
    assert r.status_code == 201, r.text
    assert r.json()["reference"]["policy_included"] is True
    assert r.json()["reference"]["policy_name"] == "lending policy"
    store = PolicyStore(api_env["data"] / "policy_store")
    assert store.get_active() is None
    job = jobs.load_job(r.json()["run_id"])
    assert job["worker_config"]["policy_pdf"] == str(store.pdf_path(job["policy_choice"]))
    # The same file again is recognised, before it is sent to be read.
    again = stage(ready, policy, "renamed.pdf")["stored_policy"]
    assert (again["name"], again["already_read"], again["pages"]) == ("lending policy", False, None)
    assert start(ready, policy_token=first["token"]).status_code == 201
    assert len(store.list_policies()) == 1


def test_a_stored_policy_is_chosen_by_its_hash_and_kept_when_the_run_starts(ready, api_env):
    store = PolicyStore(api_env["data"] / "policy_store")
    old, _ = store.register_upload(pdf("Old. "), name="Old", filename="o.pdf", uploaded_by="a")
    store.register_upload(pdf("New. "), name="New", filename="n.pdf", uploaded_by="a")
    listed = ready.get("/api/analysis/policies").json()["items"]
    assert [(p["name"], p["status"]) for p in listed] == [("New", "active"), ("Old", "superseded")]
    run = start(ready, policy_sha256=old.sha256).json()
    job = jobs.load_job(run["run_id"])
    # What is compared is fixed again when the run starts. The person's choice must survive that.
    reference.use_current_reference(job, api_env["data"] / "runs" / run["run_id"])
    assert job["reference"]["policy_name"] == "Old"
    assert start(ready).json()["reference"]["policy_name"] == "New"
    assert start(ready, policy_sha256="none").json()["reference"]["policy_included"] is False


def test_a_withdrawn_or_unknown_policy_is_refused(ready, api_env):
    store = PolicyStore(api_env["data"] / "policy_store")
    body = pdf("Withdrawn. ")
    gone, _ = store.register_upload(body, name="Gone", filename="g.pdf", uploaded_by="a")
    store.withdraw(gone.sha256)
    assert ready.get("/api/analysis/policies").json()["items"] == []
    assert start(ready, policy_sha256=gone.sha256).json()["code"] == "policy_unavailable"
    assert start(ready, policy_sha256="f" * 64).json()["code"] == "policy_unavailable"
    token = stage(ready, body, "g.pdf")["token"]
    assert start(ready, policy_token=token).json()["code"] == "policy_unavailable"


def test_the_policy_and_the_circular_cannot_be_the_same_file(ready):
    token = stage(ready, CIRCULAR, "same.pdf")["token"]
    assert start(ready, policy_token=token).json()["code"] == "same_file"


def test_only_those_who_start_checks_see_the_stored_policies(client):
    from src.api.users import add_user
    from tests.test_api.conftest import PASSWORD

    add_user("viewer@bank.test", "Viewer", "viewer", PASSWORD)
    login(client, "viewer")
    assert client.get("/api/analysis/policies").status_code == 403
    assert client.get("/api/analysis/plan").status_code == 403
