"""Reads the issue list and turns its answer into one of three: open, none, or unknown.

The issue list (``src/issues``) belongs to another branch. Its published function,
``has_open_critical(rule_id, version) -> (bool, issue_id | None)``, answers ``(False, None)``
both when nothing is open and when no store was ever set up. Those are different facts, and
the second must never let a rollout continue. So "is it set up?" is checked here first, and
anything short of a clear answer is UNKNOWN. UNKNOWN blocks.
"""

from __future__ import annotations

import importlib
import logging
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

log = logging.getLogger("rollout")

NEVER_USED = "no open critical issue: the issue list is set up and nothing was ever reported"


class IssueStatus(StrEnum):
    CRITICAL_OPEN = "critical_open"
    NO_CRITICAL = "no_critical"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class IssueCheck:
    status: IssueStatus
    reason: str
    issue_id: str | None = None

    @property
    def blocks(self) -> bool:
        """Only a definite "none open" lets a rollout continue."""
        return self.status is not IssueStatus.NO_CRITICAL


def _unknown(why: str) -> IssueCheck:
    return IssueCheck(IssueStatus.UNKNOWN, f"issue list unavailable: {why}")


def _judge(store: Any) -> tuple[str | None, int]:
    """(why it cannot be trusted or None, issues ever reported), from its own evidence."""
    intact, _ = store.verify_chain()
    if not intact:
        return "its record has been altered", 0
    reported = sum(e.get("event") == "issue.reported" for e in store.iter_events())
    if reported != len(store.list()):
        return "its list and its record do not match", reported
    return None, reported


def check_issues(rule_id: str, version: int) -> IssueCheck:
    try:
        desk = importlib.import_module("src.issues")
        store = desk.get_default_store()
        if store is None:
            return _unknown("it is not set up")
        problem, reported = _judge(store)
        if problem:
            return _unknown(problem)
        # The store just checked is passed in, so the answer cannot come from another one.
        is_open, issue_id = desk.has_open_critical(rule_id, version, store=store)
    except (ImportError, AttributeError):
        return _unknown("it is not installed")
    except Exception:
        log.exception("the issue list could not be read")
        return _unknown("it could not be read")

    if is_open is True:
        name = issue_id or "(number not given)"
        return IssueCheck(IssueStatus.CRITICAL_OPEN, f"open critical issue {name}", issue_id)
    if is_open is False and issue_id is None:
        # Empty is accepted only from a list the app registered at startup and could read. The
        # reason is kept with the stage change, so "never used" is not mistaken for "all clear".
        why = "no open critical issue" if reported else NEVER_USED
        return IssueCheck(IssueStatus.NO_CRITICAL, why)
    return _unknown("its answer was not clear")
