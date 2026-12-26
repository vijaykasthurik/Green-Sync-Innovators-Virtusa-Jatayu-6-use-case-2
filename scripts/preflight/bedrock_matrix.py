"""Safe Phase 0 preflight: 5 keys x 6 slot aliases in ap-south-1.

Rules:
- NEVER prints, logs, or commits any API key or full account ID.
- Uses neutral aliases only in stdout and report output.
- Explicit connect=10s / read=30s timeouts, max_retries=0, at most 1 retry on timeout/throttle.
- 5-minute overall wall-clock limit; 1s pause between cells; flushes after every line.
"""

from __future__ import annotations

import base64
import json
import os
import re
import statistics
import threading
import time
from pathlib import Path

import httpx2
from dotenv import load_dotenv
from openai import APIStatusError, APITimeoutError, OpenAI

REPO_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(REPO_ROOT / ".env")

OVERALL_LIMIT_S = 300.0
PAUSE_BETWEEN_CALLS_S = 1.0
CONNECT_TIMEOUT_S = 10.0
READ_TIMEOUT_S = 15.0
HARD_CELL_TIMEOUT_S = 18.0

# Internal lookup only — never printed to stdout or written into reports.
_SLOTS: list[tuple[str, str]] = [
    ("slot_a1", "openai.gpt-oss-120b"),
    ("slot_a2", "nvidia.nemotron-super-3-120b"),
    ("slot_a3", "mistral.mistral-large-3-675b-instruct"),
    ("slot_a4", "minimax.minimax-m2.5"),
    ("slot_a5", "moonshotai.kimi-k2.5"),
    ("slot_mid", "openai.gpt-oss-20b"),
]

_KEY_ENVS = [f"BEDROCK_API_KEY_{i}" for i in range(1, 6)]


def _account_last4(token: str) -> str:
    """Extract last 4 digits of account ID embedded in bearer token header (no secret logged)."""
    if not token.startswith("ABSK"):
        return "????"
    try:
        raw = base64.b64decode(token[4:] + "==").decode("utf-8", errors="ignore")
    except Exception:
        return "????"
    m = re.search(r"-at-(\d{12}):", raw)
    return m.group(1)[-4:] if m else "????"


def _classify_error(exc: Exception) -> tuple[str, str]:
    if isinstance(exc, (APITimeoutError, httpx2.TimeoutException)):
        return "timeout", "request exceeded timeout"
    if isinstance(exc, APIStatusError):
        code = exc.status_code
        body = str(exc).lower()
        if code == 429:
            return "throttled", "HTTP 429 rate limited"
        if code == 400:
            if "not supported on this route" in body:
                return "not_in_region", "HTTP 400 route unsupported"
            return "bad_request", "HTTP 400 rejected request kwargs"
        if code == 401:
            return "access_denied", "HTTP 401 unauthorized"
        if code == 403:
            if "model" in body and ("access" in body or "enable" in body or "not allowed" in body):
                return "model_not_enabled", "HTTP 403 model access disabled"
            return "access_denied", "HTTP 403 forbidden"
        if code == 404:
            if "region" in body or "not found" in body:
                return "not_in_region", "HTTP 404 unavailable on route"
            return "model_not_enabled", "HTTP 404 model not enabled"
        return "other", f"HTTP {code}"
    return "other", type(exc).__name__


def _call_once(api_key: str, base_url: str, model_id: str) -> tuple[bool, int, str, str]:
    box: dict = {}

    def _run() -> None:
        timeout = httpx2.Timeout(
            connect=CONNECT_TIMEOUT_S,
            read=READ_TIMEOUT_S,
            write=CONNECT_TIMEOUT_S,
            pool=CONNECT_TIMEOUT_S,
        )
        client = OpenAI(
            api_key=api_key,
            base_url=base_url,
            max_retries=0,
            timeout=timeout,
        )
        t0 = time.monotonic()
        try:
            stream = client.chat.completions.create(
                model=model_id,
                messages=[
                    {"role": "system", "content": "Reply with OK"},
                    {"role": "user", "content": "OK"},
                ],
                temperature=0.0,
                max_tokens=5,
                stream=True,
                stream_options={"include_usage": True},
            )
            for _chunk in stream:
                if time.monotonic() - t0 > HARD_CELL_TIMEOUT_S:
                    raise TimeoutError("stream exceeded read deadline")
            ms = int((time.monotonic() - t0) * 1000)
            box["res"] = (True, ms, "OK", "")
        except Exception as exc:
            ms = int((time.monotonic() - t0) * 1000)
            etype, detail = _classify_error(exc)
            box["res"] = (False, ms, etype, detail)
        finally:
            try:
                client.close()
            except Exception:
                pass

    t0_wall = time.monotonic()
    th = threading.Thread(target=_run, daemon=True)
    th.start()
    th.join(timeout=HARD_CELL_TIMEOUT_S)
    if th.is_alive():
        return False, int((time.monotonic() - t0_wall) * 1000), "timeout", "hard thread timeout"
    return box.get("res", (False, int((time.monotonic() - t0_wall) * 1000), "other", "no result"))


