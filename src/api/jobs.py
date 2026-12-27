"""Job store, queue and supervisor. One worker process per run; state persisted on disk.

The supervisor is the single writer of each run's ``events.jsonl``: it tails the backend audit
database, normalises each event, and appends it with a monotonically increasing ``seq``.
"""

from __future__ import annotations

import json
import logging
import os
import re
import secrets
import signal
import socket
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psutil

from src.api import audit_reader, reference
from src.api.config import REPO_ROOT, get_settings
from src.api.normalise import lifecycle, normalise
from src.api.storage import RunPaths, lock_for, read_json, write_json_atomic

log = logging.getLogger("api.jobs")

TERMINAL = {"succeeded", "failed", "cancelled"}
ACTIVE = {"starting", "running"}


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


def new_run_id() -> str:
    return "r-" + secrets.token_hex(8)


def instance_id() -> str:
    """Stable identity for this host + repository root, used to scope shared-DB claims."""
    return f"{socket.gethostname()}:{REPO_ROOT}"


def _can_claim_queued(job: dict[str, Any]) -> bool:
    """Scope queued job claims to this host/root.

    Unowned jobs (no ``owner_instance``, ``owner_root``, or ``repo_root``) are:
    - Refused on shared Postgres: an unowned row's uploaded files reside on an unknown host.
    - Admitted on local non-Postgres storage (single-host disk): safe for legacy/test runs,
      and explicitly logged when claimed.
    """
    owner_inst = job.get("owner_instance")
    if owner_inst is not None:
        return str(owner_inst) == instance_id()
    owner_root = job.get("owner_root")
    if owner_root is not None:
        return str(owner_root) == str(REPO_ROOT)
    cfg_root = (job.get("worker_config") or {}).get("repo_root")
    if cfg_root is not None:
        return str(cfg_root) == str(REPO_ROOT)
    from src.db.connection import is_postgres

    if is_postgres():
        log.warning(
            "ignoring unowned queued job on shared Postgres",
            extra={"run_id": job.get("run_id")},
        )
        return False
    log.info(
        "claiming unowned local queued job",
        extra={"run_id": job.get("run_id"), "reason": "single-host local storage"},
    )
    return True


def _owns_active(job: dict[str, Any]) -> bool:
    """An active job is pumped/recovered only by the worker instance that claimed it."""
    claimed = job.get("claimed_by")
    if claimed is not None:
        return str(claimed) == instance_id()
    claimed_root = job.get("claimed_root")
    if claimed_root is not None:
        return str(claimed_root) == str(REPO_ROOT)
    from src.db.connection import is_postgres

    if is_postgres():
        # Unstamped active rows in shared Postgres belong to an unpatched remote worker.
        return False
    return _can_claim_queued(job)


# --------------------------------------------------------------------------- job records


def load_job(run_id: str) -> dict[str, Any] | None:
    try:
        paths = RunPaths(run_id)
    except ValueError:
        return None
    from src.db.connection import is_postgres
    if is_postgres():
        from src.db.stores import get_stores
        return get_stores().runs.get_job(run_id)
    return read_json(paths.job)


def save_job(job: dict[str, Any]) -> None:
    from src.db.connection import is_postgres
    if is_postgres():
        from src.db.stores import get_stores
        get_stores().runs.save_job(job)
        return
    write_json_atomic(RunPaths(job["run_id"]).job, job)


def list_jobs() -> list[dict[str, Any]]:
    from src.db.connection import is_postgres
    if is_postgres():
        from src.db.stores import get_stores
        return get_stores().runs.list_jobs()
    root = get_settings().runs_dir
    if not root.is_dir():
        return []
    out = []
    for d in root.iterdir():
        if d.is_dir() and d.name.startswith("r-"):
            j = read_json(d / "job.json")
            if j:
                out.append(j)
    out.sort(key=lambda j: j.get("created_at", ""), reverse=True)
    return out


def owner_id() -> str:
    """Stable identifier for this API instance so shared DBs never cross-manage jobs."""
    return (
        os.environ.get("API_INSTANCE_ID", "").strip()
        or os.environ.get("K_REVISION", "").strip()
        or socket.gethostname()
    )


