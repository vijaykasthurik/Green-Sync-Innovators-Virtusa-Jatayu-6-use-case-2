import { Link } from 'react-router-dom';
import { useRuns } from '@/api/queries';
import { Scene } from '@/shell/Shell';
import { Chip, Failure, Label, Mono, Skel } from '@/ui/kit';

export default function ApproverHome() {
  const q = useRuns({ status: 'succeeded', page_size: 100 });
  const runs = q.data?.items ?? [];
  // Whose run it is, and what is still undecided, are the API's answers.
  const otherRuns = runs.filter((r) => !r.created_by_me && (r.counts?.changes_pending ?? 1) > 0);
  const ownRuns = runs.filter((r) => r.created_by_me);
  const hidden = q.data ? q.data.total - runs.length : 0;

  return (
    <Scene>
      <div className="mx-auto max-w-[1160px] space-y-6 px-6 py-6">
        <div>
          <h1 className="font-display text-2xl font-medium tracking-[-0.02em] text-ink">
            Changes waiting for review
          </h1>
          <p className="mt-1 text-sm text-ink-2">
            Open a run to accept or reject its suggested changes. Maker-checker prevents approving your own runs.
          </p>
        </div>

        {q.isLoading && <Skel className="h-24" />}
        {q.isError && <Failure message={q.error.message} onRetry={() => void q.refetch()} />}
        {hidden > 0 && (
          <p className="text-xs text-ink-2">
            Showing the newest {runs.length} of {q.data?.total} completed runs. Older ones are not listed here.
          </p>
        )}

        {q.data && <section className="space-y-3">
          <Label>Ready for your decision ({otherRuns.length})</Label>
          {otherRuns.length === 0 && (
            <div className="rounded-card border border-line bg-white p-4 text-sm text-ink-3">
              No completed run from another user has an undecided change.
            </div>
          )}
          {otherRuns.map((r) => (
            <div
              key={r.run_id}
              className="flex flex-wrap items-center justify-between gap-3 rounded-card border border-line bg-white p-4"
            >
              <div>
                <div className="font-medium text-ink">{r.display_name}</div>
                <Mono className="text-xs text-ink-3">
                  {r.run_id} · started by {r.created_by} ·{' '}
                  {r.counts ? `${r.counts.changes_pending} undecided` : 'number of changes not reported'}
                </Mono>
              </div>
              <Link
                to={`/runs/${encodeURIComponent(r.run_id)}?tab=changes`}
                className="rounded-chip border border-line bg-mist px-3 py-1.5 text-xs font-medium text-ink hover:border-line-strong"
              >
                Review changes
              </Link>
            </div>
          ))}
        </section>}

        {q.data && <section className="space-y-3">
          <div className="flex items-center gap-2">
            <Label>Your own runs ({ownRuns.length})</Label>
            <Chip s="idle">another approver must decide</Chip>
          </div>
          {ownRuns.length === 0 && (
            <div className="rounded-card border border-line bg-white p-4 text-sm text-ink-3">
              None of your own completed runs are listed here.
            </div>
          )}
          {ownRuns.map((r) => (
            <div
              key={r.run_id}
              className="flex flex-wrap items-center justify-between gap-3 rounded-card border border-line bg-mist/40 p-4"
            >
              <div>
                <div className="font-medium text-ink-2">{r.display_name}</div>
                <Mono className="text-xs text-ink-3">{r.run_id} · another approver must decide</Mono>
              </div>
              <Link
                to={`/runs/${encodeURIComponent(r.run_id)}?tab=changes`}
                className="rounded-chip border border-line bg-white px-3 py-1.5 text-xs text-ink-2 hover:text-ink"
              >
                View read-only
              </Link>
            </div>
          ))}
        </section>}
      </div>
    </Scene>
  );
}