def _probe_cell(
    api_key: str,
    mantle_url: str,
    runtime_url: str,
    model_id: str,
) -> tuple[bool, int, str, str, int]:
    """Return (ok, ms, status_or_etype, detail, calls_made)."""
    calls = 0
    for attempt in range(2):  # at most 1 retry (timeout / throttled only)
        calls += 1
        ok, ms, etype, detail = _call_once(api_key, mantle_url, model_id)
        if ok:
            return True, ms, "OK", "", calls
        if etype == "not_in_region":
            calls += 1
            ok2, ms2, etype2, detail2 = _call_once(api_key, runtime_url, model_id)
            return ok2, ms2, ("OK" if ok2 else etype2), detail2, calls
        if etype in ("timeout", "throttled") and attempt == 0:
            time.sleep(1.0)
            continue
        return False, ms, etype, detail, calls
    return False, 0, "other", "exhausted", calls


def main() -> int:
    region = os.environ.get("BEDROCK_REGION", "ap-south-1")
    mantle_url = f"https://bedrock-mantle.{region}.api.aws/v1"
    runtime_url = f"https://bedrock-runtime.{region}.amazonaws.com/openai/v1"

    keys: list[tuple[str, str, str]] = []
    for idx, env_name in enumerate(_KEY_ENVS, start=1):
        val = os.environ.get(env_name, "").strip()
        keys.append((f"key#{idx}", val, _account_last4(val)))

    start = time.monotonic()
    results: dict[tuple[str, str], dict] = {}
    total_calls = 0
    stopped_early = False

    print(f"Preflight start | region={region} | limit={int(OVERALL_LIMIT_S)}s", flush=True)
    for klabel, kval, acct4 in keys:
        if not kval:
            for alias, _mid in _SLOTS:
                results[(klabel, alias)] = {
                    "ok": False,
                    "ms": 0,
                    "etype": "access_denied",
                    "detail": "env var missing",
                }
                print(f"{klabel} | {alias} | ERROR | 0 ms | access_denied", flush=True)
            continue
        for alias, model_id in _SLOTS:
            if time.monotonic() - start >= OVERALL_LIMIT_S:
                stopped_early = True
                break
            ok, ms, status_tag, detail, calls = _probe_cell(kval, mantle_url, runtime_url, model_id)
            total_calls += calls
            results[(klabel, alias)] = {
                "ok": ok,
                "ms": ms,
                "etype": status_tag,
                "detail": detail,
                "acct4": acct4,
            }
            outcome = "OK" if ok else "ERROR"
            suffix = f" ({detail})" if detail else ""
            print(f"{klabel} | {alias} | {outcome} | {ms} ms | {status_tag}{suffix}", flush=True)
            time.sleep(PAUSE_BETWEEN_CALLS_S)
        if stopped_early:
            break

    elapsed_s = round(time.monotonic() - start, 1)
    ok_count = sum(1 for r in results.values() if r["ok"])
    distinct_accts = sorted({acct4 for _kl, _kv, acct4 in keys if acct4 != "????"})

    # Write sanitized JSON summary for report generation (no keys, no model IDs, no hostnames)
    summary_path = REPO_ROOT / "scripts" / "preflight" / "last_matrix.json"
    summary = {
        "region": region,
        "elapsed_s": elapsed_s,
        "stopped_early": stopped_early,
        "total_calls": total_calls,
        "ok_count": ok_count,
        "total_cells": len(_KEY_ENVS) * len(_SLOTS),
        "accounts_last4": [{"key": kl, "last4": a4} for kl, _kv, a4 in keys],
        "distinct_account_count": len(distinct_accts),
        "aliases": [a for a, _m in _SLOTS],
        "cells": {f"{k}|{a}": v for (k, a), v in results.items()},
    }
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    # Quick console rollup
    print(
        f"DONE | ok={ok_count}/30 | calls={total_calls} | elapsed={elapsed_s}s "
        f"| accounts={len(distinct_accts)} | stopped_early={stopped_early}",
        flush=True,
    )
    for alias, _m in _SLOTS:
        lats = [
            results[(kl, alias)]["ms"]
            for kl, _kv, _a in keys
            if results.get((kl, alias), {}).get("ok")
        ]
        med = int(statistics.median(lats)) if lats else None
        print(f"ALIAS {alias}: {len(lats)}/5 keys OK | median_ms={med}", flush=True)
    # Exit cleanly even if a daemon thread is still blocked in a hung TLS/socket read.
    os._exit(0)


if __name__ == "__main__":
    raise SystemExit(main())
