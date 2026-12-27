/**
 * Role-specific KPI dashboards for VINCARA OS.
 *
 * Layout structure and interactive card/panel patterns adapted from
 * "Corbel — Sales Analytics Dashboard" by Code and Chill (21st.dev),
 * rewritten to use framer-motion and VINCARA OS compliance API data.
 */

import clsx from 'clsx';
import { motion } from 'framer-motion';
import { AlertTriangle, CheckCircle2, Clock, FileCheck2, HelpCircle, ShieldAlert } from 'lucide-react';
import { type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { useAllChanges, useRulePaths, useRules, useRuns, useRollouts } from '@/api/queries';
import type { ChangeRow, Gate2WaitingItem, RulePath, RunSummary } from '@/api/types';
import { roleCan, type Role } from '@/auth/access';
import { useAuth } from '@/auth/AuthContext';
import { MonitorList } from '@/components/MonitorList';
import { fmtDateTime, plural } from '@/lib/format';
import { humanLabel } from '@/lib/labels';
import { EASE } from '@/lib/motion';
import { liveUrl, reviewUrl } from '@/lib/routes';
import { useAdminDashboard } from '@/scenes/DemoDashboard';
import { useGate2Waiting } from '@/scenes/SignGate2Page';
import { Scene } from '@/shell/Shell';
import { Chip, Mono, NOT_REPORTED, StageTrack, ThreeWayCompare } from '@/ui/kit';

// ------------------------------------------------------------------ shared Corbel-derived KPI primitives

type KpiTone = 'navy' | 'ok' | 'warn' | 'bad' | 'unknown';

const TONE_BADGE: Record<KpiTone, string> = {
  navy: 'bg-[#1F2E4A]/[0.07] text-[#1F2E4A]',
  ok: 'bg-[#EDF3F0] text-[#1B6B45]',
  warn: 'bg-[#F6F2EB] text-[#8A5A05]',
  bad: 'bg-[#F8EEEE] text-[#A32D2D]',
  unknown: 'bg-[#EFEFF0] text-[#343A40]',
};

function KpiCard({
  label,
  value,
  detail,
  tone = 'navy',
  icon,
}: {
  label: string;
  value: ReactNode;
  detail?: ReactNode;
  tone?: KpiTone;
  icon?: ReactNode;
}) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.25, ease: EASE }}
      className="rounded-[14px] border border-[#889098]/35 bg-white p-5 shadow-[0_1px_3px_rgba(31,46,74,0.04),0_10px_28px_-14px_rgba(31,46,74,0.10)] transition-all duration-200 hover:border-[#889098]/60 hover:shadow-[0_6px_20px_-8px_rgba(31,46,74,0.12)]"
    >
      <div className="flex items-start justify-between gap-3">
        <span className="text-[11px] font-semibold uppercase tracking-[0.07em] text-[#6C747C]">{label}</span>
        {icon && (
          <span className={clsx('flex h-8 w-8 shrink-0 items-center justify-center rounded-lg', TONE_BADGE[tone])}>
            {icon}
          </span>
        )}
      </div>
      <div className="mt-2.5 font-display text-[28px] font-semibold leading-tight tracking-tight tabular-nums text-[#1F2E4A]">
        {value}
      </div>
      {detail && <p className="mt-1.5 text-xs text-[#6C747C]">{detail}</p>}
    </motion.div>
  );
}

function Panel({
  title,
  note,
  action,
  children,
}: {
  title: string;
  note?: ReactNode;
  action?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="rounded-[14px] border border-[#889098]/35 bg-white p-6 shadow-[0_1px_3px_rgba(31,46,74,0.04),0_10px_28px_-14px_rgba(31,46,74,0.10)]">
      <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-[#889098]/25 pb-3.5">
        <div>
          <h2 className="font-display text-lg font-semibold text-[#1F2E4A]">{title}</h2>
          {note && <p className="mt-0.5 text-xs text-[#6C747C]">{note}</p>}
        </div>
        {action}
      </div>
      <div className="mt-4">{children}</div>
    </section>
  );
}

function DashboardHeader({ role, title, subtitle }: { role: Role; title: string; subtitle: string }) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <div className="text-[11px] font-medium uppercase tracking-[0.08em] text-[#6C747C]">
          Dashboard · {role}
        </div>
        <h1 className="mt-1 font-display text-[30px] font-medium leading-tight text-[#1F2E4A]">{title}</h1>
        <p className="mt-1 text-sm text-[#343A40]">{subtitle}</p>
      </div>
    </header>
  );
}

