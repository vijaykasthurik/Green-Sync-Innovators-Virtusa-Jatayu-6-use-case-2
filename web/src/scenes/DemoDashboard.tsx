import { useQuery, useQueryClient } from '@tanstack/react-query';
import { RefreshCw } from 'lucide-react';
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { api, isApiError } from '@/api/client';
import { Scene } from '@/shell/Shell';
import {
  Btn,
  Chip,
  Label,
  Mono,
  NOT_REPORTED,
  StageTrack,
  ThreeWayCompare,
  type RolloutStageItem,
} from '@/ui/kit';

export interface Section<T> {
  value: T | null;
  reason: string | null;
}

export interface PendingUpdateItem {
  update_id: string;
  entry_id: string;
  rule_id: string;
  from_revision: number | null;
  to_revision: number;
  diff: string;
  detected_at: string;
  decision: 'pending' | 'approved' | 'rejected';
  decision_reason?: string | null;
}

export interface RolloutSummary {
  rule_id: string;
  version: number;
  stage: number;
  users?: { user_id: string; name: string; in_cohort: boolean }[];
  blocked_gates?: Record<string, string>;
}

export interface IssueSummary {
  issue_id: string;
  user_id: string;
  rule_id?: string;
  rule_version?: number;
  stage?: number;
  severity: 'low' | 'medium' | 'high' | 'critical';
  description: string;
  status: string;
  reported_at?: string;
}

export interface MonitorsSummary {
  status: 'green' | 'degraded' | 'red';
  summary?: string;
}

export interface AdminDashboardResponse {
  pending_updates: Section<PendingUpdateItem[]>;
  rollout: Section<RolloutSummary>;
  open_issues: Section<IssueSummary[]>;
  gate2: Section<{ signed_roles: string[]; required_roles: string[] }>;
  monitors: Section<MonitorsSummary>;
}

export function useAdminDashboard() {
  return useQuery({
    queryKey: ['admin-dashboard'],
    queryFn: () => api<AdminDashboardResponse>('/api/admin/dashboard'),
  });
}

