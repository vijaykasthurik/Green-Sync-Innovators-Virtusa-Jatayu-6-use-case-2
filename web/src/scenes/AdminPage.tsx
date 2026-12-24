import { useQueryClient } from '@tanstack/react-query';
import { RefreshCw, ShieldAlert } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { api, isApiError } from '@/api/client';
import { Scene } from '@/shell/Shell';
import {
  Btn,
  Chip,
  HoldButton,
  Label,
  Mono,
  NOT_REPORTED,
  StageTrack,
  type RolloutStageItem,
} from '@/ui/kit';
import { useAdminDashboard, type IssueSummary, type PendingUpdateItem } from './DemoDashboard';

export default function AdminPage() {
  const qc = useQueryClient();
  const q = useAdminDashboard();
  const [reason, setReason] = useState('Reviewed against circular evidence');
  const [message, setMessage] = useState<{ tone: 'ok' | 'bad'; text: string } | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  useEffect(() => {
    if (typeof EventSource === 'undefined') return;
    const es = new EventSource('/api/admin/events', { withCredentials: true });
    es.addEventListener('admin', () => {
      void qc.invalidateQueries({ queryKey: ['admin-dashboard'] });
    });
    return () => es.close();
  }, [qc]);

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
      void qc.invalidateQueries({ queryKey: ['admin-dashboard'] });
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
      void qc.invalidateQueries({ queryKey: ['admin-dashboard'] });
    } catch (err) {
      setMessage({ tone: 'bad', text: isApiError(err) ? err.message : String(err) });
    }
  };

  const setStage = async (stage: number) => {
    setMessage(null);
    if (!rollout) {
      setMessage({
        tone: 'bad',
        text: data?.rollout.reason ?? 'not available — rollout backend not connected',
      });
      return;
    }
    try {
      await api(`/api/rollout/${encodeURIComponent(rollout.rule_id)}/stage`, {
        method: 'PATCH',
        json: { stage, reason: reason.trim() || `admin set stage ${stage}` },
      });
      setMessage({ tone: 'ok', text: `Rollout stage updated to ${stage}%.` });
      void qc.invalidateQueries({ queryKey: ['admin-dashboard'] });
    } catch (err) {
      setMessage({ tone: 'bad', text: isApiError(err) ? err.message : String(err) });
    }
  };

  const rollback = async (issueId?: string) => {
    setMessage(null);
    if (!rollout) {
      setMessage({
        tone: 'bad',
        text: data?.rollout.reason ?? 'not available — rollout backend not connected',
      });
      return;
    }
    try {
      await api(`/api/rollout/${encodeURIComponent(rollout.rule_id)}/rollback`, {
        method: 'POST',
        json: { reason: reason.trim() || 'admin rollback', issue_id: issueId },
      });
      setMessage({ tone: 'ok', text: `Rolled back ${rollout.rule_id} to previous version.` });
      void qc.invalidateQueries({ queryKey: ['admin-dashboard'] });
    } catch (err) {
      setMessage({ tone: 'bad', text: isApiError(err) ? err.message : String(err) });
    }
  };

  const actionIssue = async (issueId: string, action: 'acknowledged' | 'held') => {
    setMessage(null);
    try {
      await api(`/api/issues/${encodeURIComponent(issueId)}/action`, {
        method: 'PATCH',
        json: { action, reason: reason.trim() || `admin ${action}` },
      });
      setMessage({ tone: 'ok', text: `Issue ${issueId} marked ${action}.` });
      void qc.invalidateQueries({ queryKey: ['admin-dashboard'] });
    } catch (err) {
      setMessage({ tone: 'bad', text: isApiError(err) ? err.message : String(err) });
    }
  };

  const stages: RolloutStageItem[] = [
    { stage: 5, userCount: 1, blockedBy: rollout?.blocked_gates?.['5'] ?? null },
    { stage: 25, userCount: 2, blockedBy: rollout?.blocked_gates?.['25'] ?? null },
    { stage: 50, userCount: 3, blockedBy: rollout?.blocked_gates?.['50'] ?? null },
    { stage: 100, userCount: 5, blockedBy: rollout?.blocked_gates?.['100'] ?? null },
  ];

  return (
    <Scene>
      <div className="mx-auto max-w-[1280px] space-y-3">
        {/* Compact header so all 3 authorisation bands sit above the fold */}
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-foam pb-3">
          <div className="flex items-center gap-3">
            <h1 className="font-display text-2xl text-black">Admin Authorisation</h1>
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
            <Btn size="sm" kind="solid" icon={RefreshCw} onClick={() => void fetchRulebook()}>
              Fetch Rulebook
            </Btn>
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
          {pendingUpdates && pendingUpdates.slice(0, 2).map((u) => (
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
              <Chip s={monitors?.status === 'green' ? 'ok' : monitors?.status === 'red' ? 'bad' : 'idle'} dashed={!monitors}>
                {monitors ? `Monitors: ${monitors.status}` : 'Monitors: not available'}
              </Chip>
              <HoldButton armed={rollbackArmed} onConfirm={() => void rollback()}>
                Roll back
              </HoldButton>
            </div>
          </div>
          <StageTrack
            stages={stages}
            currentStage={rollout?.stage ?? null}
            onSelectStage={(s) => void setStage(s)}
          />
        </section>

        {/* Band 3: Issues queue (critical pinned to top) */}
        <section aria-label="Issues queue" className="rounded-card border border-foam bg-white p-4 shadow-1">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Label>Issues Queue</Label>
            <span className="mono text-xs text-ink-3">
              {sortedIssues.length} open{rollbackArmed ? ' · critical armed' : ''}
            </span>
          </div>

          {!data?.open_issues.value && (
            <p className="mt-2 text-xs italic text-ink-3">
              {data?.open_issues.reason ?? NOT_REPORTED}
            </p>
          )}
          {data?.open_issues.value && sortedIssues.length === 0 && (
            <p className="mt-2 text-xs text-ink-2">No open borrower issues reported.</p>
          )}
          {sortedIssues.map((iss) => (
            <div
              key={iss.issue_id}
              className="mt-2.5 flex flex-wrap items-center justify-between gap-3 border-t border-foam/60 pt-2.5"
            >
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <Mono className="text-xs font-semibold text-black">{iss.issue_id}</Mono>
                  <Mono className="text-xs text-ink-2">{iss.user_id}</Mono>
                  <Chip s={iss.severity === 'critical' ? 'bad' : 'warn'}>{iss.severity}</Chip>
                </div>
                <p className="mt-1 text-xs text-black">{iss.description}</p>
              </div>
              <div className="flex shrink-0 items-center gap-2">
                <Btn size="sm" kind="solid" onClick={() => void actionIssue(iss.issue_id, 'acknowledged')}>
                  Acknowledge
                </Btn>
                <Btn size="sm" kind="solid" onClick={() => void actionIssue(iss.issue_id, 'held')}>
                  Hold
                </Btn>
                <HoldButton armed={iss.severity === 'critical'} onConfirm={() => void rollback(iss.issue_id)}>
                  Roll back
                </HoldButton>
              </div>
            </div>
          ))}
        </section>
      </div>
    </Scene>
  );
}
