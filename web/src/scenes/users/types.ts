export interface DemoUserDecision {
  decision: string | null;
  unavailableReason?: string | null;
  ruleId: string;
  ruleVersion: number;
  inCohort: boolean;
  stage: number;
  quote: string;
  sourceRef: string;
  page?: number | null;
  charStart?: number | null;
  charEnd?: number | null;
}

export interface DemoUser {
  userId: string;
  name: string;
  customerId: string;
  segment: string;
  current: DemoUserDecision;
}

export interface DemoUsersResponse {
  ruleId: string;
  stage: number;
  activeVersion: number;
  previousVersion: number;
  users: DemoUser[];
}
