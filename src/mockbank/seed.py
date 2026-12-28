"""Import the bank's existing production rules into the rule store as its starting point.

python -m src.mockbank.seed --actor "Name"

These rules were live before this system existed, so no backtest, Gate 2 or shadow was run
for them here. The audit lists every gate as not run. Rules already in the store
are left alone.
"""

from __future__ import annotations

import argparse

from src.contracts.rule import RuleStatus
from src.mockbank.history import rule_timeline
from src.store.open_rules import open_rule_store
from src.store.rules import RuleStore

REASON = "baseline import: already in production before this system; gates were NOT run here"


def import_baseline(store: RuleStore, *, actor: str) -> list[str]:
    imported = []
    for rule_id, periods in rule_timeline().items():
        if store.list_versions(rule_id):
            continue
        rule = periods[-1].rule
        store.create_draft(
            rule.model_copy(update={"status": RuleStatus.DRAFT}), actor=actor, role="admin"
        )
        store.import_live(rule_id, rule.version, actor=actor, actor_role="admin", reason=REASON)
        imported.append(f"{rule_id}@{rule.version}")
    return imported


def main() -> None:
    from src.api.storage import data_path

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--actor", required=True, help="who is importing; written to the audit")
    done = import_baseline(open_rule_store(data_path("rules.sqlite3")), actor=ap.parse_args().actor)
    print("\n".join(done) or "nothing to import: every rule is already in the store")


if __name__ == "__main__":
    main()
