import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import { Files, X } from 'lucide-react';
import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { useRun } from '@/api/queries';
import { useMetrics, useObligations } from '@/api/studio';
import type { Obligation } from '@/api/types';
import { humanLabel } from '@/lib/labels';
import { EASE } from '@/lib/motion';
import { Empty, Label, Mono, Skel, Tip } from '@/ui/kit';
import { ComparisonBranches } from '@/ui/branchViews';
import { RulesUsed } from './RulesUsed';

export const PAIRS = [
  { key: 'circular_vs_policy', statusKey: 'circular_vs_policy_status', label: 'Circular ↔ Policy', leftLabel: 'Circular', rightLabel: 'Policy' },
  { key: 'circular_vs_rule', statusKey: 'circular_vs_rule_status', label: 'Circular ↔ Rule', leftLabel: 'Circular', rightLabel: 'Live rule' },
  { key: 'policy_vs_rule', statusKey: 'policy_vs_rule_status', label: 'Policy ↔ Rule', leftLabel: 'Policy', rightLabel: 'Live rule' },
] as const;

interface DiffRow {
  field?: string;
  kind?: string;
  left?: unknown;
  right?: unknown;
}

interface DrawerState {
  obligation: Obligation;
  pairLabel: string;
  leftLabel: string;
  rightLabel: string;
  status: string;
  diffs: DiffRow[];
}

function PairCell({
  status,
  diffs,
  onClick,
}: {
  status: string;
  diffs: DiffRow[];
  onClick: () => void;
}) {
  if (status !== 'compared') {
    const { label, raw } = humanLabel(status);
    return (
      <button
        type="button"
        onClick={onClick}
        title={raw ?? undefined}
        className="inline-flex items-center gap-2 rounded-full border border-line bg-white px-2.5 py-1 text-left text-xs text-ink-2 hover:border-line-strong"
      >
        <span className="h-2 w-2 shrink-0 rounded-full bg-ink-300" aria-hidden />
        <span className="truncate">{label}</span>
      </button>
    );
  }
  if (!diffs.length) {
    return (
      <button
        type="button"
        onClick={onClick}
        className="inline-flex items-center gap-2 rounded-full border border-line bg-white px-2.5 py-1 text-xs font-medium text-ink hover:border-line-strong"
      >
        <span className="h-2 w-2 shrink-0 rounded-full bg-ok" aria-hidden />
        <span>Same</span>
      </button>
    );
  }
  return (
    <button
      type="button"
      onClick={onClick}
      className="flex flex-wrap gap-1.5 text-left"
    >
      {diffs.map((d, i) => {
        const lbl = humanLabel(String(d.kind ?? 'differs')).label;
        return (
          <span
            key={i}
            className="inline-flex items-center gap-1.5 rounded-full border border-line bg-white px-2.5 py-0.5 text-[11px] font-medium text-ink hover:border-line-strong"
          >
            <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-bad" aria-hidden />
            <span>{lbl}</span>
          </span>
        );
      })}
    </button>
  );
}

