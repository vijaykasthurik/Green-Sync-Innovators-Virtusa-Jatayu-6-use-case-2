import { ArrowLeft, Check, Copy, Play, ScanLine, ShieldCheck } from 'lucide-react';
import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import type { RunSummary } from '@/api/types';
import { fmtDuration } from '@/lib/format';
import { humanLabel } from '@/lib/labels';
import { inspectorUrl, liveUrl, reviewUrl } from '@/lib/routes';
import { Mono } from '@/ui/kit';

export function RunHeader({
  runId,
  run,
  auditEvents,
  auditVerified,
  pageSubtitle,
  mode,
}: {
  runId: string;
  run: RunSummary | undefined;
  auditEvents?: number | null;
  auditVerified?: boolean | null;
  pageSubtitle?: string;
  mode: 'review' | 'inspector';
}) {
  const nav = useNavigate();
  const [copiedTrace, setCopiedTrace] = useState(false);

  const st = humanLabel(run?.status);
  const dotColor =
    run?.status === 'succeeded' ? 'bg-ok' : run?.status === 'failed' ? 'bg-bad' : 'bg-ink-300';
  const pagesTotal = run?.pages ?? null;
  const eventCount = auditEvents ?? null;

  const copyTrace = () => {
    if (!run?.check_id) return;
    void navigator.clipboard?.writeText(run.check_id);
    setCopiedTrace(true);
    window.setTimeout(() => setCopiedTrace(false), 1500);
  };

  return (
    <div className="shrink-0 rounded-[12px] border border-line bg-white px-6 py-5">
      {/* Row 1: File name + right-side text links */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex min-w-0 flex-1 items-baseline gap-3">
          <h1 className="min-w-0 truncate text-[28px] font-light leading-tight text-ink" title={run?.display_name ?? undefined}>
            {run?.display_name ?? '—'}
          </h1>
          {pageSubtitle && (
            <span className="shrink-0 text-[16px] font-normal text-ink-2">{pageSubtitle}</span>
          )}
        </div>
        <div className="flex shrink-0 items-center gap-5 text-sm">
          <button
            type="button"
            onClick={() => nav(liveUrl(runId))}
            className="inline-flex items-center gap-1.5 font-medium text-black underline decoration-foam underline-offset-2 hover:decoration-black"
          >
            <Play className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden />
            <span>Pipeline replay</span>
          </button>
          {mode === 'review' ? (
            <button
              type="button"
              onClick={() => nav(inspectorUrl(runId, 1))}
              className="inline-flex items-center gap-1.5 font-medium text-black underline decoration-foam underline-offset-2 hover:decoration-black"
            >
              <ScanLine className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden />
              <span>Page inspector</span>
            </button>
          ) : (
            <button
              type="button"
              onClick={() => nav(reviewUrl(runId))}
              className="inline-flex items-center gap-1.5 font-medium text-black underline decoration-foam underline-offset-2 hover:decoration-black"
            >
              <ArrowLeft className="h-3.5 w-3.5" strokeWidth={1.75} aria-hidden />
              <span>Back to review</span>
            </button>
          )}
        </div>
      </div>

      {/* Row 2: Neutral status pill with dot, run_id, duration, pages, neutral C6 badge, trace_id copy */}
      <div className="mt-2.5 flex flex-wrap items-center gap-3 text-[13px]">
        <span className="inline-flex items-center gap-2 rounded-full border border-line bg-white px-2.5 py-0.5 text-xs font-medium text-ink">
          <span className={`h-2 w-2 rounded-full ${dotColor}`} aria-hidden />
          <span>{st.label}</span>
        </span>
        <Mono className="text-xs text-ink-2" title="Run ID">{runId}</Mono>
        <span className="text-ink-3" aria-hidden>·</span>
        <Mono className="text-xs text-ink-2" title="Duration">{fmtDuration(run?.duration_s)}</Mono>
        <span className="text-ink-3" aria-hidden>·</span>
        <Mono className="text-xs text-ink-2" title="Total pages">
          {pagesTotal != null ? `${pagesTotal} ${pagesTotal === 1 ? 'page' : 'pages'}` : '—'}
        </Mono>
        <span className="inline-flex items-center gap-1.5 rounded-full border border-line bg-white px-2.5 py-0.5 text-xs text-ink-2">
          <ShieldCheck
            className={`h-3.5 w-3.5 ${auditVerified === false ? 'text-bad' : auditVerified === true ? 'text-ok' : 'text-ink-3'}`}
            strokeWidth={1.75}
            aria-hidden
          />
          <span className="mono">
            {eventCount != null ? `${eventCount} events` : 'audit'} · {auditVerified === false ? 'check failed' : auditVerified === true ? 'chain ok' : 'not verified'}
          </span>
        </span>
        {run?.check_id && (
          <button
            type="button"
            onClick={copyTrace}
            title={`Copy trace_id: ${run.check_id}`}
            aria-label="Copy trace ID"
            className="inline-flex items-center gap-1 rounded-full border border-line bg-white px-2.5 py-0.5 text-xs text-ink-2 transition-colors hover:border-line-strong hover:text-ink"
          >
            {copiedTrace ? <Check className="h-3 w-3 text-ok" /> : <Copy className="h-3 w-3" />}
            <span>{copiedTrace ? 'Copied trace ID' : 'Trace ID'}</span>
          </button>
        )}
      </div>
    </div>
  );
}
