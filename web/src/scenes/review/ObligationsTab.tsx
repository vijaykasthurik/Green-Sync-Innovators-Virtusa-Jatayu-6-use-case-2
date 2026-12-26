import clsx from 'clsx';
import { Check, ChevronDown, ChevronRight, Circle, Copy, ExternalLink, Search, ScanLine, X } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useRun } from '@/api/queries';
import { pageImage, useAnnexLinks, useObligations, usePagesTable, useReviews } from '@/api/studio';
import type { Obligation } from '@/api/types';
import { humanClause, humanLabel, replaceRawIdsInText } from '@/lib/labels';
import { inspectorUrl, reviewUrl } from '@/lib/routes';
import { PALETTE } from '@/theme/palette';
import { Btn, Empty, Failure, Label, Mono, Skel, Tip } from '@/ui/kit';

export type ObligationFilter = 'all' | 'VERIFIED' | 'DISPUTED' | 'QUARANTINED' | 'needs_review';
type SortKey = 'page' | 'clause' | 'risk';
type DetailTab = 'summary' | 'evidence' | 'debate' | 'technical';

function statusDotClass(status: Obligation['status']): string {
  if (status === 'VERIFIED') return 'bg-ok';
  if (status === 'DISPUTED') return 'bg-warn';
  return 'bg-bad';
}

function StatusPill({ status }: { status: Obligation['status'] }) {
  return (
    <span className="inline-flex shrink-0 items-center gap-2 rounded-full border border-line bg-white px-2.5 py-0.5 text-xs font-medium text-ink">
      <span className={clsx('h-2 w-2 rounded-full', statusDotClass(status))} aria-hidden />
      <span>{humanLabel(status).label}</span>
    </span>
  );
}

function CheckPill({
  label,
  state,
}: {
  label: string;
  state: 'pass' | 'fail' | 'idle';
}) {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-line bg-white px-2.5 py-0.5 text-xs text-ink-2">
      {state === 'pass' && <Check className="h-3 w-3 shrink-0 text-ok" strokeWidth={2.5} aria-hidden />}
      {state === 'fail' && <X className="h-3 w-3 shrink-0 text-bad" strokeWidth={2.5} aria-hidden />}
      {state === 'idle' && <Circle className="h-2.5 w-2.5 shrink-0 text-ink-3" strokeWidth={2} aria-hidden />}
      <span>{label}</span>
    </span>
  );
}

function sentenceCase(s: string): string {
  const t = s.trim();
  if (!t) return t;
  return t.charAt(0).toUpperCase() + t.slice(1);
}

function formatThreshold(t: Obligation['threshold']): string | null {
  if (!t) return null;
  const rawVal = t.value;
  const num = typeof rawVal === 'number' ? rawVal : typeof rawVal === 'string' && /^\d+(\.\d+)?$/.test(rawVal) ? Number(rawVal) : null;
  const formattedVal = num != null ? num.toLocaleString('en-US') : String(rawVal ?? '');
  const s = `${String(t.comparator ?? '')} ${formattedVal} ${String(t.unit ?? '')}`.trim();
  return s || null;
}

function c1State(v: string): { label: string; state: 'pass' | 'fail' | 'idle' } {
  if (v === 'grounded') return { label: 'C1 grounded', state: 'pass' };
  if (v === 'rejected') return { label: 'C1 rejected', state: 'fail' };
  return { label: `C1 ${humanLabel(v).label.toLowerCase()}`, state: 'idle' };
}

function c2State(v: string): { label: string; state: 'pass' | 'fail' | 'idle' } {
  if (v.startsWith('agree')) return { label: 'C2 agree', state: 'pass' };
  if (v === 'disagree') return { label: 'C2 disagree', state: 'fail' };
  return { label: 'C2 not run', state: 'idle' };
}

function c4State(v: string): { label: string; state: 'pass' | 'fail' | 'idle' } {
  if (v === 'applies' || v.toUpperCase() === 'TRUE') return { label: 'C4 applies', state: 'pass' };
  if (v === 'does_not_apply' || v.toUpperCase() === 'FALSE') return { label: 'C4 does not apply', state: 'fail' };
  return { label: `C4 ${humanLabel(v).label.toLowerCase()}`, state: 'idle' };
}

