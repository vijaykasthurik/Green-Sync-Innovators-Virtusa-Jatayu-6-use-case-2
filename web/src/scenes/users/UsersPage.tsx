import { useQueries, useQuery, useQueryClient } from '@tanstack/react-query';
import { motion, useReducedMotion } from 'framer-motion';
import { useEffect, useRef, useState } from 'react';
import { api } from '@/api/client';
import { Btn, Chip, Empty, EvidenceCard, Failure, Label, Mono, NOT_REPORTED, Skel } from '@/ui/kit';
import { mapDemoUser, type CurrentOut, type DemoUserSummary, type DemoUserView } from './types';

export const DEMO_USERS_QUERY_KEY = ['demo-users'] as const;

export interface UsersPageProps {
  /** Current rollout stage, used to invalidate queries when the admin acts. */
  rolloutStage?: number | null;
  /** The rule whose decisions are shown. The API never assumes one. */
  ruleId?: string | null;
  /** Opens the report form. Left out for a role that may not report, and then no button is shown. */
  onReportIssue?: (user: DemoUserView) => void;
  /** Optional overrides for isolated tests. */
  initialUsers?: DemoUserSummary[];
  initialDecisions?: Record<string, CurrentOut>;
}

export function UsersPage({
  rolloutStage,
  ruleId,
  onReportIssue,
  initialUsers,
  initialDecisions,
}: UsersPageProps) {
  const queryClient = useQueryClient();
  const reduce = useReducedMotion();
  const prevCohortRef = useRef<Map<string, boolean>>(new Map());
  const [changedIds, setChangedIds] = useState<Set<string>>(new Set());

  const usersQuery = useQuery<DemoUserSummary[]>({
    queryKey: DEMO_USERS_QUERY_KEY,
    queryFn: () =>
      api<DemoUserSummary[]>(`/api/demo/users?stage=${encodeURIComponent(String(rolloutStage))}`),
    enabled: initialUsers !== undefined || rolloutStage != null,
    initialData: initialUsers,
  });

  const summaries = usersQuery.data ?? [];

  const decisionQueries = useQueries({
    queries: summaries.map((u) => ({
      queryKey: ['mockbank-current', ruleId, u.user_id] as const,
      queryFn: () =>
        api<CurrentOut>(
          `/api/mockbank/user/${encodeURIComponent(u.user_id)}/current?rule_id=${encodeURIComponent(ruleId ?? '')}`,
        ),
      enabled: Boolean(ruleId),
      initialData: initialDecisions?.[u.user_id],
    })),
  });

  // Invalidate whenever the rollout stage changes so the page updates without manual refresh.
  useEffect(() => {
    if (rolloutStage === undefined) return;
    void queryClient.invalidateQueries({ queryKey: DEMO_USERS_QUERY_KEY });
    void queryClient.invalidateQueries({ queryKey: ['mockbank-current'] });
  }, [rolloutStage, queryClient]);

  const users: DemoUserView[] = summaries.map((summary, idx) =>
    mapDemoUser(summary, decisionQueries[idx]?.data ?? null),
  );

  const cohortSignature = users.map((u) => `${u.userId}:${u.inCohort ? '1' : '0'}`).join('|');

  // Track which user cards changed cohort membership on a stage update.
  useEffect(() => {
    if (!cohortSignature) return;
    const prev = prevCohortRef.current;
    const nextChanged = new Set<string>();
    const nextMap = new Map<string, boolean>();
    for (const pair of cohortSignature.split('|')) {
      const [id, flag] = pair.split(':');
      if (!id) continue;
      const member = flag === '1';
      nextMap.set(id, member);
      if (prev.has(id) && prev.get(id) !== member) {
        nextChanged.add(id);
      }
    }
    prevCohortRef.current = nextMap;
    setChangedIds(nextChanged);
  }, [cohortSignature]);

  if (usersQuery.isLoading) {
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

  if (usersQuery.isError) {
    return (
      <section className="p-6">
        <h2 id="users-page-heading" className="mb-4 font-display text-3xl font-medium text-black">
          Borrower cohort
        </h2>
        <Failure
          message="Could not load borrower accounts from the backend."
          detail={usersQuery.error instanceof Error ? usersQuery.error.message : String(usersQuery.error)}
          onRetry={() => void usersQuery.refetch()}
        />
      </section>
    );
  }

  if (initialUsers === undefined && rolloutStage === null) {
    return (
      <section aria-labelledby="users-page-heading" className="space-y-4 p-6">
        <h2 id="users-page-heading" className="font-display text-3xl font-medium text-black">
          Borrower cohort
        </h2>
        <p className="text-sm italic text-ink-3">
          stage not known — no active rollout is reported by the backend, so cohort membership cannot be computed.
        </p>
      </section>
    );
  }

  if (users.length === 0) {
    return (
      <section aria-labelledby="users-page-heading" className="p-6">
        <h2 id="users-page-heading" className="mb-4 font-display text-3xl font-medium text-black">
          Borrower cohort
        </h2>
        <Empty title="No borrower accounts are seeded yet. Run the demo seed or check /api/demo/users." />
      </section>
    );
  }

  const inCohortCount = users.filter((u) => u.inCohort).length;
  const knownStage = rolloutStage ?? null;

  return (
    <section aria-labelledby="users-page-heading" className="space-y-6 p-6">
      <header className="flex flex-wrap items-end justify-between gap-4 border-b border-foam pb-4">
        <div>
          <Label>Demo rollout · Borrower view</Label>
          <h2 id="users-page-heading" className="mt-1 font-display text-3xl font-medium text-black">
            Borrower cohort
          </h2>
          <p className="mt-1 text-sm text-ink-2">
            {knownStage !== null ? (
              <>
                <Mono>{users.length}</Mono> borrower accounts side by side. Stage <Mono>{knownStage}%</Mono> places{' '}
                <Mono>{inCohortCount}</Mono> of <Mono>{users.length}</Mono> accounts in cohort.
              </>
            ) : (
              <>
                <Mono>{users.length}</Mono> borrower accounts side by side. <Mono>stage not known</Mono> —{' '}
                <Mono>{inCohortCount}</Mono> of <Mono>{users.length}</Mono> accounts in cohort.
              </>
            )}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Chip s="ok">In cohort: {inCohortCount}</Chip>
          <Chip s="idle">Control group: {users.length - inCohortCount}</Chip>
        </div>
      </header>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-5">
        {users.map((user, idx) => {
          const dQuery = decisionQueries[idx];
          const didChange = changedIds.has(user.userId);
          const bankDecision = user.decision;
          const noDecisionReason =
            user.decisionNote && user.decisionNote.trim().length > 0
              ? user.decisionNote
              : NOT_REPORTED;
          const noQuoteReason =
            bankDecision?.source_note && bankDecision.source_note.trim().length > 0
              ? bankDecision.source_note
              : NOT_REPORTED;

          return (
            <motion.article
              key={user.userId}
              data-user-card={user.userId}
              data-in-cohort={user.inCohort ? 'true' : 'false'}
              data-stage-changed={didChange ? 'true' : 'false'}
              initial={didChange && !reduce ? { opacity: 0.4, y: 12 } : false}
              animate={{ opacity: 1, y: 0 }}
              transition={
                didChange && !reduce
                  ? { duration: 0.52, ease: [0.16, 1, 0.3, 1] }
                  : { duration: 0 }
              }
              className={
                user.inCohort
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
                  <Chip s={user.inCohort ? 'ok' : 'idle'}>
                    {user.inCohort ? 'IN COHORT' : 'CONTROL'}
                  </Chip>
                </div>

                {bankDecision ? (
                  <>
                    <div className="flex flex-wrap items-center gap-2 border-y border-foam py-2">
                      <Label>Rule version</Label>
                      <Chip s={user.inCohort ? 'warn' : 'idle'} mono>
                        v{bankDecision.rule_version}
                      </Chip>
                    </div>

                    <div>
                      <div className="flex items-center justify-between gap-2">
                        <Label>Current decision</Label>
                        <Chip s={bankDecision.decision.matched ? 'ok' : 'idle'}>
                          {bankDecision.decision.matched ? 'Matched' : 'Not matched'}
                        </Chip>
                      </div>
                      {bankDecision.decision.outcome === 'indeterminate' ? (
                        <div
                          data-decision-line="true"
                          data-outcome="indeterminate"
                          className="mt-1 rounded-sm border border-foam bg-assessing-bg p-2 text-xs text-assessing-fg"
                        >
                          <p className="font-mono font-medium">
                            Indeterminate — the rule could not be evaluated
                          </p>
                          {bankDecision.decision.reason && (
                            <p className="mt-1">{bankDecision.decision.reason}</p>
                          )}
                        </div>
                      ) : bankDecision.decision.outcome === 'no_match' ? (
                        <div
                          data-decision-line="true"
                          data-outcome="no_match"
                          className="mt-1 rounded-sm border border-foam bg-ivory-light p-2 text-xs text-ink-2"
                        >
                          <p className="font-mono font-medium text-black">
                            No match — the rule&apos;s condition did not match this application
                          </p>
                          {bankDecision.decision.reason && (
                            <p className="mt-1">{bankDecision.decision.reason}</p>
                          )}
                        </div>
                      ) : (
                        <div
                          data-decision-line="true"
                          data-outcome={bankDecision.decision.outcome}
                          className={
                            user.inCohort
                              ? 'mt-1 rounded-sm bg-yellow p-2 text-black'
                              : 'mt-1 rounded-sm bg-ivory-light p-2 text-ink-2'
                          }
                        >
                          <p className="font-mono text-sm font-medium">
                            {bankDecision.decision.outcome}
                          </p>
                          {bankDecision.decision.reason && (
                            <p className="mt-1 text-xs opacity-90">{bankDecision.decision.reason}</p>
                          )}
                        </div>
                      )}
                    </div>

                    {bankDecision.source_quote ? (
                      <EvidenceCard
                        obligationId={bankDecision.rule_id}
                        title={`Rule v${bankDecision.rule_version} basis`}
                        status={user.inCohort ? 'ok' : 'idle'}
                        statusLabel={user.inCohort ? 'ACTIVE' : 'PREVIOUS'}
                        quote={bankDecision.source_quote}
                        sourceRef={
                          bankDecision.source_circular && bankDecision.source_circular.trim().length > 0
                            ? bankDecision.source_circular
                            : NOT_REPORTED
                        }
                        className="p-3 shadow-none"
                      />
                    ) : (
                      <div
                        data-source-quote-missing="true"
                        className="rounded-sm border border-action-fg bg-action-bg p-3 text-xs text-action-fg"
                      >
                        <Label className="!text-action-fg">No quote on decision</Label>
                        <p className="mt-1">{noQuoteReason}</p>
                      </div>
                    )}
                  </>
                ) : dQuery?.isLoading ? (
                  <Skel className="h-32 w-full" />
                ) : dQuery?.isError ? (
                  <Failure
                    message="Could not load current decision."
                    detail={dQuery.error instanceof Error ? dQuery.error.message : String(dQuery.error)}
                  />
                ) : (
                  <div
                    data-decision-unavailable="true"
                    className="rounded-sm border border-foam bg-assessing-bg p-3 text-xs text-assessing-fg"
                  >
                    <Label className="!text-assessing-fg">No decision available</Label>
                    <p className="mt-1">{noDecisionReason}</p>
                  </div>
                )}
              </div>

              {onReportIssue && <Btn
                kind={user.inCohort ? 'primary' : 'solid'}
                size="sm"
                className="w-full"
                disabled={!bankDecision}
                aria-label={`Report an issue for ${user.name}`}
                onClick={() => onReportIssue(user)}
              >
                Report an issue
              </Btn>}
            </motion.article>
          );
        })}
      </div>
    </section>
  );
}
