"""web/src/auth/access.json must say what the API really does.

The web app uses that file to decide what to offer. This test calls the real API as every role.
When it fails, the API is right and access.json is wrong: correct the file, never the API.
"""

from __future__ import annotations

import json
from pathlib import Path

from src.api import auth
from src.api.users import add_user
from tests.test_api.conftest import PASSWORD, login

ACCESS_FILE = Path(__file__).resolve().parents[2] / "web" / "src" / "auth" / "access.json"
ACCESS: dict[str, list[str]] = json.loads(ACCESS_FILE.read_text("utf-8"))
LEGS = ("compliance", "risk", "it")
RULE = "RULE-ACCESS-MIRROR"
ANALYST_RUN = "r-000000000000005c"  # started by the analyst, so an approver may decide on it


def access_probes(
    role: str, *, run_id: str = ANALYST_RUN, rule: str = RULE, version: int = 1
) -> dict[str, list[tuple[str, str, dict | None]]]:
    """Requests per action. Each fails for another reason once the role check lets it through,
    except signing, which has no role answer until there is something to sign."""
    why = {"reason": "probe"}
    leg = role if role in LEGS else "compliance"
    return {
        "start_run": [
            ("POST", "/api/uploads", None),
            ("POST", "/api/runs", {}),
            ("POST", "/api/runs/none/cancel", None),
        ],
        "report_issue": [("POST", "/api/issues", {})],
        "draft_rule": [
            ("POST", f"/api/rules/{rule}/versions", {}),
            ("POST", "/api/backtest/NONE/1", None),
            ("POST", "/api/gate2/NONE/1/revise", {}),
            (
                "POST",
                f"/api/runs/{run_id}/changes/none/draft",
                {"dsl": "x", "parent_version": 1},
            ),
        ],
        # Page 0 does not exist, so nothing is recorded.
        "mark_page_reviewed": [
            ("POST", f"/api/studio/runs/{run_id}/reviews", {"page": 0, "reviewed": True})
        ],
        "decide_change": [
            ("POST", f"/api/runs/{run_id}/changes/none/decision", {"decision": "approve"})
        ],
        "sign_gate2": [
            ("POST", f"/api/gate2/{rule}/{version}/sign", {"leg": leg, "decision": "approve"})
        ],
        "move_rollout": [("PATCH", "/api/rollout/NONE/stage", {"stage": 5} | why)],
        "roll_back": [("POST", "/api/rollout/NONE/rollback", why)],
        "act_on_issue": [("PATCH", "/api/issues/none/action", {"action": "hold"} | why)],
        "decide_rulebook": [
            ("PATCH", "/api/rulebook/updates/none/decision", {"decision": "rejected"} | why),
            ("POST", "/api/rulebook/fetch", None),
        ],
    }


def _allowed(client, method: str, url: str, body: dict | None) -> bool:
    r = client.request(method, url, json=body)
    if r.status_code == 403:
        # Any other 403 (a stale session check, maker-checker) says nothing about the role.
        assert r.json()["code"] in ("forbidden", "not_authorised"), f"{method} {url}: {r.text}"
        return False
    assert r.status_code != 401 and r.status_code < 500, f"{method} {url}: {r.text}"
    return True


def test_access_file_matches_what_the_api_allows(client):
    claimed = {a: set(roles) for a, roles in ACCESS.items()}
    assert set(access_probes("viewer")) == set(claimed), "every action in access.json needs a probe"

    roles = list(auth.ROLE_RANK)
    for role in roles:
        if role not in ("analyst", "approver", "admin"):
            add_user(f"{role}@bank.test", role, role, PASSWORD)
    login(client, "analyst")
    draft = {"version": 1, "dsl": "IF loan_amount > 1 THEN require_collateral = TRUE"}
    assert client.post(f"/api/rules/{RULE}/versions", json=draft).status_code == 201

    wrong = []
    for role in roles:
        auth.LIMITER._hits.clear()
        login(client, role)
        for action, requests in access_probes(role).items():
            for method, url, body in requests:
                real = _allowed(client, method, url, body)
                if real != (role in claimed[action]):
                    says = "allows" if real else "refuses"
                    wrong.append(f"{action}: the API {says} {role} ({method} {url})")
    assert not wrong, "access.json disagrees with the API:\n" + "\n".join(wrong)
