"""An accepted change becomes a draft only after a person confirms it, or says why it cannot."""

from __future__ import annotations

import json
import sqlite3

import pytest

from src.api.users import add_user
from src.contracts.rule import RuleStatus
from src.rules.evaluate import evaluate
from src.store.rules import RuleStore
from tests.test_api.conftest import PASSWORD, _seed_run, login

RUN = "r-00000000000000d2"  # circular, policy and rules compared; started by the analyst
RULE = "RULE-MSE-COLLATERAL-01"
LIVE_7 = "IF borrower_class == 'MSE' AND facility_amount > 500000 THEN require_collateral = TRUE"
WANTED = "IF borrower_class == 'MSE' AND facility_amount > 2000000 THEN require_collateral = TRUE"
QUOTE = "Banks are mandated not to accept collateral security"


@pytest.fixture()
def run(api_env):
    analyst = api_env["users"]["analyst"]["id"]
    _seed_run(api_env["data"] / "runs", "digital_with_policy", RUN, analyst)
    return RUN


@pytest.fixture()
def changes(client, run):
    """{kind of change for the 20 lakh mandate, or 'permission': change id}"""
    login(client, "analyst")
    out = {}
    for item in client.get(f"/api/runs/{run}/changes").json()["items"]:
        mandate = item["evidence_quote"].startswith(QUOTE)
        if mandate:
            out[item["type"]] = item["id"]
        elif "increase the limit" in item["evidence_quote"] and item["type"] == "rule":
            out["permission"] = item["id"]
    assert {"rule", "policy", "mismatch", "permission"} <= set(out)
    return out


def url(change_id: str, what: str = "draft") -> str:
    return f"/api/runs/{RUN}/changes/{change_id}/{what}"


def accept(client, change_id: str, decision: str = "approve") -> None:
    login(client, "approver")
    r = client.post(url(change_id, "decision"), json={"decision": decision})
    assert r.status_code == 200, r.text


def shown(client, change_id: str) -> dict:
    r = client.get(url(change_id))
    assert r.status_code == 200, r.text
    return r.json()


def confirm(client, change_id: str, offer: dict):
    body = {"dsl": offer["dsl"], "parent_version": offer["parent_version"]}
    return client.post(url(change_id), json=body)


def sealed(client) -> list[tuple[str, str, str]]:
    audit = client.get(f"/api/runs/{RUN}/audit").json()
    assert audit["verified"] is True
    return [
        (e["action"], e["outcome"], e["what"])
        for e in audit["events"]
        if e["action"].startswith("rule_draft")
    ]


def test_accepting_creates_no_draft_and_confirming_creates_one(client, live_rules, changes):
    cid = changes["rule"]
    before = shown(client, cid)
    assert before["state"] == "not_accepted" and "accept" in before["reason"]
    assert confirm(client, cid, {"dsl": WANTED, "parent_version": 7}).status_code == 409

    accept(client, cid)
    assert [v.version for v in live_rules.list_versions(RULE)] == [7], "accepting is not drafting"
    offer = shown(client, cid)
    assert (offer["state"], offer["can_create"]) == ("offered", True)
    assert (offer["parent_dsl"], offer["dsl"], offer["version"]) == (LIVE_7, WANTED, 8)
    assert offer["source_quote"].startswith(QUOTE)

    r = confirm(client, cid, offer)
    assert r.status_code == 201, r.text
    assert (r.json()["state"], r.json()["rule_status"]) == ("created", "draft")

    draft = live_rules.get_version(RULE, 8)
    assert draft.status is RuleStatus.DRAFT and draft.share is None
    assert draft.source_quote.startswith(QUOTE)
    assert draft.finding_id == offer["finding_id"] and draft.source_run == RUN
    assert live_rules.get_live(RULE).version == 7, "the live rule must not move"
    loan = {"borrower_class": "MSE", "facility_amount": 1_500_000}
    assert evaluate(live_rules.get_live(RULE), loan).matched
    assert not evaluate(draft, loan).matched, "no collateral at 15 lakh, as the circular says"

    # A signer can see why it exists.
    waiting = client.get("/api/gate2/waiting").json()["items"][0]
    assert (waiting["version"], waiting["finding_id"], waiting["source_run"]) == (
        8, offer["finding_id"], RUN,
    )  # fmt: skip
    # Both the run's chain and the rule store's chain hold it.
    assert [(a, o) for a, o, _ in sealed(client)] == [
        ("rule_draft_proposed", "offered"),
        ("rule_draft_confirmed", "confirmed"),
        ("rule_draft_created", "created"),
    ]
    assert live_rules.verify_audit_chain()[0]
    detail = json.loads(live_rules.list_audit(RULE)[-1]["detail"])
    assert detail["finding_id"] == offer["finding_id"] and detail["source_run"] == RUN

    # It enters the existing path like any other draft, and the backtest can judge it.
    scored = client.post(f"/api/backtest/{RULE}/8").json()
    moved = scored["backtest"]["direction"]
    assert moved["looser"] and not moved["stricter"] and not moved["unclassified"]

    again = confirm(client, cid, offer)
    assert again.status_code == 409 and again.json()["code"] == "already_drafted"
    assert shown(client, cid)["state"] == "created"


