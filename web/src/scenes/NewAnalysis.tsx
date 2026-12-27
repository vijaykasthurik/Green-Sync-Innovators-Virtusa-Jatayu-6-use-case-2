// A new check starts with two documents: the bank's policy and the circular. What was found in each,
// and which comparisons will not run, is on the screen before anyone commits.
import { useQueryClient } from '@tanstack/react-query';
import clsx from 'clsx';
import { ArrowRight, CheckCircle2, FileUp, Landmark, UploadCloud, X } from 'lucide-react';
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { api, isApiError } from '@/api/client';
import { useComparisonPlan, usePoliciesToChoose, useReference, useUpload } from '@/api/queries';
import type { ComparisonPlan, RunSummary, StoredPolicy, Upload } from '@/api/types';
import { fmtBytes, fmtDate, plural } from '@/lib/format';
import { adoptThumbs } from '@/lib/pdfThumbs';
import { Scene } from '@/shell/Shell';
import { Btn, Failure, Loading, Mono, useWait } from '@/ui/kit';

const PAIRS: [keyof ComparisonPlan['pairs'], string][] = [
  ['circular_policy', 'Circular with policy'],
  ['circular_rule', 'Circular with live rules'],
  ['policy_rule', 'Policy with live rules'],
];

/** A PDF on its way to the server: checked there, then looked at page by page. */
function useStagedPdf() {
  const [file, setFile] = useState<File | null>(null);
  const [label, setLabel] = useState<string | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [fetching, setFetching] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const latest = useRef<object | null>(null);
  const found = useUpload(token);

  const clear = () => {
    latest.current = null;
    setFile(null);
    setLabel(null);
    setToken(null);
    setFetching(false);
    setError(null);
  };
  const send = async (f: File) => {
    clear();
    const mark = {};
    latest.current = mark;
    setFile(f);
    setLabel(f.name);
    const form = new FormData();
    form.append('file', f);
    try {
      const meta = await api<Upload>('/api/uploads', { form });
      if (latest.current === mark) setToken(meta.token);
    } catch (e) {
      if (latest.current === mark) setError(isApiError(e) ? e.message : 'The upload did not reach the server.');
    }
  };
  const sendUrl = async (rawUrl: string) => {
    const trimmed = rawUrl.trim();
    if (!trimmed) return;
    clear();
    const mark = {};
    latest.current = mark;
    setLabel(trimmed);
    setFetching(true);
    try {
      const meta = await api<Upload>('/api/uploads/from-url', {
        json: { url: trimmed },
      });
      if (latest.current === mark) {
        setLabel(meta.display_name);
        setToken(meta.token);
      }
    } catch (e) {
      if (latest.current === mark) setError(isApiError(e) ? e.message : 'Could not fetch the PDF from that URL.');
    } finally {
      if (latest.current === mark) setFetching(false);
    }
  };
  return { file, label, token, fetching, found: found.data, error: error ?? found.error?.message ?? null, send, sendUrl, clear };
}
type Staged = ReturnType<typeof useStagedPdf>;

function Drop({ label, hint, onFile }: { label: string; hint: string; onFile: (f: File) => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        const f = e.dataTransfer.files[0];
        if (f) onFile(f);
      }}
      className={clsx(
        'flex flex-1 flex-col items-center justify-center gap-3 rounded-[12px] border border-dashed p-6 text-center transition-all duration-150',
        over ? 'border-[#1F2E4A] bg-[#1F2E4A]/[0.04]' : 'border-[#889098]/60 bg-[#F8F9FA]/70 hover:border-[#1F2E4A]/50',
      )}
    >
      <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#1F2E4A]/[0.07] text-[#1F2E4A]" aria-hidden>
        <UploadCloud className="h-5 w-5" strokeWidth={1.75} />
      </span>
      <p className="max-w-[34ch] text-sm text-[#343A40]">{hint}</p>
      <Btn size="sm" onClick={() => input.current?.click()}>Choose a file</Btn>
      <input
        ref={input}
        type="file"
        accept="application/pdf,.pdf"
        tabIndex={-1}
        className="sr-only"
        aria-label={label}
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) onFile(f);
          e.target.value = '';
        }}
      />
    </div>
  );
}

