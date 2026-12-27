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


def _load_job_for_worker(root: Path) -> dict:
    """Read job from active store (Postgres runs.job_meta when DATABASE_URL is Postgres)."""
    cur_db = os.environ.get("DATABASE_URL", "").strip().lower()
    if cur_db.startswith("postgres://") or cur_db.startswith("postgresql://"):
        repo_root = str(Path(__file__).resolve().parents[2])
        if repo_root not in sys.path:
            sys.path.insert(0, repo_root)
        from src.db.stores import get_stores

        job = get_stores().runs.get_job(root.name)
        if job is not None:
            return job
    return json.loads((root / "job.json").read_text(encoding="utf-8"))


def _sync_audit_db_to_postgres(audit_db_path: str | None, trace_id: str | None) -> int:
    """Persist a run's C6 audit_events from its local worker SQLite DB into Postgres (1 tx)."""
    if not audit_db_path or not trace_id:
        return 0
    db_file = Path(audit_db_path)
    if not db_file.is_file():
        return 0
    import sqlite3

    from src.db.connection import connect_postgres_with_retry

    with sqlite3.connect(str(db_file)) as sq:
        rows = sq.execute(
            "SELECT trace_id, span_id, actor, action, outcome, payload_json, created_at, "
            "prev_event_hash, event_hash FROM audit_events WHERE trace_id = ? ORDER BY seq ASC",
            (trace_id,),
        ).fetchall()
    if not rows:
        return 0
    with connect_postgres_with_retry() as con:
        con.execute(
            "SELECT pg_advisory_xact_lock(hashtext(%s))",
            (f"audit_events:{trace_id}",),
        )
        existing = con.execute(
            "SELECT COUNT(*) FROM audit_events WHERE trace_id = %s",
            (trace_id,),
        ).fetchone()[0]
        if existing >= len(rows):
            return int(existing)
        rows_to_insert = [(*r, idx) for idx, r in enumerate(rows, start=1) if idx > existing]
        if rows_to_insert:
            with con.cursor() as cur:
                cur.executemany(
                    """
                    INSERT INTO audit_events (
                      trace_id, span_id, actor, action, outcome,
                      payload_json, created_at, prev_event_hash, event_hash, chain_seq
                    ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (trace_id, chain_seq) DO NOTHING
                    """,
                    rows_to_insert,
                )
        con.commit()
    return len(rows)


def _resolve_worker_path(raw: str | None, *, repo_root: Path) -> str | None:
    if not raw:
        return None
    p = Path(raw)
    return str(p if p.is_absolute() else (repo_root / p))


def main(run_dir: str) -> int:
    root = Path(run_dir).resolve()
    os.environ["STORAGE_DIR"] = str(root / "backend")
    # Load .env before checking DATABASE_URL so spawned workers always see Neon config.
    repo_root_hint = Path(__file__).resolve().parents[2]
    try:
        from dotenv import load_dotenv

        load_dotenv(repo_root_hint / ".env")
    except Exception:
        pass
    job = _load_job_for_worker(root)
    raw_cfg = job["worker_config"]
    worker_root = str(raw_cfg.get("repo_root") or repo_root_hint)
    os.chdir(worker_root)  # fails loudly if repo_root is missing; never tolerates absent root
    repo_dir = Path(worker_root)
    if worker_root not in sys.path:
        sys.path.insert(0, worker_root)

    cfg = dict(raw_cfg)
    for k in (
        "llm_cache_dir",
        "ocr_cache_dir",
        "ingestion_db",
        "profile",
        "policy_pdf",
        "policy_store_dir",
        "rules",
        "active_obligations",
    ):
        if cfg.get(k) is not None:
            cfg[k] = _resolve_worker_path(cfg[k], repo_root=repo_dir)
    if cfg.get("policy_pdfs"):
        cfg["policy_pdfs"] = [
            _resolve_worker_path(p, repo_root=repo_dir) for p in cfg["policy_pdfs"]
        ]

    os.environ["STORAGE_DIR"] = str(root / "backend")
    os.environ["LLM_CACHE_DIR"] = cfg["llm_cache_dir"]
    os.environ["OCR_CACHE_DIR"] = cfg["ocr_cache_dir"]
    cur_db = os.environ.get("DATABASE_URL", "").strip().lower()
    use_pg = cur_db.startswith("postgres://") or cur_db.startswith("postgresql://")
    if not cur_db or cur_db.startswith("sqlite:"):
        os.environ["DATABASE_URL"] = "sqlite:///" + cfg["ingestion_db"].replace("\\", "/")

    hb = _Heartbeat(root / "heartbeat")
    hb.start()
    result: dict = {"started_at": _now()}
    code = 0
    art_out = root / "artifact.json"
    if use_pg:
        import tempfile

        tmp_art_fd, tmp_art_path = tempfile.mkstemp(prefix="vincara-art-", suffix=".json")
        os.close(tmp_art_fd)
        art_out = Path(tmp_art_path)
    try:
        hb.set_phase("loading")
        from scripts.run_pipeline import run_end_to_end  # noqa: PLC0415 (env must be set first)
        from src.contracts.settings import settings as _contract_settings  # noqa: PLC0415

        _contract_settings.storage_dir = root / "backend"

        hb.set_phase("running")
        t0 = time.perf_counter()
        art = run_end_to_end(
            str(root / "upload.pdf"),
            cfg["profile"],
            policy_pdf_path=cfg.get("policy_pdf"),
            policy_pdf_paths=cfg.get("policy_pdfs"),
            policy_store_dir=cfg.get("policy_store_dir"),
            rules_path=cfg.get("rules"),
            active_obligations_path=cfg.get("active_obligations"),
            out_path=str(art_out),
            use_cache=os.environ.get("LLM_CACHE", "0").strip().lower() in ("1", "true", "yes"),
        )
        if use_pg:
            from src.db.stores import get_stores

            get_stores().runs.put_artifact(root.name, art)
            _sync_audit_db_to_postgres(art.get("audit_db_path"), art.get("trace_id"))
        if (
            art.get("blocked")
            and not (art.get("findings") or [])
            and not (art.get("verified_obligations") or [])
        ):
            code = 1
            result.update(
                status="failed",
                trace_id=art.get("trace_id"),
                elapsed_s=round(time.perf_counter() - t0, 2),
                message="analysis unavailable: no reader available",
                error_type="ReaderUnavailableError",
                error="analysis unavailable: no reader available",
            )
        else:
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
        if use_pg:
            art_out.unlink(missing_ok=True)
        result["finished_at"] = _now()
        _write(root / "result.json", result)
        hb.set_phase("finished")
        hb.stop()
    return code


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
