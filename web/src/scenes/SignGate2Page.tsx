import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { api, isApiError } from '@/api/client';
import type { Gate2WaitingItem } from '@/api/types';
import type { Role } from '@/auth/access';
import { useAuth } from '@/auth/AuthContext';
import { fmtDateTime } from '@/lib/format';
import { reviewUrl } from '@/lib/routes';
import { Scene } from '@/shell/Shell';
import { useRulePaths } from '@/api/queries';
import { RulePathBranches } from '@/ui/branchViews';
import { Card, Go, Group, Page } from '@/ui/home';
import { Btn, Chip, Loading, Mono, useWait } from '@/ui/kit';

export type { Gate2WaitingItem };

export function useGate2Waiting() {
  return useQuery<{ items: Gate2WaitingItem[] }>({
    queryKey: ['gate2-waiting'],
    queryFn: () => api<{ items: Gate2WaitingItem[] }>('/api/gate2/waiting'),
  });
}

const LEG_NAME = { compliance: 'Compliance', risk: 'Risk', it: 'IT' } as const;
type Leg = keyof typeof LEG_NAME;
type Signature = NonNullable<Gate2WaitingItem['gate2']['signatures']>[number];

/** The API lets a role sign the leg of the same name, and no other. */
const legOf = (role: Role | undefined): Leg | null => (role && role in LEG_NAME ? (role as Leg) : null);

// Where a rejected version goes next. These are the API's three answers.
const DESTINATIONS = {
  authoring: 'Send back to rule writing',
  extraction: 'Send back to reading the circular',
  closed: 'Close this version for good',
} as const;
type Destination = keyof typeof DESTINATIONS;

const signatureOf = (it: Gate2WaitingItem, leg: Leg): Signature | undefined =>
  it.gate2.signatures?.find((s) => s.leg === leg);

function LegCard({ leg, signature, mine, me, closed }: { leg: Leg; signature?: Signature; mine: boolean; me?: string; closed: boolean }) {
  return (
    <div
      data-leg={leg}
      data-mine={mine}
      className={mine ? 'rounded-card border-2 border-pine bg-white p-4' : 'rounded-card border border-line bg-mist/60 p-4'}
    >
      <div className="flex items-center justify-between gap-2">
        <span className="text-sm font-medium text-ink">{LEG_NAME[leg]}</span>
        {mine && <Chip s="idle">your leg</Chip>}
      </div>
      {signature ? (
        <div className="mt-2 text-xs text-ink-2">
          <p className={signature.decision === 'approve' ? 'font-medium text-ok-ink' : 'font-medium text-bad-ink'}>
            {signature.decision === 'approve' ? 'Signed' : 'Rejected'} by {signature.actor === me ? 'you' : signature.actor_name}
          </p>
          <p className="mt-1">{fmtDateTime(signature.signed_at)}</p>
          {signature.reason && <p className="mt-1">“{signature.reason}”</p>}
        </div>
      ) : (
        <p className="mt-2 text-xs text-ink-2">{closed ? 'Not signed. The gate is closed.' : 'Not signed yet'}</p>
      )}
    </div>
  );
}

/** Says it so that nobody can sign without having seen it. */
function NotBacktested({ it }: { it: Gate2WaitingItem }) {
  return (
    <div data-not-backtested="true" className="mt-3 rounded-card border-2 border-action-fg bg-action-bg px-4 py-3 text-action-fg">
      <p className="text-lg font-medium">Not backtested</p>
      <p className="mt-1 text-sm">
        {it.backtest_refused
          ? `The backtest was run and gave no result: ${it.backtest_refused}`
          : 'No backtest has been run for this version yet. You may still sign, but the historical impact is unknown.'}
      </p>
    </div>
  );
}

function RuleBox({ title, dsl }: { title: string; dsl: string }) {
  return (
    <div className="min-w-0">
      <p className="text-sm text-ink-2">{title}</p>
      <Mono className="mt-1 block break-words text-sm text-ink">{dsl}</Mono>
    </div>
  );
}

