"""Regression test (Part B1): blocked run with 0 requirements must fail closed visibly."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path
from typing import Any

from src.api import worker


def test_worker_fails_closed_when_no_reader_available(
    tmp_path: Path, monkeypatch: Any
) -> None:
    monkeypatch.chdir(tmp_path)
    run_dir = tmp_path / "r-nokeys01"
    run_dir.mkdir(parents=True, exist_ok=True)
    upload = run_dir / "upload.pdf"
    upload.write_bytes(b"%PDF-1.4\n%fake\n")

    job = {
        "run_id": "r-nokeys01",
        "sha256": "deadbeef",
        "display_name": "test.pdf",
        "worker_config": {
            "repo_root": str(tmp_path),
            "llm_cache_dir": str(tmp_path / "llm_cache"),
            "ocr_cache_dir": str(tmp_path / "ocr_cache"),
            "ingestion_db": str(tmp_path / "ingest.db"),
            "profile": str(tmp_path / "profile.json"),
            "policy_pdf": None,
            "policy_store_dir": str(tmp_path / "policy_store"),
            "rules": None,
            "active_obligations": None,
        },
    }
    (run_dir / "job.json").write_text(json.dumps(job), encoding="utf-8")

    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("API_STORAGE_DIR", str(tmp_path / "api_store"))
    monkeypatch.setattr(
        "scripts.run_pipeline.run_end_to_end",
        lambda *_a, **_kw: {
            "trace_id": "tr-nokeys",
            "blocked": True,
            "findings": [],
            "verified_obligations": [],
        },
    )

    rc = worker.main(str(run_dir))
    assert rc == 1
    res = json.loads((run_dir / "result.json").read_text(encoding="utf-8"))
    assert res["status"] == "failed"
    assert res["message"] == "analysis unavailable: no reader available"


def test_fallback_timeout_capped_under_60s() -> None:
    cfg_path = Path(__file__).resolve().parents[2] / "config" / "models.toml"
    cfg = tomllib.loads(cfg_path.read_text(encoding="utf-8"))
    for name, prov in cfg.get("providers", {}).items():
        if "timeout_s" in prov:
            assert float(prov["timeout_s"]) < 60.0, f"{name} timeout_s >= 60"
