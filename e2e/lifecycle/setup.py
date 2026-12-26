"""A fresh bank for the lifecycle run: eight people, the bank's rules, the recorded AI answers.

    python e2e/lifecycle/setup.py <data_dir> [folder with recorded answers]

Unlike ``e2e/seed_api_data.py`` nothing else is put there: no earlier check, no draft, no rollout.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
PEOPLE = {
    "analyst": "analyst", "approver": "approver", "approver2": "approver", "admin": "admin",
    "compliance": "compliance", "risk": "risk", "it": "it", "viewer": "viewer",
}  # fmt: skip


def main(data_dir: str, answers: str = "tests/fixtures/test_circular/ai_answers") -> None:
    data = Path(data_dir).resolve()
    if data.exists():
        shutil.rmtree(data)
    data.mkdir(parents=True)
    os.environ["API_DATA_DIR"] = str(data / "api")
    os.environ.setdefault("DATABASE_URL", f"sqlite:///{data / 'pipeline.db'}")

    from src.api.users import add_user
    from src.mockbank.seed import import_baseline
    from src.store.rules import RuleStore

    password = os.environ.get("E2E_PASSWORD", "e2e-password-123")
    for who, role in PEOPLE.items():
        add_user(f"{who}@e2e.test", who.title(), role, password)
    import_baseline(RuleStore(data / "api" / "rules.sqlite3"), actor="setup")
    if os.environ.get("E2E_AI") == "live":  # ask the real service, and keep what it says
        (data / "ai").mkdir()
    else:
        shutil.copytree(REPO / answers, data / "ai")


if __name__ == "__main__":
    main(*sys.argv[1:])
