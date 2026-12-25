"""The live rules an analysis compares a circular with, read from the rule store.

"There are none" and "they could not be read" are different answers. Neither is ever replaced by
a stand-in rule set.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from src.contracts.rule import RuleStatus, RuleVersion
from src.rules.adapt import to_rule_record
from src.store.rules import RuleStore


@dataclass(frozen=True)
class LiveRules:
    rules: list[RuleVersion] = field(default_factory=list)
    reason: str | None = None  # why there is nothing to compare with

    @property
    def used(self) -> list[dict[str, Any]]:
        """Which versions, and the share of customers each is live for (None means everyone)."""
        return [
            {"rule_id": r.rule_id, "version": r.version, "share": r.share} for r in self.rules
        ]

    def to_repository(self) -> dict[str, Any]:
        """The shape ``load_rule_repository`` reads."""
        return {
            "rules": [
                {**to_rule_record(r).model_dump(mode="json"), "share": r.share} for r in self.rules
            ]
        }

    @property
    def sha(self) -> str | None:
        if not self.rules:
            return None
        text = json.dumps(self.to_repository(), sort_keys=True)
        return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def read_live_rules(db_path: str | Path) -> LiveRules:
    path = Path(db_path)
    empty = "there are no live rules in the rule store"
    if not path.is_file():  # opening it would create an empty store; looking must not do that
        return LiveRules(reason=empty)
    try:
        rules = RuleStore(path).list_by_status(RuleStatus.LIVE)
    except (sqlite3.Error, ValueError):
        return LiveRules(reason="the rule store could not be read")
    return LiveRules(rules=sorted(rules, key=lambda r: r.rule_id), reason=None if rules else empty)
