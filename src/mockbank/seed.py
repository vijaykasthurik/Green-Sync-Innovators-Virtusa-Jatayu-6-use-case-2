"""Import the bank's existing production rules into the rule store as its starting point.

python -m src.mockbank.seed --actor "Name"

These rules were live before this system existed, so no backtest, Gate 2 or shadow was run
for them here. The audit reason on every step says exactly that. Rules already in the store
are left alone.
"""

from __future__ import annotations

import argparse

from src.contracts.rule import RuleStatus
from src.mockbank.history import rule_timeline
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
        # The store has no import operation, so its two steps are walked with the gates
        # waived. REASON records the waiver in the audit.
        for status, gates in (
            (RuleStatus.SHADOW, ("validators", "backtest", "selftest", "impact")),
            (RuleStatus.LIVE, ("gate2", "shadow_coverage", "no_unexplained_disagreement")),
        ):
            store.set_status(
                rule_id,
                rule.version,
                status,
                actor=actor,
                actor_role="admin",
                share=100 if status == RuleStatus.LIVE else None,
                gates_passed=dict.fromkeys(gates, True),
                reason=REASON,
            )
        imported.append(f"{rule_id}@{rule.version}")
    return imported


def main() -> None:
    from src.api.storage import data_path

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--actor", required=True, help="who is importing; written to the audit")
    done = import_baseline(RuleStore(data_path("rules.sqlite3")), actor=ap.parse_args().actor)
    print("\n".join(done) or "nothing to import: every rule is already in the store")


if __name__ == "__main__":
    main()
