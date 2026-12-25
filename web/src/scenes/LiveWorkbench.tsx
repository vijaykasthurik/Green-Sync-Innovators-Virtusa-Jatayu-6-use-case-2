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
import { Btn, Chip, Failure, Glass, Label, Mono, NOT_REPORTED } from '@/ui/kit';
import { QuoteLift } from '@/ui/QuoteLift';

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
  return 'text-black';
}

/** Convert raw ids like "UPLOAD-8a7eef59::annex-summary-of-changes" into human labels. */
export function humanLocation(rawId: unknown, page: number | null | undefined): { label: string; raw: string | null } {
  const parts: string[] = [];
  const rawStr = typeof rawId === 'string' ? rawId : null;
  if (rawStr) {
    let clean = rawStr;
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
    raw: rawStr,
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
    <div className="h-[460px] min-h-0 overflow-hidden">
      <div className="grid h-full min-h-0 grid-cols-[minmax(0,1fr)_240px] gap-4 overflow-hidden">
        {/* Page image + OCR regions + scan line */}
        <div className="flex h-full min-h-0 items-center justify-center overflow-hidden rounded-[12px] border border-line bg-surface-subtle p-3">
          <div
            data-ocr-preview="true"
            className="relative h-full max-h-full max-w-full overflow-hidden rounded-[12px] shadow-card"
            style={{ aspectRatio: row?.width_pt && row.height_pt ? `${row.width_pt} / ${row.height_pt}` : '612 / 792' }}
          >
            <img
              src={pageImage(runId, activePage, 130)}
              alt={`Page ${activePage}`}
              className="h-full w-full bg-white object-contain"
            />
            {row && row.width_pt > 0 && row.ocr_regions.length > 0 && (
              <svg viewBox={`0 0 ${row.width_pt} ${row.height_pt}`} className="pointer-events-none absolute inset-0 h-full w-full" aria-hidden>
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

function WaitingDots() {
  const reducedMotion = useReducedMotion();
  return (
    <span className="inline-flex items-center gap-1 text-ink-2">
      <span>Waiting</span>
      <span className="inline-flex gap-0.5" aria-hidden>
        {[0, 0.2, 0.4].map((d) => (
          <motion.span
            key={d}
            className="inline-block h-1 w-1 rounded-full bg-ink-300"
            animate={reducedMotion ? undefined : { opacity: [0.25, 1, 0.25] }}
            transition={reducedMotion ? undefined : { duration: 1.2, delay: d, repeat: Infinity, ease: 'easeInOut' }}
          />
        ))}
      </span>
    </span>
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
  const isBlind = slot === 'a2';
  const reducedMotion = useReducedMotion();
  const quotes = state.requirements.filter((r) => (slot === 'a1' ? r.first : r.second));
  const items = obligations.length ? obligations : null;

  return (
    <div className="grid grid-cols-[minmax(0,1.25fr)_minmax(0,0.9fr)] items-start gap-4">
      {/* Left: Clause / quote text lifting off the page via shared QuoteLift signature motion */}
      <div className="on-dark dark-grain rounded-card border border-ink-500 bg-ink-900 p-5 text-ivory-light">
        <Label className="mb-3 !text-foam">
          {isBlind ? 'Source text (independent read)' : 'Source text & lifted quotes'}
        </Label>
        <div className="max-w-[72ch] space-y-4 text-[14px] leading-[1.6]">
          {quotes.length === 0 && (
            <p className="text-sm italic text-foam">Waiting for extraction events — canvas is quiet.</p>
          )}
          {quotes.map((q) => (
            <div key={q.key} className="space-y-1.5">
              <div className="flex items-center gap-2">
                <span className="mono text-xs font-medium text-foam">{humanLocation(q.clause, null).label}</span>
                <Chip s={q.found ? 'ok' : 'bad'} mono>{q.found ? 'grounded' : 'ungrounded'}</Chip>
              </div>
              <QuoteLift
                quote={q.quote}
                sourceRef={`${humanLocation(q.clause, null).label} · ${q.found ? 'Grounding passed' : 'Grounding failed'}`}
                lifted={Boolean(q.quote)}
                badge={isBlind ? 'Verifier read' : 'Extractor quote'}
                tone="dark"
                offsetY={-4}
              />
            </div>
          ))}
        </div>
      </div>

      {/* Right: Found list (or frosted veil for a2 blind verifier) */}
      <div className="relative flex flex-col rounded-card border border-line bg-surface-subtle/60 p-4">
        {isBlind && (
          <div className="mb-3 flex items-center gap-2 rounded-chip border border-line bg-white/85 px-3 py-2 text-xs text-ink-2 backdrop-blur-md">
            <EyeOff className="h-3.5 w-3.5 text-cyan-500" />
            <span className="font-medium">a1 output hidden</span>
            <span className="text-ink-3">· blind verification</span>
          </div>
        )}
        <Label className="mb-2">{isBlind ? `a2 found (${quotes.length})` : `Found (${quotes.length})`}</Label>
        <div className="space-y-2">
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
                    <div className="mt-0.5 break-words text-ink">{it.subject ?? it.quote}</div>
                  </>
                ) : (
                  <>
                    <div className="mono font-medium text-ink-2">{humanLocation(it.clause, null).label}</div>
                    <div className="mt-0.5 break-words text-ink">“{it.quote}”</div>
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
  const counts = [
    { key: 'agreed', label: `agreed: ${state.agreed ?? 'not reported'}`, dot: 'bg-compliant-dot' },
    { key: 'disputed', label: `disputed: ${state.needsReview.length}`, dot: 'bg-pending-dot' },
    { key: 'quarantined', label: `quarantined: ${state.setAside}`, dot: 'bg-action-dot' },
    ...(state.coverage.done ? [{ key: 'gaps', label: `gap flags: ${state.coverage.flagged ?? 'not reported'}`, dot: 'bg-assessing-dot' }] : []),
  ];

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2" data-c3-counts="true">
        {counts.map((c) => (
          <span
            key={c.key}
            data-c3-count={c.key}
            className="mono inline-flex items-center gap-2 rounded-full border border-line bg-white px-3 py-1 text-xs font-medium text-ink"
          >
            <span data-c3-dot={c.key} className={clsx('h-2 w-2 shrink-0 rounded-full', c.dot)} aria-hidden />
            <span>{c.label}</span>
          </span>
        ))}
      </div>
      <div className="grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)] items-start gap-4">
        <div className="min-w-0 rounded-card border border-line bg-white p-4">
          <Label className="mb-2">a1 Extractor ({firstQuotes.length})</Label>
          <div className="space-y-2">
            {firstQuotes.map((q) => (
              <div key={q.key} className="rounded-chip border border-hair bg-surface-subtle/50 p-2.5 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="mono text-ink-2">{humanLocation(q.clause, null).label}</span>
                  {q.found ? <Check className="h-3.5 w-3.5 text-ok-ink" /> : <X className="h-3.5 w-3.5 text-bad-ink" />}
                </div>
                <p className="mt-1 break-words text-ink">“{q.quote}”</p>
              </div>
            ))}
          </div>
        </div>
        <div className="min-w-0 rounded-card border border-line bg-white p-4">
          <Label className="mb-2">a2 Blind Verifier ({secondQuotes.length})</Label>
          <div className="space-y-2">
            {secondQuotes.map((q) => (
              <div key={q.key} className="rounded-chip border border-hair bg-surface-subtle/50 p-2.5 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="mono text-ink-2">{humanLocation(q.clause, null).label}</span>
                  {q.found ? <Check className="h-3.5 w-3.5 text-ok-ink" /> : <X className="h-3.5 w-3.5 text-bad-ink" />}
                </div>
                <p className="mt-1 break-words text-ink">“{q.quote}”</p>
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
    <div className="flex flex-col gap-3">
      {latest?.ruling && (
        <div className="rounded-card border border-line bg-white px-4 py-3 text-sm">
          <div className="flex items-center gap-2">
            <Chip s={latest.ruling === 'applies' ? 'ok' : latest.ruling === 'does_not_apply' ? 'bad' : 'warn'} mono>
              {latest.ruling}
            </Chip>
            {latest.confidence != null && <Mono className="text-xs text-ink-2">conf={latest.confidence.toFixed(2)}</Mono>}
          </div>
          {reasoning && <p className="mt-1.5 break-words text-xs leading-relaxed text-ink-2">{reasoning}</p>}
        </div>
      )}
      <div className="grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)] items-start gap-4">
        <div className="min-w-0 rounded-card border border-line bg-white p-4">
          <div className="mb-2 flex items-center gap-2 text-xs font-medium uppercase tracking-[0.06em] text-ink-2">
            <span className="h-2 w-2 shrink-0 rounded-full bg-ok" aria-hidden />
            <span>For · a3 Advocate</span>
          </div>
          <p className="break-words text-[15px] leading-relaxed text-ink">
            {advArg ?? (latest?.advocate === 'working' ? 'Building argument why the obligation applies…' : latest?.advocate === 'done' ? 'Argument submitted.' : <WaitingDots />)}
          </p>
        </div>
        <div className="min-w-0 rounded-card border border-line bg-white p-4">
          <div className="mb-2 flex items-center gap-2 text-xs font-medium uppercase tracking-[0.06em] text-ink-2">
            <span className="h-2 w-2 shrink-0 rounded-full bg-warn" aria-hidden />
            <span>Against · a4 Challenger</span>
          </div>
          <p className="break-words text-[15px] leading-relaxed text-ink">
            {chlArg ?? (latest?.challenger === 'working' ? 'Testing exceptions and scope limits…' : latest?.challenger === 'done' ? 'Counterargument submitted.' : <WaitingDots />)}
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
            <FileText className="mx-auto h-6 w-6 text-black" strokeWidth={1.5} />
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
    <div className="space-y-2.5">
      {changes.data?.items.length ? (
        changes.data.items.map((c) => (
          <div key={c.id} className="rounded-card border border-line bg-white p-4 shadow-card">
            <div className="flex items-center gap-2">
              <Chip s="info" mono>{c.type_label ?? c.type}</Chip>
              <Mono className="text-xs text-ink-2">{c.id}</Mono>
              <Chip s="warn" mono>human_review_required</Chip>
            </div>
            {c.why && <p className="mt-2 break-words text-sm text-ink">{c.why}</p>}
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

export function GapWorkbench({ state, events }: { state: LiveState; events: UiEvent[] }) {
  const cov = [...events].reverse().find((e) => e.kind === 'coverage_checked');
  const rawClauses = (cov?.detail as Record<string, unknown> | undefined)?.clauses;
  const clauses = Array.isArray(rawClauses) ? rawClauses : [];
  return (
    <div className="space-y-2">
      <div className="flex items-center gap-2">
        <Chip s={state.coverage.flagged === null ? 'idle' : state.coverage.flagged > 0 ? 'warn' : 'ok'} mono>
          flagged: {state.coverage.flagged ?? 'not reported'}
        </Chip>
      </div>
      {clauses.map((entry, i) => {
        const isObj = entry != null && typeof entry === 'object';
        const clauseId = isObj ? (entry as { clause?: unknown }).clause : entry;
        const pageNum = isObj && typeof (entry as { page?: unknown }).page === 'number'
          ? (entry as { page: number }).page
          : null;
        const quote = isObj && typeof (entry as { quote?: unknown }).quote === 'string'
          ? (entry as { quote: string }).quote
          : null;
        return (
          <div key={i} className="rounded-card border border-warn-border bg-warn-bg/50 px-3 py-2 text-sm text-ink">
            <Mono className="text-xs text-warn-ink">{humanLocation(clauseId, pageNum).label}</Mono>
            {quote && <p className="mt-1 text-xs text-ink-2">{quote}</p>}
          </div>
        );
      })}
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
      data-workbench="true"
      data-workbench-pane="true"
      className="grid min-h-[420px] min-w-0 grid-rows-[56px_minmax(0,1fr)_48px] overflow-hidden border-line/80 bg-white/95 shadow-lift"
    >
      {/* 56px top strip (never clips role or status; location truncates with ellipsis) */}
      <div data-workbench-strip="true" className="flex h-14 min-w-0 items-center justify-between gap-3 border-b border-line bg-white/90 px-5">
        <div className="flex min-w-0 items-center gap-2.5">
          <span className="mono shrink-0 rounded-md border border-brand-100 bg-brand-50 px-2 py-0.5 text-xs font-medium text-brand-700">
            {agent.slot}
          </span>
          <span className="shrink-0 whitespace-nowrap text-sm font-medium text-ink">{agent.role}</span>
          <span className="shrink-0">
            <Chip s={isDone ? 'ok' : isFailed ? 'bad' : 'live'} mono>
              {isDone ? 'COMPLETED' : isFailed ? 'FAILED' : 'RUNNING'}
            </Chip>
          </span>
          <Mono className="shrink-0 text-xs text-ink-2">{fmtClock(elapsedSec)}</Mono>
        </div>
        <span className="min-w-0 truncate text-right text-xs text-ink-2" title={loc.raw ?? undefined}>
          {loc.label}
        </span>
      </div>

      {/* Main visual area (grows with content; page scrolls if taller) */}
      <div data-workbench-body="true" className="p-5">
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
            <ShieldAlert className="mr-2 h-4 w-4 text-black" />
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
  agent,
  runningAgents,
  following,
  runId,
  run,
  state,
  events,
  now,
  onSelectSlot,
  onFollowLive,
  onOpenLogs,
}: {
  agent: AgentRecord | null;
  runningAgents: AgentRecord[];
  following: boolean;
  runId: string;
  run: RunSummary | undefined;
  state: LiveState;
  events: UiEvent[];
  now: number;
  onSelectSlot: (slot: string) => void;
  onFollowLive: () => void;
  onOpenLogs: (slot: string | null) => void;
}) {
  const reducedMotion = useReducedMotion();
  const pages = usePagesTable(runId);
  const obs = useObligations(state.phase.status === 'done' ? runId : undefined, state.phase.status === 'done' ? 'succeeded' : undefined);

  if (!agent) {
    return (
      <div
        data-workbench-quiet="true"
        className="on-dark dark-grain flex h-[420px] flex-col items-center justify-center gap-2 rounded-card border border-ink-500 bg-ink-900 p-8 text-center text-ivory-light"
      >
        <div className="mono text-sm text-ivory-light">{state.phase.message || NOT_REPORTED}</div>
        <div className="text-xs text-foam">Backend is quiet — waiting for real events (no timers run).</div>
      </div>
    );
  }

  return (
    <div className="flex min-w-0 flex-col gap-2.5">
      {/* Follow-mode pill & Parallel running switcher */}
      {(!following || runningAgents.length > 1) && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-[12px] border border-line bg-white px-3.5 py-2 text-xs">
          {!following ? (
            <div className="flex items-center gap-2 text-ink">
              <span className="text-ink-2">
                Viewing: <strong className="font-medium text-ink">{agent.slot} {agent.role}</strong>
              </span>
              <span className="text-ink-3" aria-hidden>·</span>
              <button
                type="button"
                onClick={onFollowLive}
                className="font-medium text-black hover:underline"
              >
                ← Follow live
              </button>
            </div>
          ) : (
            <span className="text-ink-2">Following live pipeline</span>
          )}

          {runningAgents.length > 1 && (
            <div className="flex flex-wrap items-center gap-1.5" data-parallel-switcher="true">
              <span className="text-ink-3">{runningAgents.length} running:</span>
              {runningAgents.map((ra) => {
                const active = ra.slot === agent.slot;
                return (
                  <button
                    key={ra.slot}
                    type="button"
                    onClick={() => onSelectSlot(ra.slot)}
                    className={clsx(
                      'inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium transition-colors',
                      active
                        ? 'border-brand-600 bg-[#F8FAFF] text-ink'
                        : 'border-line bg-white text-ink-2 hover:border-line-strong hover:text-ink',
                    )}
                  >
                    <span className="h-1.5 w-1.5 rounded-full bg-brand-600" aria-hidden />
                    <span>{ra.slot} {ra.role}</span>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      )}

      <AnimatePresence mode="wait">
        <motion.div
          key={agent.slot}
          initial={reducedMotion ? false : { opacity: 0, x: 10 }}
          animate={{ opacity: 1, x: 0 }}
          exit={reducedMotion ? undefined : { opacity: 0, transition: { duration: 0.12 } }}
          transition={{ duration: reducedMotion ? 0.001 : 0.18, ease: EASE }}
          className="min-w-0"
        >
          <WorkbenchPane
            agent={agent}
            runId={runId}
            run={run}
            state={state}
            events={events}
            pages={pages.data?.rows ?? []}
            obligations={obs.data ?? []}
            now={now}
            onViewLogs={() => onOpenLogs(agent.slot)}
          />
        </motion.div>
      </AnimatePresence>
    </div>
  );
}
