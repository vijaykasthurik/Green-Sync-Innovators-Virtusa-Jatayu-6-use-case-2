"""Give docker compose an API_SESSION_SECRET for local development, if none is set.

Does nothing when the variable is set in the shell or has a value in .env. Otherwise it writes a
random one into .env (created from .env.example if missing). For production, set your own.
"""

from __future__ import annotations

import os
import secrets
from pathlib import Path

KEY = "API_SESSION_SECRET"


def ensure(root: Path) -> bool:
    """True when a secret was written."""
    if os.environ.get(KEY):
        return False
    env = root / ".env"
    source = env if env.exists() else root / ".env.example"
    lines = source.read_text(encoding="utf-8").splitlines() if source.exists() else []
    mine = [line for line in lines if line.strip().startswith(f"{KEY}=")]
    # The last assignment is the one compose uses.
    if env.exists() and mine and mine[-1].split("=", 1)[1].strip().strip("\"'"):
        return False
    lines = [line for line in lines if line not in mine]
    lines.append(f"{KEY}={secrets.token_hex(32)}")
    env.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return True


if __name__ == "__main__":
    if ensure(Path(__file__).resolve().parents[1]):
        print(f"Wrote a development {KEY} to .env")
