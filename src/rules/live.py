"""The live rules an analysis compares a circular with, read from the rule store.

"There are none" and "they could not be read" are different answers. Neither is ever replaced by
a stand-in rule set.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from src.contracts.rule import RuleStatus, RuleVersion
from src.rules.adapt import to_rule_record
from src.store.open_rules import STORE_ERRORS, open_rule_store, rules_in_postgres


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
        records = [(r, to_rule_record(r)) for r in self.rules]
        return {
            "rules": [
                {
                    **rec.model_dump(mode="json"),
                    "share": r.share,
                    "copied_from_policy": rec.copied_from_policy,
                }
                for r, rec in records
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
    # Opening a missing file would create an empty store; looking must not do that.
    if not rules_in_postgres() and not path.is_file():
        return LiveRules(reason=empty)
    try:
        rules = open_rule_store(path).list_by_status(RuleStatus.LIVE)
    except (*STORE_ERRORS, ValueError):
        return LiveRules(reason="the rule store could not be read")
    return LiveRules(rules=sorted(rules, key=lambda r: r.rule_id), reason=None if rules else empty)
