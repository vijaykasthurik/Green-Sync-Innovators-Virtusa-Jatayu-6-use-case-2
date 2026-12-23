"""Pure rule evaluation interface (Milestone 0a — signature only)."""

from __future__ import annotations

from typing import Any

from src.contracts.rule import Decision, RuleVersion


def evaluate(rule: RuleVersion, application: dict[str, Any]) -> Decision:
    """Pure evaluation of a ``RuleVersion`` against a single application dict.

    No database, no clock, no randomness.
    """
    raise NotImplementedError("Implemented in Milestone 4")
