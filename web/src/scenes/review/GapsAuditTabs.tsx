import { Check, ChevronDown, ChevronRight, Copy, ScanLine, ShieldAlert, ShieldCheck } from 'lucide-react';
import { useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useRun } from '@/api/queries';
import { useAuditS, useGaps } from '@/api/studio';
import { fmtDateTime } from '@/lib/format';
import { humanClause, humanLabel } from '@/lib/labels';
import { inspectorUrl } from '@/lib/routes';
import { Empty, Failure, Label, Loading, Mono, useWait } from '@/ui/kit';

const TRIGGER_WORDS = /\b(must|shall|shall not|must not|prohibited|required|mandated|ensure|advised)\b/gi;

function HighlightTriggers({ text }: { text: string }) {
  const parts = text.split(TRIGGER_WORDS);
  return (
    <>
      {parts.map((part, i) =>
        i % 2 === 1 ? (
          <mark key={i} className="rounded bg-ivory-light px-1 font-medium text-ink underline decoration-warn decoration-2 underline-offset-2">
            {part}
          </mark>
        ) : (
          <span key={i}>{part}</span>
        ),
      )}
    </>
  );
}

export function GapsTab({ runId }: { runId: string }) {
  const nav = useNavigate();
  const run = useRun(runId);
  const g = useGaps(runId, run.data?.status);
  const wait = useWait(g.isLoading);
  if (wait) return <Loading wait={wait} label="Loading gaps" />;
  if (g.isError) return <Failure message={g.error.message} onRetry={() => void g.refetch()} />;
  const flagged = g.data?.flagged_clauses ?? [];
  const uncovered = (g.data as { uncovered_obligations?: number } | undefined)?.uncovered_obligations ?? 0;

  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="rounded-[12px] border border-line bg-white px-4 py-3">
          <p className="text-xs font-medium uppercase tracking-[0.06em] text-ink-3">
            Clauses with no obligation extracted
          </p>
          <p className="mt-1 font-mono text-2xl font-medium text-ink">{flagged.length}</p>
        </div>
        <div className="rounded-[12px] border border-line bg-white px-4 py-3">
          <p className="text-xs font-medium uppercase tracking-[0.06em] text-ink-3">
            Obligations with no policy or rule
          </p>
          <p className="mt-1 font-mono text-2xl font-medium text-ink">{uncovered}</p>
        </div>
      </div>
      <p className="text-sm text-ink-2">
        Clauses containing requirement language where neither the first reader (<Mono>a1</Mono>) nor the blind verifier (<Mono>a2</Mono>) extracted an obligation.
      </p>
      {flagged.length === 0 && <Empty title="Coverage check flagged no missed clauses in this run." />}
      {flagged.map((f, i) => {
        const pageNum = typeof f.page === 'number' ? f.page : null; // null: the check did not record the page
        const clauseStr = String(f.clause ?? '');
        const kindStr = String(f.kind ?? 'missed_requirement');
        const quoteStr = String(f.quote ?? '');
        return (
          <div key={i} className="rounded-[12px] border border-line bg-white p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2.5">
                <span className="inline-flex items-center gap-1.5 rounded-full border border-line bg-white px-2.5 py-0.5 text-xs font-medium text-ink">
                  <span className="h-2 w-2 rounded-full bg-warn" aria-hidden />
                  <span>{humanLabel(kindStr).label}</span>
                </span>
                <span className="text-sm font-medium text-ink" title={clauseStr}>{humanClause(clauseStr, pageNum)}</span>
                <Mono className="text-xs text-ink-3">page {String(f.page ?? '—')}</Mono>
              </div>
              {pageNum !== null && <button
                type="button"
                onClick={() => nav(inspectorUrl(runId, pageNum))}
                className="inline-flex items-center gap-1.5 text-xs font-medium text-black hover:underline"
              >
                <ScanLine className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden />
                <span>Open in Page inspector</span>
              </button>}
            </div>
            {quoteStr && (
              <p className="mt-3 text-sm leading-relaxed text-ink">
                “<HighlightTriggers text={quoteStr} />”
              </p>
            )}
            <div className="mt-3 text-xs text-ink-2">
              Missed by: <strong className="font-medium text-ink">a1 Extractor</strong> &amp; <strong className="font-medium text-ink">a2 Blind Verifier</strong>
            </div>
          </div>
        );
      })}
    </div>
  );
}

