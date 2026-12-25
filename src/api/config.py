"""API settings. Every value can be set with an environment variable (prefix ``API_``)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]
_FIXTURES = REPO_ROOT / "tests" / "fixtures"


class ApiSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="API_", env_file=None, extra="ignore")

    # Where the API keeps jobs, uploads, sessions, decisions and the user-action log.
    data_dir: Path = REPO_ROOT / "storage" / "api"
    # Shared backend caches (passed to every worker as LLM_CACHE_DIR / OCR_CACHE_DIR).
    llm_cache_dir: Path = REPO_ROOT / "storage" / "llm_cache"
    ocr_cache_dir: Path = REPO_ROOT / "storage" / "ocr_cache"
    ingestion_db: Path = REPO_ROOT / "storage" / "pipeline.db"

    users_file: Path | None = None  # default: <data_dir>/users.json
    session_secret: str = ""  # required in production; random per process if empty
    session_ttl_minutes: int = 8 * 60
    secure_cookies: bool = True  # set false only for plain-http local development
    allowed_origins: str = ""  # comma separated; empty = same-origin only

    max_upload_mb: int = 50
    max_pages: int = 300
    min_upload_bytes: int = 2048
    concurrency: int = 1
    # false when a separate worker container runs `python -m src.api.supervisor`
    run_supervisor: bool = True
    run_timeout_minutes: int = 240
    heartbeat_timeout_seconds: int = 90
    worker_start_grace_seconds: int = 180

    login_rate_per_minute: int = 10
    upload_rate_per_minute: int = 6

    # Stored reference data used for every run (read-only to the UI). The live rules come from the
    # rule store and the policy from the policy store, both under data_dir. There is no store yet
    # for the two below, so they still default to the test data: point them at the bank's own files.
    reference_profile: Path = _FIXTURES / "standalone" / "bank_profile.json"
    reference_active_obligations: Path | None = _FIXTURES / "standalone" / "active_obligations.json"
    # auto: include the policy only when the local embedding service the backend needs for it
    # is reachable; required: always include it (run fails if unavailable); off: never include.
    policy_mode: str = "auto"
    embed_health_url: str = "http://127.0.0.1:11434/api/tags"

    # Built single-page app (web/dist). Served by the API when present.
    web_dist: Path = REPO_ROOT / "web" / "dist"
    python_executable: str = ""  # worker interpreter; default sys.executable
    log_json: bool = True
    # Internal use only: reveal model ids (never keys) in Studio views. Off by default.
    show_model_ids: bool = Field(
        default=False, validation_alias=AliasChoices("API_SHOW_MODEL_IDS", "SHOW_MODEL_IDS")
    )

    @property
    def runs_dir(self) -> Path:
        return self.data_dir / "runs"

    @property
    def resolved_users_file(self) -> Path:
        return self.users_file or (self.data_dir / "users.json")


@lru_cache(maxsize=1)
def get_settings() -> ApiSettings:
    return ApiSettings()
