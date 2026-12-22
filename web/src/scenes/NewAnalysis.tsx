import clsx from 'clsx';
import { motion } from 'framer-motion';
import { ArrowRight, FileText, UploadCloud, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { api, isApiError } from '@/api/client';
import { useReference, useUpload } from '@/api/queries';
import type { RunSummary, Upload } from '@/api/types';
import { fmtBytes, fmtDate } from '@/lib/format';
import { adoptThumbs } from '@/lib/pdfThumbs';
import { EASE, stagger } from '@/lib/motion';
import { Scene } from '@/shell/Shell';
import { useSpace } from '@/three/SpaceContext';
import { Btn, Chip, Failure, Glass, Label, Mono, Rise } from '@/ui/kit';

function Facts({ u }: { u: Upload }) {
  const done = u.classify_done;
  const pct = u.pages ? u.classified / u.pages : 0;
  const busy = !done && !u.classify_error;
  // While the router is still classifying, counts are partial: show the running tally, marked as
  // pending, instead of a bare ellipsis that reads as "no data".
  const count = (n: number) =>
    done ? n : u.classify_error ? <span className="text-ink-3">not determined</span> : <span className="text-ink-3">{n} <span className="text-[11px]">· classifying</span></span>;
  const rows: [string, React.ReactNode][] = [
    ['size', fmtBytes(u.size_bytes)],
    ['pages', u.pages],
    ['native (TEXT_ONLY)', count(u.counts.digital)],
    ['scanned (OCR_NEEDED)', count(u.counts.scanned)],
    ['mixed (HYBRID)', count(u.counts.mixed)],
    ['empty', count(u.counts.empty)],
  ];
  return (
    <div className="space-y-4">
      {busy && (
        <div aria-live="polite">
          <div className="mono mb-1.5 flex justify-between text-xs text-ink-2">
            <span>Classifying pages…</span>
            <span>page {u.classified}/{u.pages}</span>
          </div>
          <div className="h-1.5 overflow-hidden rounded-full bg-mist" role="progressbar" aria-valuenow={Math.round(pct * 100)} aria-valuemin={0} aria-valuemax={100} aria-label="Pages classified">
            <motion.div className="grad-fill h-full origin-left" initial={false} animate={{ scaleX: pct }} transition={{ duration: 0.3, ease: EASE }} />
          </div>
        </div>
      )}
      {u.classify_error && <p className="text-sm text-warn-ink">{u.classify_error}</p>}
      <dl className="mono divide-y divide-hair rounded-card border border-line bg-white/80 px-4 text-sm">
        {rows.map(([k, v]) => (
          <div key={k} className="flex items-center justify-between py-2.5">
            <dt className="text-ink-2">{k}</dt>
            <dd className="font-medium text-ink">{v}</dd>
          </div>
        ))}
      </dl>
      <div className="rounded-card border border-line bg-surface-subtle/70 p-3.5">
        <Label className="mb-1">sha256</Label>
        <Mono className="block break-all text-xs text-ink-2">{u.sha256}</Mono>
      </div>
    </div>
  );
}

export default function NewAnalysis() {
  const nav = useNavigate();
  const loc = useLocation();
  const qc = useQueryClient();
  const space = useSpace();
  const ref = useReference();
  const [token, setToken] = useState<string | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [over, setOver] = useState(false);
  const [dup, setDup] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const upload = useUpload(token).data;

  // Leaving without starting clears the stack; after a dive the Live Pipeline owns the 3D space.
  const { set: setSpace } = space;
  useEffect(() => {
    setSpace({ mode: 'none', pages: [] });
  }, [setSpace]);

  const send = async (f: File) => {
    setErr(null);
    setToken(null);
    setDup(false);
    setFile(f);
    setBusy(true);
    setSpace({ mode: 'none', pages: [] });
    const form = new FormData();
    form.append('file', f);
    try {
      const meta = await api<Upload>('/api/uploads', { form });
      setToken(meta.token);
    } catch (e) {
      setErr(isApiError(e) ? e.message : 'Upload failed.');
      space.set({ mode: 'none', pages: [] });
    } finally {
      setBusy(false);
    }
  };

  // A file handed over from elsewhere (router state) starts immediately.
  const handed = (loc.state as { file?: File } | null)?.file;
  const taken = useRef<File | null>(null);
  useEffect(() => {
    if (handed instanceof File && taken.current !== handed) {
      taken.current = handed;
      nav('/new', { replace: true, state: null });
      void send(handed);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [handed]);

  const start = async (allowDuplicate: boolean) => {
    if (!token) return;
    setBusy(true);
    const form = new FormData();
    form.append('upload_token', token);
    if (allowDuplicate) form.append('allow_duplicate', 'true');
    try {
      const run = await api<RunSummary>('/api/runs', { form });
      if (file) adoptThumbs(`file:${file.name}:${file.size}:${file.lastModified}`, `run:${run.run_id}`);
      void qc.invalidateQueries({ queryKey: ['runs'] });
      nav(`/runs/${run.run_id}/live`);
    } catch (e) {
      if (isApiError(e) && e.code === 'duplicate') setDup(true);
      else setErr(isApiError(e) ? e.message : 'Could not start.');
    } finally {
      setBusy(false);
    }
  };

  const reset = () => {
    setToken(null);
    setFile(null);
    setErr(null);
    setDup(false);
    space.set({ mode: 'none', pages: [] });
  };

  return (
    <Scene className="items-center justify-center">
      <motion.div variants={stagger} initial="initial" animate="animate" className="grid w-full max-w-[1360px] grid-cols-[1.2fr_1fr] gap-6">
        <Rise>
          <Glass className="flex h-[min(680px,calc(100vh-128px))] flex-col border-line/80 bg-white/85 p-9 shadow-lift">
            <Label>New analysis</Label>
            <h1 className="mt-1 text-2xl font-normal text-ink">{file ? 'Ready to analyse' : 'Drop a regulatory circular'}</h1>
            {!file ? (
              <div
                onDragOver={(e) => {
                  e.preventDefault();
                  setOver(true);
                }}
                onDragLeave={() => setOver(false)}
                onDrop={(e) => {
                  e.preventDefault();
                  setOver(false);
                  const f = e.dataTransfer.files?.[0];
                  if (f) void send(f);
                }}
                className={clsx(
                  'mt-6 flex flex-1 flex-col items-center justify-center gap-4 rounded-card border-2 border-dashed p-8 text-center transition-all duration-200',
                  over
                    ? 'border-brand-600 bg-brand-50/70'
                    : 'border-line-strong bg-surface-subtle/60 hover:border-brand-500/60 hover:bg-brand-50/30',
                )}
              >
                <div className="flex h-14 w-14 items-center justify-center rounded-2xl border border-brand-100 bg-brand-50 text-brand-600">
                  <UploadCloud className="h-7 w-7" strokeWidth={1.5} aria-hidden />
                </div>
                <div>
                  <p className="text-base font-medium text-ink">Drag and drop your PDF here</p>
                  <p className="mt-1 text-sm text-ink-3">PDF · digital or scanned regulatory circulars</p>
                </div>
                <Btn kind="primary" onClick={() => input.current?.click()}>Browse</Btn>
                <input ref={input} type="file" accept="application/pdf,.pdf" className="sr-only" aria-label="Choose a circular PDF" onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) void send(f);
                  e.target.value = '';
                }} />
              </div>
            ) : (
              <div className="mt-6 flex min-h-0 flex-1 flex-col">
                <div className="flex items-start gap-3 rounded-card border border-line bg-surface-subtle/70 p-3.5">
                  <FileText className="mt-0.5 h-5 w-5 shrink-0 text-brand-600" strokeWidth={1.5} aria-hidden />
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-sm font-medium text-ink" title={file.name}>{upload?.display_name ?? file.name}</div>
                    <div className="mono mt-0.5 text-xs text-ink-3">{busy && !upload ? 'validating: validate_pdf()…' : 'validated'}</div>
                  </div>
                  <button type="button" onClick={reset} className="rounded-chip p-1.5 text-ink-3 hover:bg-white hover:text-ink" aria-label="Remove file"><X className="h-4 w-4" strokeWidth={1.5} /></button>
                </div>
                <div tabIndex={0} className="scroll-panel mt-5 min-h-0 flex-1">{upload && <Facts u={upload} />}</div>
                {upload?.duplicate_of && (
                  <p className="mt-3 rounded-chip border border-warn-border bg-warn-bg px-3 py-2 text-sm text-warn-ink">
                    Same sha256 analysed on {fmtDate(upload.duplicate_of.created_at)} — <Link className="underline" to={`/runs/${upload.duplicate_of.run_id}`}>open that run</Link>{dup ? ' or confirm to run again.' : '.'}
                  </p>
                )}
                <div className="mt-4 flex justify-end">
                  <Btn kind="primary" icon={ArrowRight} disabled={!upload} busy={busy && !!upload} onClick={() => void start(dup)}>
                    {dup ? 'Run again' : 'Start — dive in'}
                  </Btn>
                </div>
              </div>
            )}
            {err && <div className="mt-4"><Failure message={err} onRetry={reset} /></div>}
          </Glass>
        </Rise>
        <Rise>
          <Glass className="flex h-[min(680px,calc(100vh-128px))] flex-col border-line/80 bg-white/85 p-8 shadow-lift">
            <Label>Compared against</Label>
            <p className="mt-1 text-sm text-ink-3">Stored reference data (read-only).</p>
            <div tabIndex={0} className="scroll-panel mt-4 min-h-0 flex-1 space-y-3 pr-1">
              {ref.isError && <Failure message={ref.error.message} onRetry={() => void ref.refetch()} />}
              {ref.data?.items.map((it) => (
                <div key={it.kind} className="rounded-card border border-line bg-white/90 p-3.5 transition-colors hover:border-line-strong">
                  <div className="flex items-center justify-between gap-2">
                    <span className="mono text-xs font-medium text-ink-2">{it.kind}</span>
                    {it.available ? <Chip s="ok" mono>in use</Chip> : <Chip s="idle" dashed mono tip={it.unavailable_reason ?? undefined}>excluded</Chip>}
                  </div>
                  <div className="mt-1.5 text-sm font-medium text-ink">{it.name}</div>
                  <div className="mono mt-0.5 text-xs text-ink-3">v={it.version ?? '—'} · {it.date ?? '—'} · {it.detail}</div>
                  {!it.available && it.unavailable_reason && <div className="mt-1.5 text-xs text-ink-2">{it.unavailable_reason}</div>}
                </div>
              ))}
              {!!ref.data?.rules.length && (
                <div className="rounded-card border border-line bg-white/90 p-3.5">
                  <span className="mono text-xs font-medium text-ink-2">rule_repository</span>
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {ref.data.rules.map((r) => <Chip key={r.rule_id} s={r.status === 'live' ? 'info' : 'idle'} mono tip={r.subject}>{r.rule_id}@{r.version}</Chip>)}
                  </div>
                </div>
              )}
            </div>
          </Glass>
        </Rise>
      </motion.div>
    </Scene>
  );
}
