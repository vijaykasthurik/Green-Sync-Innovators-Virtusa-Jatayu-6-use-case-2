import { AlertTriangle, ArrowRight, CheckCircle2, FileStack, Info, ListChecks, ShieldCheck, XCircle } from 'lucide-react';
import { useState } from 'react';
import { Link, Navigate, useParams, useSearchParams } from 'react-router-dom';
import { useChanges, useComparisons, useRequirements, useRun } from '@/api/queries';
import { RequirementDrawer } from '@/components/results/RequirementDrawer';
import { RequirementsTable } from '@/components/results/RequirementsTable';
import { ComparisonPill } from '@/components/results/statusPills';
import { Button, Card, CopyButton, ErrorCard, LoadingBlock, Pill, Skeleton, StatTile } from '@/components/ui';
import { fmtDateTime, fmtDuration } from '@/lib/format';
import { RUN_STATUS_TONE } from '@/lib/vocab';

export default function Results() {
  const { id = '' } = useParams();
  const [sp, setSp] = useSearchParams();
  const run = useRun(id);
  const status = run.data?.status;
  const reqs = useRequirements(id, status);
  const comps = useComparisons(id, status);
  const changes = useChanges(id, status);
  const [open, setOpen] = useState<string | null>(sp.get('r'));

  if (run.isLoading) return <LoadingBlock label="Loading results" />;
  if (run.isError) return <ErrorCard message={run.error.message} onRetry={() => void run.refetch()} />;
  const r = run.data;
  if (!r) return null;
  if (r.status === 'queued' || r.status === 'starting' || r.status === 'running') return <Navigate to={`/runs/${id}/live`} replace />;

  const openReq = (rid: string | null) => {
    setOpen(rid);
    const next = new URLSearchParams(sp);
    if (rid) next.set('r', rid);
    else next.delete('r');
    setSp(next, { replace: true });
  };
  const c = r.counts;
  const pending = changes.data?.items.filter((x) => x.state === 'pending').length ?? 0;

  return (
    <div>
      <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className="truncate text-xl font-semibold" title={r.display_name}>{r.display_name}</h1>
          <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-ink-500">
            <span>{fmtDateTime(r.created_at)}</span>
            <span aria-hidden>·</span>
            <span className="flex items-center gap-1">
              Check ID <span className="font-mono text-ink-700">{r.check_id}</span>
              <CopyButton value={r.check_id} label="Copy Check ID" />
            </span>
            <span aria-hidden>·</span>
            <span>Took {fmtDuration(r.duration_s)}</span>
            <Pill tone={RUN_STATUS_TONE[r.status] ?? 'neutral'}>{r.status_label}</Pill>
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link to={`/runs/${id}/live`}><Button variant="ghost">How it ran</Button></Link>
          <Link to={`/runs/${id}/audit`}><Button variant="ghost" icon={ShieldCheck}>Audit record</Button></Link>
          {r.status === 'succeeded' && (
            <Link to={`/runs/${id}/changes`}>
              <Button variant="primary" icon={ArrowRight}>Suggested changes{pending ? ` (${pending} to decide)` : ''}</Button>
            </Link>
          )}
        </div>
      </div>

      {r.status !== 'succeeded' && (
        <div className="mb-6">
          <ErrorCard message={r.error?.message ?? 'This check stopped before results were produced.'} technical={r.error?.technical ?? null} />
        </div>
      )}

      {r.health_flags.length > 0 && (
        <Card className="mb-6 p-4">
          <h2 className="mb-2 flex items-center gap-2 text-base font-semibold"><Info className="h-4 w-4 text-accent" aria-hidden /> Things to know about this check</h2>
          <ul className="space-y-1 text-sm text-ink-700">
            {r.health_flags.map((f) => (
              <li key={f.code} className="flex gap-2"><span aria-hidden className="text-ink-500">•</span>{f.message}</li>
            ))}
          </ul>
        </Card>
      )}

      {r.status === 'succeeded' && (
        <>
          <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
            <StatTile label="Requirements" value={c?.requirements ?? null} icon={ListChecks} />
            <StatTile label="Confirmed" value={c?.confirmed ?? null} icon={CheckCircle2} tone="success" />
            <StatTile label="Needs your review" value={c?.needs_review ?? null} icon={AlertTriangle} tone="review" />
            <StatTile label="Set aside" value={c?.set_aside ?? null} icon={XCircle} tone="danger" />
          </div>

          <Card className="mb-6 p-5">
            <h2 className="text-lg font-semibold">What this means for your bank</h2>
            <div className="mt-3 divide-y divide-line">
              {comps.isLoading && [0, 1, 2].map((i) => <Skeleton key={i} className="my-3 h-10 w-full" />)}
              {comps.isError && <ErrorCard message={comps.error.message} onRetry={() => void comps.refetch()} />}
              {comps.data?.items.map((cmp) => (
                <div key={cmp.key} className="flex flex-wrap items-center justify-between gap-3 py-3">
                  <div className="min-w-0">
                    <div className="font-medium text-ink-900">{cmp.label}</div>
                    <div className="text-sm text-ink-500">{cmp.state_label}</div>
                  </div>
                  <ComparisonPill c={cmp} />
                </div>
              ))}
            </div>
            {c && c.flagged_clauses > 0 && (
              <p className="mt-3 flex items-center gap-2 text-sm text-review">
                <FileStack className="h-4 w-4" aria-hidden /> The gap finder flagged {c.flagged_clauses} clause(s) that may contain a requirement nobody listed — see below.
              </p>
            )}
          </Card>

          <h2 className="mb-3 text-lg font-semibold">Requirements</h2>
          {reqs.isLoading && <LoadingBlock label="Loading requirements" />}
          {reqs.isError && <ErrorCard message={reqs.error.message} onRetry={() => void reqs.refetch()} />}
          {reqs.data && <RequirementsTable rows={reqs.data.items} onOpen={openReq} />}

          {reqs.data && reqs.data.flagged_clauses.length > 0 && (
            <Card className="mt-6 p-5">
              <h2 className="text-lg font-semibold">Clauses flagged by the gap finder</h2>
              <p className="mt-1 text-sm text-ink-500">These clauses use requirement language but neither reader listed a requirement. Please read them.</p>
              <ul className="mt-3 space-y-2">
                {reqs.data.flagged_clauses.map((f, i) => (
                  <li key={i} className="rounded-lg border border-review/25 bg-review-bg p-3 text-sm">
                    <div className="mb-1 font-medium text-ink-900">{String(f.clause ?? 'Clause')}{f.page ? ` · page ${String(f.page)}` : ''}</div>
                    <div className="text-ink-700">“{String(f.quote ?? '')}”</div>
                  </li>
                ))}
              </ul>
            </Card>
          )}
        </>
      )}
      <RequirementDrawer runId={id} rid={open} onClose={() => openReq(null)} />
    </div>
  );
}
