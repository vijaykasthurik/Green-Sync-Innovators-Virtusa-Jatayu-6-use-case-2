import clsx from 'clsx';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import { useEffect, useState } from 'react';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { useRun } from '@/api/queries';
import { useAuditS, useChangesS, useGaps, useObligations } from '@/api/studio';
import { commandCenterUrl, liveUrl, REVIEW_TABS, reviewUrl, type ReviewTab } from '@/lib/routes';
import { Scene } from '@/shell/Shell';
import { Btn, Empty, Failure, Mono, Skel } from '@/ui/kit';
import { RunHeader } from './RunHeader';
import { ChangesTab } from './review/ChangesTab';
import { ComparisonsTab, PAIRS } from './review/ComparisonsTab';
import { AuditTab, GapsTab } from './review/GapsAuditTabs';
import { ObligationsTab, type ObligationFilter } from './review/ObligationsTab';

const TAB_LABEL: Record<ReviewTab, string> = {
  obligations: 'Obligations',
  comparisons: 'Comparisons',
  changes: 'Change intents',
  gaps: 'Gaps',
  audit: 'Audit',
};

export default function RunReview() {
  const { id = '', oid } = useParams();
  const [sp, setSp] = useSearchParams();
  const nav = useNavigate();
  const reducedMotion = useReducedMotion();

  const run = useRun(id, true);
  const r = run.data;
  const obs = useObligations(id, r?.status);
  const changes = useChangesS(id, r?.status);
  const gaps = useGaps(id, r?.status);
  const audit = useAuditS(id);

  const tab: ReviewTab = oid
    ? 'obligations'
    : (REVIEW_TABS as readonly string[]).includes(sp.get('tab') ?? '')
      ? (sp.get('tab') as ReviewTab)
      : 'obligations';

  const [statusFilter, setStatusFilter] = useState<ObligationFilter>('all');

  useEffect(() => {
    if (r && !run.isFetching && ['queued', 'starting', 'running'].includes(r.status)) {
      nav(liveUrl(id), { replace: true });
    }
  }, [r, run.isFetching, id, nav]);

  const switchTab = (next: ReviewTab) => {
    if (oid) {
      nav(reviewUrl(id, next));
    } else {
      setSp({ tab: next }, { replace: true });
    }
  };

  if (run.isError) {
    return (
      <Scene>
        <div className="mx-auto max-w-lg py-16">
          <Empty
            title="Run not found"
            action={<Btn kind="primary" onClick={() => nav(commandCenterUrl())}>Back to home</Btn>}
          />
        </div>
      </Scene>
    );
  }

  if (run.isLoading && !r) {
    return (
      <Scene>
        <div className="mx-auto flex max-w-[1600px] flex-col gap-4">
          <Skel className="h-24" />
          <Skel className="h-10" />
          <Skel className="h-96" />
        </div>
      </Scene>
    );
  }

  const allObs = obs.data ?? [];
  const changesCount = changes.data ? changes.data.items.length : null;
  const gapsUncovered = (gaps.data as { uncovered_obligations?: number } | undefined)?.uncovered_obligations ?? 0;
  const gapsCount = gaps.data ? gaps.data.flagged_clauses.length + gapsUncovered : null;
  const auditCount = audit.data?.event_count ?? null;

  const tabCounts: Record<ReviewTab, number | null> = {
    obligations: obs.data ? allObs.length : null,
    comparisons: obs.data ? PAIRS.length : null,
    changes: changesCount,
    gaps: gapsCount,
    audit: auditCount,
  };

  return (
    <Scene>
      <div className="mx-auto flex max-w-[1600px] flex-col gap-4">
        <RunHeader
          runId={id}
          run={r}
          auditEvents={auditCount}
          auditVerified={audit.data?.verified}
          mode="review"
        />

        {/* Underline Tabs Row (sticky under 72px navbar) — nothing else on this row */}
        <div className="sticky top-[72px] z-30 border-b border-line bg-white/90">
          <div
            role="tablist"
            aria-label="Run views"
            onKeyDown={(e) => {
              const i = REVIEW_TABS.indexOf(tab);
              if (e.key === 'ArrowRight') {
                e.preventDefault();
                switchTab(REVIEW_TABS[(i + 1) % REVIEW_TABS.length] ?? 'obligations');
              } else if (e.key === 'ArrowLeft') {
                e.preventDefault();
                switchTab(REVIEW_TABS[(i - 1 + REVIEW_TABS.length) % REVIEW_TABS.length] ?? 'obligations');
              }
            }}
            className="flex flex-wrap items-center gap-6"
          >
            {REVIEW_TABS.map((t) => {
              const active = tab === t;
              const cnt = tabCounts[t];
              return (
                <button
                  key={t}
                  role="tab"
                  type="button"
                  aria-selected={active}
                  onClick={() => switchTab(t)}
                  className={clsx(
                    'relative inline-flex items-center gap-2 border-b-2 py-3 text-sm font-medium transition-colors',
                    active
                      ? 'border-pine text-ink'
                      : 'border-transparent text-ink-2 hover:text-ink',
                  )}
                >
                  <span>{TAB_LABEL[t]}</span>
                  {cnt != null && (
                    <Mono className="text-xs text-ink-3">{cnt}</Mono>
                  )}
                </button>
              );
            })}
          </div>
        </div>

        {r?.status === 'failed' || r?.status === 'cancelled' ? (
          <Failure
            message={r.error?.message ?? 'This run stopped before results were produced.'}
            detail={r.error?.technical ?? null}
          />
        ) : (
          <div>
            <AnimatePresence mode="wait">
              <motion.div
                key={tab}
                initial={reducedMotion ? false : { opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={reducedMotion ? undefined : { opacity: 0 }}
                transition={{ duration: reducedMotion ? 0.001 : 0.15 }}
              >
                {tab === 'obligations' && (
                  <ObligationsTab
                    runId={id}
                    oid={oid}
                    statusFilter={statusFilter}
                    onStatusFilterChange={setStatusFilter}
                  />
                )}
                {tab === 'comparisons' && <ComparisonsTab runId={id} />}
                {tab === 'changes' && <ChangesTab runId={id} />}
                {tab === 'gaps' && <GapsTab runId={id} />}
                {tab === 'audit' && <AuditTab runId={id} />}
              </motion.div>
            </AnimatePresence>
          </div>
        )}
      </div>
    </Scene>
  );
}
