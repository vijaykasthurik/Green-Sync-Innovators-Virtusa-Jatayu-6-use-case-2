import clsx from 'clsx';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import { Check, EyeOff, FileText, ShieldAlert, X } from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { pageImage, useChangesS, useObligations, usePagesTable } from '@/api/studio';
import type { Obligation, PageRow, RunSummary, UiEvent } from '@/api/types';
import type { AgentRecord } from '@/lib/agentRegistry';
import { fmtClock } from '@/lib/format';
import { EASE } from '@/lib/motion';
import type { LiveState } from '@/lib/runState';
import { PALETTE } from '@/theme/palette';
import { Btn, Chip, Failure, Glass, Label, Mono } from '@/ui/kit';

function fmtShortTime(ts: string): string {
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return ts;
  const hh = String(d.getHours()).padStart(2, '0');
  const mm = String(d.getMinutes()).padStart(2, '0');
  const ss = String(d.getSeconds()).padStart(2, '0');
  const ms = String(d.getMilliseconds()).padStart(3, '0');
  return `${hh}:${mm}:${ss}.${ms}`;
}

function eventNameColor(status: string): string {
  if (status === 'failed' || status === 'error') return 'text-bad';
  if (status === 'warning' || status === 'warn') return 'text-warn';
  if (status === 'done' || status === 'ok' || status === 'succeeded') return 'text-ok';
  return 'text-brand-600';
}

/** Convert raw ids like "UPLOAD-8a7eef59::annex-summary-of-changes" into human labels. */
export function humanLocation(rawId: string | null | undefined, page: number | null | undefined): { label: string; raw: string | null } {
  const parts: string[] = [];
  if (rawId) {
    let clean = rawId;
    const idx = clean.indexOf('::');
    if (idx !== -1) clean = clean.slice(idx + 2);
    clean = clean.replace(/[-_]+/g, ' ').trim();
    if (clean) {
      clean = clean.charAt(0).toUpperCase() + clean.slice(1);
      parts.push(clean);
    }
  }
  if (page != null) parts.push(`page ${page}`);
  return {
    label: parts.join(' · ') || 'Pipeline',
    raw: rawId ?? null,
  };
}

const MIN_TICKER_DWELL_MS = 350;

/** Single-line queued log ticker: 48px row, >=350ms dwell per event, 160ms slide transition, never drops events. */
export function SingleLineTicker({ events, frozen, onViewLogs }: { events: UiEvent[]; frozen: boolean; onViewLogs: () => void }) {
  const reducedMotion = useReducedMotion();
  const [displayed, setDisplayed] = useState<UiEvent | null>(() => events[events.length - 1] ?? null);
  const displayedRef = useRef<UiEvent | null>(displayed);
  displayedRef.current = displayed;
  const queueRef = useRef<UiEvent[]>([]);
  const lastSeqRef = useRef<number>(events[events.length - 1]?.seq ?? 0);
  const shownAtRef = useRef<number>(Date.now());
  const timerRef = useRef<number | null>(null);

  useEffect(() => {
    const fresh = events.filter((e) => e.seq > lastSeqRef.current);
    if (!fresh.length) return;
    lastSeqRef.current = fresh[fresh.length - 1]?.seq ?? lastSeqRef.current;
    queueRef.current.push(...fresh);

    const scheduleNext = () => {
      if (timerRef.current != null) return;
      const elapsed = Date.now() - shownAtRef.current;
      const delay = Math.max(0, MIN_TICKER_DWELL_MS - elapsed);
      timerRef.current = window.setTimeout(() => {
        timerRef.current = null;
        const next = queueRef.current.shift();
        if (!next) return;
        shownAtRef.current = Date.now();
        displayedRef.current = next;
        setDisplayed(next);
        if (queueRef.current.length > 0) scheduleNext();
      }, delay);
    };

    if (!displayedRef.current) {
      const first = queueRef.current.shift();
      if (first) {
        shownAtRef.current = Date.now();
        displayedRef.current = first;
        setDisplayed(first);
      }
    }
    if (queueRef.current.length > 0) {
      scheduleNext();
    }
  }, [events, frozen]);

  useEffect(() => {
    return () => {
      if (timerRef.current != null) window.clearTimeout(timerRef.current);
    };
  }, []);

  const active = displayed ?? events[events.length - 1] ?? null;
  const fullText = active ? `${fmtShortTime(active.ts)}  ${active.kind}  ${active.message}` : 'Waiting for events…';

  return (
    <div
      data-workbench-ticker="true"
      className="flex h-12 min-h-0 items-center justify-between gap-4 overflow-hidden border-t border-line bg-surface-subtle/90 px-5"
    >
      <div className="relative flex h-6 min-w-0 flex-1 items-center overflow-hidden" title={fullText}>
        {active ? (
          reducedMotion ? (
            <div data-ticker-line="true" className="mono flex w-full items-center gap-2.5 truncate text-[13px] leading-6">
              <span className="shrink-0 text-ink-3">{fmtShortTime(active.ts)}</span>
              <span className={clsx('shrink-0 font-medium', eventNameColor(active.status))}>{active.kind}</span>
              <span className="min-w-0 truncate text-ink-2">{active.message}</span>
            </div>
          ) : (
            <AnimatePresence initial={false}>
              <motion.div
                key={active.seq}
                data-ticker-line="true"
                initial={{ y: '100%', opacity: 0 }}
                animate={{ y: '0%', opacity: 1 }}
                exit={{ y: '-100%', opacity: 0 }}
                transition={{ duration: 0.16, ease: 'easeOut' }}
                className="mono absolute inset-0 flex items-center gap-2.5 truncate text-[13px] leading-6"
              >
                <span className="shrink-0 text-ink-3">{fmtShortTime(active.ts)}</span>
                <span className={clsx('shrink-0 font-medium', eventNameColor(active.status))}>{active.kind}</span>
                <span className="min-w-0 truncate text-ink-2">{active.message}</span>
              </motion.div>
            </AnimatePresence>
          )
        ) : (
          <div data-ticker-line="true" className="mono truncate text-[13px] leading-6 text-ink-3">
            Waiting for events…
          </div>
        )}
      </div>
      <Btn size="sm" kind="solid" className="shrink-0" onClick={onViewLogs}>
        View logs
      </Btn>
    </div>
  );
}

