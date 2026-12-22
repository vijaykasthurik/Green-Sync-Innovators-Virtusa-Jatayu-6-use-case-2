"""Watch a run's C6 audit db (read-only, every 20 ms) and log when each row first becomes
visible to a reader, next to its created_at. Separates "the pipeline wrote it late" from
"our adapter picked it up late".

    python scripts/perf/audit_watch.py <run_dir> <out.jsonl> [max_seconds]
"""

from __future__ import annotations

import json
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path


def main() -> None:
    run_dir, out = Path(sys.argv[1]), Path(sys.argv[2])
    stop = time.time() + float(sys.argv[3] if len(sys.argv) > 3 else 3600)
    seen = 0
    with out.open("w", encoding="utf-8") as fh:
        while time.time() < stop:
            dbs = (
                sorted((run_dir / "backend" / "audit").glob("*.db"))
                if (run_dir / "backend" / "audit").is_dir()
                else []
            )
            if dbs:
                try:
                    con = sqlite3.connect(
                        f"file:{dbs[0].as_posix()}?mode=ro", uri=True, timeout=0.05
                    )
                    rows = con.execute(
                        "SELECT seq, created_at FROM audit_events WHERE seq > ? ORDER BY seq",
                        (seen,),
                    ).fetchall()
                    con.close()
                except sqlite3.Error as exc:
                    fh.write(json.dumps({"error": str(exc), "at": time.time()}) + "\n")
                    rows = []
                now = time.time()
                for seq, created in rows:
                    lag = now - datetime.fromisoformat(created).timestamp()
                    fh.write(
                        json.dumps(
                            {
                                "seq": seq,
                                "created_at": created,
                                "seen_at": now,
                                "lag_ms": round(lag * 1000),
                            }
                        )
                        + "\n"
                    )
                    seen = seq
                fh.flush()
            try:
                job = json.loads((run_dir / "job.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):  # replaced mid-read on Windows; try next tick
                job = {}
            if job.get("status") in ("succeeded", "failed", "cancelled"):
                break
            time.sleep(0.02)


if __name__ == "__main__":
    main()