function Unavailable({ text }: { text: string }) {
  return <p className="text-sm text-[#6C747C]">{text}</p>;
}

// ------------------------------------------------------------------ 1. Analyst Dashboard

function AnalystDashboard() {
  const runs = useRuns({ page_size: 100 }, true);
  const paths = useRulePaths();
  const changes = useAllChanges();

  const myRuns = runs.data?.items.filter((r) => r.created_by_me);
  const runsWithCounts = myRuns?.filter((r) => r.counts != null);
  const obligationsExtracted =
    runsWithCounts && runsWithCounts.length > 0
      ? runsWithCounts.reduce((sum, r) => sum + (r.counts?.requirements ?? 0), 0)
      : null;
  const disputedObligations =
    runsWithCounts && runsWithCounts.length > 0
      ? runsWithCounts.reduce((sum, r) => sum + (r.counts?.needs_review ?? 0), 0)
      : null;

  const myPaths = paths.data?.items.filter((p) => p.created_by_me);
  const waitingForDraft = changes.data?.items.filter(
    (row) => row.change.history.some((h) => h.decision === 'approved') && !row.draft,
  );
  const truncatedRuns = runs.data && runs.data.total > runs.data.items.length;

  return (
    <div>
      <DashboardHeader
        role="analyst"
        title="Analysis & authoring"
        subtitle="Your circular checks, obligations extracted, rule drafts, and accepted changes waiting for a draft."
      />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard
          label="Your runs"
          tone={myRuns && myRuns.length === 0 ? 'unknown' : 'navy'}
          value={
            runs.isLoading
              ? 'Loading…'
              : runs.isError
                ? 'Unavailable'
                : myRuns
                  ? myRuns.length === 0
                    ? 'No analysis yet'
                    : myRuns.length
                  : NOT_REPORTED
          }
          detail={
            myRuns
              ? myRuns.length === 0
                ? (
                    <Link to="/new" className="font-medium text-[#1F2E4A] underline underline-offset-2">
                      Start an analysis
                    </Link>
                  )
                : `${myRuns.filter((r) => r.status === 'succeeded').length} succeeded · ${myRuns.filter((r) => r.status === 'failed').length} failed`
              : runs.isError
                ? 'Could not load runs'
                : undefined
          }
          icon={<FileCheck2 className="h-4 w-4" strokeWidth={1.75} aria-hidden />}
        />
        <KpiCard
          label="Obligations extracted"
          tone={obligationsExtracted === null ? 'unknown' : 'navy'}
          value={
            runs.isLoading
              ? 'Loading…'
              : obligationsExtracted !== null
                ? obligationsExtracted
                : myRuns?.length === 0
                  ? 'Nothing yet'
                  : NOT_REPORTED
          }
          detail={
            myRuns?.length === 0
              ? 'Run an analysis to extract obligations'
              : runsWithCounts && myRuns && runsWithCounts.length < myRuns.length
                ? `Counted across ${runsWithCounts.length} of ${myRuns.length} runs with counts`
                : undefined
          }
        />
        <KpiCard
          label="Disputed obligations"
          tone={disputedObligations === null ? 'unknown' : disputedObligations > 0 ? 'warn' : 'ok'}
          value={
            runs.isLoading
              ? 'Loading…'
              : disputedObligations !== null
                ? disputedObligations
                : myRuns?.length === 0
                  ? 'Nothing yet'
                  : NOT_REPORTED
          }
          detail={myRuns?.length === 0 ? 'No runs to review' : 'Flagged as needs review across your runs'}
        />
        <KpiCard
          label="Your rule drafts"
          tone={myPaths ? (myPaths.length === 0 ? 'unknown' : 'navy') : 'unknown'}
          value={
            paths.isLoading
              ? 'Loading…'
              : paths.isError
                ? 'Unavailable'
                : myPaths
                  ? myPaths.length === 0
                    ? 'Nothing yet'
                    : myPaths.length
                  : NOT_REPORTED
          }
          detail={
            waitingForDraft && waitingForDraft.length > 0
              ? `${plural(waitingForDraft.length, 'accepted change')} waiting for a draft`
              : myPaths?.length === 0
                ? 'No drafts authored yet'
                : undefined
          }
        />
      </div>

      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Panel
          title="Your runs"
          note={truncatedRuns ? `Showing the newest ${runs.data?.items.length} of ${runs.data?.total} total runs.` : undefined}
          action={
            roleCan('analyst', 'start_run') ? (
              <Link to="/new" className="text-xs font-medium text-[#1F2E4A] underline underline-offset-2">
                New analysis
              </Link>
            ) : undefined
          }
        >
          {runs.isLoading && <Unavailable text="Loading runs…" />}
          {runs.isError && <Unavailable text="Runs could not be loaded." />}
          {myRuns && myRuns.length === 0 && <Unavailable text="You have not started any runs yet." />}
          {myRuns && myRuns.length > 0 && (
            <ul className="divide-y divide-[#889098]/40">
              {myRuns.map((r: RunSummary) => (
                <li key={r.run_id} className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0 last:pb-0">
                  <div className="min-w-0 flex-1">
                    <Link
                      to={r.status === 'succeeded' ? reviewUrl(r.run_id) : liveUrl(r.run_id)}
                      className="block truncate text-sm font-medium text-[#1F2E4A] hover:underline"
                    >
                      {r.display_name}
                    </Link>
                    <p className="mt-0.5 text-xs text-[#6C747C]">
                      {r.counts
                        ? `${r.counts.requirements} obligations · ${r.counts.needs_review} disputed · ${r.counts.changes} changes`
                        : 'Counts not reported'}
                    </p>
                  </div>
                  <Chip s={r.status === 'succeeded' ? 'ok' : r.status === 'failed' ? 'bad' : 'idle'}>
                    {r.status_label}
                  </Chip>
                </li>
              ))}
            </ul>
          )}
        </Panel>

        <Panel
          title="Your drafts & waiting items"
          action={
            roleCan('analyst', 'draft_rule') ? (
              <Link to="/drafts" className="text-xs font-medium text-[#1F2E4A] underline underline-offset-2">
                Open Drafts
              </Link>
            ) : undefined
          }
        >
          {paths.isLoading && <Unavailable text="Loading drafts…" />}
          {paths.isError && <Unavailable text="Rule drafts could not be loaded." />}
          {myPaths && myPaths.length === 0 && (!waitingForDraft || waitingForDraft.length === 0) && (
            <Unavailable text="No rule drafts or pending draft actions." />
          )}
          {myPaths && myPaths.length > 0 && (
            <ul className="divide-y divide-[#889098]/40">
              {myPaths.map((p: RulePath) => (
                <li key={`${p.rule_id}:${p.version}`} className="flex items-center justify-between gap-3 py-3 first:pt-0 last:pb-0">
                  <div className="min-w-0">
                    <p className="mono text-sm font-medium text-[#1F2E4A]">
                      {p.rule_id} v{p.version}
                    </p>
                    <p className="mt-0.5 text-xs text-[#6C747C]">{p.current}</p>
                  </div>
                  <Chip s={p.status === 'live' ? 'ok' : p.status === 'rejected' ? 'bad' : 'warn'}>{p.status}</Chip>
                </li>
              ))}
            </ul>
          )}
          {waitingForDraft && waitingForDraft.length > 0 && (
            <div className="mt-4 border-t border-[#889098]/40 pt-3">
              <p className="text-xs font-medium uppercase tracking-wider text-[#6C747C]">
                Accepted changes awaiting draft ({waitingForDraft.length})
              </p>
              <ul className="mt-2 space-y-2">
                {waitingForDraft.map((row: ChangeRow) => (
                  <li key={`${row.run_id}:${row.change.id}`} className="flex items-center justify-between gap-2 text-sm">
                    <span className="truncate text-[#343A40]">{row.change.title}</span>
                    <Link to="/drafts" className="shrink-0 text-xs font-medium text-[#1F2E4A] underline">
                      Draft
                    </Link>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </Panel>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ 2. Approver Dashboard

function ApproverDashboard() {
  const q = useAllChanges();
  const items = q.data?.items;
  const open = items?.filter((r) => r.change.history.length === 0);
  const canDecide = open?.filter((r) => r.change.can_decide);
  const cannotDecide = open?.filter((r) => !r.change.can_decide);
  const decided = items?.filter((r) => r.change.history.length > 0);
  const unreadable = q.data?.unreadable ?? [];

  return (
    <div>
      <DashboardHeader
        role="approver"
        title="Change decisions"
        subtitle="Changes awaiting a decision across all finished runs, maker-checker blocks, and decisions recorded."
      />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard
          label="Awaiting your decision"
          tone={canDecide && canDecide.length > 0 ? 'warn' : 'ok'}
          value={q.isLoading ? 'Loading…' : q.isError ? 'Unavailable' : canDecide ? canDecide.length : NOT_REPORTED}
          detail="Ready for you to approve or reject"
        />
        <KpiCard
          label="Blocked for you"
          tone={cannotDecide && cannotDecide.length > 0 ? 'unknown' : 'navy'}
          value={q.isLoading ? 'Loading…' : q.isError ? 'Unavailable' : cannotDecide ? cannotDecide.length : NOT_REPORTED}
          detail="Open changes you may not decide"
        />
        <KpiCard
          label="Decided"
          tone="ok"
          value={q.isLoading ? 'Loading…' : q.isError ? 'Unavailable' : decided ? decided.length : NOT_REPORTED}
          detail="Changes with recorded decision history"
        />
        <KpiCard
          label="Unreadable runs"
          tone={unreadable.length > 0 ? 'bad' : 'navy'}
          value={q.isLoading ? 'Loading…' : q.isError ? 'Unavailable' : unreadable.length}
          detail={unreadable.length > 0 ? unreadable.map((r) => r.display_name).join(', ') : 'All finished runs readable'}
        />
      </div>

      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Panel title="Awaiting your decision">
          {q.isLoading && <Unavailable text="Loading changes…" />}
          {q.isError && <Unavailable text="Changes could not be loaded." />}
          {canDecide && canDecide.length === 0 && <Unavailable text="No changes are waiting for your decision." />}
          {canDecide && canDecide.length > 0 && (
            <ul className="divide-y divide-[#889098]/40">
              {canDecide.map((row) => (
                <li key={`${row.run_id}:${row.change.id}`} className="flex items-start justify-between gap-3 py-3 first:pt-0 last:pb-0">
                  <div className="min-w-0">
                    <p className="text-sm font-medium text-[#1F2E4A]">{row.change.title}</p>
                    <p className="mt-0.5 text-xs text-[#6C747C]">
                      {humanLabel(row.change.type_label).label} · {row.run_name}
                    </p>
                  </div>
                  <Link
                    to={`${reviewUrl(row.run_id, 'changes')}#${row.change.id}`}
                    className="shrink-0 rounded-sm bg-[#1F2E4A] px-2.5 py-1 text-xs font-medium text-[#F8F9FA]"
                  >
                    Decide
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Panel>

        <Panel title="May not decide & why">
          {q.isLoading && <Unavailable text="Loading changes…" />}
          {q.isError && <Unavailable text="Changes could not be loaded." />}
          {cannotDecide && cannotDecide.length === 0 && <Unavailable text="No open changes are blocked for your account." />}
          {cannotDecide && cannotDecide.length > 0 && (
            <ul className="divide-y divide-[#889098]/40">
              {cannotDecide.map((row) => (
                <li key={`${row.run_id}:${row.change.id}`} className="py-3 first:pt-0 last:pb-0">
                  <p className="text-sm font-medium text-[#1F2E4A]">{row.change.title}</p>
                  <p className="mt-1 text-xs text-[#8A5A05]">
                    {row.change.cannot_decide_reason ?? NOT_REPORTED}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </Panel>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ 3, 4, 5. Compliance / Risk / IT Dashboard

function SignerDashboard({ leg }: { leg: 'compliance' | 'risk' | 'it' }) {
  const q = useGate2Waiting();
  const legTitle = leg === 'it' ? 'IT' : leg === 'risk' ? 'Risk' : 'Compliance';
  const items = q.data?.items;

  const waitingForMe = items
    ?.filter((it) => !it.gate2.signatures?.some((s) => s.leg === leg))
    .slice()
    .sort((a, b) => a.created_at.localeCompare(b.created_at));

  const signedByMe = items?.filter((it) => it.gate2.signatures?.some((s) => s.leg === leg));
  const noBacktest = waitingForMe?.filter((it) => !it.backtest_summary);
  const oldest = waitingForMe?.[0];

  return (
    <div>
      <DashboardHeader
        role={leg}
        title={`${legTitle} Gate 2 sign-off`}
        subtitle={`Versions waiting for your ${legTitle} leg (oldest first), backtest status, and versions you have signed.`}
      />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard
          label="Waiting for your leg"
          tone={waitingForMe && waitingForMe.length > 0 ? 'warn' : 'ok'}
          value={q.isLoading ? 'Loading…' : q.isError ? 'Unavailable' : waitingForMe ? waitingForMe.length : NOT_REPORTED}
          detail="Oldest first"
          icon={<Clock className="h-4 w-4" strokeWidth={1.75} aria-hidden />}
        />
        <KpiCard
          label="Oldest waiting since"
          tone={oldest ? 'warn' : 'unknown'}
          value={
            q.isLoading ? (
              'Loading…'
            ) : oldest ? (
              <span className="text-base">{fmtDateTime(oldest.created_at)}</span>
            ) : waitingForMe?.length === 0 ? (
              <span className="text-base">None waiting</span>
            ) : (
              NOT_REPORTED
            )
          }
          detail={oldest ? `${oldest.rule_id} v${oldest.version}` : undefined}
        />
        <KpiCard
          label="Signed by your leg"
          tone="ok"
          value={q.isLoading ? 'Loading…' : q.isError ? 'Unavailable' : signedByMe ? signedByMe.length : NOT_REPORTED}
          detail="Among open Gate 2 items"
        />
        <KpiCard
          label="Waiting with no backtest"
          tone={noBacktest && noBacktest.length > 0 ? 'bad' : 'ok'}
          value={q.isLoading ? 'Loading…' : q.isError ? 'Unavailable' : noBacktest ? noBacktest.length : NOT_REPORTED}
          detail="Requires attention before signing"
          icon={<AlertTriangle className="h-4 w-4" strokeWidth={1.75} aria-hidden />}
        />
      </div>

      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Panel title={`Waiting for ${legTitle} sign-off`}>
          {q.isLoading && <Unavailable text="Loading Gate 2 queue…" />}
          {q.isError && <Unavailable text="Gate 2 queue could not be loaded." />}
          {waitingForMe && waitingForMe.length === 0 && <Unavailable text="No versions are waiting for your leg." />}
          {waitingForMe && waitingForMe.length > 0 && (
            <ul className="divide-y divide-[#889098]/40">
              {waitingForMe.map((it: Gate2WaitingItem) => (
                <li key={`${it.rule_id}:${it.version}`} className="flex flex-wrap items-start justify-between gap-3 py-3 first:pt-0 last:pb-0">
                  <div className="min-w-0">
                    <p className="mono text-sm font-medium text-[#1F2E4A]">
                      {it.rule_id} v{it.version}
                    </p>
                    <p className="mt-0.5 text-xs text-[#6C747C]">Waiting since {fmtDateTime(it.created_at)}</p>
                    {!it.backtest_summary && (
                      <p className="mt-1 text-xs font-medium text-[#A32D2D]">
                        No backtest{it.backtest_refused ? `: ${it.backtest_refused}` : ''}
                      </p>
                    )}
                  </div>
                  <Link
                    to={`/sign/${encodeURIComponent(it.rule_id)}/${it.version}`}
                    className="shrink-0 rounded-sm bg-[#1F2E4A] px-2.5 py-1 text-xs font-medium text-[#F8F9FA]"
                  >
                    Open for review
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Panel>

        <Panel title={`Signed by ${legTitle}`}>
          {q.isLoading && <Unavailable text="Loading signed items…" />}
          {q.isError && <Unavailable text="Signed items could not be loaded." />}
          {signedByMe && signedByMe.length === 0 && <Unavailable text="You have not signed any open Gate 2 versions." />}
          {signedByMe && signedByMe.length > 0 && (
            <ul className="divide-y divide-[#889098]/40">
              {signedByMe.map((it) => {
                const sig = it.gate2.signatures?.find((s) => s.leg === leg);
                return (
                  <li key={`${it.rule_id}:${it.version}`} className="py-3 first:pt-0 last:pb-0">
                    <div className="flex items-center justify-between gap-2">
                      <span className="mono text-sm font-medium text-[#1F2E4A]">
                        {it.rule_id} v{it.version}
                      </span>
                      <Chip s={sig?.decision === 'approve' ? 'ok' : 'bad'}>{sig?.decision ?? NOT_REPORTED}</Chip>
                    </div>
                    {sig && <p className="mt-1 text-xs text-[#6C747C]">Signed {fmtDateTime(sig.signed_at)}</p>}
                  </li>
                );
              })}
            </ul>
          )}
        </Panel>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ 6. Admin Dashboard

function AdminDashboard() {
  const q = useAdminDashboard();
  const rollouts = useRollouts();
  const d = q.data;

  const updates = d?.pending_updates.value;
  const issues = d?.open_issues.value;
  const criticalIssues = issues?.filter((i) => i.severity === 'critical');
  const rollout = d?.rollout.value;
  const stages = d?.stages.value;
  const monitors = d?.monitors.value;
  const comparison = d?.comparison.value;

  const monitorStates = monitors?.monitors.map((m) => m.status);
  const unknownMonitors = monitorStates?.filter((s) => s === 'unknown').length;
  const nothingInRollout = !q.isLoading && !rollout && (!rollouts.data || rollouts.data.items.length === 0);

  return (
    <div>
      <DashboardHeader
        role="admin"
        title="Rollout, monitors & governance"
        subtitle="Active rollout stages, stage blockers, monitor health, critical issues, and pending rulebook updates."
      />

      {q.isLoading && <Unavailable text="Loading dashboard…" />}
      {q.isError && (
        <div role="alert" className="mb-6 rounded-card border border-[#A32D2D] bg-[#F8EEEE] p-4 text-sm text-[#A32D2D]">
          Dashboard data could not be loaded.
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard
          label="Rules in rollout"
          tone={rollouts.data && rollouts.data.items.length > 0 ? 'navy' : 'unknown'}
          value={
            rollouts.isLoading
              ? 'Loading…'
              : rollouts.isError
                ? 'Unavailable'
                : nothingInRollout
                  ? 'Nothing yet'
                  : rollouts.data
                    ? rollouts.data.items.length
                    : NOT_REPORTED
          }
          detail={
            rollout ? (
              `Active rollout stage: ${rollout.stage}%`
            ) : nothingInRollout ? (
              <Link to="/new" className="font-medium text-[#1F2E4A] underline underline-offset-2">
                Start an analysis
              </Link>
            ) : (
              'See rollout section below'
            )
          }
        />
        <KpiCard
          label="Open critical issues"
          tone={criticalIssues ? (criticalIssues.length > 0 ? 'bad' : 'ok') : 'unknown'}
          value={criticalIssues ? criticalIssues.length : 'Unknown'}
          detail={issues ? `${issues.length} total open issues` : d?.open_issues.reason ?? NOT_REPORTED}
          icon={<ShieldAlert className="h-4 w-4" strokeWidth={1.75} aria-hidden />}
        />
        <KpiCard
          label="Pending rulebook updates"
          tone={updates ? (updates.length > 0 ? 'warn' : 'ok') : 'unknown'}
          value={updates ? updates.length : 'Unknown'}
          detail={updates ? 'Awaiting admin decision' : d?.pending_updates.reason ?? NOT_REPORTED}
        />
        <KpiCard
          label="Monitors"
          tone={unknownMonitors === undefined ? 'unknown' : unknownMonitors > 0 ? 'unknown' : 'ok'}
          value={
            unknownMonitors !== undefined
              ? unknownMonitors > 0
                ? `${unknownMonitors} unknown`
                : 'Healthy'
              : 'Unknown'
          }
          detail={
            monitors
              ? `${monitors.monitors.length} monitors tracked`
              : d?.monitors.reason && d.monitors.reason !== d?.rollout.reason
                ? d.monitors.reason
                : 'No active rollout monitors'
          }
          icon={<HelpCircle className="h-4 w-4" strokeWidth={1.75} aria-hidden />}
        />
      </div>

      <div className="mt-6 space-y-6">
        <Panel
          title="Rollout & stage blockers"
          action={
            roleCan('admin', 'move_rollout') ? (
              <Link to="/admin" className="text-xs font-medium text-[#1F2E4A] underline underline-offset-2">
                Open Admin
              </Link>
            ) : undefined
          }
        >
          {rollout && stages ? (
            <>
              <p className="mb-4 text-sm text-[#343A40]">
                Active rollout stage: {rollout.stage}% · <Mono>{rollout.rule_id}</Mono> v{rollout.version}
              </p>
              <StageTrack
                currentStage={rollout.stage}
                stages={stages.map((s) => ({
                  stage: s.stage,
                  userCount: s.users,
                  blockedBy: rollout.blocked_gates?.[String(s.stage)],
                }))}
              />
            </>
          ) : (
            <Unavailable text={d?.rollout.reason ?? d?.stages.reason ?? NOT_REPORTED} />
          )}

          {rollouts.data && rollouts.data.items.length > 0 && (
            <div className="mt-5 border-t border-[#889098]/40 pt-4">
              <p className="text-xs font-medium uppercase tracking-wider text-[#6C747C]">All rules in rollout</p>
              <ul className="mt-2 divide-y divide-[#889098]/30">
                {rollouts.data.items.map((r) => (
                  <li key={`${r.rule_id}:${r.version}`} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
                    <span className="text-[#1F2E4A]">
                      <Mono>{r.rule_id}</Mono> v{r.version}
                    </span>
                    <span className="text-xs text-[#343A40]">
                      Stage {r.stage}% · {r.status ?? NOT_REPORTED}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </Panel>

        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <Panel title="Monitors">
            {monitors ? (
              <MonitorList monitors={monitors} reason={d?.monitors.reason} />
            ) : (
              <Unavailable
                text={
                  d?.monitors.reason && d.monitors.reason !== d?.rollout.reason
                    ? d.monitors.reason
                    : 'No rollout monitors are active.'
                }
              />
            )}
          </Panel>

          <Panel title="Open issues & rulebook updates">
            <div className="space-y-4">
              <div>
                <p className="text-xs font-medium uppercase tracking-wider text-[#6C747C]">Open issues</p>
                {issues ? (
                  issues.length === 0 ? (
                    <p className="mt-1 text-sm text-[#6C747C]">No open issues.</p>
                  ) : (
                    <ul className="mt-2 space-y-2">
                      {issues.map((i) => (
                        <li key={i.issue_id} className="flex items-center justify-between gap-2 text-sm">
                          <span className="truncate text-[#343A40]">
                            <Mono>{i.issue_id}</Mono> · {i.description}
                          </span>
                          <Chip s={i.severity === 'critical' ? 'bad' : 'warn'}>{i.severity}</Chip>
                        </li>
                      ))}
                    </ul>
                  )
                ) : (
                  <p className="mt-1 text-sm text-[#6C747C]">{d?.open_issues.reason ?? NOT_REPORTED}</p>
                )}
              </div>

              <div className="border-t border-[#889098]/40 pt-3">
                <p className="text-xs font-medium uppercase tracking-wider text-[#6C747C]">Pending rulebook updates</p>
                {updates ? (
                  updates.length === 0 ? (
                    <p className="mt-1 text-sm text-[#6C747C]">No pending rulebook updates.</p>
                  ) : (
                    <ul className="mt-2 space-y-2">
                      {updates.map((u) => (
                        <li key={u.update_id} className="text-sm text-[#343A40]">
                          <Mono>{u.rule_id}</Mono>: {u.diff}
                        </li>
                      ))}
                    </ul>
                  )
                ) : (
                  <p className="mt-1 text-sm text-[#6C747C]">{d?.pending_updates.reason ?? NOT_REPORTED}</p>
                )}
              </div>
            </div>
          </Panel>
        </div>

        <Panel title="Latest three-way comparison">
          {comparison ? (
            <ThreeWayCompare
              circularValue={comparison.circular.value}
              circularSource={comparison.circular.source ?? undefined}
              policyValue={comparison.policy.value}
              policySource={comparison.policy.source ?? undefined}
              ruleValue={comparison.rule.value}
              ruleSource={comparison.rule.source ?? undefined}
              circularVsPolicyStatus={comparison.pairs.circular_policy.status}
              policyVsRuleStatus={comparison.pairs.policy_rule.status}
              policyVsRuleDiffers={(comparison.pairs.policy_rule.differences?.length ?? 0) > 0}
            />
          ) : (
            <Unavailable text={d?.comparison.reason ?? NOT_REPORTED} />
          )}
        </Panel>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ 7. Viewer Dashboard

function ViewerDashboard() {
  const runs = useRuns({ page_size: 100 }, true);
  const rules = useRules();
  const paths = useRulePaths();

  const liveRules = rules.data?.items.filter((r) => r.live_version != null);
  const truncatedRuns = runs.data && runs.data.total > runs.data.items.length;

  return (
    <div>
      <DashboardHeader
        role="viewer"
        title="Read-only compliance overview"
        subtitle="Circular checks, live rules, and rule versions you are permitted to read."
      />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard
          label="Circular checks"
          tone={runs.data && runs.data.total === 0 ? 'unknown' : 'navy'}
          value={
            runs.isLoading
              ? 'Loading…'
              : runs.isError
                ? 'Unavailable'
                : runs.data
                  ? runs.data.total === 0
                    ? 'Nothing yet'
                    : runs.data.total
                  : NOT_REPORTED
          }
          detail={
            runs.data?.total === 0
              ? 'No circular has been analysed yet'
              : truncatedRuns
                ? `Showing ${runs.data?.items.length} of ${runs.data?.total}`
                : undefined
          }
        />
        <KpiCard
          label="Rules in store"
          value={rules.isLoading ? 'Loading…' : rules.isError ? 'Unavailable' : rules.data ? rules.data.items.length : NOT_REPORTED}
          detail={liveRules ? `${liveRules.length} with a live version` : undefined}
        />
        <KpiCard
          label="Rule versions"
          tone={paths.data && paths.data.items.length === 0 ? 'unknown' : 'navy'}
          value={
            paths.isLoading
              ? 'Loading…'
              : paths.isError
                ? 'Unavailable'
                : paths.data
                  ? paths.data.items.length === 0
                    ? 'Nothing yet'
                    : paths.data.items.length
                  : NOT_REPORTED
          }
          detail={paths.data?.items.length === 0 ? 'No new versions authored yet' : 'Across all authoring & rollout stages'}
        />
        <KpiCard
          label="Audit chain"
          tone="unknown"
          value="Per-run"
          detail="Shown on each run's Audit tab"
          icon={<CheckCircle2 className="h-4 w-4" strokeWidth={1.75} aria-hidden />}
        />
      </div>

      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Panel title="Runs" note={truncatedRuns ? `Showing newest ${runs.data?.items.length} of ${runs.data?.total}.` : undefined}>
          {runs.isLoading && <Unavailable text="Loading runs…" />}
          {runs.isError && <Unavailable text="Runs could not be loaded." />}
          {runs.data && runs.data.items.length === 0 && <Unavailable text="No circular checks have been run yet." />}
          {runs.data && runs.data.items.length > 0 && (
            <ul className="divide-y divide-[#889098]/40">
              {runs.data.items.map((r) => (
                <li key={r.run_id} className="flex items-center justify-between gap-3 py-3 first:pt-0 last:pb-0">
                  <div className="min-w-0">
                    <Link
                      to={r.status === 'succeeded' ? reviewUrl(r.run_id) : liveUrl(r.run_id)}
                      className="block truncate text-sm font-medium text-[#1F2E4A] hover:underline"
                    >
                      {r.display_name}
                    </Link>
                    <p className="mt-0.5 text-xs text-[#6C747C]">
                      Started by {r.created_by} · {fmtDateTime(r.created_at)}
                    </p>
                  </div>
                  <Chip s={r.status === 'succeeded' ? 'ok' : r.status === 'failed' ? 'bad' : 'idle'}>{r.status_label}</Chip>
                </li>
              ))}
            </ul>
          )}
        </Panel>

        <Panel title="Rules & versions">
          {rules.isLoading && <Unavailable text="Loading rules…" />}
          {rules.isError && <Unavailable text="Rules could not be loaded." />}
          {rules.data && rules.data.items.length === 0 && <Unavailable text="No rules in the store." />}
          {rules.data && rules.data.items.length > 0 && (
            <ul className="divide-y divide-[#889098]/40">
              {rules.data.items.map((r) => (
                <li key={r.rule_id} className="py-3 first:pt-0 last:pb-0">
                  <p className="mono text-sm font-medium text-[#1F2E4A]">{r.rule_id}</p>
                  <p className="mt-0.5 text-xs text-[#343A40]">{r.subject ?? NOT_REPORTED}</p>
                  <p className="mt-1 text-xs text-[#6C747C]">
                    {r.live_version != null
                      ? `Live v${r.live_version}${r.live_share != null ? ` (${r.live_share}%)` : ''}`
                      : 'No live version'}{' '}
                    · Latest v{r.latest_version} ({r.latest_status})
                  </p>
                </li>
              ))}
            </ul>
          )}
        </Panel>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ Role switch

export default function RoleDashboard() {
  const { user } = useAuth();
  if (!user) return null;

  let content: ReactNode;
  if (user.role === 'analyst') content = <AnalystDashboard />;
  else if (user.role === 'approver') content = <ApproverDashboard />;
  else if (user.role === 'compliance' || user.role === 'risk' || user.role === 'it') {
    content = <SignerDashboard leg={user.role} />;
  } else if (user.role === 'admin') content = <AdminDashboard />;
  else content = <ViewerDashboard />;

  return (
    <Scene>
      <div className="mx-auto max-w-[1320px]">{content}</div>
    </Scene>
  );
}
