import { AnimatePresence, motion } from 'framer-motion';
import { AlertTriangle, FileText, Play, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { api, isApiError } from '@/api/client';
import { useUpload } from '@/api/queries';
import type { RunSummary, Upload } from '@/api/types';
import { DropZone } from '@/components/run/DropZone';
import { ReferenceCard } from '@/components/run/ReferenceCard';
import { Button, Card, ErrorCard, PageHeader } from '@/components/ui';
import { fmtBytes, fmtDate } from '@/lib/format';

export function useStageUpload() {
  const [token, setToken] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [fileName, setFileName] = useState<string | null>(null);
  const upload = useUpload(token);
  const send = async (f: File) => {
    setErr(null);
    setToken(null);
    setFileName(f.name);
    setBusy(true);
    const form = new FormData();
    form.append('file', f);
    try {
      const meta = await api<Upload>('/api/uploads', { form });
      setToken(meta.token);
    } catch (e) {
      setErr(isApiError(e) ? e.message : 'The file could not be uploaded.');
    } finally {
      setBusy(false);
    }
  };
  const reset = () => {
    setToken(null);
    setErr(null);
    setFileName(null);
  };
  return { token, err, busy, fileName, upload: upload.data, send, reset };
}

function Counts({ u }: { u: Upload }) {
  const pct = u.pages ? Math.round((u.classified / u.pages) * 100) : 0;
  return (
    <div className="mt-3">
      {u.classify_error ? (
        <p className="text-sm text-review">{u.classify_error}</p>
      ) : u.classify_done ? (
        <div className="flex flex-wrap gap-x-5 gap-y-1 text-sm">
          <span><span className="num font-semibold text-ink-900">{u.counts.digital}</span> digital</span>
          <span><span className="num font-semibold text-ink-900">{u.counts.scanned}</span> scanned</span>
          {u.counts.mixed > 0 && <span><span className="num font-semibold text-ink-900">{u.counts.mixed}</span> partly scanned</span>}
          {u.counts.empty > 0 && <span><span className="num font-semibold text-ink-900">{u.counts.empty}</span> blank</span>}
        </div>
      ) : (
        <div>
          <div className="flex justify-between text-sm text-ink-500">
            <span>Looking at page types…</span>
            <span className="num">Page {u.classified} of {u.pages}</span>
          </div>
          <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-neutral-bg" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label="Page types checked">
            <motion.div className="h-full origin-left rounded-full bg-accent" initial={false} animate={{ scaleX: pct / 100 }} transition={{ duration: 0.3, ease: 'easeOut' }} />
          </div>
        </div>
      )}
    </div>
  );
}

export default function NewCheck() {
  const nav = useNavigate();
  const qc = useQueryClient();
  const st = useStageUpload();
  const [starting, setStarting] = useState(false);
  const [startErr, setStartErr] = useState<string | null>(null);
  const [dupConfirm, setDupConfirm] = useState(false);
  const u = st.upload;
  useEffect(() => setDupConfirm(false), [st.token]);
  // A file dropped on Home arrives here in router state and is uploaded straight away.
  const loc = useLocation();
  const handedOver = (loc.state as { file?: File } | null)?.file;
  const { send } = st;
  const taken = useRef<File | null>(null);
  useEffect(() => {
    if (handedOver instanceof File && taken.current !== handedOver) {
      taken.current = handedOver;
      nav('/new', { replace: true, state: null });
      void send(handedOver);
    }
  }, [handedOver, nav, send]);

  const start = async (allowDuplicate: boolean) => {
    if (!st.token) return;
    setStarting(true);
    setStartErr(null);
    const form = new FormData();
    form.append('upload_token', st.token);
    if (allowDuplicate) form.append('allow_duplicate', 'true');
    try {
      const run = await api<RunSummary>('/api/runs', { form });
      void qc.invalidateQueries({ queryKey: ['runs'] });
      nav(`/runs/${run.run_id}/live`);
    } catch (e) {
      if (isApiError(e) && e.code === 'duplicate') setDupConfirm(true);
      else setStartErr(isApiError(e) ? e.message : 'The check could not be started.');
    } finally {
      setStarting(false);
    }
  };

  return (
    <>
      <PageHeader title="New check" subtitle="Upload a regulatory circular. It is compared with your bank’s policy and system rules." />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_380px]">
        <div className="space-y-4">
          <AnimatePresence mode="wait" initial={false}>
            {!st.token && !st.busy ? (
              <motion.div key="drop" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.15 }}>
                <DropZone onFile={(f) => void st.send(f)} />
              </motion.div>
            ) : (
              <motion.div key="file" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ duration: 0.2, ease: 'easeOut' }}>
                <Card className="p-5">
                  <div className="flex items-start gap-4">
                    <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-lg bg-accent-soft text-accent">
                      <FileText className="h-5 w-5" aria-hidden />
                    </span>
                    <div className="min-w-0 flex-1">
                      <div className="truncate font-medium text-ink-900" title={u?.display_name ?? st.fileName ?? ''}>
                        {u?.display_name ?? st.fileName}
                      </div>
                      <div className="text-sm text-ink-500">
                        {u ? `${fmtBytes(u.size_bytes)} · ${u.pages} ${u.pages === 1 ? 'page' : 'pages'}` : 'Checking the file…'}
                      </div>
                      {u && <Counts u={u} />}
                    </div>
                    <button type="button" onClick={st.reset} className="rounded-lg p-1.5 text-ink-500 hover:bg-subtle" aria-label="Remove file">
                      <X className="h-4 w-4" aria-hidden />
                    </button>
                  </div>
                  {u?.duplicate_of && (
                    <div className="mt-4 flex items-start gap-3 rounded-lg bg-review-bg p-3 text-sm text-ink-700">
                      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-review" aria-hidden />
                      <div>
                        This exact file was already checked on {fmtDate(u.duplicate_of.created_at)}.{' '}
                        <Link className="font-medium text-accent underline-offset-2 hover:underline" to={`/runs/${u.duplicate_of.run_id}`}>
                          Open the earlier result
                        </Link>
                        {dupConfirm ? ' or confirm below to check it again.' : '.'}
                      </div>
                    </div>
                  )}
                </Card>
              </motion.div>
            )}
          </AnimatePresence>
          {st.err && <ErrorCard message={st.err} onRetry={st.reset} />}
          {startErr && <ErrorCard message={startErr} />}
          <div className="flex items-center justify-end gap-3">
            {dupConfirm ? (
              <Button variant="primary" icon={Play} loading={starting} onClick={() => void start(true)}>
                Check it again
              </Button>
            ) : (
              <Button variant="primary" icon={Play} disabled={!u} loading={starting} onClick={() => void start(false)}>
                Start check
              </Button>
            )}
          </div>
        </div>
        <ReferenceCard />
      </div>
    </>
  );
}