@pytest.mark.parametrize(
    ("kind", "code", "words"),
    [
        ("permission", "not_binding", "bank's own decision"),
        ("policy", "not_a_rule_change", "policy document"),
        ("mismatch", "not_a_rule_change", "circular itself"),
    ],
)
def test_a_refusal_is_said_and_sealed_and_makes_nothing(
    client, live_rules, changes, kind, code, words
):
    cid = changes[kind]
    accept(client, cid)
    out = shown(client, cid)
    assert (out["state"], out["reason_code"]) == ("refused", code)
    assert words in out["reason"] and out["dsl"] is None
    r = confirm(client, cid, {"dsl": WANTED, "parent_version": 7})
    assert r.status_code == 409 and r.json()["code"] == code
    assert [v.version for v in live_rules.list_versions(RULE)] == [7]
    [(action, outcome, what)] = sealed(client)
    assert (action, outcome) == ("rule_draft_proposed", "refused") and out["reason"] in what


def test_a_rejected_change_offers_nothing(client, live_rules, changes):
    accept(client, changes["rule"], "reject")
    out = shown(client, changes["rule"])
    assert out["state"] == "not_accepted" and "rejected" in out["reason"]
    assert sealed(client) == []


def test_no_live_rule_and_an_unreadable_store_are_different_answers(client, api_env, changes):
    cid = changes["rule"]
    accept(client, cid)
    out = shown(client, cid)
    assert (out["state"], out["reason_code"]) == ("refused", "rule_not_live")
    (api_env["data"] / "rules.sqlite3").write_bytes(b"this is not a database, it is damaged" * 40)
    out = shown(client, cid)
    assert (out["state"], out["reason_code"]) == ("unavailable", "rule_store_unreadable")
    assert "not known" in out["reason"]


def test_the_person_confirms_exactly_what_they_read(client, live_rules, changes):
    cid = changes["rule"]
    accept(client, cid)
    offer = shown(client, cid)
    r = confirm(client, cid, offer | {"dsl": offer["dsl"].replace("2000000", "9000000")})
    assert r.status_code == 409 and r.json()["code"] == "draft_changed"
    body = {"dsl": offer["dsl"], "parent_version": 7, "rule_id": "RULE-MSE-TAT-01"}
    assert client.post(url(cid), json=body).status_code == 422
    assert len(live_rules.list_versions(RULE)) == 1


def test_the_draft_takes_the_next_free_number(client, live_rules, changes):
    login(client, "analyst")
    body = {"version": 8, "dsl": LIVE_7, "parent_version": 7}
    assert client.post(f"/api/rules/{RULE}/versions", json=body).status_code == 201
    accept(client, changes["rule"])
    offer = shown(client, changes["rule"])
    assert (offer["version"], offer["parent_version"]) == (9, 7)
    assert confirm(client, changes["rule"], offer).status_code == 201


