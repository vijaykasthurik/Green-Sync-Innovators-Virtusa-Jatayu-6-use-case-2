export type IssueSeverity = 'low' | 'medium' | 'high' | 'critical';

export interface IssueReportPayload {
  user_id: string;
  rule_id: string;
  rule_version: number;
  stage: number;
  severity: IssueSeverity;
  description: string;
}

export interface IssueReportResponse {
  issue_id: string;
  status: string;
  reported_at?: string;
}
