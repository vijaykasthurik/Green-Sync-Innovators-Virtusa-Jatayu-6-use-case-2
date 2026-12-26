"""Part B: a screen shows what the system holds, or says plainly that it holds nothing."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from src.rollout.cohorts import DEMO_COHORTS
from tests.lifecycle_helpers import RULE_ID
from tests.test_api.conftest import login

ROOT = Path(__file__).resolve().parents[2]


def sections(c):
    r = c.get("/api/admin/dashboard")
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------- the rulebook has no source


@pytest.fixture()
def fresh_rulebook():
    from src.api import rulebook

    rulebook.reset_rulebook_services()
    yield
    rulebook.reset_rulebook_services()


def test_a_rulebook_with_no_source_says_so_and_invents_no_entry(client, fresh_rulebook):
    login(client, "admin")
    d = sections(client)
    assert d["rulebook_source"]["value"] is None
    assert "No rulebook source is connected" in d["rulebook_source"]["reason"]
    assert client.get("/api/rulebook/entries").json()["items"] == []
    r = client.post("/api/rulebook/fetch")
    assert (r.status_code, r.json()["code"]) == (409, "not_connected")


def test_fetching_is_still_refused_by_role_first(client, fresh_rulebook):
    login(client, "analyst")
    assert client.post("/api/rulebook/fetch").status_code == 403


# ---------------------------------------------------------------- the caller names the rule


def test_the_rule_list_gives_each_rule_with_its_live_version(client, live_rules):
    assert client.get("/api/rules").status_code == 401
    login(client, "analyst")
    items = {i["rule_id"]: i for i in client.get("/api/rules").json()["items"]}
    stored = {r.rule_id: r for r in live_rules.list_by_status(*_every_status())}
    assert set(items) == set(stored) and len(items) == 3
    assert items[RULE_ID]["live_version"] == live_rules.get_live(RULE_ID).version


def test_a_rule_with_no_live_version_is_listed_without_one(client):
    login(client, "analyst")
    dsl = "IF facility_amount > 1 THEN require_collateral = TRUE"
    made = client.post("/api/rules/RULE-NEW/versions", json={"version": 1, "dsl": dsl})
    assert made.status_code == 201
    [item] = client.get("/api/rules").json()["items"]
    assert (item["live_version"], item["latest_version"], item["latest_status"]) == (
        None,
        1,
        "draft",
    )


def _every_status():
    from src.contracts.rule import RuleStatus

    return tuple(RuleStatus)


def test_no_rule_is_assumed_when_none_is_named(client, live_rules):
    login(client, "analyst")
    body = {"facility_amount": 1, "user_id": "user-1", "borrower_class": "MSE",
            "purpose": "business", "sector": "trade"}  # fmt: skip
    assert client.post("/api/mockbank/decide", json=body).status_code == 422
    assert client.get("/api/mockbank/user/user-1/current").status_code == 422
    other = "RULE-MSE-TAT-01"
    assert client.post("/api/mockbank/decide", json=body | {"rule_id": other}).status_code == 200
    seen = client.get(f"/api/mockbank/user/user-1/current?rule_id={other}").json()
    assert seen["current"]["rule_id"] == other


def test_the_stage_ladder_comes_from_the_one_place_it_is_written_down(client):
    login(client, "analyst")
    got = {s["stage"]: s["users"] for s in sections(client)["stages"]["value"]}
    assert got == {s: len(u) for s, u in DEMO_COHORTS.items() if s}


# ---------------------------------------------------------------- the three-way comparison


def test_no_finished_check_means_no_comparison_and_a_reason(client, api_env):
    import shutil

    shutil.rmtree(api_env["data"] / "runs")
    login(client, "analyst")
    c = sections(client)["comparison"]
    assert c["value"] is None and "No finished check" in c["reason"]


def test_a_missing_policy_is_named_with_the_reason_the_check_recorded(client, api_env, live_rules):
    for f in (api_env["data"] / "runs").glob("*/job.json"):
        job = json.loads(f.read_text(encoding="utf-8"))
        job["reference"] = {**(job.get("reference") or {}), "policy_reason": "the policy was away"}
        f.write_text(json.dumps(job), encoding="utf-8")
    login(client, "analyst")
    v = sections(client)["comparison"]["value"]
    assert v["rule_id"] == RULE_ID and v["circular"]["value"]
    assert v["policy"]["value"] is None
    assert v["policy"]["reason"] == "Not checked — the policy was away"
    assert v["pairs"]["circular_policy"]["status"] == "not_compared_missing_policy"
    assert v["pairs"]["policy_rule"]["reason"] == "Not checked — the policy was away"
    # The rule side is the version the check used, read from the rule store.
    assert v["rule"]["value"] == live_rules.get_live(RULE_ID).dsl
    made = v["pairs"]["circular_rule"]
    assert made["status"] == "compared" and "threshold" in {d["field"] for d in made["differences"]}


def test_all_three_sides_are_shown_when_the_check_compared_them(client, api_env, live_rules):
    from tests.test_api.conftest import _seed_run

    run = "r-00000000000000d2"
    _seed_run(
        api_env["data"] / "runs", "digital_with_policy", run, api_env["users"]["analyst"]["id"]
    )
    f = api_env["data"] / "runs" / run / "job.json"
    job = json.loads(f.read_text(encoding="utf-8")) | {"created_at": "2099-01-01T00:00:00+00:00"}
    f.write_text(json.dumps(job), encoding="utf-8")
    login(client, "analyst")
    v = sections(client)["comparison"]["value"]
    assert v["run_id"] == run
    assert {p["status"] for p in v["pairs"].values()} == {"compared"}
    assert all(
        v[side]["value"] and v[side]["reason"] is None for side in ("circular", "policy", "rule")
    )
    drift = {d["field"] for d in v["pairs"]["policy_rule"]["differences"]}
    assert "threshold" in drift


def test_a_comparison_the_check_never_recorded_is_not_called_compared(client, api_env):
    from src.api import readmodels

    for f in (api_env["data"] / "runs").glob("*/artifact.json"):
        art = json.loads(f.read_text(encoding="utf-8"))
        for finding in art["findings"]:
            finding["diff"] = {}
        f.write_text(json.dumps(art), encoding="utf-8")
    readmodels._load_artifact_cached.cache_clear()
    login(client, "analyst")
    run = client.get("/api/runs").json()
    run_id = (run["items"] if isinstance(run, dict) else run)[0]["run_id"]
    for item in client.get(f"/api/runs/{run_id}/comparisons").json()["items"]:
        assert item["state"] == "not_checked" and item["compared"] == 0
    readmodels._load_artifact_cached.cache_clear()


# ---------------------------------------------------------------- nothing shipped reads the tests


def test_only_the_old_offline_demo_reads_test_data_from_src():
    known = {"src/report/demo_workflow.py", "src/report/findings.py"}  # not reachable from the API
    pattern = re.compile(r"tests[./]fixtures|\"tests\"\s*/\s*\"fixtures\"")
    found = {
        p.relative_to(ROOT).as_posix()
        for p in (ROOT / "src").rglob("*.py")
        if pattern.search(p.read_text(encoding="utf-8"))
    }
    assert found == known


@pytest.mark.parametrize(
    ("shipped", "fixture"),
    [
        ("data/demo/bank_profile.json", "bank_profile.json"),
        ("data/demo/active_obligations.json", "active_obligations.json"),
        ("data/history/rule_repository.json", "rule_repository.json"),
    ],
)
def test_the_shipped_copy_and_the_test_copy_agree(shipped, fixture):
    ours = json.loads((ROOT / shipped).read_text(encoding="utf-8"))
    theirs = json.loads((ROOT / "tests/fixtures/standalone" / fixture).read_text(encoding="utf-8"))
    assert ours == theirs


def test_the_demonstration_bank_is_labelled_as_one(client):
    login(client, "analyst")
    items = {i["kind"]: i for i in client.get("/api/reference").json()["items"]}
    assert "demonstration data" in items["profile"]["detail"]
    assert "demonstration data" in items["active_requirements"]["detail"]
