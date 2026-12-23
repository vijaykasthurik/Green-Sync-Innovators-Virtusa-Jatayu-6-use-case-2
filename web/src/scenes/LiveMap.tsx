import clsx from 'clsx';
import { motion, useReducedMotion } from 'framer-motion';
import { Check, Cpu, FileText, GitBranch, Minus, ShieldAlert, X } from 'lucide-react';
import type { AgentRecord, AgentStatus } from '@/lib/agentRegistry';
import { PALETTE } from '@/theme/palette';
import { NOT_REPORTED } from '@/ui/kit';

function nodeKind(slot: string): 'SOURCE' | 'GATE' | 'AGENT' {
  if (slot === 'ingest') return 'SOURCE';
  if (slot === 'C3' || slot === 'compare' || slot === 'C6') return 'GATE';
  return 'AGENT';
}

function statusStyles(status: AgentStatus) {
  if (status === 'completed') {
    return { dot: 'bg-compliant-bg', border: 'border-ink-500 bg-ink-800', text: 'text-compliant-bg' };
  }
  if (status === 'failed') {
    return { dot: 'bg-action-bg', border: 'border-action-fg bg-ink-800', text: 'text-action-bg' };
  }
  if (status === 'skipped') {
    return { dot: 'bg-foam/60', border: 'border-dashed border-ink-500 bg-ink-900/60 opacity-75', text: 'text-foam' };
  }
  if (status === 'running') {
    return { dot: 'bg-yellow', border: 'border-yellow bg-ink-800', text: 'text-yellow' };
  }
  return { dot: 'bg-ink-500', border: 'border-ink-600 bg-ink-900/80', text: 'text-foam' };
}

function StatusGlyph({ status }: { status: AgentStatus }) {
  if (status === 'completed') return <Check className="h-3.5 w-3.5 shrink-0 text-compliant-bg" strokeWidth={2.5} aria-hidden />;
  if (status === 'failed') return <X className="h-3.5 w-3.5 shrink-0 text-action-bg" strokeWidth={2.5} aria-hidden />;
  if (status === 'skipped') return <Minus className="h-3.5 w-3.5 shrink-0 text-foam" strokeWidth={2} aria-hidden />;
  if (status === 'running') {
    return <span className="h-2.5 w-2.5 shrink-0 rounded-full bg-yellow" aria-hidden />;
  }
  return <span className="h-2 w-2 shrink-0 rounded-full border border-ink-500" aria-hidden />;
}