def _is_owned(job: dict[str, Any]) -> bool:
    """Return True if this instance owns job (unowned legacy jobs stay owned on file backend)."""
    owner = job.get("owner")
    if owner:
        return str(owner) == owner_id()
    from src.db.connection import is_postgres

    return not is_postgres()


def list_non_terminal_jobs(owner: str | None = None) -> list[dict[str, Any]]:
    from src.db.connection import is_postgres
    if is_postgres():
        from src.db.stores import get_stores
        return get_stores().runs.list_non_terminal_jobs(owner=owner)
    non_terminal = {"queued", "starting", "running"}
    out = [j for j in list_jobs() if j.get("status") in non_terminal]
    if owner is not None:
        out = [j for j in out if j.get("owner") == owner]
    return out


def queue_position(run_id: str) -> int | None:
    queued = sorted(
        (j for j in list_jobs() if j.get("status") == "queued"),
        key=lambda j: j.get("queued_at", ""),
    )
    for idx, j in enumerate(queued, start=1):
        if j["run_id"] == run_id:
            return idx
    return None


# --------------------------------------------------------------------------- events.jsonl


def read_events(run_id: str, after: int = 0) -> list[dict[str, Any]]:
    from src.db.connection import is_postgres
    if is_postgres():
        from src.db.stores import get_stores
        return get_stores().runs.read_events(run_id, after=after)
    path = RunPaths(run_id).events
    if not path.exists():
        return []
    out = []
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                break  # partially written last line; picked up next poll
            if ev.get("seq", 0) > after:
                out.append(ev)
    return out


