"""Shared rule lifecycle contracts (Milestone 0a).

``RuleVersion`` extends the existing ``RuleRecord`` field set from
``src/checks/c5_diff.py`` verbatim (including ``dsl`` and ``threshold``) so
``rule_to_normalised``, ``load_rule_repository``, and ``c5_diff`` keep working
untouched.

Do NOT define a new ``ComparisonStatus`` here — import it from
``src.checks.c5_diff``.
"""

from __future__ import annotations

from datetime import date
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from src.contracts.obligation import ThresholdSpec


class RuleStatus(StrEnum):
    DRAFT = "draft"
    SHADOW = "shadow"
    LIVE = "live"
    RETIRED = "retired"


class RuleVersion(BaseModel):
    """Immutable versioned rule record extending ``c5_diff.RuleRecord``."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    # Fields mirrored from src/checks/c5_diff.py:RuleRecord
    rule_id: str
    version: int = 1
    status: RuleStatus = RuleStatus.DRAFT
    description: str = ""
    dsl: str = ""
    action: str | None = None
    subject: str | None = None
    document_id: str | None = None
    keywords: list[str] = Field(default_factory=list)
    threshold: ThresholdSpec | None = None
    exceptions: list[str] = Field(default_factory=list)
    linked_policy_clause: str | None = None
    effective_date: date | None = None
    last_changed: date | None = None

    # Versioning, rollout & provenance
    parent_version: int | None = None
    share: int | None = Field(default=None, ge=0, le=100)
    change_intent: str | None = None
    obligation: str | None = None
    source_circular: str | None = None
    source_quote: str | None = None
    # The finding a draft came from. Finding ids repeat between runs, so the run is kept too.
    finding_id: str | None = None
    source_run: str | None = None
    created_at: str
    created_by: str


class Decision(BaseModel):
    """Output of pure ``evaluate(rule, application)``.

    ``outcome`` holds the rule's own normalised effect identifier derived from
    its ``THEN`` clause, except for two reserved values:

    - ``"no_match"``: the rule's condition did not match this application.
    - ``"indeterminate"``: the rule could not be evaluated, or matched but its
      ``THEN`` clause effect could not be parsed.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    outcome: str
    rule_id: str
    rule_version: int
    matched: bool
    reason: str


class ValidationResult(BaseModel):
    """Result of a rule validator (V1–V4).

    ``passed=None`` means the validator could NOT run (distinct from ``False``).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    validator: str
    passed: bool | None
    reason: str