export function LiveMap({
  agents,
  fileName,
  selectedSlot,
  onSelectSlot,
}: {
  agents: AgentRecord[];
  fileName?: string;
  selectedSlot?: string | null;
  onSelectSlot: (slot: string) => void;
}) {
  const reducedMotion = useReducedMotion();
  const hasAnyEvent = agents.some((a) => a.eventCount > 0 || a.status !== 'pending');
  // Cap glowing elements at 2 across the entire canvas (design rule).
  let glowBudget = 2;

  return (
    <div
      data-live-map="true"
      className="on-dark dark-grain flex h-full min-h-0 flex-col overflow-hidden rounded-card border border-ink-500 bg-ink-900 p-4 text-ivory-light"
    >
      <div className="mb-3 flex items-center justify-between gap-2 px-1">
        <span className="label !text-foam">Live pipeline</span>
        {fileName && (
          <span className="mono max-w-[180px] truncate text-[11px] text-foam" title={fileName}>
            {fileName}
          </span>
        )}
      </div>

      {!hasAnyEvent && (
        <div
          role="status"
          data-live-quiet="true"
          className="mb-3 rounded-sm border border-dashed border-ink-500 bg-ink-800 px-3 py-2 text-xs text-foam"
        >
          Backend is quiet — waiting for real pipeline events.
        </div>
      )}

      <div className="scroll-panel min-h-0 flex-1 pr-1">
        <div className="relative space-y-2.5 pl-6">
          {/* Vertical edge spine */}
          <div className="absolute bottom-3 left-[10px] top-3 w-px bg-ink-500" aria-hidden />

          {agents.map((a, idx) => {
            const c = statusStyles(a.status);
            const kind = nodeKind(a.slot);
            const Icon = kind === 'SOURCE' ? FileText : kind === 'GATE' ? GitBranch : Cpu;
            const prevDone = idx > 0 && agents[idx - 1]?.status === 'completed';
            const isFlowing = a.status === 'running' && prevDone;
            const isEscalated = a.status === 'failed';
            const canSelect = a.status !== 'pending' && a.status !== 'skipped';
            const isSelected = selectedSlot === a.slot;
            const shouldGlow = a.status === 'running' && glowBudget > 0 && Boolean(glowBudget--);

            return (
              <div key={a.slot} className="relative">
                {/* Real event packet traveling along the edge from sender into receiver */}
                {isFlowing && !reducedMotion && (
                  <motion.span
                    data-edge-packet={a.slot}
                    className="pointer-events-none absolute -left-[18px] -top-3 z-10 h-2.5 w-2.5 rounded-full"
                    style={{ backgroundColor: PALETTE.yellow }}
                    initial={{ y: 0, opacity: 0 }}
                    animate={{ y: 20, opacity: [0, 1, 1, 0] }}
                    transition={{ duration: 0.9, repeat: Infinity, ease: [0.16, 1, 0.3, 1] }}
                    aria-hidden
                  />
                )}

                {/* Failed gate stops packet, flashes action colour once, routes down escalation edge */}
                {isEscalated && (
                  <motion.span
                    data-escalation-packet={a.slot}
                    className="pointer-events-none absolute -left-[18px] top-2 z-10 h-2.5 w-2.5 rounded-sm"
                    style={{ backgroundColor: PALETTE.action.bg }}
                    initial={reducedMotion ? false : { opacity: 0, x: 0 }}
                    animate={{ opacity: [1, 0.4, 1], x: [0, 6, 0] }}
                    transition={{ duration: reducedMotion ? 0.001 : 0.45 }}
                    aria-hidden
                  />
                )}

                <button
                  type="button"
                  disabled={!canSelect}
                  onClick={() => canSelect && onSelectSlot(a.slot)}
                  aria-label={`${a.role}: ${a.status === 'completed' ? 'done' : a.status}`}
                  aria-current={isSelected ? 'step' : undefined}
                  title={
                    a.status === 'pending'
                      ? NOT_REPORTED
                      : a.status === 'skipped' && a.reason
                        ? `not run · ${a.reason}`
                        : a.role
                  }
                  className={clsx(
                    'relative flex w-full items-center gap-2.5 rounded-sm border px-3 py-2 text-left transition-colors duration-200',
                    c.border,
                    shouldGlow && !reducedMotion && 'breathe',
                    canSelect ? 'cursor-pointer hover:bg-ink-700' : 'cursor-default',
                    isSelected && 'ring-1 ring-yellow',
                  )}
                  style={
                    shouldGlow
                      ? {
                          boxShadow:
                            '0 0 0 1px rgba(235,219,188,.22), 0 0 16px rgba(235,219,188,.18)',
                        }
                      : isEscalated
                        ? { boxShadow: '0 0 0 1px rgba(248,215,215,.30), 0 0 18px rgba(248,215,215,.22)' }
                        : undefined
                  }
                >
                  <StatusGlyph status={a.status} />
                  <Icon className="h-3.5 w-3.5 shrink-0 text-foam" strokeWidth={1.75} aria-hidden />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <span className="truncate text-xs font-medium text-ivory-light">{a.role}</span>
                      <span className="mono shrink-0 text-[9px] uppercase tracking-[0.12em] text-foam">
                        {kind}
                      </span>
                    </div>
                    {a.status === 'skipped' && (
                      <div className="mt-0.5 truncate text-[11px] text-foam">
                        {a.reason ?? NOT_REPORTED}
                      </div>
                    )}
                    {isEscalated && (
                      <div className="mt-0.5 flex items-center gap-1 text-[11px] text-action-bg">
                        <ShieldAlert className="h-3 w-3 shrink-0" aria-hidden />
                        <span>routed to escalation</span>
                      </div>
                    )}
                  </div>
                  {a.eventCount > 0 && (
                    <span className={clsx('mono shrink-0 text-[11px]', c.text)}>{a.eventCount}</span>
                  )}
                </button>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