function QuoteOnPage({ runId, o }: { runId: string; o: Obligation }) {
  const box = o.bboxes.find((b) => b.page === o.page) ?? o.bboxes[0];
  if (!box) return <p className="text-sm italic text-ink-3">No fragment bbox reported for this obligation.</p>;
  const page = Number(box.page);
  const all = o.bboxes.filter((b) => b.page === page);
  const ys = all.flatMap((b) => [Number((b.bbox as number[])[1]), Number((b.bbox as number[])[3])]);
  const y0 = Math.max(0, Math.min(...ys) - 60);
  const y1 = Math.min(792, Math.max(...ys) + 60);
  return (
    <div className="overflow-hidden rounded-[12px] border border-line bg-white">
      <svg viewBox={`0 ${y0} 612 ${y1 - y0}`} className="w-full" role="img" aria-label={`Quote highlighted on page ${page}`}>
        <image href={pageImage(runId, page, 130)} x={0} y={0} width={612} height={792} />
        {all.map((b, i) => {
          const [x0 = 0, yy0 = 0, x1 = 0, yy1 = 0] = b.bbox as number[];
          return (
            <rect
              key={i}
              x={x0 - 2}
              y={yy0 - 2}
              width={x1 - x0 + 4}
              height={yy1 - yy0 + 4}
              rx={2}
              fill={PALETTE.inspector.evidenceFill}
              stroke={PALETTE.inspector.evidenceStroke}
              strokeWidth={1.5}
              strokeDasharray={b.source === 'ocr' ? '4 3' : undefined}
            />
          );
        })}
      </svg>
      <Mono className="block border-t border-hair px-3 py-1.5 text-[11px] text-ink-2">
        page {page} · offsets [{o.char_start ?? '—'}–{o.char_end ?? '—'}] · {String(box.source)}
      </Mono>
    </div>
  );
}

const DIFF_FIELDS = ['subject', 'action', 'condition', 'threshold', 'exceptions', 'effective_date', 'quote'] as const;

