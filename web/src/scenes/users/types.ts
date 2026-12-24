/** Wire shape returned by GET /api/demo/users (JSON array, snake_case). */
export interface DemoUserSummary {
  user_id: string;
  name: string;
  customer_id: string;
  segment: string;
  in_cohort: boolean;
  current_stage: number;
}

/** Wire shape matching src/contracts/rule.py:61 (Decision). */
export interface RuleDecision {
  outcome: string;
  rule_id: string;
  rule_version: number;
  matched: boolean;
  reason: string;
}

/**
 * Wire shape nested inside CurrentOut.current from GET /api/mockbank/user/{user_id}/current.
 * Single source of truth: we read rule_id and rule_version from the outer BankDecision
 * (rather than decision.rule_id / decision.rule_version) so every card, EvidenceCard, and
 * IssueReportForm uses the exact version recorded on the mockbank decision envelope.
 */
export interface BankDecision {
  decision: RuleDecision;
  effect: string;
  application_id: string;
  rule_id: string;
  rule_version: number;
  in_rollout: boolean;
  source_quote: string | null;
  source_circular: string | null;
  source_note: string | null;
}

/** Wire shape returned by GET /api/mockbank/user/{user_id}/current. */
export interface CurrentOut {
  user_id: string;
  rule_id: string;
  note: string | null;
  current: BankDecision | null;
}

/** Mapped view model consumed by UsersPage and IssueReportForm. */
export interface DemoUserView {
  userId: string;
  name: string;
  customerId: string;
  segment: string;
  inCohort: boolean;
  currentStage: number;
  ruleId: string | null;
  decisionNote: string | null;
  decision: BankDecision | null;
}

export function mapDemoUser(
  summary: DemoUserSummary,
  currentOut?: CurrentOut | null,
): DemoUserView {
  const decision = currentOut?.current ?? null;
  return {
    userId: summary.user_id,
    name: summary.name,
    customerId: summary.customer_id,
    segment: summary.segment,
    inCohort: decision ? decision.in_rollout : summary.in_cohort,
    currentStage: summary.current_stage,
    ruleId: decision?.rule_id ?? currentOut?.rule_id ?? null,
    decisionNote: currentOut?.note ?? null,
    decision,
  };
}
