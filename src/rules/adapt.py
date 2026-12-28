"""Field-copy adapter from ``RuleVersion`` to ``c5_diff.RuleRecord``."""

from __future__ import annotations

from src.checks.c5_diff import RuleRecord
from src.contracts.rule import RuleVersion

# Who a rule is recorded as created by when it was formed from the bank's own policy.
COPIED_FROM_POLICY = "corpus-seed"


def to_rule_record(rule: RuleVersion) -> RuleRecord:
    """Convert a ``RuleVersion`` into ``c5_diff.RuleRecord`` without mutating ``c5_diff``."""
    return RuleRecord(
        rule_id=rule.rule_id,
        version=rule.version,
        status=rule.status.value,
        description=rule.description,
        dsl=rule.dsl,
        action=rule.action,
        subject=rule.subject,
        document_id=rule.document_id,
        keywords=list(rule.keywords),
        threshold=rule.threshold,
        exceptions=list(rule.exceptions),
        linked_policy_clause=rule.linked_policy_clause,
        effective_date=rule.effective_date,
        last_changed=rule.last_changed,
        copied_from_policy=rule.created_by == COPIED_FROM_POLICY,
    )
