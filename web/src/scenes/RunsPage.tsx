import { ArrowUpRight, Radio, ScanLine } from 'lucide-react';
import { Link } from 'react-router-dom';
import { useRuns } from '@/api/queries';
import { fmtDateTime, fmtDuration } from '@/lib/format';
import { humanLabel } from '@/lib/labels';
import { inspectorUrl, liveUrl, newAnalysisUrl, reviewUrl } from '@/lib/routes';
import { Scene } from '@/shell/Shell';
import { Page } from '@/ui/home';
import { Btn, Chip, Failure, Loading, Mono, useWait } from '@/ui/kit';
import { useAuth } from '@/auth/AuthContext';

const RUN_TONE: Record<string, 'ok' | 'bad' | 'warn' | 'idle'> = {
  succeeded: 'ok',
  failed: 'bad',
  running: 'warn',
  starting: 'warn',
  queued: 'idle',
  cancelled: 'idle',
};

export default function RunsPage() {
  const { can } = useAuth();
  const runs = useRuns({ page_size: 100 }, true);
  const wait = useWait(runs.isLoading);
  const items = runs.data?.items ?? [];

  return (
    <Scene>
      <Page
        title="Analysis runs"
        lead="Every regulatory circular check started in this workspace, with its outcome and evidence links."
        action={
          can('start_run') ? (
            <Link
              to={newAnalysisUrl()}
              className="btn-primary-key inline-flex h-10 items-center rounded-sm px-4 text-sm font-medium"
            >
              New analysis
            </Link>
          ) : undefined
        }
      >
        {wait && <Loading wait={wait} label="Loading runs" size="small" />}
        {!wait && runs.isError && (
          <Failure message={runs.error.message} onRetry={() => void runs.refetch()} />
        )}
        {!wait && !runs.isError && items.length === 0 && (
          <section className="rounded-[14px] border border-dashed border-[#889098]/60 bg-white px-6 py-10 text-center">
            <h2 className="font-sans text-base font-medium text-[#1F2E4A]">No runs yet</h2>
            <p className="mt-1.5 text-sm text-[#6C747C]">
              No circular check has been run yet.
            </p>
            {can('start_run') && (
              <Link
                to={newAnalysisUrl()}
                className="btn-primary-key mt-4 inline-flex h-9 items-center rounded-sm px-4 text-xs font-medium"
              >
                Start a check
              </Link>
            )}
          </section>
        )}

        {!wait && !runs.isError && items.length > 0 && (
          <div className="space-y-3">
            {runs.data && runs.data.total > items.length && (
              <p className="text-xs text-[#6C747C]">
                Showing newest {items.length} of {runs.data.total} runs.
              </p>
            )}
            <ul className="space-y-3" aria-label="All analysis runs">
              {items.map((r) => {
                const st = humanLabel(r.status).label;
                const live = ['queued', 'starting', 'running'].includes(r.status);
                const failed = r.status === 'failed' || r.status === 'cancelled';
                return (
                  <li
                    key={r.run_id}
                    className="rounded-[14px] border border-[#889098]/35 bg-white p-5 shadow-[0_1px_3px_rgba(31,46,74,0.04)] transition-colors hover:border-[#889098]/65"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-4">
                      <div className="min-w-0 flex-1 space-y-1.5">
                        <div className="flex flex-wrap items-center gap-2.5">
                          <span className="truncate font-sans text-base font-medium text-[#1F2E4A]">
                            {r.display_name}
                          </span>
                          <Chip s={RUN_TONE[r.status] ?? 'idle'}>{st}</Chip>
                        </div>
                        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-[#6C747C]">
                          <Mono>{r.run_id}</Mono>
                          <span>·</span>
                          <span>Started {fmtDateTime(r.created_at)}</span>
                          <span>·</span>
                          <span>by {r.created_by || 'account not recorded'}</span>
                          <span>·</span>
                          <span>{r.pages != null ? `${r.pages} pages` : 'pages not reported'}</span>
                          <span>·</span>
                          <span>{r.duration_s != null ? fmtDuration(r.duration_s) : live ? 'running' : 'duration not recorded'}</span>
                        </div>
                        {r.status === 'succeeded' && r.counts && (
                          <div className="flex flex-wrap items-center gap-3 pt-1 text-xs text-[#343A40]">
                            <span>Requirements: <strong className="font-medium text-[#1F2E4A]">{r.counts.requirements}</strong></span>
                            <span>Confirmed: <strong className="font-medium text-[#1B6B45]">{r.counts.confirmed}</strong></span>
                            <span>Disputed: <strong className="font-medium text-[#8A5A05]">{r.counts.needs_review}</strong></span>
                            <span>Changes: <strong className="font-medium text-[#1F2E4A]">{r.counts.changes}</strong></span>
                          </div>
                        )}
                        {failed && r.error && (
                          <p className="pt-1 text-xs text-[#A32D2D]">
                            Stopped: {r.error.message}
                            {r.error.technical ? ` (${r.error.technical})` : ''}
                          </p>
                        )}
                      </div>

                      <div className="flex shrink-0 flex-wrap items-center gap-2">
                        <Link to={liveUrl(r.run_id)}>
                          <Btn size="sm" kind={live ? 'primary' : 'solid'} icon={Radio}>
                            {live ? 'Watch live' : 'Live view'}
                          </Btn>
                        </Link>
                        {r.status === 'succeeded' && (
                          <>
                            <Link to={reviewUrl(r.run_id)}>
                              <Btn size="sm" kind="primary" icon={ArrowUpRight}>
                                Open results
                              </Btn>
                            </Link>
                            <Link to={inspectorUrl(r.run_id, 1)}>
                              <Btn size="sm" kind="solid" icon={ScanLine}>
                                Pages
                              </Btn>
                            </Link>
                          </>
                        )}
                      </div>
                    </div>
                  </li>
                );
              })}
            </ul>
          </div>
        )}
      </Page>
    </Scene>
  );
}
