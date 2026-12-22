import clsx from 'clsx';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import { ArrowDown, Check, Copy, Download, Search, X } from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import type { UiEvent } from '@/api/types';
import { eventSlot } from '@/lib/agentRegistry';
import { EASE } from '@/lib/motion';

function fmtMs(ts: string): string {
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return ts;
  const hh = String(d.getHours()).padStart(2, '0');
  const mm = String(d.getMinutes()).padStart(2, '0');
  const ss = String(d.getSeconds()).padStart(2, '0');
  const ms = String(d.getMilliseconds()).padStart(3, '0');
  return `${hh}:${mm}:${ss}.${ms}`;
}

function levelTag(status: string): { label: string; cls: string } {
  if (status === 'failed' || status === 'error') return { label: 'ERR ', cls: 'text-bad-ink' };
  if (status === 'warning' || status === 'warn') return { label: 'WARN', cls: 'text-warn-ink' };
  if (status === 'done' || status === 'ok' || status === 'succeeded') return { label: 'OK  ', cls: 'text-ok-ink' };
  return { label: 'INFO', cls: 'text-brand-600' };
}

function formatLine(e: UiEvent): string {
  const slot = eventSlot(e);
  const clause = e.clause ? ` clause=${e.clause}` : '';
  const page = e.page ? ` page=${e.page}` : '';
  return `${fmtMs(e.ts)}  [${slot}]${clause}${page}  ${e.kind}  ${e.message}`;
}

