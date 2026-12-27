/**
 * Bank policies management, clause extraction detail, and analysis coverage view.
 *
 * Card and panel layout structure adapted from "Corbel — Sales Analytics Dashboard"
 * by Code and Chill (21st.dev), rewritten for VINCARA OS compliance APIs.
 */

import * as Dialog from '@radix-ui/react-dialog';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import clsx from 'clsx';
import { ArrowLeft, FileSearch, FileUp, Search, ShieldAlert, X } from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { api, isApiError } from '@/api/client';
import { reviewUrl } from '@/lib/routes';
import { Btn, Chip, HoldButton, Loading, Mono, useWait } from '@/ui/kit';

export interface PolicyItem {
  sha256: string;
  short_sha: string;
  name: string;
  filename: string;
  version: number;
  status: 'active' | 'superseded' | 'withdrawn' | string;
  uploaded_at: string;
  uploaded_by: string;
  page_count: number | null;
  clause_count: number | null;
  parsed_at: string | null;
  embedding_backend: string | null;
  error: string | null;
  used_by_runs: string[];
  effective_date?: string | null;
  parse_status?: 'parsed' | 'running' | 'failed' | 'pending' | string;
  is_thin_structure?: boolean;
}

interface PoliciesResponse {
  policies: PolicyItem[];
  active_sha256: string | null;
  has_any: boolean;
}

interface PolicyEvent {
  ts?: string;
  stage: string;
  page: number | null;
  status: string;
  detail: string;
}

interface PolicyClause {
  clause_id: string;
  heading_path: string[];
  heading: string;
  text: string;
  page_start: number;
  page_end: number;
  char_start: number;
  char_end: number;
  requires_review: boolean;
  review_reasons: string[];
}

interface PolicyAnalysisRun {
  run_id: string;
  display_name: string;
  status: string | null;
  created_at: string | null;
}

interface PolicyAnalysisMatch {
  clause_id: string;
  run_id: string;
  run_name: string;
  finding_id: string;
  obligation_id: string;
  obligation_title: string;
  verdict: string;
  diff_count: number;
}

interface PolicyDetailResponse {
  policy: PolicyItem;
  clauses: PolicyClause[];
  events: PolicyEvent[];
  analysis: {
    runs: PolicyAnalysisRun[];
    matches: PolicyAnalysisMatch[];
    unmatched_clause_ids: string[];
  };
}

function ClauseStatusCell({ p }: { p: PolicyItem }) {
  if (p.error || p.parse_status === 'failed') {
    return (
      <span className="text-xs font-medium text-[#A32D2D]" title={p.error ?? undefined}>
        Parse failed
      </span>
    );
  }
  if (p.parse_status === 'running') {
    return <span className="text-xs text-[#8A5A05]">Parsing…</span>;
  }
  if (p.clause_count == null) {
    return <span className="text-xs text-[#6C747C]">Not parsed</span>;
  }
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <span className="text-sm font-medium text-[#1F2E4A]">{p.clause_count}</span>
      {p.is_thin_structure && (
        <span className="rounded bg-[#F6F2EB] px-1.5 py-0.5 text-[10px] font-medium text-[#8A5A05]">
          thin structure
        </span>
      )}
    </div>
  );
}

