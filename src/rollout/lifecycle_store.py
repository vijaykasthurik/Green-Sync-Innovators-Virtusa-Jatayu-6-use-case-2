"""The three rule-store operations a rollout needs, as a published signature.

``RuleStore.set_status`` cannot express them today: it refuses retired -> live (rollback) and
live -> live (a change of share), and it commits once per version, so replacing one live
version with another is two transactions. The request to the owner of ``src/store`` is in
``docs/rollout-engine/patches/README.md``. Until it lands, a rollout refuses to start: a rule that
cannot be taken back must not be shipped.
"""

from __future__ import annotations

import inspect
from typing import Any, Protocol, cast

from src.contracts.rule import RuleVersion
from src.store.rules import RuleStore


class RolloutStore(Protocol):
    def get_version(self, rule_id: str, version: int) -> RuleVersion | None: ...
    def get_live(self, rule_id: str) -> RuleVersion | None: ...
    def list_versions(self, rule_id: str) -> list[RuleVersion]: ...
    def list_audit(self, rule_id: str) -> list[dict[str, Any]]: ...

    def promote_candidate(
        self,
        rule_id: str,
        version: int,
        *,
        share: int,
        actor: str,
        actor_role: str,
        gates_passed: dict[str, bool],
        reason: str,
    ) -> RuleVersion:
        """Shadow -> live at ``share``, retiring the current live version. One transaction."""
        ...

    def set_share(
        self,
        rule_id: str,
        version: int,
        *,
        share: int,
        expected_share: int | None,
        actor: str,
        actor_role: str,
        reason: str,
    ) -> RuleVersion:
        """Change a live version's share. Refused if the share is no longer ``expected_share``."""
        ...

    def previous_stable(self, rule_id: str) -> RuleVersion | None:
        """The version the current live one replaced, or None."""
        ...

    def rollback_live(
        self,
        rule_id: str,
        *,
        actor: str,
        actor_role: str,
        reason: str,
        issue_id: str | None,
    ) -> RuleVersion:
        """Live -> retired and previous -> live with its old share. One transaction, one event."""
        ...


_NEEDED = ("promote_candidate", "set_share", "previous_stable", "rollback_live")

UNAVAILABLE = "Rollout unavailable: rule store does not support versioned rollout yet."


class RolloutUnavailable(RuntimeError):
    """The rule store cannot do this yet. Different from a gate refusing."""

    def __init__(self) -> None:
        super().__init__(UNAVAILABLE)


def supports_rollout(store: RuleStore) -> bool:
    """Asked before every rollout action, so rollout switches on by itself once the store can.

    The parameters are checked too: a method with the right name and different inputs would
    otherwise be found out half way through a rollback.
    """
    for name in _NEEDED:
        method = getattr(store, name, None)
        if not callable(method):
            return False
        wanted = set(inspect.signature(getattr(RolloutStore, name)).parameters) - {"self"}
        given = inspect.signature(method).parameters
        extra_required = {n for n, p in given.items() if n not in wanted and p.default is p.empty}
        if not wanted <= set(given) or extra_required:
            return False
    return True


def require_rollout_store(store: RuleStore) -> RolloutStore:
    if not supports_rollout(store):
        raise RolloutUnavailable()
    return cast(RolloutStore, store)
