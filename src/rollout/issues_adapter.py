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

# An issue list that has never recorded anything looks exactly like one opened at the wrong
# path, so it is treated as not set up. Set to False to accept an empty list as "none open".
EMPTY_MEANS_UNKNOWN = True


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


def _why_not_ready(store: Any) -> str | None:
    """The issue list has no health check, so its own evidence is used to judge it."""
    intact, _ = store.verify_chain()
    if not intact:
        return "its record has been altered"
    reported = sum(e.get("event") == "issue.reported" for e in store.iter_events())
    if reported != len(store.list()):
        return "its list and its record do not match"
    if reported == 0 and EMPTY_MEANS_UNKNOWN:
        return "it is empty, which cannot be told apart from not being set up"
    return None


def check_issues(rule_id: str, version: int) -> IssueCheck:
    try:
        desk = importlib.import_module("src.issues")
        store = desk.get_default_store()
        if store is None:
            return _unknown("it is not set up")
        problem = _why_not_ready(store)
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
        return IssueCheck(IssueStatus.NO_CRITICAL, "no open critical issue")
    return _unknown("its answer was not clear")
