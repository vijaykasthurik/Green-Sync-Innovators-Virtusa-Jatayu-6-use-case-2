/**
 * Admin governance & rollout control screen for VINCARA OS.
 *
 * Layout structure and card/panel patterns adapted from
 * "Corbel — Sales Analytics Dashboard" by Code and Chill (21st.dev),
 * rewritten to use framer-motion and VINCARA OS governance APIs.
 */

import { useQueryClient } from '@tanstack/react-query';
import { RefreshCw, ShieldAlert } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { api, isApiError } from '@/api/client';
import { useRollouts, useRulePaths } from '@/api/queries';
import { IssueQueue, sendIssueAction, type IssueAction } from '@/components/IssueQueue';
import { MonitorList, MonitorsChip } from '@/components/MonitorList';
import { plural } from '@/lib/format';
import { Scene } from '@/shell/Shell';
import { RulePathBranches } from '@/ui/branchViews';
import { Btn, Chip, HoldButton, Mono, NOT_REPORTED, StageTrack } from '@/ui/kit';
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
      setMessage({ tone: 'bad', text: data?.rollout.reason ?? NOT_REPORTED });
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
      setMessage({ tone: 'bad', text: data?.rollout.reason ?? NOT_REPORTED });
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
  const ready = paths.data?.items?.filter((p) => p.status === 'draft' && p.current === 'shadow');
  const openIssues = rawIssues?.filter(
    (i) => i.status === 'open' || i.status === 'acknowledged' || i.status === 'held',
  ).length;
  const nothingStartedYet =
    !q.isLoading && !rollout && (!all || all.length === 0) && (!ready || ready.length === 0);

  return (
    <Scene>
      <div className="mx-auto max-w-[1320px] space-y-6">
        <header className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <div className="text-[11px] font-medium uppercase tracking-[0.08em] text-[#6C747C]">Admin</div>
            <div className="mt-1 flex flex-wrap items-center gap-3">
              <h1 className="font-display text-[30px] font-medium leading-tight text-[#1F2E4A]">
                Admin Authorisation
              </h1>
              {rollbackArmed && (
                <Chip s="bad">
                  <span className="inline-flex items-center gap-1">
                    <ShieldAlert className="h-3 w-3" aria-hidden />
                    Rollback Armed
                  </span>
                </Chip>
              )}
            </div>
            <p className="mt-1 text-sm text-[#343A40]">
              Rulebook updates, rollout stages, monitor health, and open issues.
            </p>
          </div>
          <div className="flex items-center gap-3">
            <Link
              to="/admin/policies"
              className="rounded-sm border border-[#889098] bg-white px-3 py-2 text-xs font-medium text-[#1F2E4A] transition-colors hover:border-[#1F2E4A]"
            >
              Manage bank policies
            </Link>
            {data?.rulebook_source.value ? (
              <Btn size="sm" kind="solid" icon={RefreshCw} onClick={() => void fetchRulebook()}>
                Fetch Rulebook
              </Btn>
            ) : (
              <span className="text-xs text-[#6C747C]">{data?.rulebook_source.reason ?? NOT_REPORTED}</span>
            )}
          </div>
        </header>

        {message && (
          <div
            role={message.tone === 'bad' ? 'alert' : 'status'}
            className={
              message.tone === 'bad'
                ? 'rounded-sm border border-[#A32D2D] bg-[#F8EEEE] px-4 py-2.5 text-xs font-medium text-[#A32D2D]'
                : 'rounded-sm border border-[#1B6B45] bg-[#EDF3F0] px-4 py-2.5 text-xs font-medium text-[#1B6B45]'
            }
          >
            {message.text}
          </div>
        )}

        {/* KPI summary strip: distinguishes figure vs nothing yet vs unknown */}
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-[14px] border border-[#889098]/35 bg-white p-5 shadow-[0_1px_3px_rgba(31,46,74,0.04),0_10px_28px_-14px_rgba(31,46,74,0.10)]">
            <span className="text-[11px] font-semibold uppercase tracking-[0.07em] text-[#6C747C]">Rollout state</span>
            <div className="mt-2.5 font-display text-[26px] font-semibold leading-tight tabular-nums text-[#1F2E4A]">
              {rollout ? `Stage ${rollout.stage}%` : nothingStartedYet ? 'No rollout yet' : 'Unknown'}
            </div>
            <p className="mt-1.5 text-xs text-[#6C747C]">
              {rollout ? (
                <>
                  <Mono>{rollout.rule_id}</Mono> v{rollout.version}
                </>
              ) : nothingStartedYet ? (
                <Link to="/new" className="font-medium text-[#1F2E4A] underline underline-offset-2">
                  Start an analysis
                </Link>
              ) : (
                'See rollout section below'
              )}
            </p>
          </div>

          <div className="rounded-[14px] border border-[#889098]/35 bg-white p-5 shadow-[0_1px_3px_rgba(31,46,74,0.04),0_10px_28px_-14px_rgba(31,46,74,0.10)]">
            <span className="text-[11px] font-semibold uppercase tracking-[0.07em] text-[#6C747C]">Rulebook updates</span>
            <div className="mt-2.5 font-display text-[26px] font-semibold leading-tight tabular-nums text-[#1F2E4A]">
              {pendingUpdates ? pendingUpdates.length : 'Unknown'}
            </div>
            <p className="mt-1.5 text-xs text-[#6C747C]">
              {pendingUpdates ? plural(pendingUpdates.length, 'update') + ' pending' : data?.pending_updates.reason ?? NOT_REPORTED}
            </p>
          </div>

          <div className="rounded-[14px] border border-[#889098]/35 bg-white p-5 shadow-[0_1px_3px_rgba(31,46,74,0.04),0_10px_28px_-14px_rgba(31,46,74,0.10)]">
            <span className="text-[11px] font-semibold uppercase tracking-[0.07em] text-[#6C747C]">Open issues</span>
            <div className="mt-2.5 font-display text-[26px] font-semibold leading-tight tabular-nums text-[#1F2E4A]">
              {openIssues !== undefined ? openIssues : 'Unknown'}
            </div>
            <p className="mt-1.5 text-xs text-[#6C747C]">
              {openIssues !== undefined
                ? rollbackArmed
                  ? 'Critical issue requires attention'
                  : 'Measured across active queue'
                : data?.open_issues.reason ?? NOT_REPORTED}
            </p>
          </div>

          <div className="rounded-[14px] border border-[#889098]/35 bg-white p-5 shadow-[0_1px_3px_rgba(31,46,74,0.04),0_10px_28px_-14px_rgba(31,46,74,0.10)]">
            <span className="text-[11px] font-semibold uppercase tracking-[0.07em] text-[#6C747C]">Monitors</span>
            <div className="mt-2.5 font-display text-[26px] font-semibold leading-tight tabular-nums text-[#1F2E4A]">
              {monitors ? monitors.status : 'Unknown'}
            </div>
            <p className="mt-1.5 text-xs text-[#6C747C]">
              {monitors ? `${monitors.monitors.length} monitors reported` : 'No active rollout monitors'}
            </p>
          </div>
        </div>

        {/* Decision reason input attached to the decision sections */}
        <section aria-label="Decision audit reason" className="rounded-[14px] border border-[#889098]/35 bg-white p-4 shadow-[0_1px_3px_rgba(31,46,74,0.04)]">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <label htmlFor="admin-decision-reason" className="text-sm font-medium text-[#1F2E4A]">
              Decision reason for audit log
            </label>
            <input
              id="admin-decision-reason"
              type="text"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              aria-label="Decision reason"
              placeholder="Recorded with rulebook, stage, or rollback decisions"
              className="h-9 w-full max-w-[420px] rounded-sm border border-[#889098] bg-white px-3 text-sm text-[#343A40] placeholder:text-[#6C747C]"
            />
          </div>
        </section>

        {/* Band 1: Pending Rulebook update */}
        <section aria-label="Pending Rulebook updates" className="rounded-[14px] border border-[#889098]/35 bg-white p-6 shadow-[0_1px_3px_rgba(31,46,74,0.04),0_10px_28px_-14px_rgba(31,46,74,0.10)]">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#889098]/40 pb-3">
            <h2 className="font-display text-lg font-medium text-[#1F2E4A]">Pending updates</h2>
            <span className="text-xs text-[#6C747C]">
              {pendingUpdates ? `${pendingUpdates.length} pending` : data?.pending_updates.reason ?? NOT_REPORTED}
            </span>
          </div>

          {!pendingUpdates && (
            <p className="mt-3 text-sm text-[#6C747C]">{data?.pending_updates.reason ?? NOT_REPORTED}</p>
          )}
          {pendingUpdates && pendingUpdates.length === 0 && (
            <p className="mt-3 text-sm text-[#6C747C]">No pending rulebook updates awaiting authorisation.</p>
          )}
          {pendingUpdates?.map((u) => (
            <div key={u.update_id} className="mt-3 flex flex-wrap items-center justify-between gap-4 border-t border-[#889098]/30 pt-3">
              <div className="min-w-0 flex-1 space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <Mono className="text-xs font-semibold text-[#1F2E4A]">{u.update_id}</Mono>
                  <span className="text-xs text-[#343A40]">
                    <Mono>{u.rule_id}</Mono> · rev {u.from_revision ?? '—'} → {u.to_revision}
                  </span>
                  <Chip s="warn">creates draft only</Chip>
                </div>
                <p className="truncate text-xs text-[#6C747C]">{u.diff}</p>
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

        {/* Signed versions waiting for shadow */}
        {ready && ready.length > 0 && (
          <section aria-label="Ready for a shadow run" className="rounded-[14px] border border-[#889098]/35 bg-white p-6 shadow-[0_1px_3px_rgba(31,46,74,0.04),0_10px_28px_-14px_rgba(31,46,74,0.10)]">
            <h2 className="font-display text-lg font-medium text-[#1F2E4A]">Ready for a shadow run ({ready.length})</h2>
            <ul className="divide-y divide-[#889098]/30">
              {ready.map((p) => (
                <li key={`${p.rule_id}:${p.version}`} className="py-4 last:pb-0">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="font-medium text-[#1F2E4A]">
                        <Mono>{p.rule_id}</Mono> v{p.version}
                      </p>
                      <p className="text-sm text-[#343A40]">
                        All three legs have signed. In shadow it decides beside the live rule, and no customer sees it.
                      </p>
                    </div>
                    <Btn kind="primary" busy={busyId === p.rule_id} onClick={() => void startShadow(p.rule_id, p.version)}>
                      Start the shadow run
                    </Btn>
                  </div>
                  <div className="mt-8"><RulePathBranches path={p} /></div>
                </li>
              ))}
            </ul>
          </section>
        )}

        {/* Band 2: Rollout control — the only place that states no rollout is in progress */}
        <section aria-label="Rollout stage control" className="rounded-[14px] border border-[#889098]/35 bg-white p-6 shadow-[0_1px_3px_rgba(31,46,74,0.04),0_10px_28px_-14px_rgba(31,46,74,0.10)]">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3 border-b border-[#889098]/40 pb-3">
            <div>
              <h2 className="font-display text-lg font-medium text-[#1F2E4A]">Rollout</h2>
              <p className="mt-0.5 text-xs text-[#343A40]">
                {rollout ? (
                  <>
                    <Mono>{rollout.rule_id}</Mono> v{rollout.version}
                  </>
                ) : (
                  data?.rollout.reason ?? NOT_REPORTED
                )}
              </p>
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
          {stages.length === 0 && data?.stages.reason && (
            <p className="mt-2 text-xs text-[#6C747C]">{data.stages.reason}</p>
          )}

          {monitors ? (
            <MonitorList monitors={monitors} reason={data?.monitors.reason} />
          ) : (
            data?.monitors.reason &&
            data.monitors.reason !== data?.rollout.reason && (
              <p className="mt-3 text-xs text-[#6C747C]">{data.monitors.reason}</p>
            )
          )}
          {mainPath && <div className="mt-8"><RulePathBranches path={mainPath} /></div>}
        </section>

        {/* Other rules in rollout */}
        <section aria-label="Other rules in rollout" className="rounded-[14px] border border-[#889098]/35 bg-white p-6 shadow-[0_1px_3px_rgba(31,46,74,0.04),0_10px_28px_-14px_rgba(31,46,74,0.10)]">
          <h2 className="font-display text-lg font-medium text-[#1F2E4A]">
            Other rules in rollout{others ? ` (${others.length})` : ''}
          </h2>
          {rollouts.isError && <p role="alert" className="mt-2 text-sm text-[#A32D2D]">These could not be read: {rollouts.error.message}</p>}
          {others?.length === 0 && <p className="mt-2 text-sm text-[#6C747C]">No other rule is in rollout.</p>}
          <ul className="divide-y divide-[#889098]/30">
            {others?.map((r) => {
              const path = pathOf(r.rule_id, r.version);
              return (
                <li key={r.rule_id} data-rollout={r.rule_id} className="py-4 last:pb-0">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="font-medium text-[#1F2E4A]">
                        <Mono>{r.rule_id}</Mono> {r.version === null ? '(version not known)' : `v${r.version}`}
                      </p>
                      <p className="text-sm text-[#343A40]">
                        {r.status === 'shadow' ? 'in shadow, no customer sees it yet' : `live for ${r.stage}% of the cohort`}
                        {r.next_stage === null ? '' : `, next stage ${r.next_stage}%`}
                      </p>
                      {r.armed && <p className="mt-1 text-sm text-[#A32D2D]">Rollback is armed: {r.armed_reason ?? 'the reason was not reported'}</p>}
                      {r.blocked_by && <p className="mt-1 text-sm text-[#343A40]">The next stage is refused right now: {r.blocked_by}</p>}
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

        {/* Band 3: Issues queue */}
        {!data?.open_issues.value ? (
          <section aria-label="Issues queue" className="rounded-[14px] border border-[#889098]/35 bg-white p-6 shadow-[0_1px_3px_rgba(31,46,74,0.04),0_10px_28px_-14px_rgba(31,46,74,0.10)]">
            <h2 className="font-display text-lg font-medium text-[#1F2E4A]">Issues queue</h2>
            <p className="mt-2 text-sm text-[#6C747C]">{data?.open_issues.reason ?? NOT_REPORTED}</p>
          </section>
        ) : (
          <IssueQueue issues={sortedIssues} onAction={actionIssue} />
        )}
      </div>
    </Scene>
  );
}