// ------------------------------------------------------------------ Per-agent visuals

function IngestWorkbench({ runId, state, pages }: { runId: string; state: LiveState; pages: PageRow[] }) {
  const reducedMotion = useReducedMotion();
  const activePage = state.pages.find((p) => p.ocr === 'running')?.page ?? state.pages.filter((p) => p.read).slice(-1)[0]?.page ?? 1;
  const pageTile = state.pages[activePage - 1];
  const row = pages.find((r) => r.page === activePage);
  const isOcr = pageTile?.kind === 'scanned' || pageTile?.kind === 'mixed' || pageTile?.ocr === 'running';

  return (
    <div className="h-full min-h-0 overflow-hidden">
      <div className="grid h-full min-h-0 grid-cols-[minmax(0,1fr)_240px] gap-4 overflow-hidden">
        {/* Page image + OCR regions + scan line */}
        <div className="flex h-full min-h-0 items-center justify-center overflow-hidden rounded-[12px] border border-line bg-surface-subtle p-3">
          <div
            data-ocr-preview="true"
            className="relative h-full max-h-full max-w-full overflow-hidden rounded-[12px] shadow-card"
            style={{ aspectRatio: '612 / 792' }}
          >
            <img
              src={pageImage(runId, activePage, 130)}
              alt={`Page ${activePage}`}
              className="h-full w-full bg-white object-contain"
            />
            {row && row.ocr_regions.length > 0 && (
              <svg viewBox="0 0 612 792" className="pointer-events-none absolute inset-0 h-full w-full" aria-hidden>
                {row.ocr_regions.map((r, i) => {
                  const [x0 = 0, y0 = 0, x1 = 0, y1 = 0] = r;
                  return (
                    <rect
                      key={i}
                      x={x0}
                      y={y0}
                      width={Math.max(0, x1 - x0)}
                      height={Math.max(0, y1 - y0)}
                      fill="none"
                      stroke={PALETTE.danger}
                      strokeWidth={2}
                      strokeDasharray="6 4"
                    />
                  );
                })}
              </svg>
            )}
            {isOcr && !reducedMotion && (
              <motion.div
                data-ocr-scan="true"
                className="pointer-events-none absolute inset-x-0 h-6 bg-gradient-to-b from-transparent via-bad/25 to-transparent"
                initial={{ top: '2%' }}
                animate={{ top: ['2%', '80%', '2%'] }}
                transition={{ duration: 2.2, repeat: Infinity, ease: 'easeInOut' }}
                aria-hidden
              />
            )}
          </div>
        </div>

        {/* Right diagnostics */}
        <div
          data-pages-panel="true"
          className="flex min-h-0 flex-col justify-between gap-3 overflow-hidden rounded-card border border-line bg-white p-4"
        >
          <div className="scroll-panel min-h-0 space-y-3 pr-1">
            <Label>Page {activePage}{state.totalPages ? ` / ${state.totalPages}` : ''}</Label>
            <div className="flex flex-wrap gap-1.5">
              <Chip s={isOcr ? 'bad' : 'ok'} mono dashed={isOcr}>
                route={pageTile?.kind ?? 'reading'}
              </Chip>
              {row && <Chip s="idle" mono>char_count={row.signals.char_count}</Chip>}
              {pageTile?.confidence != null && <Chip s="info" mono>conf={pageTile.confidence.toFixed(3)}</Chip>}
            </div>
            {row?.reason && <p className="text-xs text-ink-2">reason: {row.reason}</p>}
            {state.clauses != null && (
              <div className="rounded-chip border border-line bg-surface-subtle p-2.5 text-xs">
                <Mono className="text-ink">clauses segmented: {state.clauses}</Mono>
              </div>
            )}
          </div>

          {/* Page strip */}
          <div className="shrink-0">
            <Label className="mb-2">Pages</Label>
            <div className="flex flex-wrap gap-1.5">
              {state.pages.map((p) => (
                <span
                  key={p.page}
                  title={`Page ${p.page} · ${p.kind}`}
                  className={clsx(
                    'mono flex h-7 w-6 items-center justify-center rounded-md border text-[11px]',
                    p.page === activePage && 'ring-2 ring-brand-500',
                    !p.read ? 'border-hair bg-white text-ink-3' : p.kind === 'scanned' || p.kind === 'mixed' ? 'border-dashed border-bad bg-bad-bg text-bad-ink' : 'border-ok bg-ok-bg text-ok-ink',
                  )}
                >
                  {p.page}
                </span>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

function ExtractorWorkbench({
  slot,
  state,
  obligations,
}: {
  slot: 'a1' | 'a2';
  state: LiveState;
  obligations: Obligation[];
}) {
  const reducedMotion = useReducedMotion();
  const isBlind = slot === 'a2';
  const quotes = state.requirements.filter((r) => (slot === 'a1' ? r.first : r.second));
  const items = obligations.length ? obligations : null;

  return (
    <div className="grid h-full min-h-0 grid-cols-[minmax(0,1.25fr)_minmax(0,0.9fr)] gap-4 overflow-hidden">
      {/* Left: Clause / quote text with marker sweep highlights */}
      <div className="scroll-panel min-h-0 overflow-x-hidden rounded-card border border-line bg-white p-5">
        <Label className="mb-3">{isBlind ? 'Source text (independent read)' : 'Source text & extracted quotes'}</Label>
        <div className="max-w-[72ch] space-y-3 text-[16px] leading-[1.7] text-ink">
          {quotes.length === 0 && (
            <p className="text-sm italic text-ink-3">Reading clauses and extracting obligations…</p>
          )}
          {quotes.map((q) => (
            <div key={q.key} className="rounded-chip border border-hair bg-surface-subtle/50 p-3">
              <div className="mb-1 flex items-center gap-2">
                <span className="mono text-xs font-medium text-ink-2">{humanLocation(q.clause, null).label}</span>
                <Chip s={q.found ? 'ok' : 'bad'} mono>{q.found ? 'grounded' : 'ungrounded'}</Chip>
              </div>
              <motion.mark
                initial={reducedMotion ? false : { backgroundSize: '0% 100%' }}
                animate={{ backgroundSize: '100% 100%' }}
                transition={{ duration: reducedMotion ? 0.001 : 0.4, ease: EASE }}
                style={{
                  backgroundImage: isBlind
                    ? 'linear-gradient(120deg, rgba(6,182,212,0.18), rgba(6,182,212,0.18))'
                    : 'linear-gradient(120deg, rgba(37,99,235,0.16), rgba(37,99,235,0.16))',
                  backgroundRepeat: 'no-repeat',
                }}
                className="rounded px-1 text-ink"
              >
                “{q.quote}”
              </motion.mark>
            </div>
          ))}
        </div>
      </div>

      {/* Right: Found list (or frosted veil for a2 blind verifier) */}
      <div className="relative flex min-h-0 flex-col overflow-hidden rounded-card border border-line bg-surface-subtle/60 p-4">
        {isBlind && (
          <div className="mb-3 flex items-center gap-2 rounded-chip border border-line bg-white/85 px-3 py-2 text-xs text-ink-2 backdrop-blur-md">
            <EyeOff className="h-3.5 w-3.5 text-cyan-500" />
            <span className="font-medium">a1 output hidden</span>
            <span className="text-ink-3">· blind verification</span>
          </div>
        )}
        <Label className="mb-2">{isBlind ? `a2 found (${quotes.length})` : `Found (${quotes.length})`}</Label>
        <div className="scroll-panel min-h-0 flex-1 space-y-2 pr-1">
          {(items ? items.slice(0, quotes.length || items.length) : quotes).map((it, idx) => {
            const isOb = 'id' in it;
            return (
              <motion.div
                key={isOb ? it.id : it.key}
                initial={reducedMotion ? false : { opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: reducedMotion ? 0.001 : 0.25, delay: Math.min(idx * 0.04, 0.2) }}
                className="rounded-chip border border-line bg-white p-2.5 text-xs shadow-card"
              >
                {isOb ? (
                  <>
                    <div className="mono font-medium text-brand-700">{it.action ?? it.id}</div>
                    <div className="mt-0.5 truncate text-ink">{it.subject ?? it.quote}</div>
                  </>
                ) : (
                  <>
                    <div className="mono font-medium text-ink-2">{humanLocation(it.clause, null).label}</div>
                    <div className="mt-0.5 line-clamp-2 text-ink">“{it.quote}”</div>
                  </>
                )}
              </motion.div>
            );
          })}
        </div>
      </div>
    </div>
  );
}

function ComparatorWorkbench({ state }: { state: LiveState }) {
  const firstQuotes = state.requirements.filter((r) => r.first);
  const secondQuotes = state.requirements.filter((r) => r.second);
  return (
    <div className="flex h-full min-h-0 flex-col gap-3 overflow-hidden">
      <div className="flex shrink-0 flex-wrap items-center gap-2">
        <Chip s={state.readersAgree ? 'ok' : 'warn'} mono>
          agreed: {state.agreed ?? 0}
        </Chip>
        <Chip s="warn" mono>disputed: {state.needsReview.length}</Chip>
        <Chip s={state.setAside > 0 ? 'bad' : 'ok'} mono>quarantined: {state.setAside}</Chip>
        {state.coverage.done && <Chip s="info" mono>gap flags: {state.coverage.flagged}</Chip>}
      </div>
      <div className="grid min-h-0 flex-1 grid-cols-2 gap-4 overflow-hidden">
        <div className="scroll-panel rounded-card border border-line bg-white p-4">
          <Label className="mb-2">a1 Extractor ({firstQuotes.length})</Label>
          <div className="space-y-2">
            {firstQuotes.map((q) => (
              <div key={q.key} className="rounded-chip border border-hair bg-surface-subtle/50 p-2.5 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="mono text-ink-2">{humanLocation(q.clause, null).label}</span>
                  {q.found ? <Check className="h-3.5 w-3.5 text-ok-ink" /> : <X className="h-3.5 w-3.5 text-bad-ink" />}
                </div>
                <p className="mt-1 text-ink">“{q.quote}”</p>
              </div>
            ))}
          </div>
        </div>
        <div className="scroll-panel rounded-card border border-line bg-white p-4">
          <Label className="mb-2">a2 Blind Verifier ({secondQuotes.length})</Label>
          <div className="space-y-2">
            {secondQuotes.map((q) => (
              <div key={q.key} className="rounded-chip border border-hair bg-surface-subtle/50 p-2.5 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="mono text-ink-2">{humanLocation(q.clause, null).label}</span>
                  {q.found ? <Check className="h-3.5 w-3.5 text-ok-ink" /> : <X className="h-3.5 w-3.5 text-bad-ink" />}
                </div>
                <p className="mt-1 text-ink">“{q.quote}”</p>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

function DebateWorkbench({ state, events }: { state: LiveState; events: UiEvent[] }) {
  const latest = state.debates[state.debates.length - 1];
  const advEv = [...events].reverse().find((e) => e.kind === 'advocate_done' && (!latest || e.clause === latest.ref));
  const chlEv = [...events].reverse().find((e) => e.kind === 'challenger_done' && (!latest || e.clause === latest.ref));
  const rulEv = [...events].reverse().find((e) => e.kind === 'ruling' && (!latest || e.clause === latest.ref));
  const advArg = typeof (advEv?.detail as Record<string, unknown> | undefined)?.argument === 'string'
    ? String((advEv?.detail as Record<string, unknown>).argument)
    : null;
  const chlArg = typeof (chlEv?.detail as Record<string, unknown> | undefined)?.argument === 'string'
    ? String((chlEv?.detail as Record<string, unknown>).argument)
    : null;
  const reasoning = typeof (rulEv?.detail as Record<string, unknown> | undefined)?.reasoning === 'string'
    ? String((rulEv?.detail as Record<string, unknown>).reasoning)
    : null;

  return (
    <div className="flex h-full min-h-0 flex-col gap-3 overflow-hidden">
      {latest?.ruling && (
        <div className="shrink-0 rounded-card border border-brand-100 bg-brand-50 px-4 py-2.5 text-sm">
          <div className="flex items-center gap-2">
            <Chip s={latest.ruling === 'applies' ? 'ok' : latest.ruling === 'does_not_apply' ? 'bad' : 'warn'} mono>
              {latest.ruling}
            </Chip>
            {latest.confidence != null && <Mono className="text-xs text-ink-2">conf={latest.confidence.toFixed(2)}</Mono>}
          </div>
          {reasoning && <p className="mt-1 text-xs text-ink-2">{reasoning}</p>}
        </div>
      )}
      <div className="grid min-h-0 flex-1 grid-cols-2 gap-4 overflow-hidden">
        <div className="scroll-panel rounded-card border border-ok-border/60 bg-ok-bg/30 p-4">
          <Label className="mb-2 text-ok-ink">For · a3 Advocate</Label>
          <p className="text-[15px] leading-relaxed text-ink">
            {advArg ?? (latest?.advocate === 'working' ? 'Building argument why the obligation applies…' : latest?.advocate === 'done' ? 'Argument submitted.' : 'Waiting…')}
          </p>
        </div>
        <div className="scroll-panel rounded-card border border-warn-border/70 bg-warn-bg/30 p-4">
          <Label className="mb-2 text-warn-ink">Against · a4 Challenger</Label>
          <p className="text-[15px] leading-relaxed text-ink">
            {chlArg ?? (latest?.challenger === 'working' ? 'Testing exceptions and scope limits…' : latest?.challenger === 'done' ? 'Counterargument submitted.' : 'Waiting…')}
          </p>
        </div>
      </div>
    </div>
  );
}

function CompareWorkbench({ state }: { state: LiveState }) {
  const pairs: { key: string; label: string; st: LiveState['pairs']['circular_policy'] }[] = [
    { key: 'circular_policy', label: 'Circular ↔ Policy', st: state.pairs.circular_policy },
    { key: 'circular_rule', label: 'Circular ↔ Rule', st: state.pairs.circular_rule },
    { key: 'policy_rule', label: 'Policy ↔ Rule', st: state.pairs.policy_rule },
  ];
  return (
    <div className="flex h-full min-h-0 flex-col justify-center gap-4">
      <div className="grid grid-cols-3 gap-4">
        {['Circular', 'Bank Policy', 'System Rules'].map((doc) => (
          <div key={doc} className="rounded-card border border-line bg-white p-4 text-center shadow-card">
            <FileText className="mx-auto h-6 w-6 text-brand-600" strokeWidth={1.5} />
            <div className="mt-2 text-sm font-medium text-ink">{doc}</div>
          </div>
        ))}
      </div>
      <div className="space-y-2">
        {pairs.map(({ key, label, st }) => (
          <div key={key} className="flex items-center justify-between rounded-card border border-line bg-white px-4 py-3 text-sm">
            <span className="font-medium text-ink">{label}</span>
            {st.compared === 0 ? (
              <Chip s="idle" dashed mono>{st.reasons[0] ?? 'not_compared'}</Chip>
            ) : st.differences > 0 ? (
              <Chip s="bad" mono>{st.differences} diff · {st.compared} compared</Chip>
            ) : (
              <Chip s="ok" mono>[] no difference · {st.compared} compared</Chip>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

function IntentsWorkbench({ runId, state, status }: { runId: string; state: LiveState; status: string }) {
  const changes = useChangesS(status === 'done' ? runId : undefined, status === 'done' ? 'succeeded' : undefined);
  return (
    <div className="scroll-panel h-full space-y-2.5 pr-1">
      {changes.data?.items.length ? (
        changes.data.items.map((c) => (
          <div key={c.id} className="rounded-card border border-line bg-white p-4 shadow-card">
            <div className="flex items-center gap-2">
              <Chip s="info" mono>{c.type_label ?? c.type}</Chip>
              <Mono className="text-xs text-ink-2">{c.id}</Mono>
              <Chip s="warn" mono>human_review_required</Chip>
            </div>
            {c.why && <p className="mt-2 text-sm text-ink">{c.why}</p>}
          </div>
        ))
      ) : (
        state.changes.map((c) => (
          <div key={c.seq} className="rounded-card border border-line bg-white p-4 shadow-card">
            <div className="flex items-center gap-2">
              <Chip s="info" mono>{c.types.join(', ') || 'change_intent'}</Chip>
              <Mono className="text-xs text-ink-2">{c.ref}</Mono>
              <Chip s="warn" mono>human_review_required=true</Chip>
            </div>
          </div>
        ))
      )}
    </div>
  );
}

function GapWorkbench({ state, events }: { state: LiveState; events: UiEvent[] }) {
  const cov = [...events].reverse().find((e) => e.kind === 'coverage_checked');
  const clauses = ((cov?.detail as Record<string, unknown> | undefined)?.clauses as string[] | undefined) ?? [];
  return (
    <div className="scroll-panel h-full space-y-2 pr-1">
      <div className="flex items-center gap-2">
        <Chip s={state.coverage.flagged > 0 ? 'warn' : 'ok'} mono>
          flagged: {state.coverage.flagged}
        </Chip>
      </div>
      {clauses.map((c, i) => (
        <div key={i} className="rounded-card border border-warn-border bg-warn-bg/50 px-3 py-2 text-sm text-ink">
          <Mono className="text-xs text-warn-ink">{humanLocation(c, null).label}</Mono>
        </div>
      ))}
      {clauses.length === 0 && (
        <p className="text-sm text-ink-2">Scanning clauses for unextracted requirement language…</p>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ Single Workbench Pane

function WorkbenchPane({
  agent,
  runId,
  run,
  state,
  events,
  pages,
  obligations,
  now,
  onViewLogs,
}: {
  agent: AgentRecord;
  runId: string;
  run: RunSummary | undefined;
  state: LiveState;
  events: UiEvent[];
  pages: PageRow[];
  obligations: Obligation[];
  now: number;
  onViewLogs: () => void;
}) {
  const isRunning = agent.status === 'running';
  const isDone = agent.status === 'completed';
  const isFailed = agent.status === 'failed';
  const elapsedSec = agent.startedAt
    ? Math.max(0, ((agent.endedAt ? Date.parse(agent.endedAt) : now) - Date.parse(agent.startedAt)) / 1000)
    : 0;

  const loc = humanLocation(agent.lastEvent?.clause, agent.lastEvent?.page);
  const agentEvents = useMemo(
    () => events.filter((e) => e.role === agent.slot || e.stage === agent.slot || (agent.slot === 'ingest' && e.stage === 'read') || (agent.slot === 'a1' && e.stage === 'find') || (agent.slot === 'a2' && e.stage === 'check') || (agent.slot === 'C3' && e.stage === 'readers') || (['a3', 'a4', 'a5'].includes(agent.slot) && e.stage === 'opinion')),
    [events, agent.slot],
  );

  return (
    <Glass
      data-workbench-pane="true"
      className="grid h-full min-h-0 grid-rows-[56px_minmax(0,1fr)_48px] overflow-hidden border-line/80 bg-white/90 shadow-lift"
    >
      {/* 56px top strip */}
      <div className="flex h-14 items-center justify-between gap-3 border-b border-line bg-white/80 px-5">
        <div className="flex min-w-0 items-center gap-2.5">
          <span className="mono rounded-md border border-brand-100 bg-brand-50 px-2 py-0.5 text-xs font-medium text-brand-700">
            {agent.slot}
          </span>
          <span className="truncate text-sm font-medium text-ink">{agent.role}</span>
          <Chip s={isDone ? 'ok' : isFailed ? 'bad' : 'live'} mono>
            {isDone ? 'COMPLETED' : isFailed ? 'FAILED' : 'RUNNING'}
          </Chip>
          <Mono className="text-xs text-ink-2">{fmtClock(elapsedSec)}</Mono>
        </div>
        <span className="truncate text-xs text-ink-2" title={loc.raw ?? undefined}>
          {loc.label}
        </span>
      </div>

      {/* Main visual area */}
      <div data-workbench-body="true" className="min-h-0 overflow-hidden p-5">
        {isFailed && (
          <div className="mb-3">
            <Failure message={run?.error?.message ?? agent.description ?? 'Agent failed'} detail={run?.error?.technical ?? null} />
          </div>
        )}
        {agent.slot === 'ingest' && <IngestWorkbench runId={runId} state={state} pages={pages} />}
        {(agent.slot === 'a1' || agent.slot === 'a2') && (
          <ExtractorWorkbench slot={agent.slot} state={state} obligations={obligations} />
        )}
        {agent.slot === 'C3' && <ComparatorWorkbench state={state} />}
        {(['a3', 'a4', 'a5'].includes(agent.slot)) && <DebateWorkbench state={state} events={events} />}
        {agent.slot === 'mid' && <GapWorkbench state={state} events={events} />}
        {agent.slot === 'compare' && <CompareWorkbench state={state} />}
        {agent.slot === 'intents' && <IntentsWorkbench runId={runId} state={state} status={state.phase.status} />}
        {!['ingest', 'a1', 'a2', 'C3', 'a3', 'a4', 'a5', 'mid', 'compare', 'intents'].includes(agent.slot) && (
          <div className="flex h-full items-center justify-center text-sm text-ink-2">
            <ShieldAlert className="mr-2 h-4 w-4 text-brand-600" />
            {agent.description || 'Processing…'}
          </div>
        )}
      </div>

      {/* Single-line queued ticker */}
      <SingleLineTicker events={agentEvents.length ? agentEvents : events} frozen={!isRunning} onViewLogs={onViewLogs} />
    </Glass>
  );
}

export function LiveWorkbench({
  agents,
  runId,
  run,
  state,
  events,
  now,
  onOpenLogs,
}: {
  agents: AgentRecord[];
  runId: string;
  run: RunSummary | undefined;
  state: LiveState;
  events: UiEvent[];
  now: number;
  onOpenLogs: (slot: string | null) => void;
}) {
  const reducedMotion = useReducedMotion();
  const pages = usePagesTable(runId);
  const obs = useObligations(state.phase.status === 'done' ? runId : undefined, state.phase.status === 'done' ? 'succeeded' : undefined);

  if (agents.length === 0) {
    return (
      <Glass className="flex h-full flex-col items-center justify-center gap-2 border-line/80 bg-white/85 p-8 text-center">
        <div className="mono text-sm text-ink">{state.phase.message}</div>
        <div className="text-xs text-ink-3">Waiting for agent events…</div>
      </Glass>
    );
  }

  return (
    <AnimatePresence mode="wait">
      <motion.div
        key={agents.map((a) => a.slot).join('+')}
        initial={reducedMotion ? false : { opacity: 0, x: 16 }}
        animate={{ opacity: 1, x: 0 }}
        exit={reducedMotion ? undefined : { opacity: 0, x: -16 }}
        transition={{ duration: reducedMotion ? 0.001 : 0.3, ease: EASE }}
        className={clsx('grid h-full min-h-0 gap-4', agents.length > 1 ? 'grid-cols-2' : 'grid-cols-1')}
      >
        {agents.map((a) => (
          <WorkbenchPane
            key={a.slot}
            agent={a}
            runId={runId}
            run={run}
            state={state}
            events={events}
            pages={pages.data?.rows ?? []}
            obligations={obs.data ?? []}
            now={now}
            onViewLogs={() => onOpenLogs(a.slot)}
          />
        ))}
      </motion.div>
    </AnimatePresence>
  );
}
