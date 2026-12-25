import { Link } from 'react-router-dom';
import { useRules, useRuns } from '@/api/queries';
import { fmtDateTime } from '@/lib/format';
import { liveUrl, reviewUrl } from '@/lib/routes';
import { Scene } from '@/shell/Shell';
import { Chip, Failure, Label, Mono, NOT_REPORTED, Skel } from '@/ui/kit';

const TONE = { succeeded: 'ok', failed: 'bad', running: 'live', starting: 'live', queued: 'idle', cancelled: 'idle' } as const;

/** Home for a role that only reads: what was checked, and which rules are in force. */
export default function ViewerHome() {
  const q = useRuns({ page_size: 100 }, true);
  const rules = useRules();
  const runs = q.data?.items ?? [];

  return (
    <Scene>
      <div className="mx-auto max-w-[1160px] space-y-6 px-6 py-6">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h1 className="font-display text-2xl font-medium tracking-[-0.02em] text-ink">Circular checks and rules</h1>
            <p className="mt-1 text-sm text-ink-2">
              You can read every check, its evidence and its audit trail. Your role does not change anything.
            </p>
          </div>
          <Link to="/dashboard" className="text-sm font-medium text-black underline underline-offset-2">
            See the rollout
          </Link>
        </div>

        <section aria-label="Checks" className="space-y-3">
          <Label>Checks{q.data ? ` (${q.data.total})` : ''}</Label>
          {q.isLoading && <Skel className="h-24" />}
          {q.isError && <Failure message={q.error.message} onRetry={() => void q.refetch()} />}
          {q.data && q.data.total > runs.length && (
            <p className="text-xs text-ink-2">Showing the newest {runs.length} of {q.data.total}.</p>
          )}
          {q.data && runs.length === 0 && (
            <div className="rounded-card border border-line bg-white p-4 text-sm text-ink-2">No circular has been checked yet.</div>
          )}
          {runs.map((r) => (
            <div key={r.run_id} className="flex flex-wrap items-center justify-between gap-3 rounded-card border border-line bg-white p-4">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium text-ink">{r.display_name}</span>
                  <Chip s={TONE[r.status]}>{r.status_label}</Chip>
                </div>
                <p className="mt-1 text-xs text-ink-2">
                  Started by {r.created_by} · {fmtDateTime(r.created_at)}
                </p>
              </div>
              <Link
                to={r.status === 'succeeded' ? reviewUrl(r.run_id) : liveUrl(r.run_id)}
                aria-label={`Open ${r.display_name}`}
                className="rounded-chip border border-line bg-mist px-3 py-1.5 text-xs font-medium text-ink hover:border-line-strong"
              >
                Open
              </Link>
            </div>
          ))}
        </section>

        <section aria-label="Rules" className="space-y-3">
          <Label>Rules in the store{rules.data ? ` (${rules.data.items.length})` : ''}</Label>
          {rules.isLoading && <Skel className="h-16" />}
          {rules.isError && <Failure message={rules.error.message} onRetry={() => void rules.refetch()} />}
          {rules.data?.items.length === 0 && (
            <div className="rounded-card border border-line bg-white p-4 text-sm text-ink-2">The rule store holds no rules.</div>
          )}
          {rules.data?.items.map((r) => (
            <div key={r.rule_id} className="rounded-card border border-line bg-white p-4">
              <Mono className="text-sm font-medium text-ink">{r.rule_id}</Mono>
              <p className="mt-1 text-sm text-ink-2">{r.subject ?? NOT_REPORTED}</p>
              <p className="mt-1 text-xs text-ink-2">
                {r.live_version != null
                  ? `v${r.live_version} is live${r.live_share != null ? ` for ${r.live_share}% of customers` : ''}`
                  : 'No version is live'}
                {r.latest_version !== r.live_version && ` · newest is v${r.latest_version} (${r.latest_status})`}
              </p>
            </div>
          ))}
        </section>
      </div>
    </Scene>
  );
}
