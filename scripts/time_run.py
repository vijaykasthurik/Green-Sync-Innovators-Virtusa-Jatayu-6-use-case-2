"""Time one real run, stage by stage, from the run's own audit log and call records.

    python scripts/time_run.py circular.pdf --profile profile.json [--policy-pdf p.pdf]
        [--rules rules.json] [--lanes 1] [--readers 4]

The model answers are never taken from the cache, so the numbers are what a new document costs.
``--lanes 1`` takes disputed obligations one at a time, as the pipeline did before they ran side by
side. Prints key aliases only, never a key.
"""

import argparse
import json
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config.settings import settings  # noqa: E402

# A stage ends at the last event listed for it, and starts where the one before it ended.
STAGES = (
    ("policy", {("PolicyStore", None)}),
    ("A1 reading for duties", {("A1", "extract")}),
    ("A2 blind check", {("A2", "verify")}),
    ("A1/A2 comparison and coverage", {("C3", None), ("C3_coverage", None)}),
    ("disputes and drafts (A3-A6)", {("A6", None), ("A5", None), ("C5", None), ("Layer4", None)}),
    ("findings", {("Layer6", None)}),
)


def stage_walls(events: list[dict], started: float, ended: float) -> dict[str, float]:
    out: dict[str, float] = {}
    at = started
    first = next(e for e in events if e["action"] == "pipeline_started")
    before = [e for e in events if e["seq"] < first["seq"] and e["actor"] == "PolicyStore"]
    policy_ms = sum(e["payload"].get("policy_elapsed_ms") or 0 for e in before)
    start = datetime.fromisoformat(first["created_at"]).timestamp()
    out["intake and document reading"] = start - at - policy_ms / 1000
    out["policy"] = policy_ms / 1000
    at = start
    for name, wanted in STAGES[1:]:
        times = [
            datetime.fromisoformat(e["created_at"]).timestamp()
            for e in events
            if (e["actor"], None) in wanted or (e["actor"], e["action"]) in wanted
        ]
        last = max(times, default=at)
        out[name] = max(0.0, last - at)
        at = max(at, last)
    out["report"] = ended - at
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("--profile", required=True)
    ap.add_argument("--policy-pdf")
    ap.add_argument("--rules")
    ap.add_argument("--lanes", type=int)
    ap.add_argument("--readers", type=int)
    args = ap.parse_args()

    settings.storage_dir = Path(tempfile.mkdtemp(prefix="time-run-"))
    from scripts.run_pipeline import run_end_to_end
    from src.audit.c6 import AuditLog
    from src.orchestrator import lanes, machine

    if args.lanes:
        lanes.MAX_LANES = args.lanes
    if args.readers:
        machine.MAX_READERS = args.readers

    t0 = time.time()
    art = run_end_to_end(
        args.pdf,
        args.profile,
        policy_pdf_path=args.policy_pdf,
        rules_path=args.rules,
        use_cache=False,
    )
    t1 = time.time()
    log = AuditLog(settings.storage_dir / "audit" / f"{art['trace_id']}.db")
    events = log.list_events()
    log.close()
    stored = next((settings.storage_dir / "runs").rglob("*.json"))
    calls = json.loads(stored.read_text(encoding="utf-8")).get("llm_records") or []

    slots: dict[str, dict[str, float]] = {}
    for c in calls:
        s = slots.setdefault(c["slot"], {"calls": 0, "seconds": 0.0, "http_429": 0, "tokens": 0})
        s["calls"] += 1
        s["seconds"] = round(s["seconds"] + (c.get("latency_ms") or 0) / 1000, 1)
        s["http_429"] += c.get("http_429_retries") or 0
        s["tokens"] += c.get("tokens") or 0
    report = {
        "total_s": round(t1 - t0, 1),
        "stages_s": {k: round(v, 1) for k, v in stage_walls(events, t0, t1).items()},
        "model_calls": slots,
        "findings": len(art.get("findings") or []),
        "lanes": lanes.MAX_LANES,
        "readers": machine.MAX_READERS,
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
