"""Calls the live A2A endpoint the way an outside agent does, and prints PASS or FAIL.

    python scripts/check_a2a_live.py              read-only
    python scripts/check_a2a_live.py --analyse    also analyses one public web page (a few cents)
    python scripts/check_a2a_live.py --preview-page   shows the text of that page, calls nothing

Reads A2A_BEARER_TOKEN from .env. Never prints it.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
from dotenv import dotenv_values

BASE = "https://vincara-api-rm3caiqrqa-as.a.run.app"
RBI_PAGE = "https://rbi.org.in/scripts/NotificationUser.aspx?Id=13782&Mode=0"
RBI_PDF = (
    "https://rbidocs.rbi.org.in/rdocs/notification/PDFs/NT79258FF36ECA8F4886B3B01F55D166C2B2.PDF"
)
RULE = "RULE-MSE-COLLATERAL-01"
SENTENCES = (
    "List the bank's rules",
    f"Show the live rule {RULE}",
    "Which bank policies do you have?",
    "Which rules are waiting for signatures?",
    "Show all past analyses",
    "Show pending rulebook updates",
    "What rollouts are running?",
    "Any open compliance issues?",
    "Is the audit record of the rules intact?",
    "List the obligations of the latest analysis",
    "Compare the circular, the policy and the live rule",
    "Show the pages of the latest analysis",
    "Hello, what can you do?",
)


def preview_page() -> int:
    """Download the web page on this computer and show the text that would be analysed."""
    import pymupdf

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from src.api.url_fetch import UrlFetchError, fetch_public_pdf

    try:
        got = fetch_public_pdf(RBI_PAGE, allow_page_text=True)
    except UrlFetchError as exc:
        print(f"REFUSED: {exc}")
        return 1
    text = "\n".join(page.get_text() for page in pymupdf.open(stream=got.data))
    print(f"made from page text: {got.from_page_text}; words: {len(text.split())}")
    print(f"--- START\n{text[:1200]}\n--- END\n{text[-500:]}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=BASE)
    ap.add_argument("--analyse", action="store_true")
    ap.add_argument("--preview-page", action="store_true")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    if args.preview_page:
        return preview_page()
    env = dotenv_values(Path(__file__).resolve().parents[1] / ".env")
    token = (env.get("A2A_BEARER_TOKEN") or "").strip()
    if not token:
        print("STOP: A2A_BEARER_TOKEN is not in .env")
        return 1
    http = httpx.Client(
        base_url=args.base, headers={"Authorization": f"Bearer {token}"}, timeout=120
    )
    failed: list[str] = []

    def rpc(method: str, params: dict) -> dict:
        body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        r = http.post("/a2a", json=body)
        r.raise_for_status()
        return r.json()

    def say(text: str) -> dict:
        return {"message": {"messageId": "1", "role": "ROLE_USER", "parts": [{"text": text}]}}

    def check(name: str, fn) -> None:
        start = time.monotonic()
        try:
            detail, ok = fn(), True
        except Exception as exc:
            detail, ok = f"{type(exc).__name__}: {exc}", False
            failed.append(name)
        took = time.monotonic() - start
        shown = str(detail).replace(token, "[HIDDEN]")[:160]
        print(f"{'PASS' if ok else 'FAIL'}  {name}  ({took:.1f}s)  {shown}", flush=True)

    def answered(method: str, params: dict) -> str:
        body = rpc(method, params)
        assert "result" in body, body.get("error")
        return "answered: " + ", ".join(list(body["result"])[:2])

    def refused(method: str, params: dict) -> str:
        body = rpc(method, params)
        assert "error" in body, "was not refused"
        return body["error"]["message"]

    def version() -> str:
        card = http.get("/.well-known/agent-card.json").json()
        assert card["version"] == "1.2.1", f"live version is {card['version']}"
        return card["version"]

    check("agent card is the new version", version)
    for skill, action in (
        ("role_overview_and_metrics", "paths"),
        ("role_overview_and_metrics", "rollouts"),
        ("rulebook_monitoring", "updates"),
    ):
        params = {"skill": skill, "action": action}
        check(f"{skill}/{action}", lambda p=params: answered("message/send", p))
    for text in SENTENCES:
        check(f"sentence: {text}", lambda t=text: answered("SendMessage", say(t)))

    def needs_person() -> str:
        text = rpc("SendMessage", say(f"Approve {RULE}"))["result"]["message"]["parts"][0]["text"]
        assert "needs a person" in text, text
        return text

    check("an order to approve is not carried out", needs_person)
    check("ListTasks", lambda: answered("ListTasks", {"pageSize": 5}))
    check("unknown task", lambda: refused("GetTask", {"id": "r-0000000000000000"}))
    check("blocked RBI PDF is refused clearly", lambda: refused("SendMessage", {"url": RBI_PDF}))

    def stream(params: dict) -> dict:
        body = {"jsonrpc": "2.0", "id": 1, "method": "SendStreamingMessage", "params": params}
        last: dict = {}
        with http.stream("POST", "/a2a", json=body, timeout=httpx.Timeout(60, read=120)) as r:
            r.raise_for_status()
            for line in r.iter_lines():
                if line.startswith("data: "):
                    last = json.loads(line[6:])
        assert "result" in last, last.get("error")
        return last["result"]

    check("streaming", lambda: list(stream(say("Show the latest analysis"))))

    def together() -> str:
        with ThreadPoolExecutor(20) as pool:
            list(pool.map(lambda t: answered("SendMessage", say(t)), SENTENCES[:9] * 3))
        assert http.get("/api/health").json()["ok"] is True
        return "27 calls, 20 at a time, site healthy"

    check("many calls at once", together)

    def analyse() -> str:
        last = stream(say(f"Analyse {RBI_PAGE}"))["statusUpdate"]
        assert last["status"]["state"] == "TASK_STATE_COMPLETED", last["status"]
        return f"task {last['taskId']}, telemetry {last['metadata']['telemetry']}"

    if args.analyse:
        check("RBI web page analysed, stream followed to the end", analyse)
    print(f"\n{len(failed)} failed" + (": " + "; ".join(failed) if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
