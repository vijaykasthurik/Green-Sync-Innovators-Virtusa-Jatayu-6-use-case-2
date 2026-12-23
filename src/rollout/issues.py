"""Is there an open critical issue? Read from the issue desk, never assumed.

The issue desk (``src/issues``) belongs to another branch. The function used is
``has_open_critical(rule_id) -> str | None``, returning the issue's id. While it is absent the
answer is "unknown", which is neither "yes" nor "no".
"""

from __future__ import annotations

import importlib
import logging
from dataclasses import dataclass

log = logging.getLogger("rollout")


@dataclass(frozen=True)
class IssueCheck:
    known: bool
    issue_id: str | None
    reason: str


def open_critical(rule_id: str) -> IssueCheck:
    try:
        lookup = importlib.import_module("src.issues").has_open_critical
    except (ImportError, AttributeError):
        return IssueCheck(False, None, "issue reporting is not connected, so it was not checked")
    try:
        found = lookup(rule_id)
    except Exception:
        log.exception("open critical issue lookup failed")
        return IssueCheck(False, None, "the issue list could not be read")
    if found:
        name = found if isinstance(found, str) else "(number not given)"
        return IssueCheck(True, name, f"open critical issue {name}")
    return IssueCheck(True, None, "no open critical issue")