def test_who_may_confirm_is_who_may_draft(client, live_rules, changes):
    """The same roles as POST /api/rules/{id}/versions. Reading the offer is open to all."""
    accept(client, changes["rule"])
    offer = shown(client, changes["rule"])
    for role in ("viewer", "compliance", "risk", "it"):
        add_user(f"{role}@bank.test", role, role, PASSWORD)
        login(client, role)
        seen = shown(client, changes["rule"])
        assert seen["state"] == "offered" and seen["can_create"] is False
        assert seen["cannot_create_reason"]
        r = confirm(client, changes["rule"], offer)
        assert r.status_code == 403 and r.json()["code"] == "forbidden", role
    assert len(live_rules.list_versions(RULE)) == 1
    login(client, "analyst")
    assert confirm(client, changes["rule"], offer).status_code == 201


def test_a_store_that_cannot_save_leaves_no_draft_and_says_so(
    client, live_rules, changes, monkeypatch
):
    accept(client, changes["rule"])
    offer = shown(client, changes["rule"])

    def broken(*_a, **_k):
        raise sqlite3.OperationalError("disk full")

    monkeypatch.setattr(RuleStore, "create_draft", broken)
    r = confirm(client, changes["rule"], offer)
    assert r.status_code == 409 and r.json()["code"] == "not_saved"
    assert [o for _, o, _ in sealed(client)] == ["offered", "confirmed", "failed"]
    assert shown(client, changes["rule"])["state"] == "offered"


def test_postgres_run_without_backend_dir_decides_drafts_and_seals_audit(
    client, api_env, live_rules, changes, monkeypatch, tmp_path
):
    import shutil
    from types import SimpleNamespace

    from src.api import audit_reader
    from src.audit.c6 import AuditLog
    from src.db.stores import get_stores

    cid = changes["rule"]
    run_dir = api_env["data"] / "runs" / RUN
    job = json.loads((run_dir / "job.json").read_text(encoding="utf-8"))
    art = json.loads((run_dir / "artifact.json").read_text(encoding="utf-8"))
    src_db = next((run_dir / "backend" / "audit").glob("*.db"))
    pg_db = tmp_path / "pg_audit_mirror.db"
    shutil.copy2(src_db, pg_db)
    # Remove per-run backend/ to simulate Postgres run with no backend/runs or backend/audit on disk
    shutil.rmtree(run_dir / "backend")

    base_stores = get_stores()

    class _FakePgAudit:
        def append(self, event):
            log = AuditLog(db_path=pg_db)
            try:
                return log.append(event)
            finally:
                log.close()

        def list_events(self, trace_id=None, after_seq=0, limit=1_000_000):
            return audit_reader.read_events(pg_db, after_seq, limit=limit)

        def verify_events(self, events):
            return audit_reader.verify(pg_db)

    class _FakePgRuns:
        def get_job(self, run_id):
            return job if run_id == RUN else None

        def get_artifact(self, run_id):
            return art if run_id == RUN else None

        def read_events(self, run_id, after=0):
            return base_stores.runs.read_events(run_id, after=after)

        def list_jobs(self):
            return [job]

    fake_bundle = SimpleNamespace(
        backend="postgres",
        runs=_FakePgRuns(),
        audit=_FakePgAudit(),
        auth=base_stores.auth,
        embeddings=base_stores.embeddings,
        policies=None,
    )
    import src.db.connection as db_conn
    import src.db.stores as db_stores

    monkeypatch.setattr(db_conn, "is_postgres", lambda *_a, **_k: True)
    monkeypatch.setattr(db_stores, "get_stores", lambda *_a, **_k: fake_bundle)

    accept(client, cid)
    offer = shown(client, cid)
    assert (offer["state"], offer["can_create"]) == ("offered", True)
    assert offer["dsl"] == WANTED and offer["version"] == 8

    r = confirm(client, cid, offer)
    assert r.status_code == 201, r.text
    assert (r.json()["state"], r.json()["rule_status"]) == ("created", "draft")
    assert [(a, o) for a, o, _ in sealed(client)] == [
        ("rule_draft_proposed", "offered"),
        ("rule_draft_confirmed", "confirmed"),
        ("rule_draft_created", "created"),
    ]
