"""Fixtures: a temporary API data dir seeded with REAL recorded backend runs (no live calls)."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
REC = Path(__file__).parent / "fixtures" / "recorded"
PDFS = REPO / "tests" / "fixtures" / "track_a" / "pdfs"
PASSWORD = "correct horse battery"


def _seed_run(runs_dir: Path, name: str, run_id: str, created_by: str) -> None:
    from src.api import audit_reader
    from src.api.normalise import lifecycle, normalise

    art = json.loads((REC / name / "artifact.json").read_text(encoding="utf-8"))
    trace = art["trace_id"]
    d = runs_dir / run_id
    (d / "backend" / "audit").mkdir(parents=True)
    (d / "backend" / "runs").mkdir(parents=True)
    shutil.copyfile(REC / name / "audit.sqlite.fixture", d / "backend" / "audit" / f"{trace}.db")
    shutil.copyfile(REC / name / "run_store.json", d / "backend" / "runs" / f"{trace}.json")
    shutil.copyfile(REC / name / "artifact.json", d / "artifact.json")
    pdf = (
        "rbi_msme_amendment_2026.pdf"
        if name.startswith("digital")
        else "rbi_msme_amendment_2026_scanned.pdf"
    )
    shutil.copyfile(PDFS / pdf, d / "upload.pdf")
    raw = audit_reader.read_events(d / "backend" / "audit" / f"{trace}.db")
    evs = [lifecycle("run_queued", "Waiting to start", "info")]
    evs += [normalise(r) for r in raw]
    evs.append(lifecycle("run_done", "Check complete", "done"))
    with (d / "events.jsonl").open("w", encoding="utf-8") as fh:
        for i, ev in enumerate(evs, start=1):
            ts = raw[i - 2]["created_at"] if 1 < i <= len(raw) + 1 else raw[0]["created_at"]
            fh.write(json.dumps({"seq": i, "ts": ts, **ev}) + "\n")
    job = {
        "run_id": run_id,
        "display_name": pdf,
        "sha256": "x" * 64,
        "size_bytes": 1000,
        "pages": art["document_record"]["page_count"],
        "page_counts": {"digital": 2, "scanned": 0, "mixed": 0, "empty": 0},
        "created_by": created_by,
        "created_by_name": "Analyst",
        "created_at": raw[0]["created_at"],
        "queued_at": raw[0]["created_at"],
        "started_at": raw[0]["created_at"],
        "finished_at": raw[-1]["created_at"],
        "status": "succeeded",
        "trace_id": trace,
        "events_seq": len(evs),
        "audit_cursor": raw[-1]["seq"],
        "error": None,
        "reference": {
            "policy_included": False,
            "policy_reason": "the policy comparison service was not running",
            "rules_included": True,
            "profile_name": "Karur Vysya Bank",
        },
    }
    (d / "job.json").write_text(json.dumps(job), encoding="utf-8")


@pytest.fixture()
def api_env(tmp_path, monkeypatch):
    data = tmp_path / "api"
    monkeypatch.setenv("API_DATA_DIR", str(data))
    monkeypatch.setenv("API_SECURE_COOKIES", "false")
    monkeypatch.setenv("API_SESSION_SECRET", "test-secret")
    monkeypatch.setenv("API_POLICY_MODE", "off")
    monkeypatch.setenv("API_WEB_DIST", str(tmp_path / "no-dist"))
    monkeypatch.setenv("API_LOG_JSON", "false")
    from src.api import auth, config

    config.get_settings.cache_clear()
    auth.LIMITER._hits.clear()
    from src.api.users import add_user

    users = {
        "analyst": add_user("analyst@bank.test", "Asha Analyst", "analyst", PASSWORD),
        "approver": add_user("approver@bank.test", "Arun Approver", "approver", PASSWORD),
        "approver2": add_user("approver2@bank.test", "Bina Approver", "approver", PASSWORD),
        "admin": add_user("admin@bank.test", "Admin", "admin", PASSWORD),
    }
    runs = data / "runs"
    _seed_run(runs, "digital", "r-00000000000000d1", users["approver"]["id"])
    _seed_run(runs, "scanned", "r-000000000000005c", users["analyst"]["id"])
    yield {"data": data, "users": users}
    config.get_settings.cache_clear()
    os.environ.pop("API_DATA_DIR", None)


@pytest.fixture()
def client(api_env):
    from fastapi.testclient import TestClient

    from src.api.app import create_app

    app = create_app()
    with TestClient(app, base_url="http://testserver") as c:
        yield c


@pytest.fixture()
def live_rules(api_env):
    """The bank's rules in the rule store. Without this the store is empty, and says so."""
    from src.mockbank.seed import import_baseline
    from src.store.rules import RuleStore

    store = RuleStore(api_env["data"] / "rules.sqlite3")
    import_baseline(store, actor="test-seed")
    return store


def login(c, who: str = "analyst") -> str:
    r = c.post("/api/auth/login", json={"email": f"{who}@bank.test", "password": PASSWORD})
    assert r.status_code == 200, r.text
    csrf = r.json()["csrf"]
    c.headers["x-csrf-token"] = csrf
    return csrf
