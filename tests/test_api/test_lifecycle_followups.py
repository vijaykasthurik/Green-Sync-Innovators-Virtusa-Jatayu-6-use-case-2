"""Revising a rejected draft, and the lifecycle keys of artifact.json. Uses the real rule store."""

from __future__ import annotations

import json

import pytest

from src.api import lifecycle_artifact
from src.api.storage import RunPaths, data_path
from src.mockbank import seed
from src.store.rules import RuleStore
from tests.lifecycle_helpers import RULE_ID
from tests.test_api.conftest import PASSWORD, login
from tests.test_api.test_lifecycle_api import draft

RUN = "r-00000000000000d1"  # the recorded run that read the circular the drafts cite
OTHER_RUN = "r-000000000000005c"
REVISE = f"/api/gate2/{RULE_ID}/8/revise"
NEW_RULE = "IF borrower_class == 'MSE' AND facility_amount > 1500000 THEN require_collateral = TRUE"


@pytest.fixture()
def bank(client):
    from src.api.users import add_user

    for role in ("compliance", "risk", "it", "viewer"):
        add_user(f"{role}@bank.test", f"{role.title()} Person", role, PASSWORD)
    seed.import_baseline(RuleStore(data_path("rules.sqlite3")), actor="test")
    login(client, "analyst")
    draft(client)
    return client


def sign(c, leg, **body):
    login(c, leg)
    r = c.post(f"/api/gate2/{RULE_ID}/8/sign", json={"leg": leg, "decision": "approve"} | body)
    assert r.status_code == 200, r.text


def reject(c, destination="authoring"):
    sign(c, "risk", decision="reject", reason="Limit too high", destination=destination)


# ------------------------------------------------------------------ revising


def test_revising_needs_a_session(client):
    assert client.post(REVISE, json={}).status_code == 401


def test_only_roles_that_may_write_a_draft_can_revise(bank):
    reject(bank)
    for role in ("viewer", "compliance", "risk", "it"):
        login(bank, role)
        assert bank.post(REVISE, json={}).status_code == 403, role
    login(bank, "analyst")
    assert bank.post(REVISE, json={"actor": "someone-else"}).status_code == 403
    assert len(bank.get(f"/api/rules/{RULE_ID}/versions").json()) == 2


def test_a_revision_is_a_new_draft_and_the_rejected_one_is_unchanged(bank):
    versions = f"/api/rules/{RULE_ID}/versions"
    before = next(v for v in bank.get(versions).json() if v["version"] == 8)
    reject(bank)
    login(bank, "analyst")
    r = bank.post(REVISE, json={"dsl": NEW_RULE, "description": "Lower limit"})
    assert r.status_code == 201, r.text
    new = r.json()
    assert (new["version"], new["parent_version"], new["status"]) == (9, 8, "draft")
    assert (new["dsl"], new["share"], new["threshold"]) == (NEW_RULE, None, None)
    assert new["source_quote"] == before["source_quote"]  # carried over
    assert next(v for v in bank.get(versions).json() if v["version"] == 8) == before
    gate = bank.get(f"/api/gate2/{RULE_ID}/9").json()
    assert gate["signatures"] == [] and gate["waiting_for"] == ["compliance", "risk", "it"]


def test_what_cannot_be_revised(bank):
    assert bank.post(REVISE, json={}).status_code == 409  # nobody rejected it
    assert bank.post(f"/api/gate2/{RULE_ID}/99/revise", json={}).status_code == 404
    assert bank.post(REVISE, json={"status": "live"}).status_code == 422
    assert bank.post(REVISE, json={"version": 50}).status_code == 422
    reject(bank, destination="closed")
    login(bank, "analyst")
    r = bank.post(REVISE, json={})
    assert r.status_code == 409 and "closed for good" in r.json()["message"]


# ------------------------------------------------------------------ backtest without decisions


def test_the_backtest_refusal_has_its_own_code(bank):
    store = RuleStore(data_path("rules.sqlite3"))
    login(bank, "admin")
    path = f"/api/rules/{RULE_ID}/versions"
    gates = dict.fromkeys(("validators", "backtest", "selftest", "impact", "gate2",
                           "shadow_coverage", "no_unexplained_disagreement"), True)  # fmt: skip
    for version, body in (
        (8, {"status": "shadow"}),
        (7, {"status": "retired", "allow_supersede": True}),
        (8, {"status": "live", "share": 100}),
    ):
        r = bank.patch(f"{path}/{version}/status", json=body | {"gates_passed": gates})
        assert r.status_code == 200, r.text
    assert store.get_live(RULE_ID).version == 8
    login(bank, "analyst")
    draft(bank, version=9, parent_version=8)
    r = bank.post(f"/api/backtest/{RULE_ID}/9")
    assert (r.status_code, r.json()["code"]) == (409, "history_outdated")
    assert "has not decided any application yet" in r.json()["message"]


# ------------------------------------------------------------------ artifact.json


def reserve_keys(run=RUN):
    """The recorded runs are older than the reserved keys. Today's pipeline writes them as null."""
    path = RunPaths(run).artifact
    art = json.loads(path.read_text(encoding="utf-8")) | dict.fromkeys(lifecycle_artifact.KEYS)
    path.write_text(json.dumps(art), encoding="utf-8")
    return art


def artifact(run=RUN):
    return json.loads(RunPaths(run).artifact.read_text(encoding="utf-8"))


def test_results_are_copied_into_the_run_that_read_the_circular(bank):
    before = reserve_keys()
    reserve_keys(OTHER_RUN)
    assert bank.post(f"/api/backtest/{RULE_ID}/8").status_code == 200
    art = artifact()
    assert (art["backtest"]["status"], art["backtest"]["version"]) == ("completed", 8)
    assert art["impact"]["gate"] == "passed" and art["backtest"]["updated_at"]
    # A step that has not happened stays null.
    assert art["gate2"] is art["shadow"] is art["rollout"] is None

    login(bank, "admin")
    assert bank.post(f"/api/shadow/{RULE_ID}/8/start").status_code == 200
    sign(bank, "it")
    art = artifact()
    assert art["shadow"]["coverage_met"] is False and "differences" not in art["shadow"]
    assert art["gate2"]["blocked_by"] == "Gate 2 is waiting for: compliance, risk"
    assert art["rollout"] is None

    # Nothing else in the run changed, no key was added, and the other circular was left alone.
    assert {k: v for k, v in art.items() if k not in lifecycle_artifact.KEYS} == {
        k: v for k, v in before.items() if k not in lifecycle_artifact.KEYS
    }
    assert not any(artifact(OTHER_RUN)[k] for k in lifecycle_artifact.KEYS)
    run = bank.get(f"/api/runs/{RUN}").json()
    assert run["backtest"]["version"] == 8 and run["rollout"] is None


def test_runs_without_the_reserved_keys_are_not_given_them(bank):
    before = RunPaths(RUN).artifact.read_bytes()
    assert bank.post(f"/api/backtest/{RULE_ID}/8").status_code == 200
    assert RunPaths(RUN).artifact.read_bytes() == before


def test_a_copy_that_fails_does_not_fail_the_action(bank, monkeypatch):
    reserve_keys()

    def fail(*_):
        raise OSError("disk full")

    monkeypatch.setattr(lifecycle_artifact, "write_json_atomic", fail)
    assert bank.post(f"/api/backtest/{RULE_ID}/8").status_code == 200
    assert artifact()["backtest"] is None
