"""Golden-response safety net for the perf/fetch work.

Re-fetches every read endpoint for the measured finished runs and requires the JSON to be deeply
identical (list order included) to tests/perf/golden/. Needs a running API over the perf data dir:

    PERF_BASE=http://127.0.0.1:8030 PERF_RUNS="3p=r-...,3p_ocr=r-...,65p=r-..." pytest tests/perf
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = Path(__file__).parent / "golden"


@pytest.mark.skipif(not os.environ.get("PERF_BASE"), reason="needs PERF_BASE (running perf server)")
def test_read_endpoints_identical_to_golden() -> None:
    runs = [r for r in os.environ.get("PERF_RUNS", "").split(",") if r]
    assert runs, "PERF_RUNS must list label=run_id pairs"
    res = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/perf/golden.py"),
            "compare",
            os.environ["PERF_BASE"],
            str(GOLDEN),
            *runs,
        ],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    print(res.stdout)
    assert res.returncode == 0, res.stdout + res.stderr
