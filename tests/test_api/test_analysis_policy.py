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


def test_an_analyst_cannot_upload_a_policy_when_starting_a_run(ready, api_env):
    policy = pdf("Collateral is not taken for loans up to ten lakh. ")
    first = stage(ready, policy, "lending_policy.pdf")
    assert first["stored_policy"] is None
    r = start(ready, policy_token=first["token"])
    assert r.status_code == 403, r.text
    assert r.json()["code"] == "policy_upload_admin_only"
    store = PolicyStore(api_env["data"] / "policy_store")
    assert store.get_active() is None
    assert store.list_policies() == []


def test_a_stored_policy_is_chosen_by_its_hash_and_kept_when_the_run_starts(ready, api_env):
    store = PolicyStore(api_env["data"] / "policy_store")
    old, _ = store.register_upload(pdf("Old. "), name="Old", filename="o.pdf", uploaded_by="a")
    store.register_upload(pdf("New. "), name="New", filename="n.pdf", uploaded_by="a")
    listed = ready.get("/api/analysis/policies").json()["items"]
    assert [(p["name"], p["status"]) for p in listed] == [("New", "active"), ("Old", "active")]
    run = start(ready, policy_sha256=old.sha256).json()
    job = jobs.load_job(run["run_id"])
    # What is compared is fixed again when the run starts. The person's choice must survive that.
    reference.use_current_reference(job, api_env["data"] / "runs" / run["run_id"])
    assert job["reference"]["policy_name"] == "Old"
    assert start(ready).status_code == 422
    assert start(ready).json()["code"] == "policy_choice_required"
    assert start(ready, policy_sha256="none").json()["reference"]["policy_included"] is False


def test_a_withdrawn_or_unknown_policy_is_refused(ready, api_env):
    store = PolicyStore(api_env["data"] / "policy_store")
    body = pdf("Withdrawn. ")
    gone, _ = store.register_upload(body, name="Gone", filename="g.pdf", uploaded_by="a")
    store.withdraw(gone.sha256)
    res = ready.get("/api/analysis/policies").json()
    assert res["items"] == []
    assert res["all_withdrawn"] is True
    assert start(ready, policy_sha256=gone.sha256).json()["code"] == "policy_unavailable"
    assert start(ready, policy_sha256="f" * 64).json()["code"] == "policy_unavailable"
    token = stage(ready, body, "g.pdf")["token"]
    assert start(ready, policy_token=token).status_code == 403


def test_a_policy_token_is_refused_as_admin_only_even_if_same_file(ready):
    token = stage(ready, CIRCULAR, "same.pdf")["token"]
    r = start(ready, policy_token=token)
    assert r.status_code == 403
    assert r.json()["code"] == "policy_upload_admin_only"


def test_only_those_who_start_checks_see_the_stored_policies(client):
    from src.api.users import add_user
    from tests.test_api.conftest import PASSWORD

    add_user("viewer@bank.test", "Viewer", "viewer", PASSWORD)
    login(client, "viewer")
    assert client.get("/api/analysis/policies").status_code == 403
    assert client.get("/api/analysis/plan").status_code == 403


def test_upload_from_url_stages_pdf_and_rejects_errors(ready, monkeypatch):
    from src.api import url_fetch

    def fake_ok(url: str):
        assert url == "https://example.org/circular.pdf"
        return url_fetch.FetchedPdf(
            data=CIRCULAR,
            filename="circular.pdf",
            final_url=url,
        )

    monkeypatch.setattr(url_fetch, "fetch_public_pdf", fake_ok)
    r = ready.post("/api/uploads/from-url", json={"url": "https://example.org/circular.pdf"})
    assert r.status_code == 200, r.text
    assert r.json()["display_name"] == "circular.pdf"
    assert r.json()["token"]

    def fake_fail(url: str):
        raise url_fetch.UrlFetchError("Only https:// URLs are allowed.")

    monkeypatch.setattr(url_fetch, "fetch_public_pdf", fake_fail)
    r2 = ready.post("/api/uploads/from-url", json={"url": "http://example.org/c.pdf"})
    assert r2.status_code == 422
    assert r2.json()["code"] == "url_fetch_failed"


def test_snapshot_includes_only_chosen_policy_and_refuses_ambiguous_default(ready, api_env):
    store = PolicyStore(api_env["data"] / "policy_store")
    p1, _ = store.register_upload(
        pdf("Policy one. "), name="Policy One", filename="p1.pdf", uploaded_by="admin"
    )
    store.register_upload(
        pdf("Policy two. "), name="Policy Two", filename="p2.pdf", uploaded_by="admin"
    )
    ambiguous = reference.snapshot_for_run()
    assert ambiguous["policy_included"] is False
    assert "2 bank policies are active" in ambiguous["policy_reason"]

    snap = reference.snapshot_for_run(choice=p1.sha256)
    assert snap["policy_included"] is True
    assert snap["policy_names"] == ["Policy One"]
    assert snap["policy_shas"] == [p1.short_sha]
    assert len(snap["policy_pdfs"]) == 1
    cfg = reference.worker_config(snap)
    assert len(cfg["policy_pdfs"]) == 1


def test_policies_to_choose_reads_postgres_without_local_sqlite_file(ready, api_env, monkeypatch):
    from types import SimpleNamespace

    from src.db.stores import factory
    from src.knowledge.policy_store import PolicyEntry

    pg_entry = PolicyEntry(
        sha256="c" * 64,
        short_sha="c" * 12,
        name="PG Bank Policy",
        filename="pg_policy.pdf",
        version=1,
        status="active",
        uploaded_at="2026-12-27T00:00:00Z",
        uploaded_by="Admin",
        page_count=10,
        clause_count=25,
    )

    class FakePgPolicyStore:
        def __init__(self, root):
            self.root = root

        def list_policies(self):
            return [pg_entry]

        def get_active(self):
            return pg_entry

        def has_any(self):
            return True

        def has_cached_parse(self, sha256):
            return False

        def pdf_path(self, sha256):
            return self.root / f"{sha256}.pdf"

    assert not (api_env["data"] / "policy_store" / "policies.sqlite3").exists()
    monkeypatch.setattr(
        factory, "get_stores", lambda: SimpleNamespace(backend="postgres", policies=None)
    )
    monkeypatch.setattr(reference, "PolicyStore", FakePgPolicyStore)
    r = ready.get("/api/analysis/policies")
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["items"]) == 1
    assert body["items"][0]["name"] == "PG Bank Policy"
    assert body["items"][0]["status"] == "active"
    assert body["all_withdrawn"] is False


def test_policies_to_choose_reports_store_error_instead_of_empty(ready, monkeypatch):
    from src.db.stores import factory

    def broken_stores():
        raise RuntimeError("database unreachable")

    monkeypatch.setattr(factory, "get_stores", broken_stores)
    r = ready.get("/api/analysis/policies")
    assert r.status_code == 503
    assert r.json()["code"] == "error"
