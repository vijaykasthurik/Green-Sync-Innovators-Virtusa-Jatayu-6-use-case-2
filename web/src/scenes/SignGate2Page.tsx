import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { api, isApiError } from '@/api/client';
import { useAuth } from '@/auth/AuthContext';
import { Scene } from '@/shell/Shell';
import { Btn, Chip, Label, Mono } from '@/ui/kit';

export interface Gate2WaitingItem {
  rule_id: string;
  version: number;
  status: string;
  dsl: string;
  live_dsl: string | null;
  live_version: number | null;
  action: string | null;
  subject: string | null;
  source_circular: string | null;
  source_quote: string | null;
  change_intent: string | null;
  finding_id?: string | null;
  source_run?: string | null;
  created_at: string;
  created_by: string;
  has_backtest: boolean;
  backtest_summary: Record<string, unknown> | null;
  gate2: {
    status: 'waiting' | 'passed' | 'rejected' | string;
    waiting_for?: string[];
    blocked_by_text?: string | null;
    signatures?: { leg: string; actor_name?: string; decision?: string; reason?: string }[];
  };
}

export function useGate2Waiting() {
  return useQuery<{ items: Gate2WaitingItem[] }>({
    queryKey: ['gate2-waiting'],
    queryFn: () => api<{ items: Gate2WaitingItem[] }>('/api/gate2/waiting'),
  });
}

export default function SignGate2Page() {
  const { user } = useAuth();
  const qc = useQueryClient();
  const params = useParams<{ rule?: string; version?: string }>();
  const q = useGate2Waiting();
  const [reason, setReason] = useState('');
  const [destination, setDestination] = useState<'draft' | 'rejected'>('draft');
  const [notice, setNotice] = useState<{ tone: 'ok' | 'bad'; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  const leg = user?.role === 'compliance' || user?.role === 'risk' || user?.role === 'it' ? user.role : null;
  const items = q.data?.items ?? [];
  const selected =
    params.rule && params.version
      ? items.find((it) => it.rule_id === params.rule && String(it.version) === params.version) ?? null
      : null;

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
          reason: reason.trim() || `${decision} by ${leg}`,
          destination: decision === 'reject' ? destination : null,
        },
      });
      setReason('');
      setNotice({
        tone: 'ok',
        text: `Recorded ${leg} ${decision === 'approve' ? 'signature' : 'rejection'} for ${item.rule_id} v${item.version}.`,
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
              Waiting for {leg ? `${leg} signature` : 'Gate 2 sign-off'}
            </h1>
            <p className="mt-1 text-sm text-ink-2">
              Review the rule change, the circular quote behind it, and the backtest result before signing your leg.
            </p>
          </div>
          {leg && <Chip s="ok">leg: {leg}</Chip>}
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

        {q.isLoading && <p className="text-sm text-ink-3">Loading drafts waiting for Gate 2…</p>}
        {q.isError && <p className="text-sm text-bad-ink">Could not load Gate 2 queue.</p>}

        {!q.isLoading && !q.isError && items.length === 0 && (
          <div className="rounded-card border border-line bg-white p-6 text-sm text-ink-2">
            Nothing is waiting for Gate 2 signature right now.
          </div>
        )}

        {items.length > 0 && !selected && (
          <div className="space-y-3">
            {items.map((it) => {
              const signedLegs = (it.gate2.signatures ?? [])
                .filter((s) => s.decision === 'approve')
                .map((s) => s.leg);
              const mySigned = leg != null && signedLegs.includes(leg);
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
                      <Chip s={mySigned ? 'ok' : 'warn'}>
                        {mySigned ? 'you signed' : 'waiting for you'}
                      </Chip>
                      {!it.has_backtest && <Chip s="bad">no backtest run</Chip>}
                    </div>
                    <p className="truncate text-xs text-ink-2">{it.subject ?? it.dsl}</p>
                    <p className="mono text-[11px] text-ink-3">
                      Signed: {signedLegs.join(', ') || 'none'} · Status: {it.status}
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
            </section>

            {/* 3. What it would do */}
            <section className="rounded-card border border-line bg-white p-4">
              <Label>3. Backtest result</Label>
              {selected.has_backtest ? (
                <pre className="mono mt-2 overflow-x-auto rounded-chip border border-line bg-mist/60 p-3 text-xs text-ink">
                  {JSON.stringify(selected.backtest_summary, null, 2)}
                </pre>
              ) : (
                <p className="mt-2 rounded-chip border border-bad-border bg-bad-bg px-3 py-2 text-xs font-medium text-bad-ink">
                  No backtest has been run for this version yet. You may still sign, but the historical impact is unknown.
                </p>
              )}
            </section>

            {/* 4. Who has signed so far */}
            <section className="rounded-card border border-line bg-white p-4">
              <Label>4. Signatures</Label>
              <p className="mono mt-2 text-xs text-ink-2">
                Signed legs:{' '}
                {(selected.gate2.signatures ?? [])
                  .filter((s) => s.decision === 'approve')
                  .map((s) => s.leg)
                  .join(', ') || 'none'}
              </p>
              <p className="mono mt-1 text-xs text-ink-3">
                Waiting for: {(selected.gate2.waiting_for ?? []).join(', ') || 'none'}
              </p>
            </section>

            {/* Action (only leg matching caller's role) */}
            {leg && (
              <section className="rounded-card border border-line bg-white p-4">
                <Label>Record {leg} decision</Label>
                <textarea
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  placeholder="Optional note for approval; required for rejection."
                  rows={2}
                  className="mt-2 w-full rounded-chip border border-line px-3 py-2 text-sm text-ink focus:border-black focus:outline-none"
                />
                <div className="mt-3 flex flex-wrap items-center gap-3">
                  <Btn kind="primary" busy={busy} onClick={() => void submit(selected, 'approve')}>
                    Sign {leg} leg
                  </Btn>
                  <select
                    aria-label="Rejection destination"
                    value={destination}
                    onChange={(e) => setDestination(e.target.value as 'draft' | 'rejected')}
                    className="h-9 rounded-chip border border-line bg-white px-2.5 text-xs text-ink"
                  >
                    <option value="draft">Send back to draft</option>
                    <option value="rejected">Reject version</option>
                  </select>
                  <Btn busy={busy} onClick={() => void submit(selected, 'reject')}>
                    Reject {leg} leg
                  </Btn>
                  {!selected.has_backtest && (
                    <span className="text-xs font-medium text-bad-ink">
                      Warning: no backtest recorded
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
