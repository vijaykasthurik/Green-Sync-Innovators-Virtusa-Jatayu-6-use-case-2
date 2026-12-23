"""Deterministic seeding and cohort lookup for the five demo borrower accounts."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from src.users.models import DemoUser

DEFAULT_COHORTS: dict[int, list[str]] = {
    0: [],
    5: ["user-1"],
    25: ["user-1", "user-2"],
    50: ["user-1", "user-2", "user-3"],
    100: ["user-1", "user-2", "user-3", "user-4", "user-5"],
}
VALID_STAGES: tuple[int, ...] = (0, 5, 25, 50, 100)

_REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_FIXTURE_PATH = _REPO_ROOT / "data" / "demo" / "users.json"


def get_cohorts() -> dict[int, list[str]]:
    """Read DEMO_COHORTS from src.rollout.cohorts when available, else use the spec ladder."""
    try:
        from src.rollout.cohorts import DEMO_COHORTS  # type: ignore[import-not-found]

        return {int(k): list(v) for k, v in DEMO_COHORTS.items()}
    except ImportError:
        return {k: list(v) for k, v in DEFAULT_COHORTS.items()}


def in_cohort(user_id: str, stage: int) -> bool:
    """Return whether a demo borrower is included at the given rollout stage."""
    cohorts = get_cohorts()
    if stage not in cohorts:
        raise ValueError(f"Unsupported rollout stage {stage!r}; expected one of {VALID_STAGES}")
    return user_id in cohorts[stage]


def load_fixture_users(fixture_path: Path | None = None) -> list[DemoUser]:
    """Load the five seeded demo borrower accounts from the committed JSON fixture."""
    path = fixture_path or DEFAULT_FIXTURE_PATH
    raw = json.loads(path.read_text(encoding="utf-8"))
    return [DemoUser.model_validate(item) for item in raw]


def _init_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS demo_users (
            user_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            customer_id TEXT NOT NULL UNIQUE,
            segment TEXT NOT NULL
        )
        """
    )
    conn.commit()


def seed_demo_users(
    db_path: str | Path,
    fixture_path: Path | None = None,
) -> list[DemoUser]:
    """Idempotently seed the five demo borrowers into SQLite. Identical on repeated calls."""
    users = load_fixture_users(fixture_path)
    path_str = str(db_path)
    if path_str != ":memory:":
        Path(path_str).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path_str)
    try:
        _init_schema(conn)
        conn.executemany(
            """
            INSERT INTO demo_users (user_id, name, customer_id, segment)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                name = excluded.name,
                customer_id = excluded.customer_id,
                segment = excluded.segment
            """,
            [(u.user_id, u.name, u.customer_id, u.segment) for u in users],
        )
        conn.commit()
    finally:
        conn.close()
    return users


def list_demo_users(db_path: str | Path | None = None) -> list[DemoUser]:
    """Return all seeded demo users in deterministic user_id order."""
    if db_path is None:
        return load_fixture_users()
    path = Path(db_path)
    if str(db_path) != ":memory:" and not path.is_file():
        return seed_demo_users(path)
    conn = sqlite3.connect(str(db_path))
    try:
        _init_schema(conn)
        rows = conn.execute(
            "SELECT user_id, name, customer_id, segment FROM demo_users ORDER BY user_id ASC"
        ).fetchall()
    finally:
        conn.close()
    if not rows:
        return seed_demo_users(db_path)
    return [
        DemoUser(user_id=r[0], name=r[1], customer_id=r[2], segment=r[3]) for r in rows
    ]


def get_demo_user(user_id: str, db_path: str | Path | None = None) -> DemoUser | None:
    """Return a single demo borrower by user_id, or None if not found."""
    for user in list_demo_users(db_path):
        if user.user_id == user_id:
            return user
    return None