export default function DemoDashboard() {
  const qc = useQueryClient();
  const q = useAdminDashboard();
  const [stageOverride, setStageOverride] = useState<number | null>(null);
  const [refusal, setRefusal] = useState<string | null>(null);

  useEffect(() => {
    if (typeof EventSource === 'undefined') return;
    const es = new EventSource('/api/admin/events', { withCredentials: true });
    es.addEventListener('admin', () => {
      void qc.invalidateQueries({ queryKey: ['admin-dashboard'] });
    });
    return () => es.close();
  }, [qc]);

  const data = q.data;
  const rollout = data?.rollout.value ?? null;
  const monitors = data?.monitors.value ?? null;
  const issues = data?.open_issues.value ?? null;
  const pending = data?.pending_updates.value ?? null;
  const hasCritical = Boolean(issues?.some((i) => i.severity === 'critical' && i.status === 'open'));

  const currentStage = rollout?.stage ?? stageOverride ?? null;
  const stages: RolloutStageItem[] = [
    { stage: 5, userCount: 1, blockedBy: rollout?.blocked_gates?.['5'] ?? null },
    { stage: 25, userCount: 2, blockedBy: rollout?.blocked_gates?.['25'] ?? null },
    { stage: 50, userCount: 3, blockedBy: rollout?.blocked_gates?.['50'] ?? null },
    { stage: 100, userCount: 5, blockedBy: rollout?.blocked_gates?.['100'] ?? null },
  ];

  const handleStageSelect = async (next: number) => {
    setRefusal(null);
    if (!rollout) {
      setRefusal(data?.rollout.reason ?? 'not available — rollout service is not connected yet');
      return;
    }
    try {
      await api(`/api/rollout/${encodeURIComponent(rollout.rule_id)}/stage`, {
        method: 'PATCH',
        json: { stage: next, reason: 'dashboard stage update' },
      });
      setStageOverride(next);
      void qc.invalidateQueries({ queryKey: ['admin-dashboard'] });
    } catch (err) {
      setRefusal(isApiError(err) ? err.message : String(err));
    }
  };

  return (
    <Scene>
      <div className="mx-auto max-w-[1280px] space-y-6">
        <header className="flex flex-wrap items-end justify-between gap-4 border-b border-foam pb-4">
          <div>
            <Label>Demo Project · Rollout Dashboard</Label>
            <h1 className="mt-1 font-display text-3xl text-black">
              {rollout ? `${rollout.rule_id} · v${rollout.version}` : 'RULE-MSE-COLLATERAL-01'}
            </h1>
            <p className="mt-1 text-sm text-ink-2">
              {rollout
                ? `Active rollout stage: ${rollout.stage}%`
                : data?.rollout.reason ?? NOT_REPORTED}
            </p>
          </div>
          <div className="flex items-center gap-3">
            {hasCritical && <Chip s="bad">Rollback armed</Chip>}
            <Btn kind="solid" icon={RefreshCw} onClick={() => void q.refetch()}>
              Refresh
            </Btn>
            <Link
              to="/admin"
              className="btn-primary-key inline-flex h-10 items-center rounded-sm px-4 text-sm font-medium"
            >
              Open Admin
            </Link>
          </div>
        </header>

        {refusal && (
          <div role="alert" className="rounded-card border border-action-fg bg-action-bg px-4 py-3 text-sm text-action-fg">
            {refusal}
          </div>
        )}

        {/* Centrepiece: Single connected animated rollout track */}
        <section className="rounded-card border border-foam bg-white p-6 shadow-1">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <div>
              <Label>Rollout Stage Control</Label>
              <p className="mt-1 text-xs text-ink-3">
                Advancing a rollout moves along one connected track (520ms transition). Blocked stages name their gate in the tooltip.
              </p>
            </div>
            <Chip s={monitors?.status === 'green' ? 'ok' : monitors?.status === 'red' ? 'bad' : 'idle'} dashed={!monitors}>
              {monitors ? `Monitors: ${monitors.status}` : `Monitors: ${data?.monitors.reason ? 'not available' : NOT_REPORTED}`}
            </Chip>
          </div>

          <StageTrack stages={stages} currentStage={currentStage} onSelectStage={(s) => void handleStageSelect(s)} />

          {!rollout && data?.rollout.reason && (
            <p className="mt-3 text-xs italic text-ink-3">{data.rollout.reason}</p>
          )}
        </section>

        {/* Three-way comparison — honest missing-input reporting */}
        <section className="space-y-3">
          <Label>Three-Way Comparison (Circular · Policy · Live Rule)</Label>
          <ThreeWayCompare
            circularValue={pending?.[0] ? `Rulebook rev ${pending[0].to_revision}` : null}
            policyValue={null}
            ruleValue={rollout ? `v${rollout.version} (${rollout.stage}%)` : null}
            circularVsPolicyStatus="not_compared_missing_policy"
            policyVsRuleStatus={rollout ? 'not_compared_missing_policy' : 'not_compared_missing_both'}
          />
        </section>

        {/* Summary grid: Pending updates · Gate 2 · Open issues */}
        <section className="grid gap-4 md:grid-cols-3">
          <div className="rounded-card border border-foam bg-white p-5">
            <Label>Pending Rulebook Updates</Label>
            {pending ? (
              <div className="mono mt-2 text-2xl text-black">{pending.length}</div>
            ) : (
              <p className="mt-2 text-xs italic text-ink-3">{data?.pending_updates.reason ?? NOT_REPORTED}</p>
            )}
          </div>

          <div className="rounded-card border border-foam bg-white p-5">
            <Label>Gate 2 Sign-Off</Label>
            {data?.gate2.value ? (
              <div className="mono mt-2 text-sm text-black">
                {data.gate2.value.signed_roles.join(', ') || 'none signed'} / {data.gate2.value.required_roles.join(', ')}
              </div>
            ) : (
              <p className="mt-2 text-xs italic text-ink-3">{data?.gate2.reason ?? NOT_REPORTED}</p>
            )}
          </div>

          <div className="rounded-card border border-foam bg-white p-5">
            <Label>Open Issues</Label>
            {issues ? (
              <div className="mono mt-2 text-2xl text-black">
                {issues.length}
                {hasCritical && <span className="ml-2 text-xs font-medium text-action-fg">critical open</span>}
              </div>
            ) : (
              <p className="mt-2 text-xs italic text-ink-3">{data?.open_issues.reason ?? NOT_REPORTED}</p>
            )}
          </div>
        </section>

        {q.isError && (
          <div role="alert" className="rounded-card border border-action-fg bg-action-bg px-4 py-3 text-sm text-action-fg">
            <Mono>{isApiError(q.error) ? q.error.message : String(q.error)}</Mono>
          </div>
        )}
      </div>
    </Scene>
  );
}
