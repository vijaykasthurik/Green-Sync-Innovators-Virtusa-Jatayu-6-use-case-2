"""Server-side A/B for single endpoints: N sequential requests, alternating old/new server.

    python scripts/perf/endpoint_ab.py <old_base> <new_base> <n> <path> [<path> ...]

Prints median and p90 wall ms per server (one request at a time, so no queueing).
"""

from __future__ import annotations

import statistics as st
import sys
import time

import httpx


def main() -> None:
    old, new, n, *paths = sys.argv[1:]
    cs = {}
    for b in (old, new):
        c = httpx.Client(base_url=b, timeout=120)
        c.post(
            "/api/auth/login", json={"email": "analyst@e2e.test", "password": "e2e-password-123"}
        ).raise_for_status()
        cs[b] = c
    for p in paths:
        t: dict[str, list[float]] = {old: [], new: []}
        for b in (old, new):
            cs[b].get(p)  # first call (fills any cache) not counted
        for _ in range(int(n)):
            for b in (old, new):
                t0 = time.perf_counter()
                cs[b].get(p).raise_for_status()
                t[b].append((time.perf_counter() - t0) * 1000)
        q = lambda xs, f: sorted(xs)[min(len(xs) - 1, int(f * len(xs)))]  # noqa: E731
        print(
            f"{p:70} old p50 {st.median(t[old]):7.1f} p90 {q(t[old], 0.9):7.1f} | "
            f"new p50 {st.median(t[new]):7.1f} p90 {q(t[new], 0.9):7.1f} ms"
        )


if __name__ == "__main__":
    main()
