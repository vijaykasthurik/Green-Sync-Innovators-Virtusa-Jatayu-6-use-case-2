import { useQueryClient } from '@tanstack/react-query';
import { RefreshCw, ShieldAlert } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { api, isApiError } from '@/api/client';
import { useRollouts, useRulePaths } from '@/api/queries';
import { BankPoliciesPanel } from '@/components/BankPoliciesPanel';
import { IssueQueue, sendIssueAction, type IssueAction } from '@/components/IssueQueue';
import { MonitorList, MonitorsChip } from '@/components/MonitorList';
import { Scene } from '@/shell/Shell';
import {
  Btn,
  Chip,
  HoldButton,
  Label,
  Mono,
  NOT_REPORTED,
  StageTrack,
} from '@/ui/kit';
import { RulePathBranches } from '@/ui/branchViews';
import { plural } from '@/lib/format';
import { stageItems, useAdminDashboard, type IssueSummary, type PendingUpdateItem } from './DemoDashboard';

export default function AdminPage() {
  const qc = useQueryClient();
  const q = useAdminDashboard();
  const rollouts = useRollouts();
  const paths = useRulePaths();
  const [reason, setReason] = useState('');
  const [message, setMessage] = useState<{ tone: 'ok' | 'bad'; text: string } | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  useEffect(() => {
    if (typeof EventSource === 'undefined') return;
    const es = new EventSource('/api/admin/events', { withCredentials: true });
    es.addEventListener('admin', () => {
      void qc.invalidateQueries({ queryKey: ['admin-dashboard'] });
      void qc.invalidateQueries({ queryKey: ['overview'] });
    });
    return () => es.close();
  }, [qc]);

  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ['admin-dashboard'] });
    void qc.invalidateQueries({ queryKey: ['overview'] });
  };

  const data = q.data;
  const pendingUpdates: PendingUpdateItem[] | null = data?.pending_updates.value ?? null;
  const rollout = data?.rollout.value ?? null;
  const monitors = data?.monitors.value ?? null;
  const rawIssues = data?.open_issues.value;

  const sortedIssues = useMemo<IssueSummary[]>(() => {
    if (!rawIssues) return [];
    // Critical open issues pin to top of queue.
    return [...rawIssues].sort((a, b) => {
      const ac = a.severity === 'critical' && a.status === 'open' ? 0 : 1;
      const bc = b.severity === 'critical' && b.status === 'open' ? 0 : 1;
      return ac - bc;
    });
  }, [rawIssues]);

  const rollbackArmed = sortedIssues.some((i) => i.severity === 'critical' && i.status === 'open');

  const decideUpdate = async (updateId: string, decision: 'approved' | 'rejected') => {
    setMessage(null);
    setBusyId(updateId);
    try {
      const res = await api<{ draft: { version: number; status: string } | null }>(
        `/api/rulebook/updates/${encodeURIComponent(updateId)}/decision`,
        {
          method: 'PATCH',
          json: { decision, reason: reason.trim() || `${decision} by admin` },
        },
      );
      setMessage({
        tone: 'ok',
        text:
          decision === 'approved'
            ? `Update ${updateId} approved — created DRAFT v${res.draft?.version ?? '?'} (${res.draft?.status ?? 'draft'}).`
            : `Update ${updateId} rejected with reason recorded.`,
      });
      refresh();
    } catch (err) {
      setMessage({ tone: 'bad', text: isApiError(err) ? err.message : String(err) });
    } finally {
      setBusyId(null);
    }
  };

  const fetchRulebook = async () => {
    setMessage(null);
    try {
      const res = await api<{ count: number }>('/api/rulebook/fetch', { method: 'POST' });
      setMessage({ tone: 'ok', text: `Rulebook fetched — ${res.count} new revision update(s).` });
      refresh();
    } catch (err) {
      setMessage({ tone: 'bad', text: isApiError(err) ? err.message : String(err) });
    }
  };

  const startShadow = async (ruleId: string, version: number) => {
    setMessage(null);
    setBusyId(ruleId);
    try {
      await api(`/api/shadow/${encodeURIComponent(ruleId)}/${version}/start`, { method: 'POST' });
      setMessage({ tone: 'ok', text: `The shadow run of ${ruleId} v${version} has started. No customer sees it.` });
      refresh();
    } catch (err) {
      setMessage({ tone: 'bad', text: isApiError(err) ? err.message : String(err) });
    } finally {
      setBusyId(null);
    }
  };

  const setStage = async (stage: number) => {
    setMessage(null);
    if (!rollout) {
      setMessage({
        tone: 'bad',
        text: data?.rollout.reason ?? NOT_REPORTED,
      });
      return;
    }
    try {
      await api(`/api/rollout/${encodeURIComponent(rollout.rule_id)}/stage`, {
        method: 'PATCH',
        json: { stage, reason: reason.trim() || `admin set stage ${stage}` },
      });
      setMessage({ tone: 'ok', text: `Rollout stage updated to ${stage}%.` });
      refresh();
    } catch (err) {
      setMessage({ tone: 'bad', text: isApiError(err) ? err.message : String(err) });
    }
  };

  const rollback = async (ruleId = rollout?.rule_id) => {
    setMessage(null);
    if (!ruleId) {
      setMessage({
        tone: 'bad',
        text: data?.rollout.reason ?? NOT_REPORTED,
      });
      return;
    }
    try {
      await api(`/api/rollout/${encodeURIComponent(ruleId)}/rollback`, {
        method: 'POST',
        json: { reason: reason.trim() || 'admin rollback' },
      });
      setMessage({ tone: 'ok', text: `Rolled back ${ruleId} to previous version.` });
      refresh();
    } catch (err) {
      setMessage({ tone: 'bad', text: isApiError(err) ? err.message : String(err) });
    }
  };

  const actionIssue = async (issueId: string, action: IssueAction, actionReason?: string) => {
    setMessage(null);
    try {
      await sendIssueAction(issueId, action, actionReason ?? reason);
      setMessage({
        tone: 'ok',
        text:
          action === 'roll_back'
            ? `Issue ${issueId} rolled back its rule and updated status.`
            : action === 'resolve'
              ? `Issue ${issueId} resolved and closed (block released).`
              : `Issue ${issueId} action "${action}" recorded (remains open; block stays armed if critical).`,
      });
      refresh();
    } catch (err) {
      setMessage({ tone: 'bad', text: isApiError(err) ? err.message : String(err) });
      throw err;
    }
  };

  const stages = stageItems(data);
  const pathOf = (ruleId: string, version: number | null | undefined) =>
    paths.data?.items?.find((p) => p.rule_id === ruleId && p.version === version);
  const all = rollouts.data?.items;
  const others = all?.filter((r) => r.rule_id !== rollout?.rule_id);
  const mainPath = rollout && pathOf(rollout.rule_id, rollout.version);
  // Backtested without a block and signed by all three: the shadow run is the next step.
  const ready = paths.data?.items?.filter((p) => p.status === 'draft' && p.current === 'shadow');
  const openIssues = rawIssues?.filter(
    (i) => i.status === 'open' || i.status === 'acknowledged' || i.status === 'held',
  ).length;
  // Only what was read is counted; a part that could not be read says so in its own band.
  const now = [
    pendingUpdates && `${plural(pendingUpdates.length, 'rulebook update')} to decide`,
    ready && ready.length > 0 && `${plural(ready.length, 'signed rule')} ready for a shadow run`,
    all && `${plural(all.length, 'rule')} in rollout`,
    openIssues !== undefined && plural(openIssues, 'open issue'),
  ].filter(Boolean);

  return (
    <Scene>
      <div className="mx-auto max-w-[1280px] space-y-3">
        {/* Compact header so all 3 authorisation bands sit above the fold */}
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-foam pb-3">
          <div className="flex items-center gap-3">
            <div>
              <h1 className="font-display text-2xl text-black">Admin Authorisation</h1>
              {now.length > 0 && <p className="mt-1 text-sm text-ink-2">{now.join(', ')}.</p>}
            </div>
            {rollbackArmed && (
              <Chip s="bad">
                <span className="inline-flex items-center gap-1">
                  <ShieldAlert className="h-3 w-3" aria-hidden />
                  Rollback Armed
                </span>
              </Chip>
            )}
          </div>
          <div className="flex items-center gap-2">
            <input
              type="text"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              aria-label="Decision reason"
              placeholder="Reason for decision / audit log"
              className="h-9 w-[280px] rounded-sm border border-foam bg-white px-3 text-xs text-black placeholder:text-ink-3"
            />
            {data?.rulebook_source.value ? (
              <Btn size="sm" kind="solid" icon={RefreshCw} onClick={() => void fetchRulebook()}>
                Fetch Rulebook
              </Btn>
            ) : (
              <p className="max-w-[240px] text-xs italic text-ink-3">{data?.rulebook_source.reason ?? NOT_REPORTED}</p>
            )}
          </div>
        </header>

        {message && (
          <div
            role={message.tone === 'bad' ? 'alert' : 'status'}
            className={
              message.tone === 'bad'
                ? 'rounded-sm border border-action-fg bg-action-bg px-4 py-2 text-xs font-medium text-action-fg'
                : 'rounded-sm border border-compliant-fg bg-compliant-bg px-4 py-2 text-xs font-medium text-compliant-fg'
            }
          >
            {message.text}
          </div>
        )}

        {/* Band 1: Pending Rulebook update */}
        <section aria-label="Pending Rulebook updates" className="rounded-card border border-foam bg-white p-4 shadow-1">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <Label>Pending Update</Label>
            <span className="mono text-xs text-ink-3">
              {pendingUpdates ? `${pendingUpdates.length} pending` : data?.pending_updates.reason ?? NOT_REPORTED}
            </span>
          </div>

          {!pendingUpdates && (
            <p className="mt-2 text-xs italic text-ink-3">
              {data?.pending_updates.reason ?? NOT_REPORTED}
            </p>
          )}
          {pendingUpdates && pendingUpdates.length === 0 && (
            <p className="mt-2 text-xs text-ink-2">No pending Rulebook updates awaiting authorisation.</p>
          )}
          {pendingUpdates?.map((u) => (
            <div key={u.update_id} className="mt-3 flex flex-wrap items-center justify-between gap-4 border-t border-foam/60 pt-3">
              <div className="min-w-0 flex-1 space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <Mono className="text-xs font-semibold text-black">{u.update_id}</Mono>
                  <span className="text-xs text-ink-2">
                    {u.rule_id} · rev {u.from_revision ?? '—'} → {u.to_revision}
                  </span>
                  <Chip s="warn">creates draft only</Chip>
                </div>
                <p className="mono truncate text-xs text-ink-3">{u.diff}</p>
              </div>
              <div className="flex shrink-0 items-center gap-2">
                <Btn
                  kind="primary"
                  size="sm"
                  busy={busyId === u.update_id}
                  onClick={() => void decideUpdate(u.update_id, 'approved')}
                >
                  Approve
                </Btn>
                <HoldButton
                  disabled={busyId === u.update_id}
                  onConfirm={() => void decideUpdate(u.update_id, 'rejected')}
                >
                  Reject
                </HoldButton>
              </div>
            </div>
          ))}
        </section>

        {/* Signed versions that wait for their shadow run */}
        {ready && ready.length > 0 && (
          <section aria-label="Ready for a shadow run" className="rounded-card border border-foam bg-white p-4 shadow-1">
            <h2 className="font-sans text-lg font-medium text-ink">Ready for a shadow run ({ready.length})</h2>
            <ul className="divide-y divide-hair">
              {ready.map((p) => (
                <li key={`${p.rule_id}:${p.version}`} className="py-4 last:pb-0">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="font-medium text-ink">{p.rule_id} v{p.version}</p>
                      <p className="text-sm text-ink-2">All three have signed. In shadow it decides beside the live rule, and no customer sees it.</p>
                    </div>
                    <Btn kind="primary" busy={busyId === p.rule_id} onClick={() => void startShadow(p.rule_id, p.version)}>Start the shadow run</Btn>
                  </div>
                  <div className="mt-8"><RulePathBranches path={p} /></div>
                </li>
              ))}
            </ul>
          </section>
        )}

        {/* Band 2: Rollout control */}
        <section aria-label="Rollout stage control" className="rounded-card border border-foam bg-white p-4 shadow-1">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <Label>Rollout</Label>
              <Mono className="text-xs text-black">
                {rollout ? `${rollout.rule_id} v${rollout.version}` : data?.rollout.reason ?? NOT_REPORTED}
              </Mono>
            </div>
            <div className="flex items-center gap-3">
              <MonitorsChip monitors={monitors} />
              <HoldButton armed={rollbackArmed} disabled={!rollout} onConfirm={() => void rollback()}>
                Roll back
              </HoldButton>
            </div>
          </div>
          <StageTrack
            stages={stages}
            currentStage={rollout?.stage ?? null}
            onSelectStage={(s) => void setStage(s)}
          />
          {stages.length === 0 && <p className="text-xs italic text-ink-3">{data?.stages.reason ?? NOT_REPORTED}</p>}
          <MonitorList monitors={monitors} reason={data?.monitors.reason} />
          {mainPath && <div className="mt-8"><RulePathBranches path={mainPath} /></div>}
        </section>

        {/* Every other rule on its way out, or live with a version to go back to */}
        <section aria-label="Other rules in rollout" className="rounded-card border border-foam bg-white p-4 shadow-1">
          <h2 className="font-sans text-lg font-medium text-ink">Other rules in rollout{others && ` (${others.length})`}</h2>
          {rollouts.isError && <p role="alert" className="mt-2 text-sm text-bad-ink">These could not be read: {rollouts.error.message}</p>}
          {others?.length === 0 && <p className="mt-2 text-sm text-ink-2">No other rule is in rollout.</p>}
          <ul className="divide-y divide-hair">
            {others?.map((r) => {
              const path = pathOf(r.rule_id, r.version);
              return (
                <li key={r.rule_id} data-rollout={r.rule_id} className="py-4 last:pb-0">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="font-medium text-ink">
                        {r.rule_id} {r.version === null ? '(version not known)' : `v${r.version}`}
                      </p>
                      <p className="text-sm text-ink-2">
                        {r.status === 'shadow' ? 'in shadow, no customer sees it yet' : `live for ${r.stage}% of the cohort`}
                        {r.next_stage === null ? '' : `, next stage ${r.next_stage}%`}
                      </p>
                      {r.armed && <p className="mt-1 text-sm text-bad-ink">Rollback is armed: {r.armed_reason ?? 'the reason was not reported'}</p>}
                      {r.blocked_by && <p className="mt-1 text-sm text-ink">The next stage is refused right now: {r.blocked_by}</p>}
                    </div>
                    {r.rollback_to !== null && (
                      <HoldButton armed={r.armed} onConfirm={() => void rollback(r.rule_id)}>
                        Roll back to v{r.rollback_to}
                      </HoldButton>
                    )}
                  </div>
                  <MonitorList
                    monitors={{ status: r.monitors_overall, summary: '', monitors: r.monitors }}
                    reason={r.unavailable_reason}
                  />
                  {path && <div className="mt-8"><RulePathBranches path={path} /></div>}
                </li>
              );
            })}
          </ul>
        </section>

        {/* Band 3: Issues queue (critical pinned to top) */}
        {!data?.open_issues.value ? (
          <section aria-label="Issues queue" className="rounded-card border border-foam bg-white p-4 shadow-1">
            <Label>Issues Queue</Label>
            <p className="mt-2 text-xs italic text-ink-3">
              {data?.open_issues.reason ?? NOT_REPORTED}
            </p>
          </section>
        ) : (
          <IssueQueue issues={sortedIssues} onAction={actionIssue} />
        )}

        {/* Band 4: Stored bank policies (versioned, content-hashed) */}
        <BankPoliciesPanel />
      </div>
    </Scene>
  );
}
