"""The lists the home screens are built from: changes, rule paths and rollouts."""

from __future__ import annotations

import json

import pytest

from src.api.storage import data_path
from src.store.rules import RuleStore
from tests.lifecycle_helpers import RULE_ID
from tests.test_api.conftest import login
from tests.test_api.test_admin_lifecycle import bank, sign, start_shadow  # noqa: F401

SCANNED = "r-000000000000005c"  # started by the analyst
DIGITAL = "r-00000000000000d1"  # started by the approver


def rows(c, who: str) -> list[dict]:
    login(c, who)
    r = c.get("/api/overview/changes")
    assert r.status_code == 200, r.text
    return r.json()["items"]


def path(c, version: int = 8) -> dict:
    items = c.get("/api/overview/paths").json()["items"]
    return next(p for p in items if (p["rule_id"], p["version"]) == (RULE_ID, version))


def step(p: dict, key: str) -> dict:
    return next(s for s in p["steps"] if s["key"] == key)


def test_every_change_of_every_check_is_listed_with_who_may_decide(client):
    listed = rows(client, "approver")
    for run in (SCANNED, DIGITAL):
        own = client.get(f"/api/runs/{run}/changes").json()["items"]
        assert [r["change"] for r in listed if r["run_id"] == run] == own
    mine = [r for r in listed if r["run_by_me"]]
    others = [r for r in listed if not r["run_by_me"]]
    assert mine and all("maker-checker" in r["change"]["cannot_decide_reason"] for r in mine)
    assert others and all(r["change"]["can_decide"] for r in others)
    assert all(r["draft"] is None for r in listed)  # nothing is accepted, so nothing is drafted


def test_an_accepted_change_says_what_became_of_it(client):
    target = next(r for r in rows(client, "approver") if not r["run_by_me"])
    url = f"/api/runs/{target['run_id']}/changes/{target['change']['id']}/decision"
    assert client.post(url, json={"decision": "approve"}).status_code == 200
    after = next(
        r
        for r in rows(client, "analyst")
        if (r["run_id"], r["change"]["id"]) == (target["run_id"], target["change"]["id"])
    )
    assert after["change"]["state"] == "approved"
    assert after["draft"]["state"] in ("offered", "refused", "unavailable")
    assert after["draft"]["state"] == "offered" or after["draft"]["reason"]


def test_a_check_whose_result_is_gone_is_named_not_dropped(client, api_env):
    (api_env["data"] / "runs" / SCANNED / "artifact.json").unlink()
    login(client, "approver")
    out = client.get("/api/overview/changes").json()
    assert [r["run_id"] for r in out["unreadable"]] == [SCANNED]


def test_a_new_draft_has_run_nothing_and_an_imported_rule_has_no_record(bank):  # noqa: F811
    p = path(bank)
    assert (p["status"], p["current"]) == ("draft", "backtest")
    assert step(p, "draft")["state"] == "done"
    waiting = ("backtest", "compliance", "risk", "it", "shadow", "stage-5", "rollback")
    assert {step(p, k)["state"] for k in waiting} == {"not_run"}
    # The live version was imported: that it was never signed here must not read as "not yet".
    live = path(bank, 7)
    assert step(live, "backtest")["state"] == step(live, "risk")["state"] == "not_recorded"
    assert live["current"] == "stage-100"


def test_the_path_follows_signing_and_shadow(bank):  # noqa: F811
    start_shadow(bank)
    p = path(bank)
    assert p["current"] == "shadow" and step(p, "backtest")["state"] == "done"
    assert step(p, "shadow")["state"] == "working" and "0 of at least" in step(p, "shadow")["note"]
    sign(bank, "risk")
    signed = step(path(bank), "risk")
    assert (signed["state"], signed["by"]) == ("done", "Risk Person")
    sign(bank, "it", decision="reject", reason="Too wide", destination="authoring")
    refused = step(path(bank), "it")
    assert (refused["state"], refused["note"]) == ("refused", "Too wide")


def test_a_rolled_back_version_stays_on_its_path(bank):  # noqa: F811
    store = RuleStore(data_path("rules.sqlite3"))
    start_shadow(bank)
    passed = dict.fromkeys(("gate2", "shadow_coverage", "no_unexplained_disagreement"), True)
    who = {"actor": "u", "actor_role": "admin", "reason": "test"}
    store.promote_candidate(RULE_ID, 8, share=5, gates_passed=passed, **who)
    p = path(bank)
    assert p["current"] == "stage-5" and step(p, "stage-5")["state"] == "done"
    assert step(p, "stage-25")["state"] == "not_run"
    store.rollback_live(RULE_ID, issue_id=None, **(who | {"reason": "Wrong limit"}))
    p = path(bank)
    assert p["current"] == "rollback"
    assert (step(p, "rollback")["state"], step(p, "rollback")["note"]) == ("done", "Wrong limit")


def test_rollouts_are_every_rule_that_can_move_or_go_back(bank):  # noqa: F811
    assert bank.get("/api/overview/rollouts").json() == {"items": []}
    start_shadow(bank)
    items = bank.get("/api/overview/rollouts").json()["items"]
    assert [(i["rule_id"], i["version"], i["stage"]) for i in items] == [(RULE_ID, 8, 0)]
    assert items[0]["blocked_by"]


@pytest.mark.parametrize("what", ["changes", "paths", "rollouts"])
def test_nothing_is_shown_without_signing_in(client, what):
    r = client.get(f"/api/overview/{what}")
    assert r.status_code == 401, json.dumps(r.json())
