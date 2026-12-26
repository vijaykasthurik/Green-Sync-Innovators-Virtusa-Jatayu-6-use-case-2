import { useState } from 'react';
import { api, isApiError } from '@/api/client';
import { Btn, Chip, Empty, Failure, HoldButton, Label, Mono } from '@/ui/kit';
import type { IssueSeverity } from '@/scenes/issues/types';

export type IssueStatus = 'open' | 'acknowledged' | 'held' | 'resolved' | 'rolled_back';
export type IssueAction = 'acknowledge' | 'hold' | 'resolve' | 'roll_back';

const ARMED_STATUSES: ReadonlySet<IssueStatus> = new Set(['open', 'acknowledged', 'held']);

export interface IssueRecord {
  issue_id: string;
  user_id: string;
  rule_id: string;
  rule_version: number;
  stage: number;
  severity: IssueSeverity;
  description: string;
  status: IssueStatus;
  reported_at: string;
  actioned_by?: string | null;
  actioned_at?: string | null;
  action_reason?: string | null;
}

export interface IssueQueueProps {
  issues: IssueRecord[];
  onAction: (issueId: string, action: IssueAction, reason?: string) => Promise<void> | void;
}

function formatAge(iso: string): string {
  const ts = Date.parse(iso);
  if (Number.isNaN(ts)) return iso;
  const diffSec = Math.max(0, Math.floor((Date.now() - ts) / 1000));
  if (diffSec < 60) return `${diffSec}s ago`;
  const diffMin = Math.floor(diffSec / 60);
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) return `${diffHr}h ago`;
  const diffDay = Math.floor(diffHr / 24);
  return `${diffDay}d ago`;
}

function severityChip(severity: IssueSeverity) {
  switch (severity) {
    case 'critical':
      return <Chip s="bad">critical</Chip>;
    case 'high':
      return <Chip s="warn">high</Chip>;
    case 'medium':
      return <Chip s="info">medium</Chip>;
    default:
      return <Chip s="idle">low</Chip>;
  }
}

export async function sendIssueAction(
  issueId: string,
  action: IssueAction,
  reason: string,
): Promise<unknown> {
  const trimmed = reason.trim();
  if (!trimmed) {
    throw new Error('A non-empty reason is required before submitting this action.');
  }
  return api(`/api/issues/${encodeURIComponent(issueId)}/action`, {
    method: 'PATCH',
    json: { action, reason: trimmed },
  });
}