/** Everything the decision rests on, before the version is opened. */
function Waiting({ it }: { it: Gate2WaitingItem }) {
  const b = it.backtest_summary;
  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0 flex-1">
          <p className="font-medium text-ink">{it.rule_id} v{it.version}</p>
          <p className="mt-1 text-sm text-ink-2">
            {it.subject ? `${it.subject}. ` : ''}Waiting since {fmtDateTime(it.created_at)}
          </p>
        </div>
        <Go to={`/sign/${encodeURIComponent(it.rule_id)}/${it.version}`} main>Open for review</Go>
      </div>
      <div className="mt-4 grid gap-4 border-t border-line pt-4 md:grid-cols-2">
        <RuleBox title={it.live_version != null ? `Rule now, v${it.live_version}` : 'Rule now'} dsl={it.live_dsl ?? 'No version is live'} />
        <RuleBox title={`Proposed, v${it.version}`} dsl={it.dsl} />
      </div>
      <p className="mt-4 text-sm text-ink-2">The circular says</p>
      <blockquote className="mt-1 max-w-prose text-sm text-ink">{it.source_quote ? `“${it.source_quote}”` : 'No sentence was recorded.'}</blockquote>
      {b ? (
        <p className="mt-4 text-sm text-ink">
          Backtest: {b.changed} of {b.rows} past decisions would change ({b.changed_pct}%), {b.affected_customers} customers affected.
          {b.blocked_by.length > 0 && <span className="text-warn-ink"> It may not go to shadow yet: {b.blocked_by.join('; ')}</span>}
        </p>
      ) : (
        <NotBacktested it={it} />
      )}
    </Card>
  );
}

function BacktestFacts({ b }: { b: NonNullable<Gate2WaitingItem['backtest_summary']> }) {
  const facts: [string, string][] = [
    ['Compared with', `v${b.compared_with}`],
    ['Past decisions tried', String(b.rows)],
    ['Would be decided differently', `${b.changed} (${b.changed_pct}%)`],
    ['Stricter / looser / cannot be ordered', `${b.stricter} / ${b.looser} / ${b.unclassified}`],
    ['Customers affected', String(b.affected_customers)],
    ['Could not be decided', String(b.indeterminate)],
  ];
  return (
    <div className="mt-2">
      <dl aria-label="Backtest result" className="grid gap-x-6 gap-y-2 rounded-chip border border-line bg-mist/60 p-3 text-xs sm:grid-cols-2 md:grid-cols-3">
        {facts.map(([name, value]) => (
          <div key={name}>
            <dt className="text-ink-2">{name}</dt>
            <dd className="mono mt-0.5 text-sm text-ink">{value}</dd>
          </div>
        ))}
      </dl>
      <p className="mt-2 text-xs text-ink-2">Run {fmtDateTime(b.ran_at)}</p>
      {b.blocked_by.map((why) => (
        <p key={why} className="mt-2 rounded-chip border border-warn-border bg-warn-bg px-3 py-2 text-xs text-warn-ink">
          This version may not go to shadow yet: {why}
        </p>
      ))}
    </div>
  );
}

