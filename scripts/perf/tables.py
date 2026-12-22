"""Turn measure_ui.mjs JSON (+ optional PERF_TRACE log) into markdown tables.

    python scripts/perf/tables.py <ui.json> [<trace.jsonl>]

Per page (medians over the measured views):
  first / full     - first meaningful content, fully loaded (ms from navigation start)
  boot             - navigation start -> first API request (HTML + JS load/parse/execute)
  data             - first API request start -> last data response end (server + network + waits)
  render           - last data response end -> fully loaded (client work after data)
  req / api / dup  - all requests, API requests, URLs fetched more than once in one view
  slowest          - slowest API request (browser ms) and, from the trace, its server-handler ms
"""

from __future__ import annotations

import json
import re
import statistics as st
import sys
from collections import defaultdict


def norm(path: str) -> str:
    p = re.sub(r"r-[0-9a-f]{16}", "{id}", path.split("?")[0])
    return re.sub(r"/pages/\d+", "/pages/{n}", p)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ui = json.load(open(sys.argv[1], encoding="utf-8"))
    pick = next((a.split("=", 1)[1] for a in sys.argv[2:] if a.startswith("--base=")), None)
    sys.argv = [a for a in sys.argv if not a.startswith("--base=")]
    if pick and "byBase" in ui:  # A/B file: choose one side
        ui = {**ui, "runs": ui["byBase"][pick]["runs"]}
    server: dict[str, float] = {}
    if len(sys.argv) > 2:
        g: dict[str, list[float]] = defaultdict(list)
        for line in open(sys.argv[2], encoding="utf-8"):
            r = json.loads(line)
            g[norm(r["path"])].append(r["total_ms"])
        server = {k: st.median(v) for k, v in g.items()}
    for label, run in ui["runs"].items():
        mode = " — cold (empty browser cache)" if ui.get("cold") else " — repeat visit"
        print(f"\n#### {label} (`{run['runId']}`){mode}\n")
        print(
            "| Page | first | full | boot | data | render | req | api | dup"
            " | slowest API (browser / server ms) | commits |"
        )
        print("|---|---:|---:|---:|---:|---:|---:|---:|---|---|---:|")
        for p in run["pages"]:
            reqs = p["reqsFirstView"]
            api = [
                r
                for r in reqs
                if r["url"].startswith("/api/") and not re.search(r"/events(\?|$)", r["url"])
            ]
            first_api = min((r["startRel"] for r in api), default=0)
            last_data = max((r["endRel"] or 0 for r in api), default=0)
            boot = first_api
            data = max(0.0, last_data - first_api)
            render = p["renderAfterDataMs"]
            sl = p["slowest"] or {}
            srv = server.get(norm(sl.get("url", "")), None)
            slow = (
                f"`{norm(sl.get('url', '-'))}` {sl.get('ms', 0):.0f} / {srv:.0f}"
                if sl and srv is not None
                else (f"`{norm(sl.get('url', '-'))}` {sl.get('ms', 0):.0f}" if sl else "-")
            )
            dups = (
                ", ".join(
                    f"`{re.sub(r'r-[0-9a-f]{16}', '{id}', d['url'])}`×{d['n']}"
                    for d in p["duplicates"]
                )
                or "0"
            )
            cells = [
                p["page"],
                f"{p['firstContentMs']:.0f}",
                f"{p['fullyLoadedMs']:.0f}",
                f"{boot:.0f}",
                f"{data:.0f}",
                f"{render:.0f}",
                p["requests"],
                p["apiRequests"],
                dups,
                slow,
                p["commits"],
            ]
            print("| " + " | ".join(str(c) for c in cells) + " |")
        sw = run.get("inspectorSwitch") or []
        if sw:
            print(
                "\nInspector in-app page switch (click → page image decoded): "
                + ", ".join(f"to page {s['to']}: {s['ms']:.0f} ms" for s in sw)
            )


if __name__ == "__main__":
    main()
