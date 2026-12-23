"""The name ``src/api/admin.py`` looks for."""

from __future__ import annotations

from typing import Any


def get_gate2_summary() -> dict[str, Any]:
    from src.rollout.summary import gate2_summary

    return gate2_summary()