function Rows({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <dl className="divide-y divide-hair text-sm">
      {rows.map(([k, v]) => (
        <div key={k} className="flex items-baseline justify-between gap-6 py-2">
          <dt className="shrink-0 text-ink-2">{k}</dt>
          <dd className="min-w-0 text-right text-ink">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

/** Pages with no text of their own, or only some. The count is partial until every page was looked at. */
function opticalReading(u: Upload): ReactNode {
  const n = u.counts.scanned + u.counts.mixed;
  if (u.classify_error) return 'not known';
  if (!u.classify_done) return `${n} so far, ${u.classified} of ${u.pages} pages looked at`;
  return n ? `${n} of ${u.pages}` : 'none';
}

function FileFacts({ doc, status, seen, hash }: { doc: Staged; status: string; seen: ReactNode; hash?: boolean }) {
  const u = doc.found;
  const shownName = u?.display_name ?? doc.label ?? doc.file?.name;
  return (
    <div className="min-h-0 flex-1">
      <div className="flex items-start gap-3">
        <div className="min-w-0 flex-1">
          <p className="truncate font-medium text-ink" title={shownName}>{shownName}</p>
          <p className="text-sm text-ink-2" aria-live="polite">{doc.error ? 'not accepted' : u ? status : doc.fetching ? 'fetching PDF from URL' : 'uploading and checking the file'}</p>
        </div>
        <button type="button" onClick={doc.clear} className="rounded-chip p-1.5 text-ink-2 hover:bg-ivory-medium hover:text-ink" aria-label={`Remove ${shownName ?? 'file'}`}>
          <X className="h-4 w-4" strokeWidth={1.5} aria-hidden />
        </button>
      </div>
      {doc.error && <div className="mt-4"><Failure message={doc.error} /></div>}
      {u && (
        <div className="mt-3">
          <Rows rows={[['Pages', u.pages], ['Pages that need optical reading', opticalReading(u)], ['Size', fmtBytes(u.size_bytes)], ['Seen before', seen]]} />
          {u.classify_error && <p className="mt-2 text-sm text-warn-ink">{u.classify_error}</p>}
          {hash && <Mono className="mt-2 block break-all text-xs text-ink-2" title="sha256 of the file">{u.sha256}</Mono>}
        </div>
      )}
    </div>
  );
}

function StoredFacts({ p }: { p: StoredPolicy }) {
  const unread = 'not known until it is read';
  return (
    <>
      <Rows
        rows={[
          ['Pages', p.pages ?? unread],
          ['Pages that need optical reading', p.pages_needing_ocr === null || p.pages_needing_ocr === undefined ? unread : p.pages_needing_ocr || 'none'],
          ['Seen before', p.already_read ? 'yes, and it will not be read again' : 'stored, not read yet'],
        ]}
      />
      {p.error && <p className="mt-2 text-sm text-bad-ink">{p.error}</p>}
    </>
  );
}

export default function NewAnalysis() {
  const nav = useNavigate();
  const loc = useLocation();
  const qc = useQueryClient();
  const reference = useReference();
  const stored = usePoliciesToChoose();
  const waitStored = useWait(stored.isLoading);
  const circular = useStagedPdf();
  const [urlInput, setUrlInput] = useState('');
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [again, setAgain] = useState(false);

  // Show only the bank's uploaded internal policies, defaulting to the active one.
  const policies = stored.data?.items;
  const choice = policies?.find((p) => p.status === 'active')?.sha256 ?? policies?.[0]?.sha256;
  const chosen = policies?.find((p) => p.sha256 === choice);
  const plan = useComparisonPlan(choice ?? null);

  // A file handed over from another screen starts here at once.
  const handed = (loc.state as { file?: File } | null)?.file;
  const taken = useRef<File | null>(null);
  useEffect(() => {
    if (handed instanceof File && taken.current !== handed) {
      taken.current = handed;
      nav('/new', { replace: true, state: null });
      void circular.send(handed);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [handed]);

  const sendCircular = (f: File) => {
    setErr(null);
    setAgain(false);
    void circular.send(f);
  };
  const missing = !circular.found
    ? 'Add the circular to start.'
    : !choice
      ? 'No bank policy is stored yet. Ask an admin to upload one.'
      : !plan.data
        ? 'Working out which comparisons will run.'
        : null;

  const start = async () => {
    if (missing || !circular.token || !choice) return;
    setErr(null);
    setBusy(true);
    const form = new FormData();
    form.append('upload_token', circular.token);
    if (again) form.append('allow_duplicate', 'true');
    form.append('policy_sha256', choice);
    try {
      const run = await api<RunSummary>('/api/runs', { form });
      const f = circular.file;
      if (f) adoptThumbs(`file:${f.name}:${f.size}:${f.lastModified}`, `run:${run.run_id}`);
      void qc.invalidateQueries({ queryKey: ['runs'] });
      nav(`/runs/${run.run_id}/live`);
    } catch (e) {
      if (isApiError(e) && e.code === 'duplicate') setAgain(true);
      else setErr(isApiError(e) ? e.message : 'The check could not be started.');
    } finally {
      setBusy(false);
    }
  };

  const dup = circular.found?.duplicate_of;
  const rules = reference.data?.rules.filter((r) => r.status === 'live');
  const willRun = plan.data && PAIRS.filter(([k]) => plan.data.pairs[k]?.will_run).length;
  const card =
    'flex min-h-[340px] flex-col rounded-[14px] border border-[#889098]/35 bg-white p-6 shadow-[0_1px_3px_rgba(31,46,74,0.04),0_10px_28px_-14px_rgba(31,46,74,0.10)]';

  return (
    <Scene>
      <div className="mx-auto w-full max-w-[1200px] space-y-6 px-2 py-2 sm:px-6">
        <header className="border-b border-[#889098]/25 pb-5">
          <div className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[#6C747C]">Analysis</div>
          <h1 className="mt-1 font-display text-[28px] font-semibold tracking-[-0.025em] text-[#1F2E4A]">
            New analysis
          </h1>
          <p className="mt-1 text-sm text-[#343A40]">
            Two documents are compared: the bank’s policy and the regulator’s circular.
          </p>
        </header>

        <div className="grid gap-6 lg:grid-cols-2">
          <section aria-label="The bank’s policy" className={card}>
            <div className="mb-4 flex items-center gap-2.5 border-b border-[#889098]/25 pb-3">
              <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#1F2E4A]/[0.07] text-[#1F2E4A]" aria-hidden>
                <Landmark className="h-4 w-4" strokeWidth={1.75} />
              </span>
              <h2 className="font-display text-lg font-semibold text-[#1F2E4A]">The bank’s policy</h2>
            </div>
            {waitStored && <Loading wait={waitStored} label="Loading stored policies" size="small" />}
            {stored.isError && <Failure message={stored.error.message} onRetry={() => void stored.refetch()} />}
            <div className="scroll-panel max-h-[190px] space-y-2 p-0.5">
              {policies && policies.length === 0 && (
                <div className="rounded-[12px] border border-dashed border-[#889098]/50 bg-[#F8F9FA] px-5 py-6 text-center">
                  <p className="text-sm text-[#343A40]">
                    {stored.data?.all_withdrawn
                      ? 'All stored bank policies have been withdrawn. Ask an admin to upload or restore a policy.'
                      : 'No bank policy is stored yet. Ask an admin to upload one.'}
                  </p>
                </div>
              )}
              {policies?.map((p) => (
                <div
                  key={p.sha256}
                  className={clsx(
                    'rounded-[10px] border px-3.5 py-3 transition-colors',
                    choice === p.sha256 ? 'border-[#1F2E4A]/40 bg-[#1F2E4A]/[0.04]' : 'border-[#889098]/35 bg-white',
                  )}
                >
                  <span className="block text-sm font-semibold text-[#1F2E4A]">{p.name}</span>
                  <span className="mt-0.5 block text-xs text-[#6C747C]">
                    {`version ${p.version}, ${p.status === 'active' ? 'the bank’s active policy' : 'not the active one'}, stored ${fmtDate(p.uploaded_at)}`}
                  </span>
                </div>
              ))}
            </div>
            <div className="mt-3 flex min-h-0 flex-1 flex-col">
              {chosen && <StoredFacts p={chosen} />}
            </div>
          </section>

          <section aria-label="The circular" className={card}>
            <div className="mb-4 flex items-center gap-2.5 border-b border-[#889098]/25 pb-3">
              <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#1F2E4A]/[0.07] text-[#1F2E4A]" aria-hidden>
                <FileUp className="h-4 w-4" strokeWidth={1.75} />
              </span>
              <h2 className="font-display text-lg font-semibold text-[#1F2E4A]">The circular</h2>
            </div>
            {circular.file || circular.label ? (
              <FileFacts
                doc={circular}
                status="validated"
                hash
                seen={
                  dup ? (
                    <>Same sha256 analysed on {fmtDate(dup.created_at)}. <Link className="underline underline-offset-2" to={`/runs/${dup.run_id}`}>Open that check</Link></>
                  ) : (
                    'no'
                  )
                }
              />
            ) : (
              <div className="flex flex-1 flex-col gap-3.5">
                <Drop label="Choose a circular PDF" hint="Drop the circular here, as a PDF. Scanned pages are read too." onFile={sendCircular} />
                <div className="border-t border-[#889098]/25 pt-3.5">
                  <label htmlFor="circular-url-input" className="mb-1.5 block text-xs font-medium text-[#343A40]">
                    Or paste a circular PDF URL
                  </label>
                  <div className="flex gap-2">
                    <input
                      id="circular-url-input"
                      type="url"
                      value={urlInput}
                      onChange={(e) => setUrlInput(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' && urlInput.trim()) {
                          setErr(null);
                          setAgain(false);
                          void circular.sendUrl(urlInput);
                        }
                      }}
                      placeholder="https://example.org/circular.pdf"
                      className="h-9 min-w-0 flex-1 rounded-lg border border-[#889098] bg-white px-3 text-sm text-[#343A40] placeholder:text-[#6C747C] focus:border-[#1F2E4A] focus:outline-none"
                    />
                    <Btn
                      size="sm"
                      disabled={!urlInput.trim()}
                      onClick={() => {
                        setErr(null);
                        setAgain(false);
                        void circular.sendUrl(urlInput);
                      }}
                    >
                      Fetch
                    </Btn>
                  </div>
                  <p className="mt-1.5 text-xs text-[#6C747C]">
                    Public HTTPS PDF links only. Sites with anti-bot protection (such as rbidocs.rbi.org.in) cannot be fetched automatically — download and upload the PDF instead.
                  </p>
                </div>
              </div>
            )}
          </section>
        </div>

        <section
          aria-label="Compared against"
          className="rounded-[14px] border border-[#889098]/35 bg-white p-6 shadow-[0_1px_3px_rgba(31,46,74,0.04),0_10px_28px_-14px_rgba(31,46,74,0.10)]"
        >
          <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-[#889098]/25 pb-3">
            <h2 className="font-display text-lg font-semibold text-[#1F2E4A]">Compared against</h2>
            <p className="text-xs text-[#6C747C]">
              {reference.isError
                ? `The live rules could not be read: ${reference.error.message}`
                : rules
                  ? rules.length
                    ? `${plural(rules.length, 'live rule')}: ${rules.map((r) => `${r.rule_id} ${r.version}`).join(', ')}`
                    : 'No rule is live.'
                  : 'Reading the live rules.'}
            </p>
          </div>
          {plan.isError && <div className="mt-3"><Failure message={plan.error.message} onRetry={() => void plan.refetch()} /></div>}
          <ul className="mt-4 grid gap-3 md:grid-cols-3">
            {PAIRS.map(([key, name]) => {
              const pair = plan.data?.pairs[key];
              return (
                <li
                  key={key}
                  data-pair={key}
                  className={clsx(
                    'rounded-[10px] border px-4 py-3 text-sm',
                    pair?.will_run
                      ? 'border-[#1B6B45]/30 bg-[#EDF3F0]/45'
                      : 'border-dashed border-[#889098]/50 bg-[#F8F9FA]',
                  )}
                >
                  <div className="flex items-center justify-between gap-2">
                    <p className="font-medium text-[#1F2E4A]">{name}</p>
                    {pair?.will_run && <CheckCircle2 className="h-4 w-4 shrink-0 text-[#1B6B45]" strokeWidth={1.75} aria-hidden />}
                  </div>
                  <p className="mt-1 text-xs text-[#343A40]">
                    {!pair ? 'not worked out yet' : pair.will_run ? 'will run' : <>will not run: {pair.reason ?? 'the reason was not reported'}</>}
                  </p>
                </li>
              );
            })}
          </ul>
        </section>

        {err && <Failure message={err} />}
        <div className="flex flex-wrap items-center justify-end gap-4 pt-1">
          <p className="text-sm text-[#6C747C]" role="status">
            {again ? 'This circular was analysed before. Start it again?' : (missing ?? `${willRun} of ${PAIRS.length} comparisons will run.`)}
          </p>
          <Btn kind="primary" icon={ArrowRight} disabled={!!missing} busy={busy} onClick={() => void start()}>
            {again ? 'Run again' : 'Start — dive in'}
          </Btn>
        </div>
      </div>
    </Scene>
  );
}
