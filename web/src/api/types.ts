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
export type AuditOut = S['AuditOut'];
export type ReferenceOut = S['ReferenceOut'];
export type ReferenceItem = S['ReferenceItem'];
export type HealthFlag = S['HealthFlag'];
export type RunStatus = RunSummary['status'];
