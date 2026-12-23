# API Requests — Akash S (`feat/ui-reviewer`)

UI-only branch; no Python routes were added. Below are the exact shapes E1–E4 consume (built against documented shapes in `2_TASK.md` and `ref/demo_project.md`):

## 1. `GET /api/demo/users` (E1)

Returns all five seeded borrower accounts with current cohort membership, decision, quote, and source line. If the decision engine is unavailable for a user, return `decision: null` and `unavailableReason: "<reason>"` (UI falls back to `NOT_REPORTED`).

```ts
interface DemoUsersResponse {
  ruleId: string;
  stage: number;
  activeVersion: number;
  previousVersion: number;
  users: Array<{
    userId: string;
    name: string;
    customerId: string;
    segment: string;
    current: {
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
    };
  }>;
}
```

## 2. `POST /api/issues` (E2)

Request body: `{ user_id, rule_id, rule_version, stage, severity, description }`.
Success response: `{ issue_id, status, reported_at? }`.
Failure response: `{ code, message }` where `message` explains the refusal in words.

## 3. `GET /api/admin/events` (E3)

SSE stream emitting `message` or `rollout` events with JSON payloads matching:
`{ ruleId?, version?, stage?, userCount?, monitorName?, monitorState?: 'green' | 'unknown' | 'red', rolledBackToVersion?: number | null }`.

## 4. `PATCH /api/issues/{issue_id}/action` (E4)

Request body: `{ action: 'acknowledge' | 'hold' | 'rollback', reason?: string }`.
Returns updated issue or `4xx/5xx` with `{ message }` explaining refusal.