function PolicyDetailView({
  sha256,
  initialTab,
  onBack,
}: {
  sha256: string;
  initialTab: 'clauses' | 'analysis';
  onBack: () => void;
}) {
  const [tab, setTab] = useState<'clauses' | 'analysis'>(initialTab);
  const [query, setQuery] = useState('');
  const [jumpId, setJumpId] = useState('');
  const [highlightedId, setHighlightedId] = useState<string | null>(null);

  useEffect(() => {
    setTab(initialTab);
  }, [initialTab, sha256]);

  const detailQ = useQuery<PolicyDetailResponse>({
    queryKey: ['admin-policy-detail', sha256],
    queryFn: () => api<PolicyDetailResponse>(`/api/admin/policies/${encodeURIComponent(sha256)}/detail`),
    refetchInterval: (q) => (q.state.data?.policy.parse_status === 'running' ? 2000 : false),
  });

  const d = detailQ.data;
  const p = d?.policy;
  const clauses = useMemo(() => d?.clauses ?? [], [d?.clauses]);
  const events = d?.events ?? [];

  const filteredClauses = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return clauses;
    return clauses.filter(
      (c) =>
        c.clause_id.toLowerCase().includes(q) ||
        c.heading.toLowerCase().includes(q) ||
        c.text.toLowerCase().includes(q),
    );
  }, [clauses, query]);

  const jumpToClause = (cid: string) => {
    if (!cid) return;
    setTab('clauses');
    setQuery('');
    setHighlightedId(cid);
    requestAnimationFrame(() => {
      document.getElementById(`clause-${cid}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    });
  };

  if (detailQ.isLoading) {
    return (
      <div className="rounded-[14px] border border-[#889098]/35 bg-white p-8 shadow-[0_1px_3px_rgba(31,46,74,0.04)]">
        <p className="text-sm text-[#6C747C]">Loading policy extraction…</p>
      </div>
    );
  }

  if (detailQ.isError || !d || !p) {
    return (
      <div className="rounded-[14px] border border-[#A32D2D]/40 bg-[#F8EEEE] p-6 text-sm text-[#A32D2D]">
        <p>Could not load policy detail.</p>
        <button type="button" onClick={onBack} className="mt-3 text-xs font-medium underline">
          Back to policies
        </button>
      </div>
    );
  }

  const parseState: 'parsed' | 'running' | 'pending' | 'failed' =
    p.error || p.parse_status === 'failed'
      ? 'failed'
      : clauses.length > 0 || p.parse_status === 'parsed'
        ? 'parsed'
        : p.parse_status === 'pending'
          ? 'pending'
          : 'running';

  const failedEvent = [...events].reverse().find((ev) => ev.status === 'error');

  return (
    <div className="space-y-6">
      {/* Header + Provenance (hash lives here, not in the table) */}
      <section className="rounded-[14px] border border-[#889098]/35 bg-white p-6 shadow-[0_1px_3px_rgba(31,46,74,0.04),0_10px_28px_-14px_rgba(31,46,74,0.10)]">
        <div className="flex flex-wrap items-start justify-between gap-4 border-b border-[#889098]/25 pb-4">
          <div>
            <button
              type="button"
              onClick={onBack}
              className="mb-2 inline-flex items-center gap-1.5 text-xs font-medium text-[#1F2E4A] hover:underline"
            >
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden />
              <span>All policies</span>
            </button>
            <div className="flex flex-wrap items-center gap-2.5">
              <h2 className="font-display text-2xl font-semibold text-[#1F2E4A]">{p.name}</h2>
              <Chip s={p.status === 'active' ? 'ok' : p.status === 'withdrawn' ? 'bad' : 'idle'}>
                {p.status === 'superseded' ? 'not active' : p.status}
              </Chip>
              <span className="text-xs text-[#6C747C]">v{p.version}</span>
            </div>
            <p className="mt-1 text-xs text-[#6C747C]">{p.filename}</p>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setTab('clauses')}
              className={clsx(
                'rounded-lg px-3.5 py-2 text-xs font-medium transition-colors',
                tab === 'clauses' ? 'bg-[#1F2E4A] text-[#F8F9FA]' : 'border border-[#889098]/50 text-[#343A40] hover:border-[#1F2E4A]',
              )}
            >
              Extracted clauses ({clauses.length})
            </button>
            <button
              type="button"
              onClick={() => setTab('analysis')}
              className={clsx(
                'rounded-lg px-3.5 py-2 text-xs font-medium transition-colors',
                tab === 'analysis' ? 'bg-[#1F2E4A] text-[#F8F9FA]' : 'border border-[#889098]/50 text-[#343A40] hover:border-[#1F2E4A]',
              )}
            >
              View analysis ({d.analysis.runs.length} {d.analysis.runs.length === 1 ? 'run' : 'runs'})
            </button>
          </div>
        </div>

        <dl className="mt-4 grid grid-cols-1 gap-4 text-xs sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <dt className="text-[#6C747C]">Effective date</dt>
            <dd className="mt-1 font-medium text-[#1F2E4A]">{p.effective_date ?? 'Not stated in document'}</dd>
          </div>
          <div>
            <dt className="text-[#6C747C]">Uploaded</dt>
            <dd className="mt-1 text-[#343A40]">
              {p.uploaded_at.slice(0, 19).replace('T', ' ')} UTC · {p.uploaded_by}
            </dd>
          </div>
          <div>
            <dt className="text-[#6C747C]">Pages &amp; clauses</dt>
            <dd className="mt-1 text-[#343A40]">
              {p.page_count != null ? `${p.page_count} pages` : 'Pages not reported'} ·{' '}
              {p.clause_count != null ? `${p.clause_count} clauses` : 'Not parsed'}
            </dd>
          </div>
          <div>
            <dt className="text-[#6C747C]">Content hash (SHA-256)</dt>
            <dd className="mt-1 break-all text-[#1F2E4A]">
              <Mono title={p.sha256}>{p.short_sha}</Mono>
            </dd>
          </div>
        </dl>
      </section>

      {/* Section 5: Observation when a multi-page document yields one clause or single heading level */}
      {parseState === 'parsed' && p.is_thin_structure && (
        <div
          role="note"
          className="rounded-[14px] border border-[#8A5A05]/40 bg-[#F6F2EB] px-5 py-4 text-sm text-[#8A5A05]"
        >
          <p className="font-medium">Thin document structure observed</p>
          <p className="mt-1 text-xs leading-relaxed">
            The parse succeeded ({p.page_count} pages, {clauses.length} {clauses.length === 1 ? 'clause' : 'clauses'}),
            but the structure found is thinner than the document probably has. Headings numbered outside{' '}
            <em>Chapter N</em>, <em>N. Heading</em>, or <em>(a) Heading</em> collapse into fewer sections — inspect
            the extracted text below before relying on the clause count.
          </p>
        </div>
      )}

      {/* Four states: failed -> stage + reason; running -> stage log; parsed -> clauses or analysis */}
      {parseState === 'failed' ? (
        <section className="rounded-[14px] border border-[#A32D2D]/40 bg-[#F8EEEE] p-6 text-[#A32D2D]">
          <div className="flex items-center gap-2 text-sm font-semibold">
            <ShieldAlert className="h-4 w-4 shrink-0" aria-hidden />
            <span>Parsing failed{failedEvent ? ` at stage "${failedEvent.stage}"` : ''}</span>
          </div>
          <p className="mt-2 text-sm">{p.error ?? failedEvent?.detail ?? 'The document could not be parsed.'}</p>
        </section>
      ) : parseState === 'pending' ? (
        <section className="rounded-[14px] border border-[#889098]/35 bg-white p-6">
          <h3 className="font-display text-base font-semibold text-[#1F2E4A]">Not parsed yet</h3>
          <p className="mt-1.5 text-sm text-[#6C747C]">
            This policy has been stored, and clause extraction has not started yet.
          </p>
        </section>
      ) : parseState === 'running' ? (
        <section className="rounded-[14px] border border-[#889098]/35 bg-white p-6">
          <h3 className="font-display text-base font-semibold text-[#1F2E4A]">Parsing in progress</h3>
          <ul className="mt-3 space-y-1.5 text-xs text-[#343A40]">
            {events.map((ev, i) => (
              <li key={i} className="flex flex-wrap items-center gap-2">
                <span className="font-medium text-[#1F2E4A]">{ev.stage}</span>
                {ev.page != null && <span className="text-[#6C747C]">page {ev.page}</span>}
                <span className="text-[#6C747C]">{ev.status}</span>
                <span>{ev.detail}</span>
              </li>
            ))}
          </ul>
        </section>
      ) : tab === 'clauses' ? (
        <section className="rounded-[14px] border border-[#889098]/35 bg-white p-6 shadow-[0_1px_3px_rgba(31,46,74,0.04),0_10px_28px_-14px_rgba(31,46,74,0.10)]">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#889098]/25 pb-4">
            <div className="relative flex-1 min-w-[240px] max-w-[420px]">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[#6C747C]" aria-hidden />
              <input
                type="search"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search clauses by id, heading, or text…"
                aria-label="Search extracted clauses"
                className="h-9 w-full rounded-lg border border-[#889098] bg-white pl-9 pr-3 text-sm text-[#343A40] placeholder:text-[#6C747C] focus:border-[#1F2E4A] focus:outline-none"
              />
            </div>

            <div className="flex items-center gap-2">
              <select
                value={jumpId}
                onChange={(e) => {
                  setJumpId(e.target.value);
                  jumpToClause(e.target.value);
                }}
                aria-label="Jump to clause id"
                className="h-9 max-w-[280px] rounded-lg border border-[#889098] bg-white px-2.5 text-xs text-[#343A40] focus:border-[#1F2E4A] focus:outline-none"
              >
                <option value="">Jump to clause…</option>
                {clauses.map((c) => (
                  <option key={c.clause_id} value={c.clause_id}>
                    {c.clause_id}
                  </option>
                ))}
              </select>
              <span className="text-xs text-[#6C747C]">
                Showing {filteredClauses.length} of {clauses.length}
              </span>
            </div>
          </div>

          {filteredClauses.length === 0 ? (
            <p className="py-8 text-center text-sm text-[#6C747C]">No clauses match your search.</p>
          ) : (
            <div className="divide-y divide-[#889098]/20">
              {filteredClauses.map((c) => {
                const depth = Math.min(Math.max((c.heading_path.length || 1) - 1, 0), 3);
                const indentCls = depth === 0 ? 'pl-0' : depth === 1 ? 'pl-5' : depth === 2 ? 'pl-10' : 'pl-14';
                const pageLabel = c.page_start === c.page_end ? `Page ${c.page_start}` : `Pages ${c.page_start}–${c.page_end}`;
                return (
                  <article
                    key={c.clause_id}
                    id={`clause-${c.clause_id}`}
                    className={clsx(
                      'py-5 transition-colors',
                      indentCls,
                      highlightedId === c.clause_id && 'bg-[#EDF3F0]/60 px-3 rounded-lg',
                    )}
                  >
                    <div className="flex flex-wrap items-baseline justify-between gap-2">
                      <h3 className="text-base font-semibold text-[#1F2E4A]">{c.heading}</h3>
                      <div className="flex flex-wrap items-center gap-3 text-xs text-[#6C747C]">
                        <span>{pageLabel}</span>
                        <Mono className="text-[11px] text-[#6C747C]">
                          chars {c.char_start}–{c.char_end}
                        </Mono>
                      </div>
                    </div>
                    <div className="mt-0.5 text-[11px] text-[#6C747C]">
                      <Mono>{c.clause_id}</Mono>
                    </div>
                    <p className="mt-2.5 max-w-[72ch] whitespace-pre-wrap text-[15px] leading-relaxed text-[#343A40]">
                      {c.text}
                    </p>
                  </article>
                );
              })}
            </div>
          )}
        </section>
      ) : (
        /* View analysis */
        <div className="space-y-6">
          <section className="rounded-[14px] border border-[#889098]/35 bg-white p-6 shadow-[0_1px_3px_rgba(31,46,74,0.04)]">
            <h3 className="font-display text-lg font-semibold text-[#1F2E4A]">
              Runs using this policy ({d.analysis.runs.length})
            </h3>
            {d.analysis.runs.length === 0 ? (
              <p className="mt-2 text-sm text-[#6C747C]">No analyses have used this policy yet.</p>
            ) : (
              <ul className="mt-3 divide-y divide-[#889098]/25">
                {d.analysis.runs.map((r) => (
                  <li key={r.run_id} className="flex flex-wrap items-center justify-between gap-3 py-2.5 text-sm">
                    <Link to={reviewUrl(r.run_id)} className="font-medium text-[#1F2E4A] hover:underline">
                      {r.display_name}
                    </Link>
                    <span className="text-xs text-[#6C747C]">
                      {r.status ?? 'unknown'} {r.created_at ? `· ${r.created_at.slice(0, 19).replace('T', ' ')} UTC` : ''}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="rounded-[14px] border border-[#889098]/35 bg-white p-6 shadow-[0_1px_3px_rgba(31,46,74,0.04)]">
            <h3 className="font-display text-lg font-semibold text-[#1F2E4A]">
              Matched clauses ({d.analysis.matches.length})
            </h3>
            {d.analysis.matches.length === 0 ? (
              <p className="mt-2 text-sm text-[#6C747C]">No circular obligations matched clauses in this policy.</p>
            ) : (
              <ul className="mt-3 divide-y divide-[#889098]/25">
                {d.analysis.matches.map((m, idx) => (
                  <li key={`${m.run_id}:${m.finding_id}:${m.clause_id}:${idx}`} className="py-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <button
                        type="button"
                        onClick={() => jumpToClause(m.clause_id)}
                        className="text-left text-xs font-medium text-[#1F2E4A] hover:underline"
                      >
                        <Mono>{m.clause_id}</Mono>
                      </button>
                      <Chip s={m.verdict === 'aligned' ? 'ok' : m.verdict === 'divergent' ? 'bad' : 'idle'}>
                        {m.verdict}
                      </Chip>
                    </div>
                    <p className="mt-1 text-sm text-[#343A40]">{m.obligation_title}</p>
                    <p className="mt-0.5 text-xs text-[#6C747C]">
                      Run: {m.run_name} · {m.diff_count} {m.diff_count === 1 ? 'difference' : 'differences'}
                    </p>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="rounded-[14px] border border-[#889098]/35 bg-white p-6 shadow-[0_1px_3px_rgba(31,46,74,0.04)]">
            <h3 className="font-display text-lg font-semibold text-[#1F2E4A]">
              Untouched clauses — no circular obligation matched ({d.analysis.unmatched_clause_ids.length})
            </h3>
            {d.analysis.unmatched_clause_ids.length === 0 ? (
              <p className="mt-2 text-sm text-[#1B6B45]">Every extracted clause was matched by at least one circular obligation.</p>
            ) : (
              <ul className="mt-3 divide-y divide-[#889098]/20">
                {d.analysis.unmatched_clause_ids.map((cid) => {
                  const cl = clauses.find((c) => c.clause_id === cid);
                  return (
                    <li key={cid} className="flex flex-wrap items-center justify-between gap-3 py-2.5 text-sm">
                      <div className="min-w-0">
                        <p className="font-medium text-[#1F2E4A]">{cl?.heading ?? cid}</p>
                        <p className="text-xs text-[#6C747C]">
                          <Mono>{cid}</Mono>
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => jumpToClause(cid)}
                        className="shrink-0 text-xs font-medium text-[#1F2E4A] underline underline-offset-2"
                      >
                        Inspect clause
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </section>
        </div>
      )}
    </div>
  );
}

/** "Chapter 3" / "2. Collateral…" / "(a)" → the number a reader would quote, and the nearest title. */
function clauseLabel(c: PolicyClause): { number: string; heading: string; firstLine: string } {
  const path = c.heading_path.length ? c.heading_path : [c.heading];
  const split = (h: string) => /^(Chapter\s+\S+|\d+(?:\.\d+)*\.?|\([A-Za-z0-9]+\))\s*(.*)$/.exec(h);
  const last = split(path[path.length - 1] ?? '');
  let number = last?.[1]?.replace(/\.$/, '') ?? '—';
  let heading = last ? (last[2] ?? '') : (path[path.length - 1] ?? '');
  if (number.startsWith('(') && path.length > 1) {
    const parent = split(path[path.length - 2] ?? '');
    if (parent?.[1]) number = `${parent[1].replace(/\.$/, '')}${number}`;
    heading = heading || (parent?.[2] ?? '');
  }
  const lines = c.text.split('\n').map((l) => l.trim()).filter(Boolean);
  const firstLine = lines.find((l) => l !== path[path.length - 1]) ?? lines[0] ?? '';
  return { number, heading, firstLine };
}

function ReadingLog({ events }: { events: PolicyEvent[] }) {
  return (
    <ul className="mt-2 space-y-1 text-xs text-[#343A40]">
      {events.map((ev, i) => (
        <li key={i} className="flex flex-wrap items-center gap-2">
          <span className="font-medium text-[#1F2E4A]">{ev.stage}</span>
          {ev.page != null && <span className="text-[#6C747C]">page {ev.page}</span>}
          <span className="text-[#6C747C]">{ev.status}</span>
          {/* Hashes belong in the details view, not here. */}
          <span>{ev.detail.replace(/\s*\((?:v\d+, )?[0-9a-f]{12}\)/g, '')}</span>
        </li>
      ))}
    </ul>
  );
}

/** What the upload became, shown where it was started: the log while reading, then the clauses. */
function UploadResult({
  sha256,
  name,
  events,
  onClose,
}: {
  sha256: string;
  name: string;
  events: PolicyEvent[];
  onClose: () => void;
}) {
  const q = useQuery<PolicyDetailResponse>({
    queryKey: ['admin-policy-detail', sha256],
    queryFn: () => api<PolicyDetailResponse>(`/api/admin/policies/${encodeURIComponent(sha256)}/detail`),
    // The stream can drop; the stored state is asked again until reading has ended.
    refetchInterval: (query) => {
      const state = query.state.data?.policy.parse_status;
      return state === 'parsed' || state === 'failed' ? false : 2000;
    },
  });
  const state = q.data?.policy.parse_status;
  const failedEvent = [...(q.data?.events ?? []), ...events].reverse().find((e) => e.status === 'error');
  const failed = state === 'failed' || events.some((e) => e.status === 'error');
  const done = !failed && state === 'parsed';
  const log = q.data?.events?.length ? q.data.events : events;
  const clauses = done ? (q.data?.clauses ?? []) : [];

  return (
    <div aria-label="Uploaded policy" className="mb-6 rounded-[12px] border border-[#889098]/40 bg-[#F8F9FA] p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <h3 className="font-display text-base font-semibold text-[#1F2E4A]">{name}</h3>
          <Chip s={failed ? 'bad' : done ? 'ok' : 'idle'}>
            {failed ? 'reading failed' : done ? `${clauses.length} ${clauses.length === 1 ? 'clause' : 'clauses'} read` : 'reading'}
          </Chip>
        </div>
        <button type="button" onClick={onClose} aria-label="Close upload result" className="rounded-md p-1 text-[#6C747C] hover:text-[#1F2E4A]">
          <X className="h-4 w-4" strokeWidth={1.75} />
        </button>
      </div>

      {failed ? (
        <div role="alert" className="mt-3 text-sm text-[#A32D2D]">
          <p>{q.data?.policy.error ?? failedEvent?.detail ?? 'The document could not be read.'}</p>
          <p className="mt-1 text-xs">No clauses were extracted.</p>
        </div>
      ) : done ? (
        <>
          <details className="mt-3">
            <summary className="cursor-pointer text-xs text-[#6C747C]">Reading log ({log.length} lines)</summary>
            <ReadingLog events={log} />
          </details>
          {clauses.length === 0 ? (
            <p className="mt-3 text-sm text-[#343A40]">The document was read and no clauses were found in it.</p>
          ) : (
            <ul aria-label="Extracted clauses" className="mt-3 max-h-[420px] divide-y divide-[#889098]/25 overflow-y-auto">
              {clauses.map((c) => {
                const label = clauseLabel(c);
                return (
                  <li key={c.clause_id} className="grid grid-cols-[72px_minmax(0,1fr)_auto] gap-3 py-2.5 text-sm">
                    <span className="font-medium text-[#1F2E4A]">{label.number}</span>
                    <span className="min-w-0">
                      <span className="block font-medium text-[#1F2E4A]">{label.heading}</span>
                      <span className="block truncate text-xs text-[#343A40]">{label.firstLine}</span>
                    </span>
                    <span className="whitespace-nowrap text-xs text-[#6C747C]">page {c.page_start}</span>
                  </li>
                );
              })}
            </ul>
          )}
        </>
      ) : (
        <div aria-label="Policy parsing stream" className="mt-2 max-h-44 overflow-y-auto">
          {q.isError && <p role="alert" className="text-xs text-[#A32D2D]">The reading state could not be fetched. Trying again.</p>}
          <ReadingLog events={log} />
        </div>
      )}
    </div>
  );
}

export function BankPoliciesPanel() {
  const qc = useQueryClient();
  const fileRef = useRef<HTMLInputElement | null>(null);
  const [name, setName] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [busySha, setBusySha] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ tone: 'ok' | 'bad'; text: string } | null>(null);
  const [streamingSha, setStreamingSha] = useState<string | null>(null);
  const [events, setEvents] = useState<PolicyEvent[]>([]);
  const [confirmTarget, setConfirmTarget] = useState<PolicyItem | null>(null);
  const [uploaded, setUploaded] = useState<{ sha256: string; name: string } | null>(null);
  const [selected, setSelected] = useState<{ sha256: string; tab: 'clauses' | 'analysis' } | null>(null);

  const q = useQuery<PoliciesResponse>({
    queryKey: ['admin-policies'],
    queryFn: () => api<PoliciesResponse>('/api/admin/policies'),
  });
  const wait = useWait(q.isLoading);

  useEffect(() => {
    if (!streamingSha || typeof EventSource === 'undefined') return;
    const es = new EventSource(`/api/admin/policies/${encodeURIComponent(streamingSha)}/events`, {
      withCredentials: true,
    });
    es.addEventListener('policy', (ev) => {
      try {
        const parsed = JSON.parse(ev.data) as PolicyEvent;
        setEvents((prev) => [...prev, parsed]);
        if (parsed.stage === 'done' || parsed.stage === 'error') {
          es.close();
          setStreamingSha(null);
          void qc.invalidateQueries({ queryKey: ['admin-policies'] });
          void qc.invalidateQueries({ queryKey: ['admin-policy-detail', streamingSha] });
        }
      } catch {
        // Ignore malformed SSE lines.
      }
    });
    es.onerror = () => {
      es.close();
      setStreamingSha(null);
    };
    return () => es.close();
  }, [qc, streamingSha]);

  const upload = async () => {
    setNotice(null);
    if (!file) {
      setNotice({ tone: 'bad', text: 'Choose a PDF file to upload.' });
      return;
    }
    setBusy(true);
    setEvents([]);
    setUploaded(null);
    try {
      const fd = new FormData();
      fd.append('file', file);
      if (name.trim()) fd.append('name', name.trim());
      const res = await api<PolicyItem & { is_duplicate?: boolean; parsing?: boolean }>(
        '/api/admin/policies',
        { method: 'POST', form: fd },
      );
      setName('');
      setFile(null);
      if (fileRef.current) fileRef.current.value = '';
      setUploaded({ sha256: res.sha256, name: res.name });
      void qc.invalidateQueries({ queryKey: ['admin-policy-detail', res.sha256] });
      if (res.parsing) setStreamingSha(res.sha256);
      if (res.is_duplicate && !res.parsing) {
        setNotice({ tone: 'ok', text: `${res.name} matches a document already read — marked active.` });
      }
      void qc.invalidateQueries({ queryKey: ['admin-policies'] });
    } catch (err) {
      setNotice({ tone: 'bad', text: isApiError(err) ? err.message : String(err) });
    } finally {
      setBusy(false);
    }
  };

  const withdraw = async (sha256: string) => {
    setNotice(null);
    setBusySha(sha256);
    try {
      const res = await api<PolicyItem>(
        `/api/admin/policies/${encodeURIComponent(sha256)}/withdraw`,
        { method: 'POST' },
      );
      setNotice({
        tone: 'ok',
        text: `Marked ${res.name} withdrawn. Stored evidence preserved.`,
      });
      void qc.invalidateQueries({ queryKey: ['admin-policies'] });
    } catch (err) {
      setNotice({ tone: 'bad', text: isApiError(err) ? err.message : String(err) });
    } finally {
      setBusySha(null);
    }
  };

  const remove = async (sha256: string) => {
    setNotice(null);
    setBusySha(sha256);
    try {
      const res = await api<{ name: string }>(`/api/admin/policies/${encodeURIComponent(sha256)}`, {
        method: 'DELETE',
      });
      if (uploaded?.sha256 === sha256) setUploaded(null);
      setNotice({
        tone: 'ok',
        text: `Deleted ${res.name} and its clauses. The audit record keeps who deleted it and when.`,
      });
      void qc.invalidateQueries({ queryKey: ['admin-policies'] });
    } catch (err) {
      setNotice({ tone: 'bad', text: isApiError(err) ? err.message : String(err) });
    } finally {
      setBusySha(null);
      setConfirmTarget(null);
    }
  };

  if (selected) {
    return (
      <PolicyDetailView
        sha256={selected.sha256}
        initialTab={selected.tab}
        onBack={() => setSelected(null)}
      />
    );
  }

  const policies = (!wait && q.data?.policies) || [];

  return (
    <section
      aria-label="Bank policies"
      className="rounded-[14px] border border-[#889098]/35 bg-white p-6 shadow-[0_1px_3px_rgba(31,46,74,0.04),0_10px_28px_-14px_rgba(31,46,74,0.10)]"
    >
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <h2 className="font-display text-lg font-semibold text-[#1F2E4A]">Stored policies</h2>
          <span className="text-xs text-[#6C747C]">{policies.length} stored</span>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <input
            type="text"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Policy display name"
            aria-label="Policy display name"
            className="h-9 rounded-lg border border-[#889098] bg-white px-3 text-xs text-[#343A40] placeholder:text-[#6C747C] focus:border-[#1F2E4A] focus:outline-none"
          />
          <input
            ref={fileRef}
            type="file"
            accept="application/pdf,.pdf"
            aria-label="Policy PDF file"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            className="text-xs text-[#343A40] file:mr-2 file:rounded-lg file:border file:border-[#889098] file:bg-[#F8F9FA] file:px-3 file:py-1.5 file:text-xs file:font-medium file:text-[#1F2E4A]"
          />
          <Btn kind="primary" size="sm" busy={busy} onClick={() => void upload()}>
            <FileUp className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden />
            <span>Upload policy</span>
          </Btn>
        </div>
      </div>

      {notice && (
        <div
          role="alert"
          className={`mb-4 flex items-center gap-2 rounded-lg border px-3.5 py-2.5 text-xs ${
            notice.tone === 'ok'
              ? 'border-[#1B6B45]/40 bg-[#EDF3F0] text-[#1B6B45]'
              : 'border-[#A32D2D]/40 bg-[#F8EEEE] text-[#A32D2D]'
          }`}
        >
          {notice.tone === 'bad' && <ShieldAlert className="h-3.5 w-3.5 shrink-0" />}
          <span>{notice.text}</span>
        </div>
      )}

      {uploaded && (
        <UploadResult sha256={uploaded.sha256} name={uploaded.name} events={events} onClose={() => setUploaded(null)} />
      )}

      {wait && <Loading wait={wait} label="Loading stored policies" size="small" />}
      {!wait && q.isError && (
        <p className="text-sm text-[#A32D2D]">Could not load stored policies.</p>
      )}
      {!wait && !q.isError && policies.length === 0 && (
        <div className="rounded-[12px] border border-dashed border-[#889098]/50 bg-[#F8F9FA] px-6 py-8 text-center">
          <FileSearch className="mx-auto h-6 w-6 text-[#6C747C]" strokeWidth={1.5} aria-hidden />
          <p className="mt-2 text-sm font-medium text-[#1F2E4A]">No bank policy uploaded yet</p>
          <p className="mt-1 text-xs text-[#6C747C]">
            Upload a policy PDF above to extract its clauses and compare future circulars against it.
          </p>
        </div>
      )}

      {policies.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left text-xs">
            <thead className="border-b border-[#889098]/40 text-[11px] uppercase tracking-[0.05em] text-[#6C747C]">
              <tr>
                <th className="py-2.5 pr-3 font-medium">Policy</th>
                <th className="py-2.5 pr-3 font-medium">Version</th>
                <th className="py-2.5 pr-3 font-medium">Status</th>
                <th className="py-2.5 pr-3 font-medium">Clauses</th>
                <th className="py-2.5 pr-3 font-medium">Effective</th>
                <th className="py-2.5 pr-3 font-medium">Uploaded</th>
                <th className="py-2.5 pr-3 font-medium">Runs</th>
                <th className="py-2.5 text-right font-medium">Actions</th>
              </tr>
            </thead>
            <tbody>
              {policies.map((p) => (
                <tr key={p.sha256} className="border-t border-[#889098]/25 align-middle hover:bg-[#F8F9FA]/60">
                  <td className="py-3 pr-3">
                    <button
                      type="button"
                      onClick={() => setSelected({ sha256: p.sha256, tab: 'clauses' })}
                      className="text-left font-medium text-[#1F2E4A] hover:underline"
                    >
                      {p.name}
                    </button>
                    <div className="text-[11px] text-[#6C747C]">{p.filename}</div>
                  </td>
                  <td className="whitespace-nowrap py-3 pr-3 text-[#343A40]">v{p.version}</td>
                  <td className="whitespace-nowrap py-3 pr-3">
                    <Chip s={p.status === 'active' ? 'ok' : p.status === 'withdrawn' ? 'bad' : 'idle'}>
                      {p.status === 'superseded' ? 'not active' : p.status}
                    </Chip>
                  </td>
                  <td className="whitespace-nowrap py-3 pr-3">
                    <ClauseStatusCell p={p} />
                  </td>
                  <td className="whitespace-nowrap py-3 pr-3 text-[#343A40]">
                    {p.effective_date ?? <span className="text-[#6C747C]">Not stated</span>}
                  </td>
                  <td className="whitespace-nowrap py-3 pr-3 text-[#343A40]">
                    <div>{p.uploaded_at.slice(0, 19).replace('T', ' ')} UTC</div>
                    <div className="text-[11px] text-[#6C747C]">{p.uploaded_by}</div>
                  </td>
                  <td className="whitespace-nowrap py-3 pr-3 text-[#343A40]">
                    {p.used_by_runs.length > 0 ? p.used_by_runs.length : <span className="text-[#6C747C]">None yet</span>}
                  </td>
                  <td className="whitespace-nowrap py-3 text-right">
                    <div className="flex items-center justify-end gap-2">
                      <Btn size="sm" onClick={() => setSelected({ sha256: p.sha256, tab: 'clauses' })}>
                        View clauses
                      </Btn>
                      {p.used_by_runs.length > 0 && (
                        <Btn size="sm" onClick={() => setSelected({ sha256: p.sha256, tab: 'analysis' })}>
                          View analysis
                        </Btn>
                      )}
                      {p.status !== 'withdrawn' ? (
                        <HoldButton
                          disabled={busySha === p.sha256}
                          subLabel="Hold"
                          className="!h-8 !px-3 !text-xs"
                          onConfirm={() => void withdraw(p.sha256)}
                        >
                          Withdraw
                        </HoldButton>
                      ) : null}
                      <Btn
                        size="sm"
                        disabled={busySha === p.sha256 || p.used_by_runs.length > 0}
                        title={p.used_by_runs.length > 0 ? 'Past checks compared against this policy, so it can only be withdrawn' : undefined}
                        onClick={() => setConfirmTarget(p)}
                      >
                        Delete
                      </Btn>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <Dialog.Root open={!!confirmTarget} onOpenChange={(o) => !o && setConfirmTarget(null)}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-[90] bg-[#1F2E4A]/20 backdrop-blur-[2px]" />
          <Dialog.Content className="fixed left-1/2 top-1/2 z-[91] w-[440px] max-w-[92vw] -translate-x-1/2 -translate-y-1/2 rounded-[16px] border border-[#889098]/35 bg-white p-6 shadow-[0_20px_50px_-15px_rgba(31,46,74,0.22)] outline-none">
            <div className="flex items-start justify-between gap-3">
              <Dialog.Title className="font-display text-lg font-semibold text-[#1F2E4A]">
                Delete “{confirmTarget?.name}”?
              </Dialog.Title>
              <button
                type="button"
                onClick={() => setConfirmTarget(null)}
                aria-label="Close confirmation"
                className="rounded-md p-1 text-[#6C747C] transition-colors hover:bg-[#F8F9FA] hover:text-[#1F2E4A]"
              >
                <X className="h-4 w-4" strokeWidth={1.75} />
              </button>
            </div>
            <Dialog.Description className="mt-2.5 text-sm leading-relaxed text-[#343A40]">
              This removes version v{confirmTarget?.version}, its PDF and its extracted clauses. It cannot be undone.
              The audit record keeps who deleted it and when. To keep the document, withdraw it instead.
            </Dialog.Description>
            <div className="mt-6 flex items-center justify-end gap-2.5">
              <Btn size="sm" onClick={() => setConfirmTarget(null)}>
                Cancel
              </Btn>
              <Btn
                size="sm"
                kind="danger"
                busy={busySha === confirmTarget?.sha256}
                onClick={() => confirmTarget && void remove(confirmTarget.sha256)}
              >
                Delete policy
              </Btn>
            </div>
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </section>
  );
}