function stageGroup(actor: string, action: string): string {
  const a = `${actor} ${action}`.toLowerCase();
  if (a.includes('ingest') || a.includes('page') || a.includes('ocr')) return 'Track A · Ingest';
  if (a.includes('a1')) return 'a1 Extractor';
  if (a.includes('a2')) return 'a2 Blind Verifier';
  if (a.includes('c1') || a.includes('c2') || a.includes('c3')) return 'C1–C3 Verification';
  if (a.includes('a3') || a.includes('a4') || a.includes('a5') || a.includes('debate')) return 'a3–a5 Debate';
  if (a.includes('mid') || a.includes('coverage') || a.includes('gap')) return 'mid Gap Analyst';
  if (a.includes('c4') || a.includes('c5') || a.includes('compare')) return 'Comparisons';
  if (a.includes('intent') || a.includes('change')) return 'Change intents';
  return 'Pipeline & Audit';
}

export function AuditTab({ runId }: { runId: string }) {
  const a = useAuditS(runId);
  const [stageFilter, setStageFilter] = useState<string>('all');
  const [statusFilter, setStatusFilter] = useState<string>('all');
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>({});
  const [copiedSeal, setCopiedSeal] = useState<number | null>(null);

  const d = a.data;
  const wait = useWait(a.isLoading);
  const t0 = useMemo(() => (d?.events[0]?.ts ? Date.parse(d.events[0].ts) : 0), [d]);

  const grouped = useMemo(() => {
    if (!d) return [];
    const map = new Map<string, typeof d.events>();
    for (const ev of d.events) {
      const grp = stageGroup(ev.actor, ev.action);
      if (stageFilter !== 'all' && grp !== stageFilter) continue;
      if (statusFilter !== 'all' && ev.outcome !== statusFilter) continue;
      const arr = map.get(grp) ?? [];
      arr.push(ev);
      map.set(grp, arr);
    }
    return Array.from(map.entries());
  }, [d, stageFilter, statusFilter]);

  if (wait) return <Loading wait={wait} label="Loading audit trail" />;
  if (a.isError) return <Failure message={a.error.message} onRetry={() => void a.refetch()} />;
  if (!d) return null;

  const last6 = d.events.slice(-6);
  const allGroups = Array.from(new Set(d.events.map((e) => stageGroup(e.actor, e.action))));

  return (
    <div className="grid grid-cols-[minmax(0,1.45fr)_minmax(0,1fr)] items-start gap-4">
      {/* Left: Chain card + grouped event table */}
      <div className="flex flex-col gap-3">
        {/* Chain card */}
        <div className="rounded-[12px] border border-line bg-white p-4">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="flex items-center gap-3">
              {d.verified === false ? (
                <ShieldAlert className="h-6 w-6 text-bad" strokeWidth={1.5} />
              ) : (
                <ShieldCheck className="h-6 w-6 text-ok" strokeWidth={1.5} />
              )}
              <div>
                <div className="mono text-sm font-medium text-ink">
                  {d.verified ? 'verify_chain() = true' : d.verified === false ? `Chain broken at seq ${d.break_at_seq}` : 'No audit log yet'}
                </div>
                <Mono className="text-xs text-ink-2">
                  {d.event_count} events · SHA-256 linked{d.break_reason ? ` · ${d.break_reason}` : ''}
                </Mono>
              </div>
            </div>

            {/* Last 6 hash blocks visual */}
            <div className="flex items-center gap-1" aria-label="Last 6 audit hash blocks">
              {last6.map((ev, i) => (
                <span key={ev.seq} className="flex items-center gap-1">
                  {i > 0 && <span className="h-px w-2 bg-line-strong" aria-hidden />}
                  <span
                    title={`#${ev.seq} ${ev.seal}`}
                    className="mono rounded-md border border-line bg-ivory-light px-1.5 py-0.5 text-[10px] text-ink-2"
                  >
                    {ev.seal.slice(0, 6)}
                  </span>
                </span>
              ))}
            </div>
          </div>
        </div>

        {/* Filter bar + grouped table (all expanded by default, scrolls with page) */}
        <div className="rounded-[12px] border border-line bg-white">
          <div className="flex flex-wrap items-center gap-2 border-b border-line bg-ivory-light px-4 py-2.5">
            <select
              value={stageFilter}
              onChange={(e) => setStageFilter(e.target.value)}
              aria-label="Filter by stage"
              className="h-8 rounded-[8px] border border-line bg-white px-2 text-xs text-ink outline-none"
            >
              <option value="all">All stages ({d.events.length})</option>
              {allGroups.map((g) => <option key={g} value={g}>{g}</option>)}
            </select>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              aria-label="Filter by status"
              className="h-8 rounded-[8px] border border-line bg-white px-2 text-xs text-ink outline-none"
            >
              <option value="all">All outcomes</option>
              {Array.from(new Set(d.events.map((e) => e.outcome))).map((o) => (
                <option key={o} value={o}>{o}</option>
              ))}
            </select>
          </div>

          <div>
            {grouped.map(([grp, evs]) => {
              const isCollapsed = collapsed[grp] ?? false;
              return (
                <div key={grp} className="border-b border-hair last:border-b-0">
                  <button
                    type="button"
                    onClick={() => setCollapsed((prev) => ({ ...prev, [grp]: !isCollapsed }))}
                    className="flex w-full items-center justify-between bg-ivory-light px-4 py-2 text-left text-xs font-medium text-ink hover:bg-mist"
                  >
                    <span className="flex items-center gap-1.5">
                      {isCollapsed ? <ChevronRight className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
                      {grp}
                    </span>
                    <Mono className="text-ink-3">{evs.length}</Mono>
                  </button>
                  {!isCollapsed && (
                    <ol className="mono text-[11px]">
                      {evs.map((e) => {
                        const relSec = t0 ? ((Date.parse(e.ts) - t0) / 1000).toFixed(1) : '0.0';
                        const isFail = e.outcome === 'failed' || e.outcome === 'error';
                        return (
                          <li
                            key={e.seq}
                            className="grid grid-cols-[44px_64px_92px_minmax(0,1fr)_100px_96px] items-center gap-2 border-t border-hair px-4 py-1.5"
                            title={e.what}
                          >
                            <span className="text-ink-3">#{e.seq}</span>
                            <span className="text-ink-3" title={fmtDateTime(e.ts)}>+{relSec}s</span>
                            <span className="truncate text-ink-2">{e.actor}</span>
                            <span className="truncate text-ink">{e.action}</span>
                            <span className="flex items-center gap-1.5 truncate text-ink-2">
                              {isFail && <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-bad" aria-hidden />}
                              <span className="truncate">{e.outcome}</span>
                            </span>
                            <button
                              type="button"
                              onClick={() => {
                                void navigator.clipboard?.writeText(e.seal);
                                setCopiedSeal(e.seq);
                                window.setTimeout(() => setCopiedSeal(null), 1200);
                              }}
                              title={`Copy hash: ${e.seal}`}
                              className="inline-flex items-center gap-1 truncate text-ink-3 hover:text-ink"
                            >
                              {copiedSeal === e.seq ? <Check className="h-3 w-3 text-ok" /> : <Copy className="h-3 w-3" />}
                              <span>{e.seal.slice(0, 8)}</span>
                            </button>
                          </li>
                        );
                      })}
                    </ol>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      </div>

      {/* Right: Decisions & user actions timeline (sticky) */}
      <div className="sticky top-[136px] flex flex-col self-start rounded-[12px] border border-line bg-white">
        <div className="border-b border-line px-5 py-3.5">
          <Label>Decisions &amp; user actions</Label>
          <Mono className="mt-0.5 block text-xs text-ink-2">
            user_actions.jsonl · {d.user_actions_verified ? 'verified ✓' : 'unverified'}
          </Mono>
        </div>
        <div className="p-5">
          {d.user_actions.length === 0 ? (
            <Empty title="No user actions recorded for this run." />
          ) : (
            <ol className="relative space-y-4 border-l border-line pl-5">
              {d.user_actions.map((u, i) => (
                <li key={i} className="relative">
                  <span className="absolute -left-[25px] top-1.5 h-2.5 w-2.5 rounded-full border-2 border-ink bg-white" aria-hidden />
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-medium text-ink">{humanLabel(u.action).label}</span>
                    <span className="inline-flex items-center gap-1 text-xs text-ink-2">
                      <Check className="h-3.5 w-3.5 text-ok" />
                      Verified
                    </span>
                  </div>
                  <div className="mt-0.5 text-xs text-ink-2">{u.user} · {fmtDateTime(u.ts)}</div>
                  {u.detail && <Mono className="mt-1 block text-[11px] text-ink-3">{u.detail}</Mono>}
                </li>
              ))}
            </ol>
          )}
        </div>
      </div>
    </div>
  );
}
