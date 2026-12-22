"""Golden responses for every read endpoint the UI uses.

    python scripts/perf/golden.py capture <base_url> <out_dir> <label=run_id> [...]
    python scripts/perf/golden.py compare <base_url> <golden_dir> <label=run_id> [...]

capture: GET every read endpoint for each finished run and save the parsed JSON (page images are
stored as sha256 + byte length). compare: fetch again and require deep equality, list order
included. Exit code 1 and a per-endpoint report on any difference.

Values that legitimately change between two identical requests (measured with a double capture:
see VOLATILE) are compared after masking, and the mask is listed in the report.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import httpx

EMAIL = "analyst@e2e.test"
PASSWORD = "e2e-password-123"

# endpoint key -> JSON paths whose values differ between two back-to-back identical requests.
# Filled from a double capture; empty means "everything must match exactly".
VOLATILE: dict[str, list[str]] = {}


def _client(base: str) -> httpx.Client:
    c = httpx.Client(base_url=base, timeout=120)
    c.post("/api/auth/login", json={"email": EMAIL, "password": PASSWORD}).raise_for_status()
    return c


def _get(c: httpx.Client, url: str) -> Any:
    r = c.get(url)
    if r.headers.get("content-type", "").startswith("image/"):
        return {
            "status": r.status_code,
            "sha256": hashlib.sha256(r.content).hexdigest(),
            "len": len(r.content),
        }
    try:
        body = r.json()
    except ValueError:
        body = r.text
    return {"status": r.status_code, "body": body}


def endpoints(c: httpx.Client, rid: str) -> dict[str, str]:
    eps = {
        "run": f"/api/runs/{rid}",
        "events_log": f"/api/runs/{rid}/events/log",
        "pages": f"/api/runs/{rid}/pages",
        "requirements": f"/api/runs/{rid}/requirements",
        "comparisons": f"/api/runs/{rid}/comparisons",
        "changes": f"/api/runs/{rid}/changes",
        "audit": f"/api/runs/{rid}/audit",
        "studio_events": f"/api/studio/runs/{rid}/events",
        "studio_metrics": f"/api/studio/runs/{rid}/metrics",
        "studio_pages": f"/api/studio/runs/{rid}/pages",
        "studio_obligations": f"/api/studio/runs/{rid}/obligations",
        "studio_calls": f"/api/studio/runs/{rid}/calls",
        "studio_reviews": f"/api/studio/runs/{rid}/reviews",
    }
    reqs = c.get(f"/api/runs/{rid}/requirements").json()
    for item in reqs.get("items", []) if isinstance(reqs, dict) else []:
        rq = item.get("id")
        if rq:
            eps[f"requirement__{rq}"] = f"/api/runs/{rid}/requirements/{rq}"
    pages = c.get(f"/api/runs/{rid}").json().get("pages") or 0
    # studio page list is computed lazily; wait until ready so the detail endpoints are stable
    for _ in range(240):
        t = c.get(f"/api/studio/runs/{rid}/pages").json()
        if t.get("ready"):
            break
        import time

        time.sleep(0.5)
    for n in range(1, int(pages) + 1):
        eps[f"studio_page_{n}"] = f"/api/studio/runs/{rid}/pages/{n}"
    for n in (1, min(3, int(pages))):
        eps[f"studio_page_{n}_image"] = f"/api/studio/runs/{rid}/pages/{n}/image"
    return eps


GLOBAL = {
    "runs_list": "/api/runs?page=1&page_size=100",
    "trend": "/api/studio/trend",
    "reference": "/api/reference",
}


_ACTIVE = {"queued", "starting", "running"}


def _stable(obj: Any) -> Any:
    """Elapsed time of a run that is still running changes between any two requests; mask it
    (only for active runs - finished runs must match exactly)."""
    if isinstance(obj, list):
        return [_stable(x) for x in obj]
    if isinstance(obj, dict):
        out = {k: _stable(v) for k, v in obj.items()}
        if out.get("status") in _ACTIVE and "duration_s" in out:
            out["duration_s"] = "<running>"
        return out
    return obj


def _mask(obj: Any, paths: list[str]) -> Any:
    if not paths:
        return obj
    obj = json.loads(json.dumps(obj))
    for p in paths:
        cur = obj
        parts = p.split(".")
        for i, k in enumerate(parts):
            last = i == len(parts) - 1
            if isinstance(cur, list):
                for el in cur:
                    if isinstance(el, dict) and k in el:
                        if last:
                            el[k] = "<volatile>"
                cur = [el.get(k) for el in cur if isinstance(el, dict)] if not last else cur
            elif isinstance(cur, dict) and k in cur:
                if last:
                    cur[k] = "<volatile>"
                else:
                    cur = cur[k]
    return obj


def capture(base: str, out: Path, runs: list[tuple[str, str]]) -> None:
    c = _client(base)
    out.mkdir(parents=True, exist_ok=True)
    for key, url in GLOBAL.items():
        (out / f"_{key}.json").write_text(
            json.dumps(_get(c, url), indent=1, ensure_ascii=False), encoding="utf-8"
        )
    for label, rid in runs:
        d = out / label
        d.mkdir(parents=True, exist_ok=True)
        eps = endpoints(c, rid)
        (d / "_index.json").write_text(
            json.dumps({"run_id": rid, "endpoints": eps}, indent=1), encoding="utf-8"
        )
        for key, url in eps.items():
            (d / f"{key}.json").write_text(
                json.dumps(_get(c, url), indent=1, ensure_ascii=False), encoding="utf-8"
            )
        print(f"captured {label} {rid}: {len(eps)} endpoints")


def compare(base: str, gold: Path, runs: list[tuple[str, str]]) -> int:
    c = _client(base)
    bad = 0
    checks: list[tuple[str, Path, str]] = [(k, gold / f"_{k}.json", u) for k, u in GLOBAL.items()]
    for label, _rid in runs:
        idx = json.loads((gold / label / "_index.json").read_text(encoding="utf-8"))
        checks += [
            (f"{label}/{k}", gold / label / f"{k}.json", u) for k, u in idx["endpoints"].items()
        ]
    for key, path, url in checks:
        want = json.loads(path.read_text(encoding="utf-8"))
        got = json.loads(json.dumps(_get(c, url), ensure_ascii=False))
        vol = VOLATILE.get(key.split("/")[-1], [])
        if _stable(_mask(want, vol)) != _stable(_mask(got, vol)):
            bad += 1
            print(f"DIFF {key} {url}")
    print(f"{len(checks) - bad}/{len(checks)} endpoints identical")
    return 1 if bad else 0


def diff(base_old: str, base_new: str, runs: list[tuple[str, str]]) -> int:
    """Differential check: same request against the baseline-code server and the new-code server
    (both over the same data dir). Usable while other runs are still changing the run list."""
    co, cn = _client(base_old), _client(base_new)
    checks = list(GLOBAL.items())
    for label, rid in runs:
        checks += [(f"{label}/{k}", u) for k, u in endpoints(co, rid).items()]
    bad = 0
    for key, url in checks:
        a = _stable(json.loads(json.dumps(_get(co, url), ensure_ascii=False)))
        b = _stable(json.loads(json.dumps(_get(cn, url), ensure_ascii=False)))
        if a != b:
            bad += 1
            print(f"DIFF {key} {url}")
    print(
        f"{len(checks) - bad}/{len(checks)} endpoints identical (old {base_old} vs new {base_new})"
    )
    return 1 if bad else 0


def main() -> None:
    mode, base, d, *rest = sys.argv[1:]
    runs = [tuple(a.split("=", 1)) for a in rest]
    if mode == "diff":  # golden.py diff <old_base> <new_base> label=run_id ...
        sys.exit(diff(base, d, runs))  # type: ignore[arg-type]
    if mode == "capture":
        capture(base, Path(d), runs)  # type: ignore[arg-type]
    else:
        sys.exit(compare(base, Path(d), runs))  # type: ignore[arg-type]


if __name__ == "__main__":
    main()
