"""What outside agents really send: A2A 1.0 calls, plain sentences, and links to web pages."""

from __future__ import annotations

import json
import threading

import httpx
import pytest

from src.api import a2a, a2a_compat, jobs, overview, url_fetch

SEEDED = "r-00000000000000d1"
RULE = "RULE-MSE-COLLATERAL-01"


@pytest.fixture()
def call(client, live_rules, monkeypatch):
    monkeypatch.setenv("A2A_BEARER_TOKEN", "test-token")

    def send(method, params):
        r = client.post(
            "/a2a",
            headers={"Authorization": "Bearer test-token"},
            json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
        )
        assert r.status_code == 200, r.text
        if r.headers["content-type"].startswith("text/event-stream"):
            return [json.loads(x[6:]) for x in r.text.split("\n\n") if x.startswith("data: ")]
        return r.json()

    return send


def say(text, **more):
    return {"message": {"role": "ROLE_USER", "messageId": "m", "parts": [{"text": text}]}, **more}


@pytest.mark.parametrize(
    ("text", "skill", "action"),
    [
        ("List the bank's rules", "rule_registry_and_drafts", "list"),
        (f"Show the live rule {RULE}", "rule_registry_and_drafts", "get"),
        (f"version history of {RULE}", "rule_registry_and_drafts", "versions"),
        ("Which bank policies do you have?", "bank_policy_store", "available"),
        ("Which rules are waiting for the three signatures?", "rule_lifecycle_rollout", None),
        ("Is the audit record of the rules intact?", "audit_chain_verification", None),
        ("Show all past analyses", "role_overview_and_metrics", "trend"),
        ("Any open compliance issues?", "compliance_issues", "list"),
        ("Show pending rulebook updates", "rulebook_monitoring", "updates"),
        ("What rollouts are running?", "role_overview_and_metrics", "rollouts"),
        ("What did the last analysis cost?", "role_overview_and_metrics", "costs"),
        ("List the obligations", "obligation_extraction", None),
        ("Compare the circular, the policy and the live rule", "policy_and_rule_comparison", None),
        ("What gaps did you find?", "gap_analysis_and_change_intents", None),
        ("Show the debate between the agents", "adversarial_debate", None),
        ("Verify the quotes", "blind_verification_and_grounding", None),
    ],
)
def test_sentences_reach_the_right_skill(call, text, skill, action):
    _, params, v1 = a2a_compat.normalise("SendMessage", say(text))
    assert v1 and params["skill"] == skill
    if action:
        assert params["action"] == action
    result = call("SendMessage", say(text))["result"]
    assert set(result) in ({"message"}, {"task"})


@pytest.mark.parametrize(
    "text",
    [f"Approve {RULE}", "please sign the rule", "Roll back the last rule", "delete policy 3"],
)
def test_a_sentence_can_never_change_anything(call, text):
    msg = call("SendMessage", say(text))["result"]["message"]
    assert "needs a person" in msg["parts"][0]["text"]


def test_unknown_sentence_says_what_is_possible(call):
    msg = call("SendMessage", say("Hello, what can you do?"))["result"]["message"]
    assert "https://" in msg["parts"][0]["text"]
    assert len(msg["parts"][1]["data"]["skills"]) == 14


def test_url_and_task_id_inside_a_sentence():
    _, p, _ = a2a_compat.normalise("message/send", say("Analyse https://x.org/a.pdf, please."))
    assert p["url"] == "https://x.org/a.pdf"
    _, p, _ = a2a_compat.normalise("message/send", say(f"Compare policy and rule for {SEEDED}"))
    assert (p["taskId"], p["skill"]) == (SEEDED, "policy_and_rule_comparison")


def test_v1_parts_and_metadata_are_read():
    body = {
        "message": {"parts": [{"raw": "aGk=", "filename": "c.pdf"}]},
        "metadata": {"version": 7.0},
    }
    _, p, _ = a2a_compat.normalise("SendMessage", body)
    assert p["version"] == 7
    assert a2a._extract_pdf_part(p) == (b"hi", "c.pdf")
    _, p, _ = a2a_compat.normalise(
        "SendMessage", {"message": {"parts": [{"url": "https://a.b/c"}]}}
    )
    assert a2a._extract_url(p) == "https://a.b/c"
    data = {"skill": "rule_registry_and_drafts", "action": "get", "ruleId": RULE}
    _, p, _ = a2a_compat.normalise("SendMessage", {"message": {"parts": [{"data": data}]}})
    assert p["skill"] == "rule_registry_and_drafts" and p["ruleId"] == RULE


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"message": None},
        {"message": 5},
        {"message": {"parts": 3}},
        {"message": {"parts": [None, 4, {"text": None}]}},
    ],
)
def test_broken_messages_are_refused_politely(call, params):
    assert call("message/send", params)["error"]["code"] == -32602
    assert call("SendStreamingMessage", params)[-1]["error"]["code"] == -32602


