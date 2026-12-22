import clsx from 'clsx';
import { motion, useReducedMotion } from 'framer-motion';
import { Check, Cpu, FileText, GitBranch, Minus, X } from 'lucide-react';
import type { AgentRecord, AgentStatus } from '@/lib/agentRegistry';
import { PALETTE } from '@/theme/palette';
import { Glass } from '@/ui/kit';

function statusColors(status: AgentStatus) {
  if (status === 'completed') return { dot: 'bg-ok', border: 'border-ok-border bg-ok-bg/60', text: 'text-ok-ink' };
  if (status === 'failed') return { dot: 'bg-bad', border: 'border-bad-border bg-bad-bg/70', text: 'text-bad-ink' };
  if (status === 'skipped') return { dot: 'bg-idle', border: 'border-dashed border-line opacity-65', text: 'text-ink-3' };
  if (status === 'running') return { dot: 'bg-brand-600', border: 'border-brand-500 bg-brand-50/90 shadow-card', text: 'text-brand-700' };
  return { dot: 'bg-ink-300', border: 'border-line/70 bg-white/60', text: 'text-ink-3' };
}

function StatusGlyph({ status }: { status: AgentStatus }) {
  if (status === 'completed') return <Check className="h-3.5 w-3.5 shrink-0 text-ok-ink" strokeWidth={2.5} aria-hidden />;
  if (status === 'failed') return <X className="h-3.5 w-3.5 shrink-0 text-bad-ink" strokeWidth={2.5} aria-hidden />;
  if (status === 'skipped') return <Minus className="h-3.5 w-3.5 shrink-0 text-ink-3" strokeWidth={2} aria-hidden />;
  if (status === 'running') {
    return (
      <span className="relative flex h-3.5 w-3.5 shrink-0 items-center justify-center" aria-hidden>
        <span className="absolute h-3 w-3 animate-ping rounded-full bg-brand-500/40" />
        <span className="h-2 w-2 rounded-full bg-brand-600" />
      </span>
    );
  }
  return <span className="h-2 w-2 shrink-0 rounded-full border border-ink-300" aria-hidden />;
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

  return (
    <Glass className="flex h-full min-h-0 flex-col border-line/80 bg-white/80 p-4">
      <div className="mb-3 flex items-center justify-between gap-2 px-1">
        <span className="label">Live map</span>
        {fileName && (
          <span className="mono max-w-[180px] truncate text-[11px] text-ink-3" title={fileName}>
            {fileName}
          </span>
        )}
      </div>

      <div className="scroll-panel min-h-0 flex-1 pr-1">
        <div className="relative space-y-2 pl-4">
          {/* Vertical flow spine */}
          <div className="absolute bottom-3 left-[7px] top-3 w-0.5 bg-line" aria-hidden />

          {agents.map((a, idx) => {
            const c = statusColors(a.status);
            const Icon = a.slot === 'ingest' ? FileText : a.slot === 'C3' || a.slot === 'compare' ? GitBranch : Cpu;
            const prevDone = idx > 0 && agents[idx - 1]?.status === 'completed';
            const isFlowing = a.status === 'running' && prevDone;
            const canSelect = a.status !== 'pending' && a.status !== 'skipped';
            const isSelected = selectedSlot === a.slot;

            return (
              <div key={a.slot} className="relative">
                {/* Active edge dot travelling down the spine into the running node */}
                {isFlowing && !reducedMotion && (
                  <motion.span
                    className="absolute -left-[12px] -top-2 h-2 w-2 rounded-full"
                    style={{ backgroundColor: PALETTE.brand500 }}
                    animate={{ y: [0, 14], opacity: [0, 1, 0] }}
                    transition={{ duration: 0.9, repeat: Infinity, ease: 'easeInOut' }}
                    aria-hidden
                  />
                )}

                <button
                  type="button"
                  disabled={!canSelect}
                  onClick={() => canSelect && onSelectSlot(a.slot)}
                  aria-label={`${a.slot} ${a.role}: ${a.status === 'completed' ? 'done' : a.status}`}
                  aria-current={isSelected ? 'step' : undefined}
                  title={
                    a.status === 'pending'
                      ? 'Not started'
                      : a.status === 'skipped' && a.reason
                        ? `skipped · ${a.reason}`
                        : `${a.slot} · ${a.role}`
                  }
                  className={clsx(
                    'relative flex w-full items-center gap-2.5 rounded-chip border px-3 py-2 text-left transition-all duration-200',
                    c.border,
                    canSelect ? 'cursor-pointer hover:shadow-card' : 'cursor-default',
                    isSelected && 'ring-2 ring-brand-600',
                  )}
                >
                  <StatusGlyph status={a.status} />
                  <Icon className="h-3.5 w-3.5 shrink-0 text-ink-2" strokeWidth={1.75} aria-hidden />
                  <span className="mono shrink-0 text-xs font-medium text-ink">{a.slot}</span>
                  <span className="min-w-0 flex-1 truncate text-xs text-ink-2">
                    {a.status === 'skipped' && a.reason ? `skipped · ${a.reason}` : a.role}
                  </span>
                  {a.eventCount > 0 && (
                    <span className={clsx('mono shrink-0 text-[11px]', c.text)}>{a.eventCount}</span>
                  )}
                </button>
              </div>
            );
          })}
        </div>
      </div>
    </Glass>
  );
}
