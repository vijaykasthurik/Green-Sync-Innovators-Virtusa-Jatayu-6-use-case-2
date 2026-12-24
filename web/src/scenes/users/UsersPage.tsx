import { useQuery, useQueryClient } from '@tanstack/react-query';
import { motion, useReducedMotion } from 'framer-motion';
import { useEffect, useRef, useState } from 'react';
import { api } from '@/api/client';
import { Btn, Chip, Empty, EvidenceCard, Failure, Label, Mono, NOT_REPORTED, Skel } from '@/ui/kit';
import type { DemoUser, DemoUsersResponse } from './types';

export const DEMO_USERS_QUERY_KEY = ['demo-users'] as const;

export interface UsersPageProps {
  /** Current rollout stage, used to invalidate the user query when the admin acts. */
  rolloutStage?: number;
  /** Called when a user clicks "Report an issue" on their card. */
  onReportIssue?: (user: DemoUser) => void;
  /** Optional override for tests / Storybook when the backend endpoint is not running yet. */
  initialData?: DemoUsersResponse;
}

export function UsersPage({ rolloutStage, onReportIssue, initialData }: UsersPageProps) {
  const queryClient = useQueryClient();
  const reduce = useReducedMotion();
  const prevCohortRef = useRef<Map<string, boolean>>(new Map());
  const [changedIds, setChangedIds] = useState<Set<string>>(new Set());

  const query = useQuery<DemoUsersResponse>({
    queryKey: DEMO_USERS_QUERY_KEY,
    queryFn: () => api<DemoUsersResponse>('/api/demo/users'),
    initialData,
  });

  // Invalidate whenever the rollout stage changes so the page updates without manual refresh.
  useEffect(() => {
    if (rolloutStage === undefined) return;
    void queryClient.invalidateQueries({ queryKey: DEMO_USERS_QUERY_KEY });
  }, [rolloutStage, queryClient]);

  // Track which user cards changed cohort membership on a stage update.
  useEffect(() => {
    const users = query.data?.users;
    if (!users) return;
    const prev = prevCohortRef.current;
    const nextChanged = new Set<string>();
    const nextMap = new Map<string, boolean>();
    for (const u of users) {
      nextMap.set(u.userId, u.current.inCohort);
      if (prev.has(u.userId) && prev.get(u.userId) !== u.current.inCohort) {
        nextChanged.add(u.userId);
      }
    }
    prevCohortRef.current = nextMap;
    setChangedIds(nextChanged);
  }, [query.data]);

  if (query.isLoading) {
    return (
      <section aria-label="Loading demo users" className="space-y-4 p-6">
        <Label>Loading borrower accounts and current rule decisions</Label>
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-5">
          {[1, 2, 3, 4, 5].map((n) => (
            <Skel key={n} className="h-80 w-full" />
          ))}
        </div>
      </section>
    );
  }

  if (query.isError) {
    return (
      <section className="p-6">
        <Failure
          message="Could not load borrower accounts from the backend."
          detail={query.error instanceof Error ? query.error.message : String(query.error)}
          onRetry={() => void query.refetch()}
        />
      </section>
    );
  }

  const users = query.data?.users ?? [];
  if (users.length === 0) {
    return (
      <section aria-labelledby="users-page-heading" className="space-y-6 p-6">
        <header className="flex flex-wrap items-end justify-between gap-4 border-b border-foam pb-4">
          <div>
            <Label>Demo rollout · Borrower view</Label>
            <h1 id="users-page-heading" className="mt-1 font-display text-3xl font-medium text-black">
              Users Page
            </h1>
          </div>
        </header>
        <Empty title="No borrower accounts are seeded yet. Run the demo seed or check /api/demo/users." />
      </section>
    );
  }

  const inCohortCount = users.filter((u) => u.current.inCohort).length;
  const activeVersion = query.data?.activeVersion;
  const stage = query.data?.stage;

  return (
    <section aria-labelledby="users-page-heading" className="space-y-6 p-6">
      <header className="flex flex-wrap items-end justify-between gap-4 border-b border-foam pb-4">
        <div>
          <Label>Demo rollout · Borrower view</Label>
          <h1 id="users-page-heading" className="mt-1 font-display text-3xl font-medium text-black">
            Users Page
          </h1>
          <p className="mt-1 text-sm text-ink-2">
            Five borrower accounts side by side. Stage <Mono>{stage ?? 0}%</Mono> places{' '}
            <Mono>{inCohortCount}</Mono> of <Mono>{users.length}</Mono> accounts on{' '}
            <Mono>v{activeVersion ?? 1}</Mono>.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Chip s="ok">In cohort: {inCohortCount}</Chip>
          <Chip s="idle">Control group: {users.length - inCohortCount}</Chip>
        </div>
      </header>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-5">
        {users.map((user) => {
          const { current } = user;
          const didChange = changedIds.has(user.userId);
          const decisionMissing = current.decision === null;

          return (
            <motion.article
              key={user.userId}
              data-user-card={user.userId}
              data-in-cohort={current.inCohort ? 'true' : 'false'}
              data-stage-changed={didChange ? 'true' : 'false'}
              initial={didChange && !reduce ? { opacity: 0.4, y: 12 } : false}
              animate={{ opacity: 1, y: 0 }}
              transition={
                didChange && !reduce
                  ? { duration: 0.52, ease: [0.16, 1, 0.3, 1] }
                  : { duration: 0 }
              }
              className={
                current.inCohort
                  ? 'flex h-full flex-col justify-between gap-4 rounded-card border border-black bg-ivory-medium p-4 shadow-2'
                  : 'flex h-full flex-col justify-between gap-4 rounded-card border border-foam bg-white p-4 shadow-1'
              }
            >
              <div className="space-y-3">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <h2 className="font-display text-lg font-medium text-black">{user.name}</h2>
                    <Mono className="text-xs text-ink-3">{user.customerId}</Mono>
                  </div>
                  <Chip s={current.inCohort ? 'ok' : 'idle'}>
                    {current.inCohort ? 'IN COHORT' : 'CONTROL'}
                  </Chip>
                </div>

                <div className="flex flex-wrap items-center gap-2 border-y border-foam py-2">
                  <Label>Rule version</Label>
                  <Chip s={current.inCohort ? 'warn' : 'idle'} mono>
                    v{current.ruleVersion}
                  </Chip>
                </div>

                <div>
                  <Label>Current decision</Label>
                  {decisionMissing ? (
                    <p
                      data-decision-unavailable="true"
                      className="mt-1 rounded-sm border border-foam bg-assessing-bg p-2 text-xs text-assessing-fg"
                    >
                      {current.unavailableReason ?? NOT_REPORTED}
                    </p>
                  ) : (
                    <p
                      data-decision-line="true"
                      className={
                        current.inCohort
                          ? 'mt-1 rounded-sm bg-yellow p-2 font-mono text-sm font-medium text-black'
                          : 'mt-1 rounded-sm bg-ivory-light p-2 font-mono text-sm text-ink-2'
                      }
                    >
                      {current.decision}
                    </p>
                  )}
                </div>

                <EvidenceCard
                  obligationId={current.ruleId}
                  title={`Rule v${current.ruleVersion} basis`}
                  status={current.inCohort ? 'ok' : 'idle'}
                  statusLabel={current.inCohort ? 'ACTIVE' : 'PREVIOUS'}
                  quote={current.quote}
                  sourceRef={current.sourceRef}
                  page={current.page}
                  charStart={current.charStart}
                  charEnd={current.charEnd}
                  className="p-3 shadow-none"
                />
              </div>

              <Btn
                kind={current.inCohort ? 'primary' : 'solid'}
                size="sm"
                className="w-full"
                aria-label={`Report an issue for ${user.name}`}
                onClick={() => onReportIssue?.(user)}
              >
                Report an issue
              </Btn>
            </motion.article>
          );
        })}
      </div>
    </section>
  );
}
