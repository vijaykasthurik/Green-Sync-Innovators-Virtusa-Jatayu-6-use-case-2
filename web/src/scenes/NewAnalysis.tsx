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
import { adoptThumbs, renderThumbs } from '@/lib/pdfThumbs';
import { EASE, stagger } from '@/lib/motion';
import { Scene } from '@/shell/Shell';
import { useSpace } from '@/three/SpaceContext';
import { Btn, Chip, Failure, Glass, Label, Mono, Rise } from '@/ui/kit';

function Facts({ u }: { u: Upload }) {
  const done = u.classify_done;
  const pct = u.pages ? u.classified / u.pages : 0;
  const rows: [string, React.ReactNode][] = [
    ['size', fmtBytes(u.size_bytes)],
    ['pages', u.pages],
    ['native (TEXT_ONLY)', done ? u.counts.digital : '…'],
    ['scanned (OCR_NEEDED)', done ? u.counts.scanned : '…'],
    ['mixed (HYBRID)', done ? u.counts.mixed : '…'],
    ['empty', done ? u.counts.empty : '…'],
  ];
  return (
    <div className="space-y-3">
      <dl className="mono grid grid-cols-[1fr_auto] gap-x-6 gap-y-1 text-sm">
        {rows.map(([k, v]) => (
          <div key={k} className="contents">
            <dt className="text-ink-2">{k}</dt>
            <dd className="text-right text-ink">{v}</dd>
          </div>
        ))}
      </dl>
      {!done && !u.classify_error && (
        <div>
          <div className="mono mb-1 flex justify-between text-xs text-ink-2"><span>router: measure() + route()</span><span>page {u.classified}/{u.pages}</span></div>
          <div className="h-1 overflow-hidden rounded-full bg-white/70" role="progressbar" aria-valuenow={Math.round(pct * 100)} aria-valuemin={0} aria-valuemax={100} aria-label="Pages classified">
            <motion.div className="grad-fill h-full origin-left" initial={false} animate={{ scaleX: pct }} transition={{ duration: 0.3, ease: EASE }} />
          </div>
        </div>
      )}
      {u.classify_error && <p className="text-sm text-warn-ink">{u.classify_error}</p>}
      <div>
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
  const dived = useRef(false);
  const { set: setSpace } = space;
  useEffect(() => () => {
    if (!dived.current) setSpace({ mode: 'none', pages: [] });
  }, [setSpace]);

  const send = async (f: File) => {
    setErr(null);
    setToken(null);
    setDup(false);
    setFile(f);
    setBusy(true);
    renderThumbs(`file:${f.name}:${f.size}:${f.lastModified}`, f)
      .then((pages) => space.set({ mode: 'stack', pages, lit: {} }))
      .catch(() => space.set({ mode: 'none', pages: [] }));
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
      dived.current = true;
      space.set({ mode: 'carousel', energy: 0.5 }); // dive: the stack fans out into the carousel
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
      <motion.div variants={stagger} initial="initial" animate="animate" className={clsx('grid w-full max-w-[1180px] gap-4', file ? 'grid-cols-[1fr_380px]' : 'grid-cols-[1fr_380px]')}>
        <Rise>
          <Glass className={clsx('flex h-[560px] flex-col p-8', file && 'ml-auto w-[460px] !bg-white/[.82]')}>
            <Label>New analysis</Label>
            <h1 className="mt-1 text-2xl">{file ? 'Ready to analyse' : 'Drop a regulatory circular'}</h1>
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
                className={clsx('mt-6 flex flex-1 flex-col items-center justify-center gap-4 rounded-card border-2 border-dashed transition-colors duration-300', over ? 'border-g2 bg-white/60' : 'border-white/80 bg-white/30')}
              >
                <UploadCloud className="h-10 w-10 text-g2" strokeWidth={1.25} aria-hidden />
                <p className="text-ink-2">PDF · digital or scanned</p>
                <Btn kind="solid" onClick={() => input.current?.click()}>Browse</Btn>
                <input ref={input} type="file" accept="application/pdf,.pdf" className="sr-only" aria-label="Choose a circular PDF" onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) void send(f);
                  e.target.value = '';
                }} />
              </div>
            ) : (
              <div className="mt-6 flex min-h-0 flex-1 flex-col">
                <div className="flex items-start gap-3">
                  <FileText className="mt-0.5 h-5 w-5 shrink-0 text-g2" strokeWidth={1.5} aria-hidden />
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-ink" title={file.name}>{upload?.display_name ?? file.name}</div>
                    <div className="mono text-xs text-ink-2">{busy && !upload ? 'validating: validate_pdf()…' : 'validated'}</div>
                  </div>
                  <button type="button" onClick={reset} className="rounded-chip p-1.5 text-ink-2 hover:bg-white/70" aria-label="Remove file"><X className="h-4 w-4" strokeWidth={1.5} /></button>
                </div>
                <div tabIndex={0} className="scroll-panel mt-5 min-h-0 flex-1">{upload && <Facts u={upload} />}</div>
                {upload?.duplicate_of && (
                  <p className="mt-3 rounded-chip border border-[#FDE68A] bg-[#FFFBEB] px-3 py-2 text-sm text-[#92400E]">
                    Same sha256 analysed on {fmtDate(upload.duplicate_of.created_at)} — <Link className="underline" to={`/runs/${upload.duplicate_of.run_id}`}>open that run</Link>{dup ? ' or confirm to run again.' : '.'}
                  </p>
                )}
                <div className="mt-4 flex justify-end">
                  <Btn kind="grad" icon={ArrowRight} disabled={!upload} busy={busy && !!upload} onClick={() => void start(dup)}>
                    {dup ? 'Run again' : 'Start — dive in'}
                  </Btn>
                </div>
              </div>
            )}
            {err && <div className="mt-4"><Failure message={err} onRetry={reset} /></div>}
          </Glass>
        </Rise>
        <Rise>
          <Glass className="flex h-[560px] flex-col p-6">
            <Label>Compared against</Label>
            <p className="mt-1 text-sm text-ink-2">Stored reference data (read-only).</p>
            <div tabIndex={0} className="scroll-panel mt-4 min-h-0 flex-1 space-y-4">
              {ref.isError && <Failure message={ref.error.message} onRetry={() => void ref.refetch()} />}
              {ref.data?.items.map((it) => (
                <div key={it.kind}>
                  <div className="flex items-center justify-between gap-2">
                    <span className="mono text-xs text-ink-2">{it.kind}</span>
                    {it.available ? <Chip s="ok" mono>in use</Chip> : <Chip s="idle" dashed mono tip={it.unavailable_reason ?? undefined}>excluded</Chip>}
                  </div>
                  <div className="mt-1 text-sm text-ink">{it.name}</div>
                  <div className="mono text-xs text-ink-3">v={it.version ?? '—'} · {it.date ?? '—'} · {it.detail}</div>
                  {!it.available && it.unavailable_reason && <div className="mt-1 text-xs text-ink-2">{it.unavailable_reason}</div>}
                </div>
              ))}
              {!!ref.data?.rules.length && (
                <div>
                  <span className="mono text-xs text-ink-2">rule_repository</span>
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
