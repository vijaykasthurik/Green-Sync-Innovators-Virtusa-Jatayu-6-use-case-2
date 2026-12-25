"""Worker process: runs ONE check by calling the existing backend entry point unchanged.

    python -m src.api.worker <run_dir>

The parent (API supervisor) watches ``heartbeat`` and ``result.json``. Backend settings are read
from the environment at import time, so the environment is set before any backend import.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
import traceback
from datetime import UTC, datetime
from pathlib import Path


def _now() -> str:
    return datetime.now(UTC).isoformat()


_write_lock = threading.Lock()


def _write(path: Path, data: dict) -> None:
    """Atomic write. Serialised and with a unique temp name: the heartbeat thread and the main
    thread both write the heartbeat file, and on Windows a shared temp name made them collide."""
    with _write_lock:
        tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(data, default=str), encoding="utf-8")
        for _ in range(40):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:  # a reader has the target open for a moment
                time.sleep(0.05)
        tmp.unlink(missing_ok=True)


def _beat(path: Path, data: dict) -> None:
    """A missed heartbeat must never stop a check; the supervisor tolerates gaps."""
    try:
        _write(path, data)
    except OSError:
        pass


class _Heartbeat(threading.Thread):
    def __init__(self, path: Path) -> None:
        super().__init__(daemon=True)
        self.path = path
        self.phase = "starting"
        self._stop = threading.Event()

    def run(self) -> None:
        while not self._stop.is_set():
            _beat(self.path, {"ts": time.time(), "phase": self.phase, "pid": os.getpid()})
            self._stop.wait(2.0)

    def set_phase(self, phase: str) -> None:
        self.phase = phase
        _beat(self.path, {"ts": time.time(), "phase": phase, "pid": os.getpid()})

    def stop(self) -> None:
        self._stop.set()


def _plain_error(exc: BaseException) -> str:
    name = type(exc).__name__
    text = str(exc)
    if "Ollama" in text or "embedding" in text.lower():
        return "The policy comparison service is not available, so the check could not finish."
    if name == "DocIntelError":
        return "The circular could not be read. It may be damaged or in an unsupported format."
    if "CACHE MISS" in text:
        return "The check needed the AI service but was started in offline mode."
    if name in ("AgentError", "AllObligationsInvalidError"):
        return "The AI readers could not produce a usable answer. Please try again later."
    if name in ("APIConnectionError", "APITimeoutError", "ConnectError", "ReadTimeout"):
        return "The AI service could not be reached. Please try again later."
    return "The check stopped because of an internal error."


def main(run_dir: str) -> int:
    root = Path(run_dir).resolve()
    job = json.loads((root / "job.json").read_text(encoding="utf-8"))
    cfg = job["worker_config"]

    os.environ["STORAGE_DIR"] = str(root / "backend")
    os.environ["LLM_CACHE_DIR"] = cfg["llm_cache_dir"]
    os.environ["OCR_CACHE_DIR"] = cfg["ocr_cache_dir"]
    cur_db = os.environ.get("DATABASE_URL", "").strip().lower()
    if not cur_db or cur_db.startswith("sqlite:"):
        os.environ["DATABASE_URL"] = "sqlite:///" + cfg["ingestion_db"].replace("\\", "/")
    os.chdir(cfg["repo_root"])  # backend reads .env and relative config from the repo root
    sys.path.insert(0, cfg["repo_root"])

    hb = _Heartbeat(root / "heartbeat")
    hb.start()
    result: dict = {"started_at": _now()}
    code = 0
    try:
        hb.set_phase("loading")
        from scripts.run_pipeline import run_end_to_end  # noqa: PLC0415 (env must be set first)

        hb.set_phase("running")
        t0 = time.perf_counter()
        art = run_end_to_end(
            str(root / "upload.pdf"),
            cfg["profile"],
            policy_pdf_path=cfg.get("policy_pdf"),
            policy_store_dir=cfg.get("policy_store_dir"),
            rules_path=cfg.get("rules"),
            active_obligations_path=cfg.get("active_obligations"),
            out_path=str(root / "artifact.json"),
            use_cache=True,
        )
        result.update(
            status="succeeded",
            trace_id=art.get("trace_id"),
            elapsed_s=round(time.perf_counter() - t0, 2),
        )
    except BaseException as exc:  # noqa: BLE001 — everything must be reported, nothing hidden
        code = 1
        tb = traceback.format_exc()
        frames = traceback.extract_tb(exc.__traceback__)
        last = frames[-1] if frames else None
        result.update(
            status="failed",
            message=_plain_error(exc),
            error_type=type(exc).__name__,
            error=str(exc)[:4000],
            traceback=tb[-20000:],
            file=last.filename if last else None,
            function=last.name if last else None,
            line=last.lineno if last else None,
        )
        print(tb, file=sys.stderr, flush=True)
    finally:
        result["finished_at"] = _now()
        _write(root / "result.json", result)
        hb.set_phase("finished")
        hb.stop()
    return code


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