function ReaderDiffTable({ o }: { o: Obligation }) {
  if (!o.a1 && !o.a2) {
    return <p className="text-sm italic text-ink-3">No separate first/second reader versions recorded (verified by agreement).</p>;
  }
  const conflicts = new Set(o.field_conflicts.map((c) => String(c.field)));
  const show = (v: unknown) => (v === null || v === undefined || v === '' ? '—' : typeof v === 'object' ? JSON.stringify(v) : String(v));
  return (
    <table className="w-full table-fixed border-collapse text-xs">
      <thead>
        <tr className="border-b border-line text-left text-ink-2">
          <th className="w-24 py-2 font-medium">Field</th>
          <th className="py-2 pr-2 font-medium">First reader</th>
          <th className="py-2 pr-2 font-medium">Second reader</th>
          <th className="w-20 py-2 text-right font-medium">Match</th>
        </tr>
      </thead>
      <tbody>
        {DIFF_FIELDS.map((f) => {
          const a = show(o.a1?.[f]);
          const b = show(o.a2?.[f]);
          const diff = conflicts.has(f) || a !== b;
          return (
            <tr key={f} className="border-t border-hair align-top">
              <td className="py-2 pr-2 font-medium text-ink-2">{humanLabel(f).label}</td>
              <td className="break-words py-2 pr-2 text-ink">{a}</td>
              <td className="break-words py-2 pr-2 text-ink">{b}</td>
              <td className="py-2 text-right">
                <span className="inline-flex items-center gap-1 rounded-full border border-line bg-white px-2 py-0.5 text-[11px] text-ink-2">
                  <span className={clsx('h-1.5 w-1.5 rounded-full', diff ? 'bg-warn' : 'bg-ok')} aria-hidden />
                  {diff ? 'Differs' : 'Match'}
                </span>
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function CollapsibleJson({ data }: { data: Record<string, unknown> }) {
  const [openKeys, setOpenKeys] = useState<Record<string, boolean>>({});
  const toggle = (k: string) => setOpenKeys((prev) => ({ ...prev, [k]: !prev[k] }));
  return (
    <div className="mono space-y-1.5 rounded-[12px] border border-line bg-[#F8FAFC] p-3 text-[12px] leading-relaxed">
      {Object.entries(data).map(([k, v]) => {
        const isObj = v !== null && typeof v === 'object';
        const open = openKeys[k] ?? false;
        return (
          <div key={k} className="whitespace-pre-wrap break-words">
            {isObj ? (
              <div>
                <button type="button" onClick={() => toggle(k)} className="inline-flex items-center gap-1 text-black hover:underline">
                  {open ? <ChevronDown className="h-3 w-3" /> : <ChevronRight className="h-3 w-3" />}
                  <span>{k}:</span>
                  {!open && <span className="text-ink-3">{Array.isArray(v) ? `[${v.length}]` : '{…}'}</span>}
                </button>
                {open && (
                  <pre className="mt-1 whitespace-pre-wrap break-words pl-4 text-ink-2">
                    {JSON.stringify(v, null, 2)}
                  </pre>
                )}
              </div>
            ) : (
              <div>
                <span className="text-ink-2">{k}: </span>
                <span className="text-ink">{JSON.stringify(v)}</span>
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

function DebateCard({ title, tone, text }: { title: string; tone: 'ok' | 'warn'; text: string }) {
  const [collapsed, setCollapsed] = useState(false);
  const clean = replaceRawIdsInText(text);
  const isLong = clean.length > 420;
  return (
    <div className="rounded-[12px] border border-line bg-white p-3.5">
      <div className="flex items-center gap-1.5 text-xs font-medium text-ink">
        <span className={clsx('h-2 w-2 rounded-full', tone === 'ok' ? 'bg-ok' : 'bg-warn')} aria-hidden />
        <span>{title}</span>
      </div>
      <p className={clsx('mt-1.5 text-sm leading-relaxed text-ink-2', collapsed && isLong && 'line-clamp-6')}>{clean}</p>
      {isLong && (
        <button type="button" onClick={() => setCollapsed((e) => !e)} className="mt-1 text-xs font-medium text-black hover:underline">
          {collapsed ? 'Show more' : 'Collapse'}
        </button>
      )}
    </div>
  );
}

function ObligationDetail({
  runId,
  o,
  reviewed,
  onToggleReview,
}: {
  runId: string;
  o: Obligation;
  reviewed: boolean;
  onToggleReview: () => void;
}) {
  const nav = useNavigate();
  const [subTab, setSubTab] = useState<DetailTab>('summary');
  const [copiedJson, setCopiedJson] = useState(false);
  const d = o.debate as Record<string, unknown> | null;
  const riskPct = o.risk_score != null ? Math.round(Math.min(1, Math.max(0, o.risk_score)) * 100) : null;
  const riskFill = riskPct == null ? 'bg-ink' : riskPct >= 95 ? 'bg-bad' : riskPct >= 80 ? 'bg-warn' : 'bg-ink';

  const techPayload = {
    id: o.id,
    obligation_id: o.obligation_id,
    clause_id: o.clause_id,
    c1: o.c1,
    c2: o.c2,
    c4: o.c4,
    risk_score: o.risk_score,
    verified_by: o.verified_by,
    can_auto_pass: o.can_auto_pass,
    min_confidence: o.min_confidence,
    source_kind: o.source_kind,
    effective_date: o.effective_date,
    rule_resolution: o.rule_resolution,
    change_ids: o.change_ids,
  };

  const c1 = c1State(o.c1);
  const c2 = c2State(o.c2);
  const c4 = o.c4 ? c4State(o.c4) : null;

  return (
    <div className="sticky top-[136px] flex flex-col self-start rounded-[12px] border border-line bg-white">
      {/* Detail header + sub-tabs */}
      <div className="border-b border-line px-5 pt-4">
        <div className="flex items-center justify-between gap-2">
          <div className="flex min-w-0 items-center gap-2.5">
            <StatusPill status={o.status} />
            <Mono className="text-xs text-ink-2">{o.id}</Mono>
            <span className="truncate text-xs text-ink-2" title={o.clause_id ?? undefined}>{humanClause(o.clause, o.page)}</span>
          </div>
          {o.page != null && (
            <button
              type="button"
              onClick={() => nav(inspectorUrl(runId, o.page ?? 1))}
              className="inline-flex shrink-0 items-center gap-1 text-xs font-medium text-black hover:underline"
            >
              <span>Open in Page inspector</span>
              <ExternalLink className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden />
            </button>
          )}
        </div>

        <div role="tablist" aria-label="Obligation detail tabs" className="mt-3 flex gap-5">
          {([
            ['summary', 'Summary'],
            ['evidence', 'Evidence'],
            ['debate', 'Debate'],
            ['technical', 'Technical'],
          ] as const).map(([k, lbl]) => (
            <button
              key={k}
              role="tab"
              type="button"
              aria-selected={subTab === k}
              onClick={() => setSubTab(k)}
              className={clsx(
                'border-b-2 pb-2.5 text-[14px] font-medium transition-colors',
                subTab === k ? 'border-brand-600 text-ink' : 'border-transparent text-ink-2 hover:text-ink',
              )}
            >
              {lbl}
            </button>
          ))}
        </div>
      </div>

      {/* Sub-tab body */}
      <div className="space-y-5 p-5">
        {subTab === 'summary' && (
          <>
            <div>
              <Label className="mb-1.5">Requirement</Label>
              <p className="text-[16px] leading-relaxed text-ink">{sentenceCase(o.subject ?? o.quote)}</p>
            </div>

            {o.reason && (
              <div className="flex items-center gap-2 rounded-[10px] border border-line bg-white px-3.5 py-2.5 text-sm text-ink">
                <span className="h-2 w-2 shrink-0 rounded-full bg-bad" aria-hidden />
                <span>{humanLabel(o.reason).label}</span>
              </div>
            )}

            {/* Field grid with 1px dividers, no tinted background */}
            <div className="grid grid-cols-2 divide-x divide-y divide-hair rounded-[10px] border border-line bg-white">
              <div className="p-3.5">
                <div className="text-[11px] font-medium uppercase tracking-[0.08em] text-ink-3">Action</div>
                <div className="mt-1 text-[16px] text-ink">{o.action ? humanLabel(o.action).label : '—'}</div>
              </div>
              <div className="p-3.5">
                <div className="text-[11px] font-medium uppercase tracking-[0.08em] text-ink-3">Threshold</div>
                <Mono className="mt-1 block text-[16px] text-ink">{formatThreshold(o.threshold) ?? '—'}</Mono>
              </div>
              <div className="p-3.5">
                <div className="text-[11px] font-medium uppercase tracking-[0.08em] text-ink-3">Location</div>
                <div className="mt-1 text-[16px] text-ink">{humanClause(o.clause, o.page)} · Page {o.page ?? '—'}</div>
              </div>
              <div className="p-3.5">
                <div className="text-[11px] font-medium uppercase tracking-[0.08em] text-ink-3">Risk score</div>
                {riskPct != null ? (
                  <div className="mt-2 flex items-center gap-2.5">
                    <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-ink-300">
                      <div className={clsx('h-full rounded-full', riskFill)} style={{ width: `${riskPct}%` }} />
                    </div>
                    <Mono className="text-sm text-ink">{riskPct}%</Mono>
                  </div>
                ) : (
                  <span className="mt-1 block text-[16px] text-ink-3" title="No risk score reported">—</span>
                )}
              </div>
            </div>

            <div className="flex flex-wrap gap-2">
              <CheckPill label={c1.label} state={c1.state} />
              <CheckPill label={c2.label} state={c2.state} />
              {c4 && <CheckPill label={c4.label} state={c4.state} />}
              {o.requires_review && (
                <span className="inline-flex items-center gap-1.5 rounded-full border border-line bg-white px-2.5 py-0.5 text-xs text-ink-2">
                  <span className="h-2 w-2 rounded-full bg-warn" aria-hidden />
                  <span>Needs human review</span>
                </span>
              )}
            </div>
          </>
        )}

        {subTab === 'evidence' && (
          <>
            <div>
              <Label className="mb-1.5">Exact source quote</Label>
              <blockquote className="rounded-[10px] border border-line bg-[#F8FAFC] px-4 py-3 text-sm leading-relaxed text-ink">
                “{o.quote}”
              </blockquote>
            </div>
            {o.bboxes.length > 0 && (
              <div>
                <Label className="mb-1.5">On page {o.page ?? '—'}</Label>
                <QuoteOnPage runId={runId} o={o} />
              </div>
            )}
            <div>
              <Label className="mb-1.5">First reader vs second reader</Label>
              <ReaderDiffTable o={o} />
            </div>
          </>
        )}

        {subTab === 'debate' && (
          <>
            {o.a5_ruling && (
              <div className="flex items-center justify-between rounded-[10px] border border-line bg-white px-4 py-3">
                <div>
                  <Label>Adjudicator ruling (a5)</Label>
                  <div className="mt-0.5 text-sm font-medium text-ink">{humanLabel(o.a5_ruling).label}</div>
                </div>
                {o.a5_confidence != null && <Mono className="text-xs text-ink-2">conf={o.a5_confidence}</Mono>}
              </div>
            )}
            {d ? (
              <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
                <DebateCard
                  title="For · Advocate (a3)"
                  tone="ok"
                  text={String(d.advocate_argument ?? 'No advocate argument recorded.')}
                />
                <DebateCard
                  title="Against · Challenger (a4)"
                  tone="warn"
                  text={String(d.challenger_argument ?? 'No challenger argument recorded.')}
                />
              </div>
            ) : (
              <Empty title="No debate recorded for this obligation." />
            )}
            {Boolean(d?.reasoning) && (
              <div className="rounded-[10px] border border-line bg-[#F8FAFC] p-3.5 text-sm text-ink">
                <Label className="mb-1">Reasoning</Label>
                <p className="leading-relaxed text-ink-2">{replaceRawIdsInText(String(d?.reasoning))}</p>
              </div>
            )}
          </>
        )}

        {subTab === 'technical' && (
          <div>
            <div className="mb-2 flex items-center justify-between">
              <Label>Raw record fields</Label>
              <Btn
                size="sm"
                kind="solid"
                icon={copiedJson ? Check : Copy}
                onClick={() => {
                  void navigator.clipboard?.writeText(JSON.stringify(techPayload, null, 2));
                  setCopiedJson(true);
                  window.setTimeout(() => setCopiedJson(false), 1500);
                }}
              >
                {copiedJson ? 'Copied' : 'Copy JSON'}
              </Btn>
            </div>
            <CollapsibleJson data={techPayload} />
          </div>
        )}
      </div>

      {/* Footer: outline style button */}
      {o.page != null && (
        <div className="flex items-center justify-between border-t border-line bg-white px-5 py-3">
          <span className="text-xs text-ink-2">Page {o.page} review status</span>
          <Btn size="sm" kind="solid" icon={Check} onClick={onToggleReview}>
            {reviewed ? 'Page reviewed' : 'Mark page reviewed'}
          </Btn>
        </div>
      )}
    </div>
  );
}

export function ObligationsTab({
  runId,
  oid,
  statusFilter,
  onStatusFilterChange,
}: {
  runId: string;
  oid?: string;
  statusFilter: ObligationFilter;
  onStatusFilterChange: (f: ObligationFilter) => void;
}) {
  const nav = useNavigate();
  const run = useRun(runId);
  const obs = useObligations(runId, run.data?.status);
  const annexLinksQ = useAnnexLinks(runId, run.data?.status);
  const annexLinks = useMemo(() => annexLinksQ.data ?? [], [annexLinksQ.data]);
  const pagesTable = usePagesTable(runId);
  const reviews = useReviews(runId);

  const [page, setPage] = useState<number | 'all'>('all');
  const [query, setQuery] = useState('');
  const [sort, setSort] = useState<SortKey>('page');

  const total = run.data?.pages ?? 0;
  const pageRowsByNum = useMemo(
    () => Object.fromEntries((pagesTable.data?.rows ?? []).map((r) => [r.page, r])),
    [pagesTable.data],
  );

  const allObs = useMemo(() => obs.data ?? [], [obs.data]);
  const counts: Record<ObligationFilter, number> = useMemo(
    () => ({
      all: allObs.length,
      VERIFIED: allObs.filter((o) => o.status === 'VERIFIED').length,
      DISPUTED: allObs.filter((o) => o.status === 'DISPUTED').length,
      QUARANTINED: allObs.filter((o) => o.status === 'QUARANTINED').length,
      needs_review: allObs.filter((o) => o.requires_review).length,
    }),
    [allObs],
  );

  const list = useMemo(() => {
    const q = query.trim().toLowerCase();
    const filtered = allObs.filter((o) => {
      if (page !== 'all' && o.page !== page) return false;
      if (statusFilter === 'needs_review' && !o.requires_review) return false;
      if (statusFilter !== 'all' && statusFilter !== 'needs_review' && o.status !== statusFilter) return false;
      if (q) {
        const hay = `${o.id} ${o.subject ?? ''} ${o.quote} ${humanClause(o.clause, o.page)}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    return [...filtered].sort((a, b) => {
      if (sort === 'risk') return (b.risk_score ?? 0) - (a.risk_score ?? 0);
      if (sort === 'clause') return humanClause(a.clause, a.page).localeCompare(humanClause(b.clause, b.page));
      return (a.page ?? 999) - (b.page ?? 999) || a.id.localeCompare(b.id);
    });
  }, [allObs, page, statusFilter, query, sort]);

  const sel = allObs.find((o) => o.id === oid) ?? list[0] ?? null;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (!list.length || t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT') return;
      const idx = sel ? list.findIndex((o) => o.id === sel.id) : -1;
      const next = e.key === 'ArrowDown' ? list[idx + 1] : e.key === 'ArrowUp' ? list[Math.max(0, idx - 1)] : undefined;
      if (next) {
        e.preventDefault();
        nav(reviewUrl(runId, 'obligations', next.id), { replace: true });
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [sel, list, nav, runId]);

  const reviewed = reviews.data ? Object.values(reviews.data.pages).filter(Boolean).length : 0;
  if (obs.isLoading) return <Skel className="h-96" />;
  if (obs.isError) return <Failure message={obs.error.message} onRetry={() => void obs.refetch()} />;

  return (
    <div className="space-y-4">
      {/* Single aligned toolbar row */}
      <div
        data-obligations-toolbar="true"
        className="flex min-h-[56px] flex-wrap items-center justify-between gap-4"
      >
        <div
          role="radiogroup"
          aria-label="Filter obligations by status"
          className="inline-flex h-9 items-center rounded-[10px] border border-line bg-[#F8FAFC] p-0.5"
        >
          {([
            ['all', 'All'],
            ['VERIFIED', 'Verified'],
            ['DISPUTED', 'Disputed'],
            ['QUARANTINED', 'Quarantined'],
            ['needs_review', 'Needs review'],
          ] as const).map(([k, lbl]) => {
            const count = counts[k];
            const active = statusFilter === k;
            const disabled = count === 0 && k !== 'all';
            return (
              <button
                key={k}
                type="button"
                role="radio"
                aria-checked={active}
                disabled={disabled}
                onClick={() => onStatusFilterChange(k)}
                className={clsx(
                  'inline-flex h-8 items-center gap-1.5 rounded-[8px] px-3 text-xs font-medium transition-all',
                  active
                    ? 'bg-white text-ink shadow-card'
                    : disabled
                      ? 'cursor-not-allowed text-ink-3'
                      : 'text-ink-2 hover:text-ink',
                )}
              >
                <span>{lbl}</span>
                <Mono className="text-ink-3">{count}</Mono>
              </button>
            );
          })}
        </div>

        <div className="flex items-center gap-2">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-3" />
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search obligations…"
              aria-label="Search obligations"
              className="h-9 w-[280px] rounded-[10px] border border-line bg-white pl-8 pr-3 text-xs text-ink outline-none placeholder:text-ink-3 focus:border-brand-500"
            />
          </div>
          <select
            value={sort}
            onChange={(e) => setSort(e.target.value as SortKey)}
            aria-label="Sort obligations"
            className="h-9 w-[160px] rounded-[10px] border border-line bg-white px-3 text-xs text-ink outline-none focus:border-brand-500"
          >
            <option value="page">Sort: Page</option>
            <option value="clause">Sort: Clause</option>
            <option value="risk">Sort: Risk</option>
          </select>
        </div>
      </div>

      {/* 3 columns aligned 16px below toolbar */}
      <div className="grid grid-cols-[240px_minmax(0,1fr)_44%] items-start gap-4">
        {/* Left: Pages (240px, sticky) */}
        <div className="sticky top-[136px] flex flex-col self-start rounded-[12px] border border-line bg-white p-3">
          <Label>Pages</Label>
          <Mono className="mt-1 text-xs text-ink-2">{reviewed} / {total} pages reviewed</Mono>
          <div className="mt-2 h-1 overflow-hidden rounded-full bg-line">
            <div className="h-full bg-ink transition-all" style={{ width: `${total ? (reviewed / total) * 100 : 0}%` }} />
          </div>
          <div className="mt-3 space-y-1">
            <button
              type="button"
              onClick={() => setPage('all')}
              className={clsx(
                'flex w-full items-center justify-between rounded-[8px] border px-2.5 py-2 text-xs font-medium transition-colors',
                page === 'all' ? 'border-brand-600 bg-[#F8FAFF] text-ink' : 'border-transparent text-ink-2 hover:bg-[#F8FAFC] hover:text-ink',
              )}
            >
              <span>All pages</span>
              <Mono className="text-ink-3">{allObs.length}</Mono>
            </button>
            {Array.from({ length: total }, (_, i) => i + 1).map((p) => {
              const n = allObs.filter((o) => o.page === p).length;
              const done = !!reviews.data?.pages[p];
              const routeRow = pageRowsByNum[p];
              const isOcr = routeRow?.bucket === 'OCR_NEEDED' || routeRow?.bucket === 'HYBRID';
              return (
                <div
                  key={p}
                  className={clsx(
                    'flex items-center gap-2 rounded-[8px] border px-2 py-1.5 transition-colors',
                    page === p ? 'border-brand-600 bg-[#F8FAFF]' : 'border-transparent hover:bg-[#F8FAFC]',
                  )}
                >
                  <Tip content={done ? `Reviewed by ${reviews.data?.by[p] ?? ''}` : 'Mark page reviewed'}>
                    <button
                      type="button"
                      aria-pressed={done}
                      aria-label={`Page ${p} reviewed`}
                      onClick={() => reviews.set.mutate({ page: p, reviewed: !done })}
                      className={clsx(
                        'flex h-[18px] w-[18px] shrink-0 items-center justify-center rounded-[4px] border-[1.5px]',
                        done ? 'border-ink bg-ink text-white' : 'border-ink-300 bg-white',
                      )}
                    >
                      {done && <Check className="h-3 w-3" strokeWidth={3} />}
                    </button>
                  </Tip>
                  <button
                    type="button"
                    onClick={() => setPage(p)}
                    className="flex min-w-0 flex-1 items-center gap-2 text-left text-xs text-ink"
                  >
                    <span className={clsx('h-1.5 w-1.5 shrink-0 rounded-full', isOcr ? 'bg-bad' : 'bg-ok')} aria-hidden />
                    <span className="truncate font-medium">Page {p}</span>
                    <Mono className="ml-auto text-ink-3">{n}</Mono>
                  </button>
                  <Tip content="Open page inspector">
                    <button
                      type="button"
                      onClick={() => nav(inspectorUrl(runId, p))}
                      className="rounded-md p-1 text-ink-3 hover:text-black"
                      aria-label={`Inspect page ${p}`}
                    >
                      <ScanLine className="h-3.5 w-3.5" strokeWidth={1.5} />
                    </button>
                  </Tip>
                </div>
              );
            })}
          </div>
        </div>

        {/* Middle: Obligation cards (12px gap, neutral, no left stripe) */}
        <div className="space-y-3">
          {list.length === 0 && (
            <Empty title={page === 'all' ? 'No obligations match the current filter.' : `No obligations on Page ${page}.`} />
          )}
          {list.map((o) => {
            const active = sel?.id === o.id;
            const tVal = formatThreshold(o.threshold);
            const c1 = c1State(o.c1);
            const c2 = c2State(o.c2);
            const c4 = o.c4 ? c4State(o.c4) : null;
            return (
              <button
                key={o.id}
                id={`ob-${o.id}`}
                type="button"
                onClick={() => nav(reviewUrl(runId, 'obligations', o.id))}
                aria-current={active || undefined}
                className={clsx(
                  'scroll-mt-[152px] flex w-full flex-col gap-2 rounded-[12px] border px-5 py-4 text-left transition-colors',
                  active
                    ? 'border-brand-600 bg-[#F8FAFF]'
                    : 'border-line bg-white hover:border-line-strong',
                )}
              >
                <div className="flex w-full items-center justify-between gap-3">
                  <div className="flex min-w-0 flex-1 items-center gap-2">
                    <Mono className="shrink-0 rounded-md border border-line bg-[#F8FAFC] px-2 py-0.5 text-[12px] text-ink-2">
                      {o.action ?? '—'}
                    </Mono>
                    <span className="truncate text-sm font-medium text-ink" title={o.subject ?? o.quote}>
                      {sentenceCase(o.subject ?? o.quote)}
                    </span>
                  </div>
                  <StatusPill status={o.status} />
                </div>

                <div className="flex w-full items-center justify-between gap-2 text-xs text-ink-2">
                  <span className="flex items-center gap-2">
                    <span>{humanClause(o.clause, o.page)}</span>
                    <span aria-hidden>·</span>
                    <span>p{o.page ?? '—'}</span>
                    <span aria-hidden>·</span>
                    <Mono className="text-ink-3">{o.id}</Mono>
                  </span>
                  {tVal && <Mono className="shrink-0 text-ink">{tVal}</Mono>}
                </div>

                <div className="flex flex-wrap items-center gap-2 pt-0.5">
                  <CheckPill label={c1.label} state={c1.state} />
                  <CheckPill label={c2.label} state={c2.state} />
                  {c4 && <CheckPill label={c4.label} state={c4.state} />}
                </div>
              </button>
            );
          })}
          {annexLinks.length > 0 && (
            <div className="mt-4 rounded-[12px] border border-line bg-[#F8FAFC] p-4" data-testid="linked-annex-rows">
              <div className="mb-2 flex items-center justify-between gap-2">
                <Label>Linked annex summary rows</Label>
                <Mono className="text-[11px] text-ink-3">{annexLinks.length} linked</Mono>
              </div>
              <p className="mb-3 text-xs text-ink-2">
                These annex summary-of-changes items matched a body paragraph and are kept visible here with their link.
              </p>
              <div className="space-y-2">
                {annexLinks.map((lnk) => {
                  const target = allObs.find((o) => o.obligation_id === lnk.linked_body_obligation_id);
                  const m = lnk.linked_body_clause_id.match(/::(\d+)$/);
                  const paraLabel = m ? `para ${m[1]}` : lnk.linked_body_clause_id;
                  return (
                    <div
                      key={lnk.annex_obligation_id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-[10px] border border-line bg-white px-3.5 py-2.5 text-xs"
                    >
                      <div className="min-w-0 flex-1">
                        <div className="truncate font-medium text-ink" title={lnk.subject}>
                          {sentenceCase(lnk.subject)}
                        </div>
                        <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[11px] text-ink-2">
                          <span>same as {paraLabel}</span>
                          {lnk.match_method && (
                            <>
                              <span aria-hidden>·</span>
                              <Mono className="text-ink-3">{lnk.match_method}</Mono>
                            </>
                          )}
                          {lnk.match_score && (
                            <>
                              <span aria-hidden>·</span>
                              <Mono className="text-ink-3">score={lnk.match_score}</Mono>
                            </>
                          )}
                        </div>
                      </div>
                      {target ? (
                        <button
                          type="button"
                          onClick={() => nav(reviewUrl(runId, 'obligations', target.id))}
                          className="inline-flex shrink-0 items-center gap-1 rounded-md border border-line bg-white px-2.5 py-1 text-[11px] font-medium text-ink hover:border-brand-600 hover:text-brand-700"
                        >
                          <span>View {paraLabel}</span>
                          <ExternalLink className="h-3 w-3" strokeWidth={1.75} aria-hidden />
                        </button>
                      ) : (
                        <Mono className="text-[11px] text-ink-3">{paraLabel}</Mono>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>

        {/* Right: Detail (44%, sticky) */}
        {sel ? (
          <ObligationDetail
            runId={runId}
            o={sel}
            reviewed={sel.page != null ? !!reviews.data?.pages[sel.page] : false}
            onToggleReview={() => sel.page != null && reviews.set.mutate({ page: sel.page, reviewed: !reviews.data?.pages[sel.page] })}
          />
        ) : (
          <div className="flex items-center justify-center rounded-[12px] border border-line bg-white p-6">
            <p className="text-sm text-ink-2">Select an obligation to inspect details.</p>
          </div>
        )}
      </div>
    </div>
  );
}