export default function SignGate2Page() {
  const { user } = useAuth();
  const qc = useQueryClient();
  const params = useParams<{ rule?: string; version?: string }>();
  const q = useGate2Waiting();
  const wait = useWait(q.isLoading);
  const [reason, setReason] = useState('');
  const [destination, setDestination] = useState<Destination>('authoring');
  const [notice, setNotice] = useState<{ tone: 'ok' | 'bad'; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  const leg = legOf(user?.role);
  const items = (!wait && q.data?.items) || [];
  const selected =
    params.rule && params.version
      ? items.find((it) => it.rule_id === params.rule && String(it.version) === params.version) ?? null
      : null;
  const signed = selected && leg ? signatureOf(selected, leg) : undefined;
  const paths = useRulePaths();
  const path = selected && paths.data?.items?.find((x) => x.rule_id === selected.rule_id && x.version === selected.version);
  // The API lists the oldest first.
  const forMe = q.data?.items.filter((it) => leg && it.gate2.status === 'waiting' && it.gate2.waiting_for?.includes(leg));
  const others = q.data?.items.filter((it) => !forMe?.includes(it)) ?? [];

  const submit = async (item: Gate2WaitingItem, decision: 'approve' | 'reject') => {
    if (!leg) return;
    if (decision === 'reject' && !reason.trim()) {
      setNotice({ tone: 'bad', text: 'Rejection requires a reason.' });
      return;
    }
    setNotice(null);
    setBusy(true);
    try {
      await api(`/api/gate2/${encodeURIComponent(item.rule_id)}/${item.version}/sign`, {
        method: 'POST',
        json: {
          leg,
          decision,
          reason: reason.trim(),
          destination: decision === 'reject' ? destination : null,
        },
      });
      setReason('');
      setNotice({
        tone: 'ok',
        text: `Your ${LEG_NAME[leg]} ${decision === 'approve' ? 'signature' : 'rejection'} is recorded for ${item.rule_id} v${item.version}.`,
      });
      void qc.invalidateQueries({ queryKey: ['gate2-waiting'] });
    } catch (err) {
      setNotice({ tone: 'bad', text: isApiError(err) ? err.message : String(err) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Scene>
      <Page
        title={leg ? `${LEG_NAME[leg]} sign-off` : 'Gate 2 sign-off'}
        lead={
          <>
            {leg && forMe && (forMe.length === 1 ? '1 rule waits for your signature. ' : `${forMe.length} rules wait for your signature. `)}
            You sign the {leg ? LEG_NAME[leg] : ''} leg only. Two other people sign the other two.
          </>
        }
      >
        {notice && (
          <div
            role="alert"
            className={`rounded-card border px-4 py-2.5 text-sm ${
              notice.tone === 'ok'
                ? 'border-ok-border bg-ok-bg text-ok-ink'
                : 'border-bad-border bg-bad-bg text-bad-ink'
            }`}
          >
            {notice.text}
          </div>
        )}

        {selected === null && params.rule && wait && <Loading wait={wait} label="Loading drafts waiting for Gate 2" size="small" />}
        {!wait && q.data && params.rule && !selected && (
          <p className="text-sm text-ink-2">
            {params.rule} v{params.version} is not waiting for signatures any more. The open ones are listed here.
          </p>
        )}

        {!selected && (
          <>
            <Group title="Waiting for your signature" note="Oldest first." items={forMe} query={q} loading="Loading drafts waiting for Gate 2" empty="No rule is waiting for your signature right now.">
              {(it) => <Waiting key={`${it.rule_id}:${it.version}`} it={it} />}
            </Group>
            {others.length > 0 && (
              <Group title="Waiting for someone else" items={others} query={q} loading="Loading drafts waiting for Gate 2" empty="">
                {(it) => {
                  const mine = leg ? signatureOf(it, leg) : undefined;
                  const rejected = it.gate2.status === 'rejected';
                  return (
                    <Card key={`${it.rule_id}:${it.version}`} className="flex flex-wrap items-center justify-between gap-4">
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-medium text-ink">{it.rule_id} v{it.version}</span>
                          {rejected ? (
                            <Chip s="bad">rejected</Chip>
                          ) : (
                            mine && <Chip s="ok">{`your leg is signed${mine.actor === user?.id ? '' : ` by ${mine.actor_name}`}`}</Chip>
                          )}
                          {!it.has_backtest && <Chip s="bad">Not backtested</Chip>}
                        </div>
                        <p className="mt-1 text-sm text-ink-2">
                          {rejected ? it.gate2.blocked_by_text : `Still missing: ${(it.gate2.waiting_for ?? []).map((l) => LEG_NAME[l]).join(', ')}`}
                        </p>
                      </div>
                      <Go to={`/sign/${encodeURIComponent(it.rule_id)}/${it.version}`} label={`Read ${it.rule_id} v${it.version}`}>Read</Go>
                    </Card>
                  );
                }}
              </Group>
            )}
          </>
        )}

        {selected && (
          <div className="space-y-4">
            <Link to="/sign" className="text-xs text-ink-2 underline hover:text-ink">
              ← Back to waiting list
            </Link>

            {/* 1. What changes */}
            <section className="rounded-card border border-line bg-white p-5">
              <h2 className="font-sans text-base font-medium">What changes</h2>
              <div className="mt-2 grid grid-cols-1 gap-4 md:grid-cols-2">
                <div className="rounded-chip border border-line bg-mist/60 p-3">
                  <div className="mb-1 text-[11px] font-medium uppercase tracking-[0.06em] text-ink-3">
                    Live rule {selected.live_version != null ? `(v${selected.live_version})` : '(none)'}
                  </div>
                  <Mono className="block break-words text-xs text-ink">{selected.live_dsl ?? 'No live version'}</Mono>
                </div>
                <div className="rounded-chip border border-line bg-white p-3">
                  <div className="mb-1 text-[11px] font-medium uppercase tracking-[0.06em] text-ink-3">
                    Proposed rule (v{selected.version})
                  </div>
                  <Mono className="block break-words text-xs text-ink">{selected.dsl}</Mono>
                </div>
              </div>
            </section>

            {/* 2. Why */}
            <section className="rounded-card border border-line bg-white p-5">
              <h2 className="font-sans text-base font-medium">Why: the circular</h2>
              <p className="mt-2 text-sm text-ink">{selected.source_quote ?? 'No source quote recorded.'}</p>
              <Mono className="mt-1 block text-xs text-ink-3">
                Source: {selected.source_circular ?? 'not reported'}
              </Mono>
              <Mono className="mt-1 block text-xs text-ink-3">
                Finding: {selected.finding_id ? `${selected.finding_id} in run ${selected.source_run ?? 'not recorded'}` : 'not recorded — this version was not drafted from a finding'}
              </Mono>
              {selected.source_run && (
                <Link to={reviewUrl(selected.source_run, 'changes')} className="mt-2 inline-block text-xs text-black underline">
                  Open the check it came from
                </Link>
              )}
            </section>

            {/* 3. What it would do */}
            <section className="rounded-card border border-line bg-white p-5">
              <h2 className="font-sans text-base font-medium">Backtest result</h2>
              {selected.backtest_summary ? (
                <BacktestFacts b={selected.backtest_summary} />
              ) : (
                <NotBacktested it={selected} />
              )}
            </section>

            {path && (
              <section className="rounded-card border border-line bg-white p-5">
                <h2 className="mb-6 font-sans text-base font-medium">Where this version stands</h2>
                <RulePathBranches path={path} />
              </section>
            )}

            {/* 4. Who has signed so far */}
            <section className="rounded-card border border-line bg-white p-5">
              <h2 className="font-sans text-base font-medium">Signatures</h2>
              <div className="mt-3 grid gap-3 md:grid-cols-3">
                {(Object.keys(LEG_NAME) as Leg[]).map((l) => (
                  <LegCard
                    key={l}
                    leg={l}
                    signature={signatureOf(selected, l)}
                    mine={l === leg}
                    me={user?.id}
                    closed={selected.gate2.status === 'rejected'}
                  />
                ))}
              </div>
            </section>

            {/* Shown only while this person's own leg is open */}
            {leg && !signed && selected.gate2.status === 'waiting' && (
              <section className="rounded-card border border-line bg-white p-4">
                <h2 className="font-sans text-base font-medium">Your decision ({LEG_NAME[leg]})</h2>
                <textarea
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  aria-label="Reason"
                  placeholder="A note if you sign. A reason if you reject."
                  rows={2}
                  className="mt-2 w-full rounded-chip border border-line px-3 py-2 text-sm text-ink"
                />
                <div className="mt-3 flex flex-wrap items-center gap-3">
                  <Btn kind="primary" busy={busy} onClick={() => void submit(selected, 'approve')}>
                    Sign the {LEG_NAME[leg]} leg
                  </Btn>
                  <select
                    aria-label="Rejection destination"
                    value={destination}
                    onChange={(e) => setDestination(e.target.value as Destination)}
                    className="h-9 rounded-chip border border-line bg-white px-2.5 text-xs text-ink"
                  >
                    {Object.entries(DESTINATIONS).map(([value, label]) => (
                      <option key={value} value={value}>{label}</option>
                    ))}
                  </select>
                  <Btn busy={busy} onClick={() => void submit(selected, 'reject')}>
                    Reject
                  </Btn>
                  {!selected.has_backtest && (
                    <span className="text-xs font-medium text-bad-ink">
                      Warning: no backtest result
                    </span>
                  )}
                </div>
              </section>
            )}
          </div>
        )}
      </Page>
    </Scene>
  );
}
