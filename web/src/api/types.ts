// Aliases over the generated OpenAPI types (src/api/schema.d.ts — run `npm run gen:api`).
import type { components } from './schema';

type S = components['schemas'];

export type User = S['UserOut'];
export type Session = S['SessionOut'];
export type SessionState = S['SessionState'];
export type Upload = S['UploadOut'];
export type RunSummary = S['RunSummary'];
export type RunList = S['RunList'];
export type StageTiming = S['StageTiming'];
export type UiEvent = S['UiEvent'];
export type PagesOut = S['PagesOut'];
export type PageOut = S['PageOut'];
export type RequirementRow = S['RequirementRow'];
export type RequirementList = S['RequirementList'];
export type RequirementDetail = S['RequirementDetail'];
export type Comparison = S['Comparison'];
export type ComparisonsOut = S['ComparisonsOut'];
export type Change = S['ChangeOut'];
export type ChangesOut = S['ChangesOut'];
export type DecisionRecord = S['DecisionRecord'];
export type RuleDraft = S['RuleDraftOut'];
export type Gate2WaitingItem = S['Gate2WaitingItem'];
export type RuleList = S['RuleListOut'];
export type AuditOut = S['AuditOut'];
export type ReferenceOut = S['ReferenceOut'];
export type ReferenceItem = S['ReferenceItem'];
export type ChangeRow = S['ChangeRow'];
export type ChangeRows = S['ChangeRows'];
export type RulePath = S['RulePath'];
export type RulePaths = S['RulePaths'];
export type RolloutState = S['RolloutState'];
export type Rollouts = S['Rollouts'];
export type StoredPolicies = S['StoredPolicies'];
export type StoredPolicy = S['StoredPolicy'];
export type ComparisonPlan = S['ComparisonPlan'];
export type HealthFlag = S['HealthFlag'];
export type RunStatus = RunSummary['status'];

// Studio
export type Metrics = S['Metrics'];
export type TrendPoint = S['TrendPoint'];
export type PagesTable = S['PagesTable'];
export type PageRow = S['PageRow'];
export type PageDetail = S['PageDetail'];
export type Fragment = S['Fragment'];
export type Obligation = S['Obligation'];
export type CallRecord = S['CallRecord'];
export type ReviewState = S['ReviewState'];
export type SlotStat = S['SlotStat'];

export type AnnexSummaryLink = {
  annex_obligation_id: string;
  annex_clause_id: string;
  linked_body_obligation_id: string;
  linked_body_clause_id: string;
  subject: string;
  match_method?: string | null;
  match_score?: string | null;
};
