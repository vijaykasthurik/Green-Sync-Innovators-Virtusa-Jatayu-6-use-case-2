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
import { Btn, Chip, Label, Loading, Mono, useWait } from '@/ui/kit';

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
      className={mine ? 'rounded-card border-2 border-black bg-white p-4' : 'rounded-card border border-line bg-mist/60 p-4'}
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
  const waitingForMe = items.filter((it) => leg && it.gate2.waiting_for?.includes(leg)).length;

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
      <div className="mx-auto max-w-[1160px] space-y-5 px-6 py-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="font-display text-2xl font-medium tracking-[-0.02em] text-ink">
              {leg ? `${LEG_NAME[leg]} sign-off` : 'Gate 2 sign-off'}
            </h1>
            <p className="mt-1 text-sm text-ink-2">
              {leg && q.data && (waitingForMe === 1 ? '1 rule waits for your signature. ' : `${waitingForMe} rules wait for your signature. `)}
              You sign the {leg ? LEG_NAME[leg] : ''} leg only. Two other people sign the other two.
            </p>
          </div>
        </div>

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

        {wait && <Loading wait={wait} label="Loading drafts waiting for Gate 2" size="small" />}
        {!wait && q.isError && <p className="text-sm text-bad-ink">Could not load Gate 2 queue.</p>}

        {!wait && !q.isError && items.length === 0 && (
          <div className="rounded-card border border-line bg-white p-6 text-sm text-ink-2">
            No rule is waiting for signatures right now.
          </div>
        )}

        {!wait && q.data && params.rule && !selected && (
          <p className="text-sm text-ink-2">
            {params.rule} v{params.version} is not waiting for signatures any more. The open ones are listed here.
          </p>
        )}

        {items.length > 0 && !selected && (
          <div className="space-y-3">
            {items.map((it) => {
              const mine = leg ? signatureOf(it, leg) : undefined;
              const rejected = it.gate2.status === 'rejected';
              return (
                <div
                  key={`${it.rule_id}:${it.version}`}
                  className="flex flex-wrap items-center justify-between gap-4 rounded-card border border-line bg-white p-4"
                >
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <Mono className="text-sm font-medium text-ink">
                        {it.rule_id} v{it.version}
                      </Mono>
                      <Chip s={rejected ? 'bad' : mine ? 'ok' : 'warn'}>
                        {rejected
                          ? 'rejected'
                          : mine
                            ? `your leg is signed${mine.actor === user?.id ? '' : ` by ${mine.actor_name}`}`
                            : 'waiting for you'}
                      </Chip>
                      {!it.has_backtest && <Chip s="bad">{it.backtest_refused ? 'backtest gave no result' : 'no backtest run'}</Chip>}
                    </div>
                    <p className="truncate text-xs text-ink-2">{it.subject ?? it.dsl}</p>
                    <p className="text-xs text-ink-2">
                      {rejected
                        ? it.gate2.blocked_by_text
                        : `Still missing: ${(it.gate2.waiting_for ?? []).map((l) => LEG_NAME[l]).join(', ')}`}
                    </p>
                  </div>
                  <Link
                    to={`/sign/${encodeURIComponent(it.rule_id)}/${it.version}`}
                    className="rounded-chip border border-line bg-mist px-3 py-1.5 text-xs font-medium text-ink hover:border-line-strong"
                  >
                    Open for review
                  </Link>
                </div>
              );
            })}
          </div>
        )}

        {selected && (
          <div className="space-y-4">
            <Link to="/sign" className="text-xs text-ink-2 underline hover:text-ink">
              ← Back to waiting list
            </Link>

            {/* 1. What changes */}
            <section className="rounded-card border border-line bg-white p-4">
              <Label>1. What changes</Label>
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
            <section className="rounded-card border border-line bg-white p-4">
              <Label>2. Why (circular source)</Label>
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
            <section className="rounded-card border border-line bg-white p-4">
              <Label>3. Backtest result</Label>
              {selected.backtest_summary ? (
                <BacktestFacts b={selected.backtest_summary} />
              ) : selected.backtest_refused ? (
                <p className="mt-2 rounded-chip border border-bad-border bg-bad-bg px-3 py-2 text-xs font-medium text-bad-ink">
                  The backtest was run and gave no result: {selected.backtest_refused}
                </p>
              ) : (
                <p className="mt-2 rounded-chip border border-bad-border bg-bad-bg px-3 py-2 text-xs font-medium text-bad-ink">
                  No backtest has been run for this version yet. You may still sign, but the historical impact is unknown.
                </p>
              )}
            </section>

            {/* 4. Who has signed so far */}
            <section className="rounded-card border border-line bg-white p-4">
              <Label>4. Signatures</Label>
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
                <Label>Your decision ({LEG_NAME[leg]})</Label>
                <textarea
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  aria-label="Reason"
                  placeholder="Optional note for approval; required for rejection."
                  rows={2}
                  className="mt-2 w-full rounded-chip border border-line px-3 py-2 text-sm text-ink focus:border-black focus:outline-none"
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
      </div>
    </Scene>
  );
}