def test_v1_task_shape(call):
    got = call("GetTask", {"id": SEEDED})["result"]
    assert got["status"]["state"] == "TASK_STATE_COMPLETED"
    assert got["contextId"] == SEEDED and "history" not in got
    assert got["task"]["metadata"]["telemetry"]
    assert (
        "data" in got["artifacts"][0]["parts"][0] and "kind" not in got["artifacts"][0]["parts"][0]
    )
    assert call("GetTask", {"id": "r-none"})["error"]["code"] == -32001
    listed = call("ListTasks", {})["result"]
    assert listed["totalSize"] == 2 and listed["tasks"][0]["status"]["state"].startswith("TASK_")


def test_task_skill_without_a_task_uses_the_latest(call):
    got = call("message/send", {"skill": "obligation_extraction"})["result"]
    assert got["id"].startswith("r-") and "latest" in got["metadata"]["note"]


def test_a_crash_is_a_json_rpc_error(call, monkeypatch):
    def boom(*_a, **_k):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(overview, "all_changes", boom)
    params = {"skill": "role_overview_and_metrics", "action": "changes"}
    err = call("message/send", params)["error"]
    assert err["code"] == -32603 and "secret" not in err["message"]
    assert call("message/stream", params)[-1]["error"]["code"] == -32603


@pytest.mark.parametrize("method", ["message/stream", "SendStreamingMessage"])
def test_stream_follows_a_run_to_its_end(call, monkeypatch, method):
    monkeypatch.setattr(a2a, "STREAM_POLL_S", 0.05)
    job = {**jobs.load_job(SEEDED), "status": "running"}
    jobs.save_job(job)
    timer = threading.Timer(0.4, lambda: jobs.save_job({**job, "status": "succeeded"}))
    timer.start()
    frames = [f["result"] for f in call(method, {"taskId": SEEDED})]
    timer.join()
    last = frames[-1]["statusUpdate"]
    assert last["metadata"]["telemetry"]
    assert any("artifactUpdate" in f for f in frames)
    if method == "message/stream":
        assert last["final"] is True and last["state"] == "completed"
        assert frames[0]["statusUpdate"]["state"] == "working"
    else:
        assert last["status"]["state"] == "TASK_STATE_COMPLETED"
        assert frames[0]["task"]["status"]["state"] == "TASK_STATE_WORKING"


def test_stream_ends_when_a_run_takes_too_long(call, monkeypatch):
    monkeypatch.setattr(a2a, "STREAM_POLL_S", 0.02)
    monkeypatch.setattr(a2a, "STREAM_MAX_S", 0.1)
    jobs.save_job({**jobs.load_job(SEEDED), "status": "running"})
    last = call("message/stream", {"taskId": SEEDED})[-1]["result"]["statusUpdate"]
    assert last["final"] is True and last["state"] == "working" and "tasks/get" in last["message"]


CIRCULAR = " ".join(
    f"Banks shall comply with requirement number {n} by March 31." for n in range(40)
)
PAGE = f"""<html><head><title>x</title><script>var a = "Banks";</script></head><body>
<div id=menu>{"".join(f"<li><a href=/m{i}>Menu entry {i}</a>" for i in range(200))}</div>
<table><tr><td><p>RBI/2026-27/1</p><a href="https://docs.example/a.PDF">PDF</a>
<p>{CIRCULAR}</p><br>Yours faithfully</td></tr></table><div>Footer text</div></body></html>"""


def _site(pdf_answer: httpx.Response, page: str = PAGE) -> httpx.Client:
    def handler(request):
        if request.url.path.endswith("a.PDF"):
            return pdf_answer
        return httpx.Response(200, headers={"content-type": "text/html"}, text=page)

    return httpx.Client(transport=httpx.MockTransport(handler))


@pytest.mark.parametrize("status", [200, 418])
def test_page_text_is_used_when_the_pdf_is_blocked(monkeypatch, status):
    import pymupdf

    monkeypatch.setattr(url_fetch, "_validate_https_url", lambda _u: ("example", 443))
    blocked = httpx.Response(status, headers={"content-type": "text/html"}, text="<html>no</html>")
    url = "https://example/page"
    got = url_fetch.fetch_public_pdf(url, client=_site(blocked), allow_page_text=True)
    again = url_fetch.fetch_public_pdf(url, client=_site(blocked), allow_page_text=True)
    assert got.from_page_text and got.data == again.data
    text = " ".join(" ".join(p.get_text() for p in pymupdf.open(stream=got.data)).split())
    assert "RBI/2026-27/1" in text and "requirement number 39 by March 31." in text
    assert "Menu entry" not in text and "var a" not in text

    with pytest.raises(url_fetch.UrlFetchError, match="block automated downloads"):
        short = "<html><body><script>challenge()</script>Please wait</body></html>"
        url_fetch.fetch_public_pdf(url, client=_site(blocked, short), allow_page_text=True)
    with pytest.raises(url_fetch.UrlFetchError):
        url_fetch.fetch_public_pdf(url, client=_site(blocked))


def test_hostile_pages_finish_quickly():
    import time

    from src.api.page_text import page_as_pdf

    start = time.monotonic()
    page_as_pdf("<div>word " * 100_000, "https://x")
    page_as_pdf("</p></b>" * 200_000, "https://x")
    page_as_pdf("<script>" * 100_000, "https://x")
    assert page_as_pdf("a " * 2_000_000, "https://x") is None
    assert time.monotonic() - start < 40
