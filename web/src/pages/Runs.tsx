import clsx from 'clsx';
import { History } from 'lucide-react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { useRuns } from '@/api/queries';
import type { RunSummary } from '@/api/types';
import { Button, EmptyState, ErrorCard, PageHeader, Pill, Skeleton } from '@/components/ui';
import { fmtDateTime, fmtDuration } from '@/lib/format';
import { RUN_STATUS_TONE } from '@/lib/vocab';

const STATUS = [
  { key: '', label: 'All' },
  { key: 'running', label: 'Checking' },
  { key: 'queued', label: 'Waiting' },
  { key: 'succeeded', label: 'Done' },
  { key: 'failed', label: 'Stopped' },
  { key: 'cancelled', label: 'Cancelled' },
];

export function runHref(r: RunSummary): string {
  return ['queued', 'starting', 'running'].includes(r.status) ? `/runs/${r.run_id}/live` : `/runs/${r.run_id}`;
}

export default function Runs() {
  const [sp, setSp] = useSearchParams();
  const nav = useNavigate();
  const status = sp.get('status') ?? '';
  const q = sp.get('q') ?? '';
  const needs = sp.get('needs_review') === '1';
  const page = Number(sp.get('page') ?? '1') || 1;
  const runs = useRuns({ status, q, needs_review: needs, page, page_size: 20 }, true);
  const set = (k: string, v: string) => {
    const n = new URLSearchParams(sp);
    if (v) n.set(k, v);
    else n.delete(k);
    if (k !== 'page') n.delete('page');
    setSp(n, { replace: true });
  };
  const total = runs.data?.total ?? 0;
  return (
    <div>
      <PageHeader title="Runs" subtitle="Every check, newest first." />
      <div className="mb-4 flex flex-wrap items-center gap-2">
        {STATUS.map((s) => (
          <button key={s.key} type="button" aria-pressed={status === s.key} onClick={() => set('status', s.key)} className={clsx('rounded-full border px-3 py-1 text-sm', status === s.key ? 'border-accent bg-accent-soft font-medium text-accent' : 'border-line text-ink-700 hover:bg-subtle')}>
            {s.label}
          </button>
        ))}
        <label className="ml-2 inline-flex items-center gap-2 text-sm text-ink-700">
          <input type="checkbox" checked={needs} onChange={(e) => set('needs_review', e.target.checked ? '1' : '')} className="h-4 w-4 accent-accent" />
          Needs review only
        </label>
        <div className="ml-auto">
          <label htmlFor="runs-q" className="sr-only">Search runs</label>
          <input id="runs-q" defaultValue={q} onKeyDown={(e) => e.key === 'Enter' && set('q', (e.target as HTMLInputElement).value.trim())} placeholder="Search name or Check ID" className="h-9 w-64 rounded-lg border border-line px-3 text-sm" />
        </div>
      </div>
      {runs.isError && <ErrorCard message={runs.error.message} onRetry={() => void runs.refetch()} />}
      <div className="card overflow-x-auto">
        <table className="w-full min-w-[760px] text-left">
          <thead className="bg-subtle text-sm text-ink-500">
            <tr>
              <th className="px-4 py-2.5 font-medium">Circular</th>
              <th className="px-4 py-2.5 font-medium">Started</th>
              <th className="px-4 py-2.5 font-medium">Status</th>
              <th className="px-4 py-2.5 font-medium">Requirements</th>
              <th className="px-4 py-2.5 font-medium">Needs review</th>
              <th className="px-4 py-2.5 font-medium">Duration</th>
            </tr>
          </thead>
          <tbody>
            {runs.isLoading &&
              [0, 1, 2, 3].map((i) => (
                <tr key={i}>
                  <td colSpan={6} className="px-4 py-3"><Skeleton className="h-6 w-full" /></td>
                </tr>
              ))}
            {runs.data?.items.map((r) => (
              <tr key={r.run_id} tabIndex={0} onClick={() => nav(runHref(r))} onKeyDown={(e) => e.key === 'Enter' && nav(runHref(r))} className="cursor-pointer border-t border-line hover:bg-accent-soft focus-visible:bg-accent-soft">
                <td className="max-w-[320px] px-4 py-3">
                  <div className="truncate font-medium text-ink-900" title={r.display_name}>{r.display_name}</div>
                  <div className="truncate font-mono text-sm text-ink-500">{r.check_id}</div>
                </td>
                <td className="px-4 py-3 text-sm text-ink-700">{fmtDateTime(r.created_at)}<div className="text-ink-500">{r.created_by}</div></td>
                <td className="px-4 py-3"><Pill tone={RUN_STATUS_TONE[r.status] ?? 'neutral'}>{r.status_label}</Pill></td>
                <td className="num px-4 py-3 text-ink-700">{r.counts?.requirements ?? '—'}</td>
                <td className="num px-4 py-3">{r.counts ? (r.counts.needs_review ? <span className="font-medium text-review">{r.counts.needs_review}</span> : '0') : '—'}</td>
                <td className="num px-4 py-3 text-sm text-ink-700">{fmtDuration(r.duration_s)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {runs.data && runs.data.items.length === 0 && (
          <div className="p-6">
            <EmptyState icon={History} title={q || status || needs ? 'No checks match these filters.' : 'No checks yet.'} action={<Button onClick={() => nav('/new')} variant="primary">Check a circular</Button>} />
          </div>
        )}
      </div>
      {total > 20 && (
        <div className="mt-4 flex items-center justify-end gap-2 text-sm">
          <Button size="sm" disabled={page <= 1} onClick={() => set('page', String(page - 1))}>Previous</Button>
          <span className="num text-ink-500">Page {page} of {Math.ceil(total / 20)}</span>
          <Button size="sm" disabled={page * 20 >= total} onClick={() => set('page', String(page + 1))}>Next</Button>
        </div>
      )}
    </div>
  );
}
