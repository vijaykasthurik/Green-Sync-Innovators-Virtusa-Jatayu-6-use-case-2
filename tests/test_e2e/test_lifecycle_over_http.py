"""One circular, from upload to a rolled-back rule, over HTTP with real sessions.

A real API server and its real worker process run in a folder of their own. The test only signs in
and sends requests, as seven different people. Users and the bank's existing rules are put there by
the operator's own commands, before the server starts.

The AI answers are the ones recorded for this circular (tests/fixtures/test_circular/README.md), so
no key is needed and nothing is sent anywhere. ``E2E_AI=live`` asks the real service instead.

The steps run in order. One that needs an earlier step which failed, fails too and names it.
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

from tests.test_api.test_access_mirror import ACCESS, access_probes

REPO = Path(__file__).resolve().parents[2]
CIRCULAR = REPO / "tests/fixtures/test_circular/test_circular.pdf"
ANSWERS = REPO / "tests/fixtures/test_circular/ai_answers"
POLICY = REPO / "tests/fixtures/track_a/pdfs/kvb_msme_policy.pdf"
RULE = "RULE-MSE-COLLATERAL-01"
LAKH = 100_000
LEGS = ("compliance", "risk", "it")
PEOPLE = {
    "viewer": "viewer", "compliance": "compliance", "risk": "risk", "it": "it",
    "analyst": "analyst", "approver": "approver", "approver2": "approver", "admin": "admin",
}  # fmt: skip
PASSWORD = "correct horse battery"
LIVE = os.environ.get("E2E_AI") == "live"
DONE = ("succeeded", "failed", "cancelled")


class Bank:
    """A running server, one signed-in browser session per person, and what the steps found."""

    def __init__(self, url: str) -> None:
        self.url = url
        self.found: dict = {}
        self.people = {who: httpx.Client(base_url=url, timeout=120) for who in PEOPLE}
        for who, c in self.people.items():
            r = c.post("/api/auth/login", json={"email": f"{who}@bank.test", "password": PASSWORD})
            assert r.status_code == 200, r.text
            assert r.json()["user"]["role"] == PEOPLE[who]
            c.headers["x-csrf-token"] = r.json()["csrf"]

    def __getitem__(self, who: str) -> httpx.Client:
        return self.people[who]

    def need(self, key: str, step: str):
        """What an earlier step left behind. Without it this step cannot run, and says so."""
        if key not in self.found:
            pytest.fail(f"this step could not run: “{step}” did not finish")
        return self.found[key]

    def analyse(self, who: str, **form) -> dict:
        r = self[who].post(
            "/api/runs",
            files={"file": (CIRCULAR.name, CIRCULAR.read_bytes(), "application/pdf")},
            data=form,
        )
        assert r.status_code == 201, r.text
        run_id, end = r.json()["run_id"], time.monotonic() + (1500 if LIVE else 180)
        while (run := self[who].get(f"/api/runs/{run_id}").json())["status"] not in DONE:
            assert time.monotonic() < end, f"the analysis is still {run['status']}"
            time.sleep(1)
        assert run["status"] == "succeeded", (
            f"{run['error']} — without a key the recorded answers must fit the code: see "
            "tests/fixtures/test_circular/README.md"
        )
        return run


def _ok(r: httpx.Response, status: int = 200) -> dict:
    assert r.status_code == status, f"{r.request.method} {r.request.url}: {r.text}"
    return r.json()


def _refused(r: httpx.Response, status: int, code: str) -> str:
    assert (r.status_code, r.json().get("code")) == (status, code), r.text
    return r.json()["message"]


@pytest.fixture(scope="module")
def bank(tmp_path_factory):
    home = tmp_path_factory.mktemp("bank")
    answers = home / "ai"
    shutil.copytree(ANSWERS, answers) if not LIVE else answers.mkdir()
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {k: v for k, v in os.environ.items() if not k.startswith("API_")} | {
        "API_DATA_DIR": str(home / "api"),
        "API_PORT": str(port),
        "API_SECURE_COOKIES": "false",
        "API_SESSION_SECRET": "end-to-end",
        "API_LOG_JSON": "false",
        "API_LOGIN_RATE_PER_MINUTE": "100",
        "API_LLM_CACHE_DIR": str(answers),
        "LLM_CACHE": "1",
        "API_OCR_CACHE_DIR": str(home / "ocr"),
        "API_INGESTION_DB": str(home / "pipeline.db"),
        "DATABASE_URL": f"sqlite:///{home / 'pipeline.db'}",
        "ROLLOUT_MIN_STAGE_SECONDS": "0",  # the wait at each stage has its own tests
        "PYTHONUTF8": "1",
    }
    if not LIVE:  # set but empty: an answer that was not recorded must fail, never go out
        env |= (
            {f"TYPHOON_API_KEY_{i}": "" for i in range(1, 5)}
            | {f"BEDROCK_API_KEY_{i}": "" for i in range(1, 6)}
            | {"NVIDIA_API_KEY": ""}
        )

    def command(*args: str, typed: str = "") -> None:
        done = subprocess.run(
            [sys.executable, "-m", *args], cwd=REPO, env=env, input=typed, text=True,
            capture_output=True,
        )  # fmt: skip
        assert done.returncode == 0, done.stderr

    for who, role in PEOPLE.items():
        command("src.api.users", "add", f"{who}@bank.test", "--name", who.title(), "--role", role,
                "--password-stdin", typed=PASSWORD + "\n")  # fmt: skip
    command("src.mockbank.seed", "--actor", "setup")

    log = (home / "server.log").open("w", encoding="utf-8")
    server = subprocess.Popen(
        [sys.executable, "-m", "src.api.app"], cwd=REPO, env=env, stdout=log, stderr=log
    )
    try:
        url, end = f"http://127.0.0.1:{port}", time.monotonic() + 60
        while True:
            try:
                httpx.get(f"{url}/api/health", timeout=2)
                break
            except httpx.HTTPError:
                assert server.poll() is None, (home / "server.log").read_text("utf-8")
                assert time.monotonic() < end, "the server did not start"
                time.sleep(0.3)
        yield Bank(url)
    finally:
        if sys.platform == "win32":  # ending the server alone would leave its worker running
            subprocess.run(["taskkill", "/PID", str(server.pid), "/T", "/F"], capture_output=True)
        server.terminate()
        server.wait(timeout=30)
        log.close()


# ------------------------------------------------------------------ the sequence


def test_01_an_analyst_uploads_a_circular_and_it_is_analysed(bank):
    run = bank.analyse("analyst")
    assert run["pages"] == 2
    assert run["reference"]["rules_included"], run["reference"]["rules_reason"]
    bank.found["run"] = run["run_id"]


def test_02_every_obligation_has_its_quote(bank):
    run_id = bank.need("run", "the analysis")
    items = _ok(bank["analyst"].get(f"/api/studio/runs/{run_id}/obligations"))
    text = " ".join(_circular_text().split())
    # What the second reader set aside or A5 ruled out (does_not_apply) is not a bank obligation.
    ruled_out = [o for o in items if o.get("a5_ruling") == "does_not_apply"]
    items = [o for o in items if o["status"] != "QUARANTINED" and o.get("a5_ruling") != "does_not_apply"]
    # The readers named the duty in clause 3 differently, so it is listed once for each of them.
    for o in items:
        assert o["quote"] and " ".join(o["quote"].split()) in text
    by_clause = {o["clause_id"].split("::")[1]: o for o in items}
    assert len({" ".join(o["quote"].split()) for o in items}) == 3
    assert set(by_clause) == {
        "2-collateral", "3-acknowledgement-of-applications", "4-disclosure-of-charges"
    }  # fmt: skip
    money = by_clause["2-collateral"]
    assert money["action"] == "prohibit"
    # "The Authority shall review" binds the regulator: ruled does_not_apply OR flagged for a person.
    if ruled_out:
        assert any("The Authority shall review" in (o.get("quote") or "") for o in ruled_out)
    else:
        found = _ok(bank["analyst"].get(f"/api/runs/{run_id}/requirements"))
        [flagged] = found["flagged_clauses"]
        assert "The Authority shall review" in flagged["quote"]


def test_03_the_circular_is_compared_with_the_live_rule(bank):
    run_id = bank.need("run", "the analysis")
    live = _ok(bank["analyst"].get(f"/api/rules/{RULE}"))
    used = _ok(bank["analyst"].get(f"/api/runs/{run_id}"))["reference"]["rules_used"]
    assert {"rule_id": RULE, "version": live["version"], "share": 100} in used
    pairs = _comparisons(bank, run_id)
    assert set(pairs) == {"circular_policy", "circular_rule", "policy_rule"}
    assert pairs["circular_rule"]["state"] == "differences" and pairs["circular_rule"]["compared"]
    # The planted conflict: no collateral up to 15 lakh, where the live rule asks above 5 lakh.
    change = _rule_change(bank["analyst"], run_id)
    assert "prohibit" in change["required_state_raw"], change
    assert "require" in change["current_state_raw"], change
    # No policy is stored yet. That is said, and is not shown as a comparison without differences.
    for key in ("circular_policy", "policy_rule"):
        assert (pairs[key]["state"], pairs[key]["compared"]) == ("not_checked", 0), pairs[key]
        assert "no bank policy has been uploaded" in " ".join(pairs[key]["reasons"])


def test_03b_the_policy_is_compared_with_the_live_rule(bank):
    """Unmatched / unavailable policy comparison fails closed to human review (never auto-passes)."""
    bank.need("run", "the analysis")
    r = bank["admin"].post(
        "/api/admin/policies", files={"file": (POLICY.name, POLICY.read_bytes(), "application/pdf")}
    )
    sha = _ok(r, 201)["sha256"]
    try:
        run = bank.analyse("analyst", allow_duplicate="true")
        pairs = _comparisons(bank, run["run_id"])
        assert pairs["policy_rule"]["state"] == "not_checked"
        items = _ok(bank["analyst"].get(f"/api/studio/runs/{run['run_id']}/obligations"))
        assert items, "expected at least one obligation in studio obligations"
        unmatched = [
            it
            for it in items
            if (it.get("diff") or {}).get("policy_vs_rule_status")
            in (
                None,
                "not_compared_missing_policy",
                "not_compared_missing_both",
                "not_compared_embedding_unavailable",
                "skipped",
            )
        ]
        assert unmatched, "expected unmatched policy_vs_rule obligation"
        assert all(it.get("requires_review") is True for it in unmatched)
        assert all(it.get("can_auto_pass") is False for it in unmatched)
    finally:
        _ok(bank["admin"].post(f"/api/admin/policies/{sha}/withdraw"))


def test_04_an_approver_accepts_the_change_but_never_on_their_own_run(bank):
    run_id = bank.need("run", "the analysis")
    own = bank.analyse("approver2", allow_duplicate="true")["run_id"]
    change = _rule_change(bank["approver2"], own)
    decision = f"/api/runs/{own}/changes/{change['id']}/decision"
    _refused(bank["approver2"].post(decision, json={"decision": "approve"}), 403, "maker_checker")

    change = _rule_change(bank["approver"], run_id)
    assert change["can_decide"]
    url = f"/api/runs/{run_id}/changes/{change['id']}"
    _ok(bank["approver"].post(f"{url}/decision", json={"decision": "approve", "note": "agreed"}))
    bank.found["change"] = url


def test_05_the_acceptance_opens_a_draft_with_the_circulars_sentence(bank):
    url = bank.need("change", "the approver's decision")
    offer = _ok(bank["analyst"].get(f"{url}/draft"))
    assert (offer["state"], offer["rule_id"]) == ("offered", RULE), offer
    body = {"dsl": offer["dsl"], "parent_version": offer["parent_version"]}
    made = _ok(bank["analyst"].post(f"{url}/draft", json=body), 201)
    assert made["state"] == "created" and made["rule_status"] == "draft"
    assert "facility_amount > 1500000" in made["dsl"]
    assert " ".join(made["source_quote"].split()) in " ".join(_circular_text().split())
    bank.found["draft"] = made["version"]
    bank.found["before"] = made["parent_version"]


def test_06_the_draft_is_backtested(bank):
    version = bank.need("draft", "the draft")
    r = _ok(bank["analyst"].post(f"/api/backtest/{RULE}/{version}"))
    assert r["compared_with"] == bank.found["before"]
    assert r["backtest"], r["self_test"]
    waiting = _ok(bank["risk"].get("/api/gate2/waiting"))["items"]
    item = next(i for i in waiting if i["version"] == version)
    assert item["has_backtest"], "the signers are not shown the backtest"
    assert item["gate2"]["waiting_for"] == list(LEGS)
    bank.found["backtest"] = version


def test_07_three_people_each_sign_their_own_leg(bank):
    version = bank.need("backtest", "the backtest")
    url = f"/api/gate2/{RULE}/{version}/sign"

    def sign(who: str, leg: str) -> httpx.Response:
        return bank[who].post(url, json={"leg": leg, "decision": "approve"})

    for leg in LEGS:
        _refused(sign("admin", leg), 403, "not_authorised")
    for i, leg in enumerate(LEGS):
        state = _ok(sign(leg, leg))
        assert state["waiting_for"] == list(LEGS[i + 1 :])
        for other in LEGS:  # neither the same leg again nor somebody else's
            assert "already signed" in _refused(sign(leg, other), 409, "refused")
    assert state["status"] == "passed"
    assert len({s["actor"] for s in state["signatures"]}) == 3
    bank.found["signed"] = version


def test_08_shadow_starts_and_sees_enough_traffic(bank):
    version = bank.need("signed", "the three signatures")
    _refused(bank["analyst"].post(f"/api/shadow/{RULE}/{version}/start"), 403, "not_authorised")
    first = _ok(bank["admin"].post(f"/api/shadow/{RULE}/{version}/start"))
    assert not first["coverage_met"] and first["coverage_reason"]
    early = bank["admin"].patch(f"/api/rollout/{RULE}/stage", json={"stage": 5, "reason": "early"})
    _refused(early, 409, "blocked")
    for i in range(1000):  # until the server itself says it has seen enough
        _decide(bank, customer_id=f"CUST-{i:06d}", amount=(4 + i % 20) * LAKH)
        if i % 50 == 49 and _shadow(bank, version)["coverage_met"]:
            break
    seen = _shadow(bank, version)
    assert seen["coverage_met"], seen["coverage_reason"]
    assert seen["evaluated"] == i + 1 and seen["differed"] > 0 and seen["unexplained"] == 0
    bank.found["shadowed"] = version


def test_09_an_admin_moves_the_first_stage(bank):
    version = bank.need("shadowed", "the shadow run")
    body = {"stage": 5, "reason": "first stage"}
    _refused(bank["approver"].patch(f"/api/rollout/{RULE}/stage", json=body), 403, "not_authorised")
    state = _ok(bank["admin"].patch(f"/api/rollout/{RULE}/stage", json=body))
    assert (state["version"], state["stage"]) == (version, 5) and state["cohort"]
    who = state["cohort"][0]
    assert _decide(bank, user_id=who, amount=10 * LAKH)["rule_version"] == version
    bank.found["live"], bank.found["borrower"] = version, who


def test_10_a_borrower_reports_a_critical_issue(bank):
    """Borrowers have no account: a member of staff who may report writes it down for them."""
    version = bank.need("live", "the first stage")
    issue = _ok(
        bank["analyst"].post(
            "/api/issues",
            json={"user_id": bank.found["borrower"], "rule_id": RULE, "rule_version": version,
                  "stage": 5, "severity": "critical", "description": "Collateral was asked for"},
        ),
        201,
    )  # fmt: skip
    queue = _ok(bank["admin"].get("/api/issues"))
    assert queue["armed"] and queue["open_critical_count"] == 1
    bank.found["issue"] = issue["issue_id"]


def test_11_the_issue_blocks_the_next_stage(bank):
    issue = bank.need("issue", "the borrower's report")
    r = bank["admin"].patch(f"/api/rollout/{RULE}/stage", json={"stage": 25, "reason": "next"})
    assert issue in _refused(r, 409, "blocked")
    assert _ok(bank["admin"].get(f"/api/rollout/{RULE}"))["stage"] == 5
    bank.found["blocked"] = True


def test_12_a_viewer_is_refused_every_action(bank):
    run_id = bank.need("run", "the analysis")
    version = bank.need("live", "the first stage")
    probes = access_probes("viewer", run_id=run_id, rule=RULE, version=version)
    assert set(probes) == set(ACCESS), "every action in access.json is tried"
    for action, requests in probes.items():
        assert "viewer" not in ACCESS[action]
        for method, url, body in requests:
            r = bank["viewer"].request(method, url, json=body)
            assert r.status_code == 403, f"{action}: {method} {url} answered {r.status_code}"


def test_13_an_admin_rolls_back(bank):
    bank.need("blocked", "the blocked stage")
    before = bank.found["before"]
    url, body = f"/api/rollout/{RULE}/rollback", {"reason": "critical issue"}
    _refused(bank["analyst"].post(url, json=body), 403, "not_authorised")
    _ok(bank["admin"].post(url, json=body | {"issue_id": bank.found["issue"]}))
    assert _ok(bank["viewer"].get(f"/api/rules/{RULE}"))["version"] == before
    served = _decide(bank, user_id=bank.found["borrower"], amount=10 * LAKH)
    assert served["rule_version"] == before
    bank.found["rolled_back"] = True


def test_14_every_record_of_the_sequence_verifies(bank):
    bank.need("rolled_back", "the rollback")
    audit = _ok(bank["viewer"].get(f"/api/runs/{bank.found['run']}/audit"))
    assert audit["verified"] is True and audit["user_actions_verified"] is True
    actions = [e["action"] for e in audit["events"]]
    for expected in ("structural_diff", "rule_draft_confirmed", "rule_draft_created"):
        assert expected in actions
    after = _ok(bank["viewer"].get("/api/lifecycle/audit"))
    assert after["verified"] is True
    assert {r["record"]: r["verified"] for r in after["records"]} == {
        "rules": True, "lifecycle": True, "issues": True
    }  # fmt: skip
    assert all(r["events"] > 0 for r in after["records"])


# ------------------------------------------------------------------ small helpers


def _circular_text() -> str:
    import pymupdf

    with pymupdf.open(CIRCULAR) as doc:
        return "\n".join(page.get_text() for page in doc)


def _comparisons(bank: Bank, run_id: str) -> dict:
    items = _ok(bank["analyst"].get(f"/api/runs/{run_id}/comparisons"))["items"]
    return {i["key"]: i for i in items}


def _rule_change(client: httpx.Client, run_id: str) -> dict:
    items = _ok(client.get(f"/api/runs/{run_id}/changes"))["items"]
    return next(c for c in items if RULE in c["target"])


def _shadow(bank: Bank, version: int) -> dict:
    return _ok(bank["admin"].get(f"/api/shadow/{RULE}/{version}"))


def _decide(bank: Bank, *, amount: int, **who: str) -> dict:
    body = {"rule_id": RULE, "facility_amount": amount, "borrower_class": "MSE",
            "purpose": "business", "sector": "trade"}  # fmt: skip
    return _ok(bank["analyst"].post("/api/mockbank/decide", json=body | who))