export function IssueQueue({ issues, onAction }: IssueQueueProps) {
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [errorByIssue, setErrorByIssue] = useState<Record<string, string>>({});
  const [reasonByIssue, setReasonByIssue] = useState<Record<string, string>>({});

  // Pin critical issues to the top while preserving order within each group.
  const sorted = [...issues].sort((a, b) => {
    const aCrit = a.severity === 'critical' ? 0 : 1;
    const bCrit = b.severity === 'critical' ? 0 : 1;
    return aCrit - bCrit;
  });

  const openCriticalCount = issues.filter(
    (i) => i.severity === 'critical' && ARMED_STATUSES.has(i.status),
  ).length;
  const rollbackArmed = openCriticalCount > 0;

  async function runAction(issueId: string, action: IssueAction) {
    const trimmed = (reasonByIssue[issueId] ?? '').trim();
    if (!trimmed) {
      setErrorByIssue((prev) => ({
        ...prev,
        [issueId]: 'Enter a reason before submitting this action.',
      }));
      return;
    }
    const key = `${issueId}:${action}`;
    setBusyKey(key);
    setErrorByIssue((prev) =>
      Object.fromEntries(Object.entries(prev).filter(([k]) => k !== issueId)),
    );
    try {
      await onAction(issueId, action, trimmed);
      setReasonByIssue((prev) =>
        Object.fromEntries(Object.entries(prev).filter(([k]) => k !== issueId)),
      );
    } catch (err) {
      const msg = isApiError(err)
        ? err.message
        : err instanceof Error && err.message
          ? err.message
          : 'The action was refused and no reason was returned.';
      setErrorByIssue((prev) => ({ ...prev, [issueId]: msg }));
    } finally {
      setBusyKey(null);
    }
  }

  return (
    <section
      aria-label="Admin issue queue"
      data-issue-queue="true"
      data-rollback-armed={rollbackArmed ? 'true' : 'false'}
      className="overflow-hidden rounded-card border border-foam bg-white shadow-1"
    >
      <header
        data-queue-header="true"
        className={
          rollbackArmed
            ? 'flex flex-wrap items-center justify-between gap-3 border-b border-action-fg bg-ink-900 px-5 py-3 text-ivory-light'
            : 'flex flex-wrap items-center justify-between gap-3 border-b border-foam bg-ivory-light px-5 py-3 text-black'
        }
      >
        <div className="flex items-center gap-3">
          <Label className={rollbackArmed ? '!text-action-bg' : undefined}>
            Issues
          </Label>
          <span className="mono text-xs">
            {issues.length} total
            {openCriticalCount > 0 ? ` · ${openCriticalCount} critical open` : ''}
          </span>
        </div>
        {rollbackArmed && (
          <Chip s="bad" className="!border-action-fg !bg-action-bg !text-action-fg">
            Rollback armed — manual hold required
          </Chip>
        )}
      </header>

      {sorted.length === 0 ? (
        <div className="p-8">
          <Empty title="No open issues. Reports from the Users Page appear here immediately." />
        </div>
      ) : (
        <ul className="divide-y divide-foam">
          {sorted.map((issue) => {
            const isCritical = issue.severity === 'critical';
            const isOpen = ARMED_STATUSES.has(issue.status);
            const issueError = errorByIssue[issue.issue_id];

            return (
              <li
                key={issue.issue_id}
                data-issue-row={issue.issue_id}
                data-critical={isCritical ? 'true' : 'false'}
                className={
                  isCritical && isOpen
                    ? 'space-y-3 bg-action-bg/40 p-5'
                    : 'space-y-3 bg-white p-5 hover:bg-ivory-light'
                }
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <Mono className="text-xs font-semibold text-black">{issue.issue_id}</Mono>
                      <Mono className="text-xs text-ink-2">{issue.user_id}</Mono>
                      {severityChip(issue.severity)}
                      <Chip s={isOpen ? 'warn' : 'idle'}>{issue.status}</Chip>
                      <span className="mono text-xs text-ink-3">{formatAge(issue.reported_at)}</span>
                    </div>
                    <p className="text-sm text-black">{issue.description}</p>
                    <p className="mono text-xs text-ink-3">
                      {issue.rule_id} · v{issue.rule_version} · stage {issue.stage}%
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <input
                      type="text"
                      value={reasonByIssue[issue.issue_id] ?? ''}
                      onChange={(e) =>
                        setReasonByIssue((prev) => ({
                          ...prev,
                          [issue.issue_id]: e.target.value,
                        }))
                      }
                      aria-label={`Action reason for ${issue.issue_id}`}
                      placeholder="Reason (required)"
                      className="h-8 w-44 rounded-sm border border-foam bg-white px-2.5 text-xs text-black placeholder:text-ink-3"
                    />
                    <Btn
                      kind="solid"
                      size="sm"
                      busy={busyKey === `${issue.issue_id}:acknowledge`}
                      disabled={busyKey !== null}
                      title="Marks the issue seen. Keeps the rollout block armed if critical."
                      onClick={() => void runAction(issue.issue_id, 'acknowledge')}
                    >
                      Acknowledge
                    </Btn>
                    <Btn
                      kind="solid"
                      size="sm"
                      busy={busyKey === `${issue.issue_id}:hold`}
                      disabled={busyKey !== null}
                      title="Keeps the issue open and keeps the rollout block armed if critical."
                      onClick={() => void runAction(issue.issue_id, 'hold')}
                    >
                      Hold (keep open)
                    </Btn>
                    <Btn
                      kind="solid"
                      size="sm"
                      busy={busyKey === `${issue.issue_id}:resolve`}
                      disabled={busyKey !== null}
                      title="Closes the issue and releases the rollout block."
                      onClick={() => void runAction(issue.issue_id, 'resolve')}
                    >
                      Resolve (close)
                    </Btn>
                    <HoldButton
                      tone="destructive"
                      armed={isCritical && isOpen}
                      disabled={busyKey !== null}
                      ariaLabel={`Hold to roll back rule for ${issue.issue_id}`}
                      subLabel="Hold"
                      onConfirm={() => void runAction(issue.issue_id, 'roll_back')}
                    >
                      Roll back
                    </HoldButton>
                  </div>
                </div>

                {issueError && <Failure message={issueError} />}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
