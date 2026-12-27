"""Container entrypoint for Cloud Run.

1. If STATE_BUCKET is set: restore the latest snapshot into API_DATA_DIR BEFORE starting the app.
   Any download error other than "no snapshot yet" exits non-zero.
2. Run ``python -m src.mockbank.seed --actor "cloud setup"`` (idempotent; adds missing rules only).
3. Start ``python -m src.api.app`` as a child process.
4. Every 30 s, if state changed, upload a new snapshot with LATEST generation precondition.
5. On SIGTERM/SIGINT: forward signal to the app, stop it cleanly, save one final snapshot,
   and exit within 8 s total.
"""

from __future__ import annotations

import logging
import os
import signal
import subprocess
import sys
import threading
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("docker.start")

SNAPSHOT_INTERVAL_S = 30.0
SHUTDOWN_WAIT_S = 4.0


def main() -> int:
    from scripts import storage_sync

    data_dir = Path(os.environ.get("API_DATA_DIR", "/app/storage/api"))
    data_dir.mkdir(parents=True, exist_ok=True)

    sync = storage_sync.from_env()
    if sync is not None:
        try:
            sync.restore()
        except Exception as exc:
            log.error("State restore failed (%s); refusing to start empty.", type(exc).__name__)
            return 1

    seed_proc = subprocess.run(
        [sys.executable, "-m", "src.mockbank.seed", "--actor", "cloud setup"],
        cwd=str(REPO_ROOT),
        check=False,
    )
    if seed_proc.returncode != 0:
        log.warning("mockbank.seed exited with code %s", seed_proc.returncode)

    stop_event = threading.Event()
    app_proc = subprocess.Popen([sys.executable, "-m", "src.api.app"], cwd=str(REPO_ROOT))

    def _handle_signal(signum: int, _frame: object) -> None:
        log.info("Received signal %s; forwarding to app and stopping.", signum)
        stop_event.set()
        if app_proc.poll() is None:
            try:
                app_proc.send_signal(signum)
            except ProcessLookupError:
                pass

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    def _snapshot_loop() -> None:
        assert sync is not None
        while not stop_event.wait(SNAPSHOT_INTERVAL_S):
            if sync.disabled:
                break
            try:
                sync.save_if_changed()
            except Exception as exc:
                log.exception("Periodic snapshot failed: %s", type(exc).__name__)

    snap_thread: threading.Thread | None = None
    if sync is not None:
        snap_thread = threading.Thread(target=_snapshot_loop, name="state-snapshot", daemon=True)
        snap_thread.start()

    while app_proc.poll() is None and not stop_event.is_set():
        stop_event.wait(0.5)

    if app_proc.poll() is None:
        try:
            app_proc.wait(timeout=SHUTDOWN_WAIT_S)
        except subprocess.TimeoutExpired:
            log.warning("App did not exit in %.1fs; terminating.", SHUTDOWN_WAIT_S)
            app_proc.kill()
            app_proc.wait(timeout=2.0)

    exit_code = int(app_proc.returncode or 0)
    if sync is not None and not sync.disabled:
        try:
            sync.save_if_changed(force=False)
        except Exception as exc:
            log.error("Final snapshot failed: %s", type(exc).__name__)

    if snap_thread is not None:
        snap_thread.join(timeout=1.0)
    return 0 if stop_event.is_set() else exit_code


if __name__ == "__main__":
    raise SystemExit(main())
