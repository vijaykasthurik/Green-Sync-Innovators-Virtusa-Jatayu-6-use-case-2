"""Upload PDFs and run real analyses through the API, one after another.

    python scripts/perf/drive_runs.py <base_url> <email> <password> <pdf> [<pdf> ...]

Prints one line per finished run: file, run_id, status, wall seconds. Used only to create the
finished runs the perf harness measures; it calls the public API exactly like the UI does.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import httpx


def _get(c: httpx.Client, url: str) -> dict:
    for attempt in range(10):  # Windows keep-alive resets (WinError 10053) are transient
        try:
            return c.get(url).json()
        except httpx.TransportError:
            if attempt == 9:
                raise
            time.sleep(2)
    return {}


def _wait(c: httpx.Client, rid: str, name: str, t0: float) -> None:
    while (s := _get(c, f"/api/runs/{rid}")["status"]) not in ("succeeded", "failed", "cancelled"):
        time.sleep(5)
    print(f"done {name} {rid} {s} {time.time() - t0:.1f}s", flush=True)


def main() -> None:
    base, email, pw, *pdfs = sys.argv[1:]
    c = httpx.Client(base_url=base, timeout=120)
    r = c.post("/api/auth/login", json={"email": email, "password": pw})
    r.raise_for_status()
    csrf = c.cookies.get("csrf") or next(v for k, v in c.cookies.items() if "csrf" in k.lower())
    h = {"x-csrf-token": csrf}
    for pdf in pdfs:
        if pdf.startswith("wait:"):  # resume: wait for an already started run
            _wait(c, pdf[5:], pdf[5:], time.time())
            continue
        p = Path(pdf)
        up = c.post(
            "/api/uploads", headers=h, files={"file": (p.name, p.read_bytes(), "application/pdf")}
        )
        up.raise_for_status()
        tok = up.json()["token"]
        while not (m := _get(c, f"/api/uploads/{tok}"))["classify_done"] and not m.get(
            "classify_error"
        ):
            time.sleep(1)
        t0 = time.time()
        run = c.post("/api/runs", headers=h, data={"upload_token": tok, "allow_duplicate": "true"})
        run.raise_for_status()
        rid = run.json()["run_id"]
        print(f"started {p.name} {rid}", flush=True)
        _wait(c, rid, p.name, t0)


if __name__ == "__main__":
    main()
