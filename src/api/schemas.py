"""Response/request models. The frontend's TypeScript types are generated from these."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

RunStatus = Literal["queued", "starting", "running", "succeeded", "failed", "cancelled"]
ReqStatus = Literal["confirmed", "needs_review", "set_aside"]
CompareState = Literal["no_differences", "differences", "not_checked", "partial"]
DecisionState = Literal["pending", "approved", "rejected"]


class Problem(BaseModel):
    code: str
    message: str


class UserOut(BaseModel):
    id: str
    email: str
    name: str
    role: Literal["analyst", "approver", "admin", "compliance", "risk", "it", "viewer"]


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=1, max_length=500)


class SessionOut(BaseModel):
    user: UserOut
    csrf: str


class SessionState(BaseModel):
    user: UserOut | None
    csrf: str | None


class PageCounts(BaseModel):
    digital: int = 0
    scanned: int = 0
    mixed: int = 0
    empty: int = 0


class RunRef(BaseModel):
    run_id: str
    display_name: str
    created_at: str
    status: RunStatus


class StoredPolicy(BaseModel):
    """A bank policy the store holds. It is known by its content, so it is never read twice."""

    sha256: str
    name: str
    version: int
    status: Literal["active", "superseded", "withdrawn"]
    uploaded_at: str
    uploaded_by: str
    already_read: bool
    pages: int | None = None  # None: not read yet
    pages_needing_ocr: int | None = None
    clauses: int | None = None
    error: str | None = None  # why it could not be read


class StoredPolicies(BaseModel):
    items: list[StoredPolicy]
    all_withdrawn: bool = False


class PlannedPair(BaseModel):
    will_run: bool
    reason: str | None = None


class ComparisonPlan(BaseModel):
    policy_included: bool
    pairs: dict[Literal["circular_policy", "circular_rule", "policy_rule"], PlannedPair]


class UploadOut(BaseModel):
    token: str
    display_name: str
    size_bytes: int
    sha256: str
    pages: int
    classified: int
    counts: PageCounts
    classify_done: bool
    classify_error: str | None = None
    duplicate_of: RunRef | None = None  # an earlier check of this same circular
    stored_policy: StoredPolicy | None = None  # the policy store already holds this file


class StartRunIn(BaseModel):
    upload_token: str
    allow_duplicate: bool = False


class StageTiming(BaseModel):
    stage: str
    label: str
    status: Literal["waiting", "active", "done", "failed", "skipped"]
    started_at: str | None = None
    finished_at: str | None = None
    duration_s: float | None = None


class Counts(BaseModel):
    requirements: int
    confirmed: int
    needs_review: int
    set_aside: int
    changes: int
    changes_pending: int
    mismatches: int
    flagged_clauses: int


class HealthFlag(BaseModel):
    code: str
    message: str


class RunError(BaseModel):
    message: str
    technical: str | None = None


class RuleUsed(BaseModel):
    rule_id: str
    version: int
    share: int | None = None  # percent of customers it was live for; None means everyone


class ReferenceUse(BaseModel):
    policy_included: bool
    policy_reason: str | None = None
    policy_name: str | None = None
    rules_included: bool
    rules_reason: str | None = None
    # The live versions this check compared with. None: the check did not record them.
    rules_used: list[RuleUsed] | None = None
    profile_name: str | None = None


class RunSummary(BaseModel):
    run_id: str
    check_id: str
    display_name: str
    status: RunStatus
    status_label: str
    created_at: str
    started_at: str | None = None
    finished_at: str | None = None
    duration_s: float | None = None
    created_by: str
    created_by_me: bool
    queue_position: int | None = None
    pages: int
    page_counts: PageCounts
    counts: Counts | None = None
    stage_timings: list[StageTiming] = []
    error: RunError | None = None
    health_flags: list[HealthFlag] = []
    reference: ReferenceUse
    events_seq: int = 0
    rule_versions: list[dict[str, object]] = []
    backtest: dict[str, object] | None = None
    impact: dict[str, object] | None = None
    gate2: dict[str, object] | None = None
    shadow: dict[str, object] | None = None
    rollout: dict[str, object] | None = None
    issues: list[dict[str, object]] = []
    rulebook_update: dict[str, object] | None = None


class RunList(BaseModel):
    items: list[RunSummary]
    total: int
    page: int
    page_size: int


class UiEvent(BaseModel):
    seq: int
    ts: str
    stage: str
    kind: str
    status: str
    message: str
    role: str | None = None
    page: int | None = None
    clause: str | None = None
    detail: dict[str, Any] = {}


class PageOut(BaseModel):
    page: int
    kind: Literal["digital", "scanned", "mixed", "empty", "unknown"]
    label: str
    ocr_confidence: float | None = None
    confidence_band: Literal["high", "low"] | None = None
    needs_check: bool = False
    backup_reader_used: bool = False


class PagesOut(BaseModel):
    total: int
    pages: list[PageOut]


class ReaderVersion(BaseModel):
    subject: str | None = None
    action: str | None = None
    condition: str | None = None
    threshold: str | None = None
    exceptions: list[str] = []
    effective_date: str | None = None
    quote: str | None = None


class FieldDifference(BaseModel):
    field: str
    first: str | None
    second: str | None


class Debate(BaseModel):
    advocate: str | None = None
    challenger: str | None = None
    judge: str | None = None
    ruling: Literal["applies", "does_not_apply", "cannot_determine"] | None = None
    ruling_label: str | None = None
    confidence: float | None = None


class CheckResult(BaseModel):
    code: str
    label: str
    state: Literal["passed", "failed", "not_applicable", "not_run"]
    detail: str | None = None


class Highlight(BaseModel):
    page: int
    bbox: list[float]


class RequirementRow(BaseModel):
    id: str
    status: ReqStatus
    status_label: str
    status_tooltip: str
    title: str
    quote: str
    page: int | None = None
    clause: str | None = None
    source: Literal["digital", "scanned"] | None = None
    numbers: Literal["match", "mismatch", "no_numbers", "not_checked"]
    numbers_label: str
    wording_found: bool | None = None
    ruling_label: str | None = None
    needs_approval: bool = False
    scanned_double_check: bool = False


class RequirementDetail(RequirementRow):
    plain: str
    action_label: str | None = None
    threshold: str | None = None
    effective_date: str | None = None
    applies: str | None = None
    applies_reason: str | None = None
    char_start: int | None = None
    char_end: int | None = None
    highlights: list[Highlight] = []
    first_reader: ReaderVersion | None = None
    second_reader: ReaderVersion | None = None
    differences: list[FieldDifference] = []
    debate: Debate | None = None
    checks: list[CheckResult] = []
    change_ids: list[str] = []
    technical: dict[str, Any] = {}


class RequirementList(BaseModel):
    items: list[RequirementRow]
    flagged_clauses: list[dict[str, Any]] = []
    uncovered_obligations: int = 0


class Comparison(BaseModel):
    key: Literal["circular_policy", "circular_rule", "policy_rule"]
    label: str
    state: CompareState
    state_label: str
    tooltip: str
    differences: int
    compared: int
    not_compared: int
    reasons: list[str] = []


class ComparisonsOut(BaseModel):
    items: list[Comparison]


class DecisionRecord(BaseModel):
    decision: Literal["approved", "rejected"]
    by: str
    at: str
    note: str
    audit_hash: str | None = None
    message: str


class ChangeOut(BaseModel):
    id: str
    type: Literal["policy", "rule", "mismatch", "conflict"]
    type_label: str
    title: str
    target: str
    before: str | None = None
    after: str | None = None
    why: str | None = None
    evidence_quote: str | None = None
    page: int | None = None
    requirement_ids: list[str] = []
    needs_approval: bool
    review_reasons: list[str] = []
    # Raw backend values for technical views (cleaned of model/provider names).
    current_state_raw: str | None = None
    required_state_raw: str | None = None
    review_codes: list[str] = []
    state: DecisionState
    history: list[DecisionRecord] = []
    can_decide: bool
    cannot_decide_reason: str | None = None


class ChangesOut(BaseModel):
    items: list[ChangeOut]


class DecisionIn(BaseModel):
    decision: Literal["approve", "reject"]
    note: str = Field(default="", max_length=2000)


class RuleDraftOut(BaseModel):
    """Whether an accepted change can become a draft rule version, and which one."""

    change_id: str
    finding_id: str
    # refused: the writer looked and cannot do it safely. unavailable: it could not look.
    state: Literal["not_accepted", "offered", "refused", "unavailable", "created"]
    reason_code: str | None = None
    reason: str | None = None
    note: str | None = None
    rule_id: str | None = None
    version: int | None = None
    dsl: str | None = None
    parent_version: int | None = None
    parent_dsl: str | None = None
    source_circular: str | None = None
    source_quote: str | None = None
    rule_status: str | None = None
    created_at: str | None = None
    created_by: str | None = None
    can_create: bool = False
    cannot_create_reason: str | None = None


class RuleDraftConfirmIn(BaseModel):
    """The rule the person read and confirms. The server refuses if it has changed since."""

    model_config = ConfigDict(extra="forbid")

    dsl: str = Field(max_length=4000)
    parent_version: int


class AuditEventOut(BaseModel):
    seq: int
    ts: str
    who: str
    what: str
    outcome: str
    seal: str
    actor: str = ""
    action: str = ""
    span_id: str | None = None


class UserAction(BaseModel):
    ts: str
    user: str
    action: str
    detail: str


class AuditOut(BaseModel):
    available: bool
    verified: bool | None = None
    verified_label: str
    event_count: int
    break_at_seq: int | None = None
    break_reason: str | None = None
    events: list[AuditEventOut]
    user_actions: list[UserAction]
    user_actions_verified: bool


class RuleOut(BaseModel):
    rule_id: str
    version: str
    status: str
    subject: str
    last_changed: str | None = None


class ReferenceItem(BaseModel):
    kind: Literal["policy", "rules", "profile", "active_requirements"]
    name: str
    version: str | None = None
    date: str | None = None
    detail: str
    available: bool
    unavailable_reason: str | None = None
    used_by: list[RunRef] = []


class ReferenceOut(BaseModel):
    items: list[ReferenceItem]
    rules: list[RuleOut]


class HealthOut(BaseModel):
    ok: bool
    storage_writable: bool
    worker_supervisor_alive: bool
    queued: int
    running: int
