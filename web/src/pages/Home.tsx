import { motion } from 'framer-motion';
import { ArrowRight, FilePlus2, Gavel, Loader2 } from 'lucide-react';
import { Link, useNavigate } from 'react-router-dom';
import { useRuns } from '@/api/queries';
import type { RunSummary } from '@/api/types';
import { useAuth } from '@/auth/AuthContext';
import { DropZone } from '@/components/run/DropZone';
import { Button, Card, EmptyState, ErrorCard, Pill, Skeleton } from '@/components/ui';
import { fmtDate, greeting } from '@/lib/format';
import { STAGES } from '@/lib/runState';
import { STAGE_LABEL } from '@/lib/vocab';
import { runHref } from './Runs';

function InProgress({ r }: { r: RunSummary }) {
  const idx = r.stage_timings.reduce((a, t, i) => (t.status !== 'waiting' ? i : a), -1);
  const active = r.stage_timings.find((t) => t.status === 'active');
  return (
    <Link to={`/runs/${r.run_id}/live`} className="card block p-4 transition-colors hover:border-accent/40">
      <div className="flex items-center gap-2">
        <Loader2 className="h-4 w-4 animate-spin text-accent" aria-hidden />
        <span className="truncate font-medium text-ink-900">{r.display_name}</span>
      </div>
      <div className="mt-3 flex gap-1" aria-hidden>
        {STAGES.map((k, i) => (
          <span key={k} className={`h-1.5 flex-1 rounded-full ${i < idx ? 'bg-accent' : i === idx ? 'bg-accent/50' : 'bg-line'}`} />
        ))}
      </div>
      <div className="mt-2 text-sm text-ink-500">
        {r.status === 'queued'
          ? `Waiting to start${r.queue_position ? ` · position ${r.queue_position}` : ''}`
          : active
            ? `Stage ${idx + 1} of 7 · ${STAGE_LABEL[active.stage as keyof typeof STAGE_LABEL] ?? active.label}`
            : 'Starting'}
      </div>
    </Link>
  );
}

function Recent({ r }: { r: RunSummary }) {
  return (
    <Link to={runHref(r)} className="card block p-4 transition-colors hover:border-accent/40">
      <div className="truncate font-medium text-ink-900" title={r.display_name}>{r.display_name}</div>
      <div className="mt-0.5 text-sm text-ink-500">{fmtDate(r.created_at)}{r.counts ? ` · ${r.counts.requirements} requirements` : ''}</div>
      <div className="mt-3 flex flex-wrap gap-2">
        {r.status === 'succeeded' && r.counts ? (
          <>
            {r.counts.needs_review > 0 ? <Pill tone="review">{r.counts.needs_review} need review</Pill> : <Pill tone="success">Nothing to review</Pill>}
            {r.counts.mismatches > 0 && <Pill tone="danger">{r.counts.mismatches} mismatches</Pill>}
            {r.counts.changes_pending > 0 && <Pill tone="accent" icon={null}>{r.counts.changes_pending} changes to decide</Pill>}
          </>
        ) : (
          <Pill tone={r.status === 'failed' ? 'danger' : 'neutral'}>{r.status_label}</Pill>
        )}
      </div>
    </Link>
  );
}

export function Home() {
  const { user, can } = useAuth();
  const nav = useNavigate();
  const runs = useRuns({ page_size: 50 }, true);
  const items = runs.data?.items ?? [];
  const active = items.filter((r) => ['queued', 'starting', 'running'].includes(r.status));
  const recent = items.filter((r) => !['queued', 'starting', 'running'].includes(r.status)).slice(0, 5);
  const awaiting = can('approver')
    ? items.filter((r) => r.status === 'succeeded' && r.counts && r.counts.changes_pending > 0 && !r.created_by_me)
    : [];
  const awaitingCount = awaiting.reduce((a, r) => a + (r.counts?.changes_pending ?? 0), 0);

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">{greeting()}, {user?.name.split(' ')[0]}</h1>
        <p className="mt-1 text-ink-500">Check a new circular against your bank’s policy and system rules. AI reads, code checks, people approve.</p>
      </div>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_320px]">
        <Card className="p-6">
          <div className="mb-4 flex items-center justify-between gap-3">
            <h2 className="text-lg font-semibold">Check a new circular</h2>
            <Button variant="ghost" icon={FilePlus2} onClick={() => nav('/new')}>Open New check</Button>
          </div>
          <DropZone compact onFile={(file) => nav('/new', { state: { file } })} />
          <p className="mt-3 text-sm text-ink-500">You will see the file details and what it is compared against before the check starts.</p>
        </Card>
        {can('approver') && (
          <Card className="flex flex-col justify-between p-6">
            <div>
              <div className="flex items-center gap-2 text-ink-500"><Gavel className="h-4 w-4" aria-hidden /> Waiting for your approval</div>
              <div className="num mt-2 text-2xl font-semibold text-ink-900">{runs.isLoading ? '—' : awaitingCount}</div>
              <p className="text-sm text-ink-500">suggested change{awaitingCount === 1 ? '' : 's'} in {awaiting.length} check{awaiting.length === 1 ? '' : 's'}</p>
            </div>
            {awaiting[0] && (
              <Link to={`/runs/${awaiting[0].run_id}/changes`} className="mt-4 inline-flex items-center gap-1 font-medium text-accent hover:underline">
                Review now <ArrowRight className="h-4 w-4" aria-hidden />
              </Link>
            )}
          </Card>
        )}
      </div>

      {runs.isError && <ErrorCard message={runs.error.message} onRetry={() => void runs.refetch()} />}

      {active.length > 0 && (
        <section>
          <h2 className="mb-3 text-lg font-semibold">In progress</h2>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {active.map((r) => (
              <motion.div key={r.run_id} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }}>
                <InProgress r={r} />
              </motion.div>
            ))}
          </div>
        </section>
      )}

      <section>
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-lg font-semibold">Recent results</h2>
          <Link to="/runs" className="text-sm font-medium text-accent hover:underline">All runs</Link>
        </div>
        {runs.isLoading ? (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-28" />)}</div>
        ) : recent.length === 0 ? (
          <EmptyState title="No results yet — your first check will appear here." action={<Button variant="primary" onClick={() => nav('/new')}>Check a circular</Button>} />
        ) : (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {recent.map((r) => (
              <Recent key={r.run_id} r={r} />
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
