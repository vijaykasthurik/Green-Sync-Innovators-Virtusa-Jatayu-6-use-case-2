"""Append-only SQLite rule store interface (Milestone 0a — shapes only)."""

from __future__ import annotations

from pathlib import Path

from src.contracts.rule import RuleStatus, RuleVersion


class RuleStoreError(Exception):
    """Base error for rule store operations."""


class IllegalTransition(RuleStoreError):
    """Raised when a requested status move is not permitted by the state machine."""


class GateBlocked(RuleStoreError):
    """Raised when a transition is legal but refused by an unmet gate."""

    def __init__(self, gate: str, message: str | None = None) -> None:
        self.gate = gate
        super().__init__(message or f"Blocked by gate: {gate}")


class NotAuthorised(RuleStoreError):
    """Raised when the caller's role is not permitted to perform a transition."""


class RuleStore:
    """Append-only versioned rule store backed by SQLite."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)

    def create_draft(self, rule: RuleVersion, *, actor: str) -> RuleVersion:
        raise NotImplementedError("Implemented in Milestone 1")

    def get_live(self, rule_id: str) -> RuleVersion | None:
        raise NotImplementedError("Implemented in Milestone 1")

    def get_version(self, rule_id: str, version: int) -> RuleVersion | None:
        raise NotImplementedError("Implemented in Milestone 1")

    def list_versions(self, rule_id: str) -> list[RuleVersion]:
        raise NotImplementedError("Implemented in Milestone 1")

    def set_status(
        self,
        rule_id: str,
        version: int,
        new_status: RuleStatus,
        *,
        actor: str,
        actor_role: str,
        share: int | None = None,
        gates_passed: dict[str, bool] | None = None,
        reason: str = "",
        allow_supersede: bool = False,
    ) -> RuleVersion:
        raise NotImplementedError("Implemented in Milestone 1")
