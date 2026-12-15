"""Run the job supervisor on its own (worker container in a split deployment).

API_RUN_SUPERVISOR=false python -m src.api.app      # api container
python -m src.api.supervisor                        # worker container (same data volume)
"""

from __future__ import annotations

import signal
import threading

from src.api import jobs
from src.api.logs import setup_logging


def main() -> None:
    setup_logging()
    jobs.ensure_dirs()
    jobs.SUPERVISOR.start()
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    stop.wait()
    jobs.SUPERVISOR.stop()


if __name__ == "__main__":
    main()
