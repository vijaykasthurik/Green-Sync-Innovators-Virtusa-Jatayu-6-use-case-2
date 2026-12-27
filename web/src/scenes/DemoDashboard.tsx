import { useQuery, useQueryClient } from '@tanstack/react-query';
import { RefreshCw } from 'lucide-react';
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { api, isApiError } from '@/api/client';
import { whoCan } from '@/auth/access';
import { useAuth } from '@/auth/AuthContext';
import type { IssueStatus } from '@/components/IssueQueue';
import { MonitorList, MonitorsChip, type MonitorsSummary } from '@/components/MonitorList';
import { reviewUrl } from '@/lib/routes';
import { Scene } from '@/shell/Shell';
import {
  Btn,
  Chip,
  Label,
  Mono,
  NOT_REPORTED,
  StageTrack,
  ThreeWayCompare,
  type ComparisonStatus,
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
  can_roll_back?: boolean;
}

export interface IssueSummary {
  issue_id: string;
  user_id: string;
  rule_id: string;
  rule_version: number;
  stage: number;
  severity: 'low' | 'medium' | 'high' | 'critical';
  description: string;
  status: IssueStatus;
  reported_at: string;
}

export interface ComparisonSide {
  value: string | null;
  source: string | null;
  reason: string | null;
}

export interface ComparisonPair {
  status: ComparisonStatus;
  reason: string | null;
  differences: { field: string; left: string | null; right: string | null }[] | null;
}

export interface DashboardComparison {
  run_id: string | null;
  run_name: string | null;
  checked_at: string | null;
  finding_id: string | null;
  rule_id: string | null;
  circular: ComparisonSide;
  policy: ComparisonSide;
  rule: ComparisonSide;
  pairs: Record<'circular_policy' | 'circular_rule' | 'policy_rule', ComparisonPair>;
}

export interface AdminDashboardResponse {
  pending_updates: Section<PendingUpdateItem[]>;
  rulebook_source: Section<{ connected: boolean }>;
  comparison: Section<DashboardComparison>;
  stages: Section<{ stage: number; users: number }[]>;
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

/** The stages and how many customers each reaches, from the API. Empty when it does not say. */
export function stageItems(data: AdminDashboardResponse | undefined): RolloutStageItem[] {
  const blocked = data?.rollout.value?.blocked_gates;
  return (data?.stages.value ?? []).map((s) => ({
    stage: s.stage,
    userCount: s.users,
    blockedBy: blocked?.[String(s.stage)] ?? null,
  }));
}

export function ComparisonSection({ section }: { section: Section<DashboardComparison> | undefined }) {
  const c = section?.value;
  if (!c) return <p className="text-xs italic text-ink-3">{section?.reason ?? NOT_REPORTED}</p>;
  const { circular_policy: cp, policy_rule: pr, circular_rule: cr } = c.pairs;
  return (
    <>
      <ThreeWayCompare
        circularValue={c.circular.value}
        circularSource={c.circular.source}
        circularReason={c.circular.reason}
        policyValue={c.policy.value}
        policySource={c.policy.source}
        policyReason={c.policy.reason}
        ruleValue={c.rule.value}
        ruleSource={c.rule.source}
        ruleReason={c.rule.reason}
        circularVsPolicyStatus={cp.status}
        circularVsPolicyReason={cp.reason}
        circularVsPolicyDiffers={cp.differences ? cp.differences.length > 0 : undefined}
        circularVsPolicyFields={cp.differences?.map((d) => d.field)}
        policyVsRuleStatus={pr.status}
        policyVsRuleReason={pr.reason}
        policyVsRuleDiffers={pr.differences ? pr.differences.length > 0 : undefined}
        policyVsRuleFields={pr.differences?.map((d) => d.field)}
      />
      <p data-pair="circular-rule" className="text-xs text-ink-2">
        <span className="font-medium text-black">Circular ↔ Live rule:</span>{' '}
        {cr.status !== 'compared' || !cr.differences
          ? `not compared: ${cr.reason ?? NOT_REPORTED}`
          : cr.differences.length
            ? `differs in ${cr.differences.map((d) => d.field.replace(/_/g, ' ')).join(', ')}`
            : 'aligned'}
      </p>
      {c.run_id && (
        <p className="text-xs text-ink-3">
          From{' '}
          <Link className="underline" to={reviewUrl(c.run_id, 'comparisons')}>
            {c.run_name ?? c.run_id}
          </Link>
          , finding <Mono>{c.finding_id ?? 'not recorded'}</Mono>. This is one requirement; the check has the rest.
        </p>
      )}
    </>
  );
}

export default function DemoDashboard() {
  const qc = useQueryClient();
  const q = useAdminDashboard();
  const { can } = useAuth();
  const mayMove = can('move_rollout');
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

  const stages = stageItems(data);

  const handleStageSelect = async (next: number) => {
    setRefusal(null);
    if (!rollout) {
      setRefusal(data?.rollout.reason ?? NOT_REPORTED);
      return;
    }
    try {
      await api(`/api/rollout/${encodeURIComponent(rollout.rule_id)}/stage`, {
        method: 'PATCH',
        json: { stage: next, reason: 'dashboard stage update' },
      });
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
              {rollout ? `${rollout.rule_id} · v${rollout.version}` : 'No rule in rollout'}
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
            {mayMove && <Link
              to="/admin"
              className="btn-primary-key inline-flex h-10 items-center rounded-sm px-4 text-sm font-medium"
            >
              Open Admin
            </Link>}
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
              <Label>{mayMove ? 'Rollout Stage Control' : 'Rollout Stage'}</Label>
              <p className="mt-1 text-xs text-ink-3">
                {mayMove
                  ? 'Choose the next stage to widen the rollout. A blocked stage names what blocks it.'
                  : `How far the new version has reached. Stages are moved by ${whoCan('move_rollout')}.`}
              </p>
            </div>
            <MonitorsChip monitors={monitors} />
          </div>

          <StageTrack stages={stages} currentStage={rollout?.stage ?? null} onSelectStage={mayMove ? (s) => void handleStageSelect(s) : undefined} />

          {stages.length === 0 && <p className="text-xs italic text-ink-3">{data?.stages.reason ?? NOT_REPORTED}</p>}
          <MonitorList monitors={monitors} reason={data?.monitors.reason} />

          {!rollout && data?.rollout.reason && (
            <p className="mt-3 text-xs italic text-ink-3">{data.rollout.reason}</p>
          )}
        </section>

        {/* Three-way comparison: every side, status and reason comes from the API */}
        <section className="space-y-3">
          <Label>Three-Way Comparison (Circular · Policy · Live Rule)</Label>
          <ComparisonSection section={data?.comparison} />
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
