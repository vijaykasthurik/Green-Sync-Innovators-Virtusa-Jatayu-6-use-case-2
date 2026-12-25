import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { api } from '@/api/client';
import { useAuth } from '@/auth/AuthContext';
import { Scene } from '@/shell/Shell';
import { Chip, Label, Mono } from '@/ui/kit';

interface RunRow {
  run_id: string;
  display_name: string;
  status: string;
  created_by?: string;
  created_by_name?: string;
  created_at?: string;
  counts?: { disputed?: number; changes?: number };
}

export default function ApproverHome() {
  const { user } = useAuth();
  const q = useQuery<{ runs: RunRow[] }>({
    queryKey: ['approver-runs'],
    queryFn: () => api<{ runs: RunRow[] }>('/api/runs'),
  });
  const runs = (q.data?.runs ?? []).filter((r) => r.status === 'succeeded');
  const otherRuns = runs.filter((r) => r.created_by !== user?.id);
  const ownRuns = runs.filter((r) => r.created_by === user?.id);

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

        <section className="space-y-3">
          <Label>Ready for your decision ({otherRuns.length})</Label>
          {otherRuns.length === 0 && (
            <div className="rounded-card border border-line bg-white p-4 text-sm text-ink-3">
              No completed runs from other users are waiting right now.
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
                  {r.run_id} · started by {r.created_by_name ?? r.created_by ?? 'unknown'}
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
        </section>

        <section className="space-y-3">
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
        </section>
      </div>
    </Scene>
  );
}