export function ComparisonsTab({ runId }: { runId: string }) {
  const reducedMotion = useReducedMotion();
  const run = useRun(runId);
  const obs = useObligations(runId, run.data?.status);
  const m = useMetrics(runId);
  const [drawer, setDrawer] = useState<DrawerState | null>(null);

  useEffect(() => {
    if (!drawer) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setDrawer(null);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [drawer]);

  const rows = (obs.data ?? []).filter((o) => o.diff);
  const [picked, setPicked] = useState<string | null>(null);
  // Starts on a requirement where something differs, when there is one.
  const differs = (o: Obligation) => PAIRS.some((p) => ((o.diff?.[p.key] as DiffRow[] | undefined) ?? []).length > 0);
  const shown = rows.find((o) => o.id === picked) ?? rows.find(differs) ?? rows[0];

  return (
    <div className="relative flex flex-col gap-4">
      {run.data && <RulesUsed reference={run.data.reference} />}
      {run.data && !run.data.reference.policy_included && (
        <p className="text-sm text-ink-2">
          No bank policy was compared: {run.data.reference.policy_reason ?? 'the reason was not recorded'}.
        </p>
      )}
      {shown && (
        <section aria-label="One requirement compared" className="rounded-card border border-line bg-white p-5">
          <div className="mb-6 flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0 flex-1">
              <h2 className="font-sans text-base font-medium">{shown.subject ?? shown.quote}</h2>
              <p className="mt-1 text-xs text-ink-2">Open a step to read what each side says.</p>
            </div>
            <select
              aria-label="Requirement to show"
              value={shown.id}
              onChange={(e) => setPicked(e.target.value)}
              className="h-10 max-w-[280px] rounded-chip border border-line bg-white px-3 text-sm text-ink"
            >
              {rows.map((o) => <option key={o.id} value={o.id}>{o.id}: {o.subject ?? o.quote}</option>)}
            </select>
          </div>
          <ComparisonBranches key={shown.id} o={shown} runId={runId} />
        </section>
      )}
      {/* 3 Summary Cards */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        {PAIRS.map(({ key, label }) => {
          const p = m.data?.comparisons[key];
          const total = p ? Math.max(1, p.compared + p.not_compared) : 1;
          const reasons = p ? Object.entries(p.statuses).filter(([s]) => s !== 'compared') : [];
          return (
            <div key={key} className="rounded-[12px] border border-line bg-white p-4">
              <div className="flex items-center gap-2 text-sm font-medium text-ink">
                <Files className="h-4 w-4 text-ink-2" strokeWidth={1.75} />
                <span>{label}</span>
              </div>
              {p ? (
                <>
                  <div className="mt-3 grid grid-cols-3 gap-2">
                    <div>
                      <div className="text-[11px] uppercase tracking-[0.06em] text-ink-3">Compared</div>
                      <div className="mono text-xl font-light text-ink">{p.compared}</div>
                    </div>
                    <div>
                      <div className="text-[11px] uppercase tracking-[0.06em] text-ink-3">Differences</div>
                      {/* nothing compared is not the same as nothing different */}
                      {p.compared > 0
                        ? <div className="mono text-xl font-light text-ink">{p.differences}</div>
                        : <div className="pt-1.5 text-sm text-ink-2">Not known</div>}
                    </div>
                    <div>
                      <div className="text-[11px] uppercase tracking-[0.06em] text-ink-3">Not compared</div>
                      <div className="mono text-xl font-light text-ink-2">{p.not_compared}</div>
                    </div>
                  </div>
                  <div className="mt-3 flex h-1.5 overflow-hidden rounded-full bg-line">
                    {p.compared > 0 && (
                      <div
                        className={p.differences > 0 ? 'bg-bad' : 'bg-ok'}
                        style={{ width: `${(p.compared / total) * 100}%` }}
                        title={`Compared: ${p.compared}`}
                      />
                    )}
                    {reasons.map(([rKey, count]) => (
                      <div
                        key={rKey}
                        className="bg-ink-300"
                        style={{ width: `${(count / total) * 100}%` }}
                        title={`${humanLabel(rKey).label} (${rKey}): ${count}`}
                      />
                    ))}
                  </div>
                  {reasons.length > 0 && (
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {reasons.map(([rKey, count]) => (
                        <Tip key={rKey} content={<span className="mono">{rKey} × {count}</span>}>
                          <span className="rounded-md border border-line bg-white px-2 py-0.5 text-[11px] text-ink-2">
                            {humanLabel(rKey).label} · {count}
                          </span>
                        </Tip>
                      ))}
                    </div>
                  )}
                </>
              ) : (
                <Skel className="mt-3 h-16" />
              )}
            </div>
          );
        })}
      </div>

      {/* Comparison Matrix */}
      <div className="overflow-x-auto rounded-[12px] border border-line bg-white">
        <table className="w-full border-collapse text-sm">
          <thead className="border-b border-line bg-ivory-light text-xs text-ink-2">
            <tr>
              <th className="sticky left-0 z-10 min-w-[260px] bg-ivory-light px-4 py-3 text-left font-medium">Obligation</th>
              {PAIRS.map((p) => (
                <th key={p.key} className="px-4 py-3 text-left font-medium">{p.label}</th>
              ))}
              <th className="px-4 py-3 text-left font-medium">Matched rule</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((o) => {
              const d = o.diff as Record<string, unknown>;
              const rr = o.rule_resolution as Record<string, unknown> | null;
              return (
                <tr key={o.id} className="h-16 border-t border-hair bg-white hover:bg-ivory-light">
                  <td className="sticky left-0 z-10 bg-white px-4 py-2.5">
                    <div className="max-w-[260px] truncate text-sm font-medium text-ink" title={o.subject ?? o.quote}>
                      {o.subject ?? o.quote}
                    </div>
                    <Mono className="text-[11px] text-ink-3">{o.id}</Mono>
                  </td>
                  {PAIRS.map((p) => {
                    const status = String(d[p.statusKey] ?? 'not_recorded');
                    const diffs = (d[p.key] as DiffRow[]) ?? [];
                    return (
                      <td key={p.key} className="px-4 py-2.5">
                        <PairCell
                          status={status}
                          diffs={diffs}
                          onClick={() =>
                            setDrawer({
                              obligation: o,
                              pairLabel: p.label,
                              leftLabel: p.leftLabel,
                              rightLabel: p.rightLabel,
                              status,
                              diffs,
                            })
                          }
                        />
                      </td>
                    );
                  })}
                  <td className="px-4 py-2.5">
                    {rr?.matched ? (
                      <div>
                        <Mono className="text-xs font-medium text-ink">{String(rr.rule_id ?? '—')}</Mono>
                        {Boolean(rr.matched_via) && (
                          <div className="text-[11px] text-ink-2">{humanLabel(String(rr.matched_via)).label}</div>
                        )}
                      </div>
                    ) : (
                      <span className="text-xs text-ink-3">No rule</span>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        {!rows.length && <Empty title="No comparisons in this run." />}
      </div>

      {/* Cell Detail Drawer (portaled to body so page scroll / motion transform never clips the close button) */}
      {typeof document !== 'undefined' &&
        createPortal(
          <AnimatePresence>
            {drawer && (
              <>
                <motion.div
                  initial={reducedMotion ? false : { opacity: 0 }}
                  animate={{ opacity: 1 }}
                  exit={reducedMotion ? undefined : { opacity: 0 }}
                  transition={{ duration: reducedMotion ? 0.001 : 0.16 }}
                  onClick={() => setDrawer(null)}
                  className="fixed inset-0 z-[89] bg-ink/10"
                  aria-hidden
                />
                <motion.aside
                  initial={reducedMotion ? false : { x: 420, opacity: 0 }}
                  animate={{ x: 0, opacity: 1 }}
                  exit={reducedMotion ? undefined : { x: 420, opacity: 0 }}
                  transition={{ duration: reducedMotion ? 0.001 : 0.22, ease: EASE }}
                  className="glass fixed bottom-4 right-4 top-[84px] z-[90] flex w-[460px] max-w-[92vw] flex-col overflow-hidden rounded-[16px] border border-line bg-white shadow-lift"
                  aria-label="Comparison detail"
                >
                  <div className="flex shrink-0 items-center justify-between border-b border-line bg-white px-5 py-4">
                    <div>
                      <div className="text-sm font-medium text-ink">{drawer.pairLabel}</div>
                      <Mono className="text-xs text-ink-2">{drawer.obligation.id}</Mono>
                    </div>
                    <button
                      type="button"
                      onClick={() => setDrawer(null)}
                      aria-label="Close comparison detail"
                      className="rounded-chip border border-line bg-white p-1.5 text-ink-2 hover:bg-mist hover:text-ink"
                    >
                      <X className="h-4 w-4" />
                    </button>
                  </div>

                  <div className="scroll-panel min-h-0 flex-1 space-y-4 bg-white p-5">
                    <div>
                      <Label className="mb-1">Obligation</Label>
                      <p className="text-sm text-ink">{drawer.obligation.subject ?? drawer.obligation.quote}</p>
                    </div>

                    {drawer.status !== 'compared' ? (
                      <div className="rounded-[12px] border border-line bg-white p-4">
                        <div className="flex items-center gap-2 text-sm font-medium text-ink">
                          <span className="h-2 w-2 rounded-full bg-ink-300" aria-hidden />
                          <span>{humanLabel(drawer.status).label}</span>
                        </div>
                        <Mono className="mt-1 block text-xs text-ink-3">{drawer.status}</Mono>
                      </div>
                    ) : drawer.diffs.length === 0 ? (
                      <span className="inline-flex items-center gap-2 rounded-full border border-line bg-white px-3 py-1 text-xs font-medium text-ink">
                        <span className="h-2 w-2 rounded-full bg-ok" aria-hidden />
                        <span>Same – no structural differences</span>
                      </span>
                    ) : (
                      <table className="w-full table-fixed border-collapse text-xs">
                        <thead>
                          <tr className="border-b border-line text-left text-ink-2">
                            <th className="w-24 py-2 font-medium">Field</th>
                            <th className="py-2 pr-2 font-medium">{drawer.leftLabel}</th>
                            <th className="py-2 font-medium">{drawer.rightLabel}</th>
                          </tr>
                        </thead>
                        <tbody>
                          {drawer.diffs.map((r, idx) => (
                            <tr key={idx} className="border-t border-hair align-top">
                              <td className="py-2 pr-2 font-medium text-ink-2">
                                {humanLabel(String(r.field ?? 'field')).label}
                              </td>
                              <td className="break-words py-2 pr-2 text-ink">{JSON.stringify(r.left ?? '—')}</td>
                              <td className={'break-words py-2 text-ink'}>{JSON.stringify(r.right ?? '—')}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    )}
                  </div>
                </motion.aside>
              </>
            )}
          </AnimatePresence>,
          document.body,
        )}
    </div>
  );
}