export function LiveLogsDrawer({
  open,
  events,
  slotFilter,
  running,
  onClose,
}: {
  open: boolean;
  events: UiEvent[];
  slotFilter: string | null;
  running: boolean;
  onClose: () => void;
}) {
  const reduce = useReducedMotion();
  const [query, setQuery] = useState('');
  const [selectedSlot, setSelectedSlot] = useState<string>(slotFilter ?? 'all');
  const [expandedSeq, setExpandedSeq] = useState<number | null>(null);
  const [copied, setCopied] = useState(false);
  const [autoScroll, setAutoScroll] = useState(true);
  const listRef = useRef<HTMLDivElement>(null);
  const closeRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    setSelectedSlot(slotFilter ?? 'all');
  }, [slotFilter, open]);

  useEffect(() => {
    if (!open) return;
    closeRef.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        e.stopPropagation();
        onClose();
      }
    };
    window.addEventListener('keydown', onKey, true);
    return () => window.removeEventListener('keydown', onKey, true);
  }, [open, onClose]);

  const slots = useMemo(() => {
    const s = new Set<string>();
    for (const e of events) s.add(eventSlot(e));
    return ['all', ...Array.from(s)];
  }, [events]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return events.filter((e) => {
      if (selectedSlot !== 'all' && eventSlot(e) !== selectedSlot && e.stage !== selectedSlot) return false;
      if (!q) return true;
      return formatLine(e).toLowerCase().includes(q) || JSON.stringify(e.detail ?? {}).toLowerCase().includes(q);
    });
  }, [events, selectedSlot, query]);

  useEffect(() => {
    if (!open || !autoScroll || !running) return;
    const el = listRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [filtered.length, open, autoScroll, running]);

  const handleScroll = () => {
    const el = listRef.current;
    if (!el) return;
    const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 28;
    setAutoScroll(atBottom);
  };

  const copyAll = async () => {
    const text = filtered.map(formatLine).join('\n');
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      /* ignore clipboard denial */
    }
  };

  const downloadLog = () => {
    const text = filtered.map(formatLine).join('\n');
    const blob = new Blob([text], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `pipeline-${selectedSlot}.log`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return createPortal(
    <AnimatePresence>
      {open && (
        <div className="fixed inset-0 z-[95] flex justify-end" role="presentation">
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: reduce ? 0.001 : 0.2 }}
            onClick={onClose}
            className="fixed inset-0 bg-ink/20 backdrop-blur-[4px]"
            aria-hidden
          />
          <motion.aside
            role="dialog"
            aria-modal="true"
            aria-label="Agent logs"
            initial={{ x: reduce ? 0 : 480 }}
            animate={{ x: 0 }}
            exit={{ x: reduce ? 0 : 480 }}
            transition={{ duration: reduce ? 0.001 : 0.28, ease: EASE }}
            className="relative z-10 flex h-full w-[480px] max-w-[94vw] flex-col border-l border-line bg-white shadow-lift"
          >
            {/* Glass header */}
            <div className="glass shrink-0 rounded-none border-x-0 border-t-0 border-b border-line px-5 py-4">
              <div className="flex items-center justify-between gap-3">
                <div>
                  <div className="label">Logs</div>
                  <div className="mono mt-0.5 text-xs text-ink-2">
                    {selectedSlot === 'all' ? 'All agents' : `[${selectedSlot}]`} · {filtered.length} events
                  </div>
                </div>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => void copyAll()}
                    className="inline-flex h-8 items-center gap-1.5 rounded-chip border border-line bg-white px-2.5 text-xs text-ink-2 hover:text-ink"
                    aria-label="Copy logs"
                  >
                    {copied ? <Check className="h-3.5 w-3.5 text-ok-ink" /> : <Copy className="h-3.5 w-3.5" />}
                    <span>{copied ? 'Copied' : 'Copy'}</span>
                  </button>
                  <button
                    type="button"
                    onClick={downloadLog}
                    className="inline-flex h-8 items-center gap-1.5 rounded-chip border border-line bg-white px-2.5 text-xs text-ink-2 hover:text-ink"
                    aria-label="Download .log"
                  >
                    <Download className="h-3.5 w-3.5" />
                    <span>.log</span>
                  </button>
                  <button
                    ref={closeRef}
                    type="button"
                    onClick={onClose}
                    className="rounded-chip border border-line bg-white p-1.5 text-ink-2 hover:text-ink"
                    aria-label="Close logs"
                  >
                    <X className="h-4 w-4" />
                  </button>
                </div>
              </div>

              {/* Search + slot pills */}
              <div className="mt-3 flex items-center gap-2 rounded-chip border border-line-strong bg-white px-3">
                <Search className="h-3.5 w-3.5 shrink-0 text-ink-3" />
                <input
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Filter events, clauses, details…"
                  className="h-8 w-full bg-transparent text-xs text-ink placeholder:text-ink-3 focus:outline-none focus:shadow-none"
                />
              </div>
              <div className="mt-2.5 flex flex-wrap gap-1">
                {slots.map((s) => (
                  <button
                    key={s}
                    type="button"
                    onClick={() => setSelectedSlot(s)}
                    className={clsx(
                      'mono rounded-md px-2 py-0.5 text-[11px] transition-colors',
                      selectedSlot === s ? 'bg-ink text-white' : 'bg-white/80 text-ink-2 hover:bg-mist',
                    )}
                  >
                    {s}
                  </button>
                ))}
              </div>
            </div>

            {/* Solid terminal body */}
            <div className="relative min-h-0 flex-1 bg-surface-subtle/50">
              <div
                ref={listRef}
                role="log"
                aria-label="Event console"
                onScroll={handleScroll}
                tabIndex={0}
                className="scroll-panel mono h-full p-3 text-[12px] leading-[18px] text-ink"
              >
                {filtered.length === 0 && <div className="py-8 text-center text-xs italic text-ink-3">No matching events</div>}
                {filtered.map((e) => {
                  const tag = levelTag(e.status);
                  const slot = eventSlot(e);
                  const isExp = expandedSeq === e.seq;
                  return (
                    <div key={e.seq} className="border-b border-hair/60 py-1">
                      <button
                        type="button"
                        onClick={() => setExpandedSeq(isExp ? null : e.seq)}
                        className="flex w-full items-start gap-2 text-left hover:bg-white/80"
                      >
                        <span className={clsx('shrink-0 font-medium', tag.cls)}>{tag.label}</span>
                        <span className="shrink-0 text-ink-3">{fmtMs(e.ts)}</span>
                        <span className="shrink-0 text-brand-700">[{slot}]</span>
                        <span className="min-w-0 flex-1 break-words text-ink">
                          {e.clause && <span className="text-ink-2">clause={e.clause} </span>}
                          <span className="font-medium">{e.kind}</span>{' '}
                          <span className="text-ink-2">{e.message}</span>
                        </span>
                      </button>
                      {isExp && (
                        <pre className="mt-1 overflow-x-auto rounded-md border border-line bg-white p-2 text-[11px] leading-relaxed text-ink-2">
                          {JSON.stringify(e.detail ?? {}, null, 2)}
                        </pre>
                      )}
                    </div>
                  );
                })}
              </div>

              {!autoScroll && running && (
                <button
                  type="button"
                  onClick={() => {
                    setAutoScroll(true);
                    if (listRef.current) listRef.current.scrollTop = listRef.current.scrollHeight;
                  }}
                  className="glass absolute bottom-4 right-4 inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-medium text-brand-700 shadow-lift"
                >
                  <ArrowDown className="h-3.5 w-3.5" />
                  Jump to live
                </button>
              )}
            </div>
          </motion.aside>
        </div>
      )}
    </AnimatePresence>,
    document.body,
  );
}