def append_events(
    job: dict[str, Any], events: list[dict[str, Any]], ts: list[str] | None = None
) -> None:
    if not events:
        return
    from src.db.connection import is_postgres
    if is_postgres():
        from src.db.stores import get_stores
        get_stores().runs.append_events(job, events, ts=ts)
        return
    paths = RunPaths(job["run_id"])
    with lock_for(f"events:{job['run_id']}"):
        seq = int(job.get("events_seq", 0))
        lines = []
        for i, ev in enumerate(events):
            seq += 1
            rec = {"seq": seq, "ts": (ts[i] if ts else None) or now_iso(), **ev}
            lines.append(json.dumps(rec, default=str))
        paths.root.mkdir(parents=True, exist_ok=True)
        with paths.events.open("a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
        job["events_seq"] = seq


def add_lifecycle(
    job: dict[str, Any], kind: str, message: str, status: str, detail: dict[str, Any] | None = None
) -> None:
    append_events(job, [lifecycle(kind, message, status, detail)])


_TB_FRAME_RE = re.compile(r'File "([^"]+)", line (\d+), in (\S+)')
_TB_EXC_RE = re.compile(
    r"^([A-Za-z_][A-Za-z0-9_.]*(?:Error|Exception|Exit|Interrupt|Failure|Warning))"
    r"\b(?::\s*(.*))?$"
)


def _extract_worker_failure(paths: RunPaths, job: dict[str, Any]) -> tuple[str, str, str]:
    """Extract (error_type, stage_or_function, technical_detail) when a worker exits silently."""
    default_stage = str(job.get("last_phase") or "worker")
    default_detail = f"worker exited without a result (pid {job.get('pid')})"
    if not paths.worker_log.is_file():
        return "WorkerFailure", default_stage, default_detail
    try:
        tail = paths.worker_log.read_text(encoding="utf-8", errors="replace")[-16384:]
    except OSError:
        return "WorkerFailure", default_stage, default_detail
    lines = [ln.rstrip() for ln in tail.splitlines() if ln.strip()]
    exc_type = "WorkerFailure"
    detail = default_detail
    func: str | None = None
    for ln in reversed(lines):
        m_exc = _TB_EXC_RE.match(ln.strip())
        if m_exc and exc_type == "WorkerFailure":
            exc_type = m_exc.group(1)
            msg = (m_exc.group(2) or "").strip()
            detail = f"{exc_type}: {msg}" if msg else exc_type
            continue
        m_fr = _TB_FRAME_RE.search(ln)
        if m_fr:
            func = m_fr.group(3)
            break
    return exc_type, func or default_stage, detail


def _failed_lifecycle_message(
    message: str, error_type: str | None, stage_or_func: str | None
) -> str:
    tag = " · ".join(str(x) for x in (error_type, stage_or_func) if x)
    return f"{message} ({tag})" if tag else message


# --------------------------------------------------------------------------- process helpers


def _pid_alive(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        p = psutil.Process(pid)
        return p.is_running() and p.status() != psutil.STATUS_ZOMBIE
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return False


def _kill_tree(pid: int | None) -> None:
    if not pid:
        return
    try:
        parent = psutil.Process(pid)
        children = parent.children(recursive=True)
        for c in children:
            c.kill()
        parent.kill()
        psutil.wait_procs([parent, *children], timeout=5)
    except psutil.NoSuchProcess:
        pass
    except psutil.AccessDenied:
        if os.name != "nt":
            os.kill(pid, signal.SIGKILL)


# --------------------------------------------------------------------------- supervisor


class Supervisor:
    def __init__(self) -> None:
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._procs: dict[str, subprocess.Popen[bytes]] = {}
        self.last_tick: float = 0.0
        self._lock = threading.Lock()

    # lifecycle ------------------------------------------------------------
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._recover()
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="api-supervisor", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)

    def alive(self) -> bool:
        return (
            bool(self._thread and self._thread.is_alive()) and (time.time() - self.last_tick) < 10
        )

    def _recover(self) -> None:
        """After an API restart: re-adopt live workers, fail dead ones. Never leave 'running'."""
        for job in list_jobs():
            if job.get("status") in ACTIVE and _owns_active(job):
                paths = RunPaths(job["run_id"])
                if paths.result.exists():
                    continue  # finalised on first tick
                if not _pid_alive(job.get("pid")):
                    self._fail(
                        job,
                        "The check stopped unexpectedly while the service restarted.",
                        technical="worker process not alive at API start",
                    )

    # loop -----------------------------------------------------------------
    def _loop(self) -> None:
        while not self._stop.is_set():
            busy = False
            try:
                busy = bool(self.tick())
            except Exception:  # noqa: BLE001
                log.exception("supervisor tick failed")
            self.last_tick = time.time()
            try:
                hb = get_settings().data_dir / "supervisor.heartbeat"
                hb.write_text(str(self.last_tick), encoding="utf-8")
            except OSError:
                log.warning("supervisor heartbeat not writable")
            self._stop.wait(0.5 if busy else 2.0)

    def tick(self) -> bool:
        me = owner_id()
        jobs = [j for j in list_non_terminal_jobs(owner=me) if _is_owned(j)]
        changed = False
        # Cancels requested by an API process that does not run the supervisor (split deployment).
        for job in jobs:
            req = RunPaths(job["run_id"]).root / "cancel.request"
            if job.get("status") not in TERMINAL and req.exists():
                self.cancel(job["run_id"], req.read_text(encoding="utf-8").strip() or "unknown")
                changed = True
        with self._lock:
            if changed:
                jobs = [j for j in list_non_terminal_jobs(owner=me) if _is_owned(j)]
            active = [j for j in jobs if j.get("status") in ACTIVE and _owns_active(j)]
            for job in active:
                self._pump(job)
            if active:
                jobs = [j for j in list_non_terminal_jobs(owner=me) if _is_owned(j)]
                running = sum(1 for j in jobs if j.get("status") in ACTIVE and _owns_active(j))
            else:
                running = 0
            capacity = max(1, get_settings().concurrency) - running
            if capacity > 0:
                queued = sorted(
                    (
                        j
                        for j in jobs
                        if j.get("status") == "queued" and _can_claim_queued(j)
                    ),
                    key=lambda j: j.get("queued_at", ""),
                )
                for job in queued[:capacity]:
                    self._launch(job)
                    changed = True
            if changed:
                jobs = [j for j in list_non_terminal_jobs(owner=me) if _is_owned(j)]
        return bool(jobs)

    # launching ------------------------------------------------------------
    def _launch(self, job: dict[str, Any]) -> None:
        if not _is_owned(job):
            return
        job.setdefault("owner", owner_id())
        s = get_settings()
        paths = RunPaths(job["run_id"])
        # What to compare with is fixed now, not when the run was queued: rules may have changed.
        try:
            reference.use_current_reference(job, paths.root)
        except Exception as exc:  # noqa: BLE001 — raising would block every queued run for good
            log.exception("reference data unreadable", extra={"run_id": job["run_id"]})
            self._fail(
                job,
                "The check did not start: what it compares with could not be read.",
                technical=f"{type(exc).__name__}: {exc}",
            )
            return
        job["claimed_by"] = instance_id()
        job["claimed_root"] = str(REPO_ROOT)
        job["claimed_at"] = now_iso()
        save_job(job)  # the worker reads job.json
        snap = job["reference"]
        py = s.python_executable or sys.executable
        log_fh = paths.worker_log.open("ab")
        kwargs: dict[str, Any] = {"cwd": str(REPO_ROOT), "stdout": log_fh, "stderr": log_fh}
        if os.name == "nt":
            kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
        else:
            kwargs["start_new_session"] = True
        env = dict(os.environ)
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        proc = subprocess.Popen([py, "-m", "src.api.worker", str(paths.root)], env=env, **kwargs)
        self._procs[job["run_id"]] = proc
        job.update(status="starting", pid=proc.pid, started_at=now_iso(), last_phase="starting")
        add_lifecycle(
            job,
            "run_started",
            "Check started",
            "started",
            {
                k: snap[k]
                for k in ("policy_included", "policy_reason", "rules_included", "rules_reason")
            },
        )
        save_job(job)
        log.info("worker launched", extra={"run_id": job["run_id"], "pid": proc.pid})

    # pumping --------------------------------------------------------------
    def _pump(self, job: dict[str, Any]) -> None:
        s = get_settings()
        paths = RunPaths(job["run_id"])
        changed = False

        hb = read_json(paths.heartbeat, {}) or {}
        phase = hb.get("phase")
        if phase and phase != job.get("last_phase"):
            if phase == "loading":
                add_lifecycle(job, "engine_loading", "Starting the reading engine", "started")
            elif phase == "running":
                job["status"] = "running"
                add_lifecycle(job, "engine_ready", "Reading engine ready", "progress")
            job["last_phase"] = phase
            changed = True

        changed |= self._tail_audit(job, paths)

        result = read_json(paths.result)
        if result:
            self._tail_audit(job, paths)
            self._finish(job, result)
            return

        proc = self._procs.get(job["run_id"])
        alive = proc.poll() is None if proc is not None else _pid_alive(job.get("pid"))
        if not alive:
            time.sleep(0.3)
            result = read_json(paths.result)
            if result:
                self._finish(job, result)
            else:
                err_type, err_func, err_detail = _extract_worker_failure(paths, job)
                self._fail(
                    job,
                    "The check stopped unexpectedly.",
                    technical=err_detail,
                    error_type=err_type,
                    function=err_func,
                )
            return

        started = _parse(job.get("started_at"))
        age = time.time() - started if started else 0
        hb_age = time.time() - float(hb.get("ts", 0) or 0) if hb else age
        if hb_age > s.heartbeat_timeout_seconds and age > s.worker_start_grace_seconds:
            _kill_tree(job.get("pid"))
            self._fail(
                job,
                "The check stopped responding and was ended.",
                technical=f"no heartbeat for {int(hb_age)} s",
            )
            return
        if age > s.run_timeout_minutes * 60:
            _kill_tree(job.get("pid"))
            self._fail(
                job,
                "The check took longer than the allowed time and was ended.",
                technical=f"run exceeded {s.run_timeout_minutes} min",
            )
            return
        if changed:
            save_job(job)

    def _tail_audit(self, job: dict[str, Any], paths: RunPaths) -> bool:
        db = paths.audit_db()
        if db is None:
            return False
        if not job.get("trace_id"):
            job["trace_id"] = db.stem
        cursor = int(job.get("audit_cursor", 0))
        raw = audit_reader.read_events(db, cursor)
        if not raw:
            return False
        evs = [normalise(r) for r in raw]
        append_events(job, evs, [r["created_at"] for r in raw])
        job["audit_cursor"] = raw[-1]["seq"]
        return True

    def _finish(self, job: dict[str, Any], result: dict[str, Any]) -> None:
        self._procs.pop(job["run_id"], None)
        job["finished_at"] = result.get("finished_at") or now_iso()
        job["trace_id"] = result.get("trace_id") or job.get("trace_id")
        if job.get("status") == "cancelled":
            save_job(job)
            return
        if result.get("status") == "succeeded":
            job["status"] = "succeeded"
            job["error"] = None
            add_lifecycle(job, "run_done", "Check complete", "done")
        else:
            job["status"] = "failed"
            err_type = result.get("error_type") or "WorkerError"
            err_func = result.get("function") or job.get("last_phase") or "worker"
            msg = result.get("message") or "The check stopped."
            job["error"] = {
                "message": msg,
                "error_type": err_type,
                "file": result.get("file"),
                "function": err_func,
                "line": result.get("line"),
                "detail": result.get("error"),
            }
            add_lifecycle(
                job,
                "run_failed",
                _failed_lifecycle_message(msg, err_type, err_func),
                "failed",
                {"error_type": err_type, "function": err_func, "reason": result.get("error")},
            )
        save_job(job)

    def _fail(
        self,
        job: dict[str, Any],
        message: str,
        technical: str = "",
        *,
        error_type: str = "WorkerFailure",
        function: str | None = None,
    ) -> None:
        self._procs.pop(job["run_id"], None)
        job["status"] = "failed"
        job["finished_at"] = now_iso()
        stage_or_func = function or str(job.get("last_phase") or "worker")
        job["error"] = {
            "message": message,
            "error_type": error_type,
            "function": stage_or_func,
            "detail": technical,
        }
        add_lifecycle(
            job,
            "run_failed",
            _failed_lifecycle_message(message, error_type, stage_or_func),
            "failed",
            {"error_type": error_type, "function": stage_or_func, "reason": technical},
        )
        save_job(job)

    # cancel ---------------------------------------------------------------
    def cancel(self, run_id: str, user_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = load_job(run_id)
            if job is None:
                return None
            if job["status"] in TERMINAL:
                return job
            was = job["status"]
            if was in ACTIVE:
                _kill_tree(job.get("pid"))
                self._procs.pop(run_id, None)
                self._tail_audit(job, RunPaths(run_id))
            job.update(status="cancelled", finished_at=now_iso(), cancelled_by=user_id)
            add_lifecycle(
                job, "run_cancelled", "Check cancelled", "failed", {"was": was, "by": user_id}
            )
            save_job(job)
            return job


def _parse(ts: str | None) -> float | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts).timestamp()
    except ValueError:
        return None


SUPERVISOR = Supervisor()


def supervisor_alive() -> bool:
    """True when a supervisor (in this process or the worker container) ticked recently."""
    if SUPERVISOR.alive():
        return True
    try:
        hb = float((get_settings().data_dir / "supervisor.heartbeat").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return time.time() - hb < 10


def request_cancel(run_id: str, user_id: str) -> dict[str, Any] | None:
    """Cancel in-process when this process runs the supervisor; otherwise hand it over."""
    if SUPERVISOR.alive():
        return SUPERVISOR.cancel(run_id, user_id)
    job = load_job(run_id)
    if job is None or job["status"] in TERMINAL:
        return job
    (RunPaths(run_id).root / "cancel.request").write_text(user_id, encoding="utf-8")
    for _ in range(40):  # the supervisor ticks every 0.5 s
        time.sleep(0.25)
        job = load_job(run_id)
        if job and job["status"] in TERMINAL:
            break
    return job


def ensure_dirs() -> None:
    s = get_settings()
    for p in (s.data_dir, s.runs_dir, s.data_dir / "uploads"):
        Path(p).mkdir(parents=True, exist_ok=True)
