// A new check starts with two documents: the bank's policy and the circular. What was found in each,
// and which comparisons will not run, is on the screen before anyone commits.
import { useQueryClient } from '@tanstack/react-query';
import clsx from 'clsx';
import { ArrowRight, X } from 'lucide-react';
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { api, isApiError } from '@/api/client';
import { useComparisonPlan, usePoliciesToChoose, useReference, useUpload } from '@/api/queries';
import type { ComparisonPlan, RunSummary, StoredPolicy, Upload } from '@/api/types';
import { fmtBytes, fmtDate, plural } from '@/lib/format';
import { adoptThumbs } from '@/lib/pdfThumbs';
import { Scene } from '@/shell/Shell';
import { Btn, Failure, Loading, Mono, useWait } from '@/ui/kit';

const NONE = 'none';
const UPLOAD = 'upload';

const PAIRS: [keyof ComparisonPlan['pairs'], string][] = [
  ['circular_policy', 'Circular with policy'],
  ['circular_rule', 'Circular with live rules'],
  ['policy_rule', 'Policy with live rules'],
];

/** A PDF on its way to the server: checked there, then looked at page by page. */
function useStagedPdf() {
  const [file, setFile] = useState<File | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const latest = useRef<File | null>(null);
  const found = useUpload(token);

  const clear = () => {
    latest.current = null;
    setFile(null);
    setToken(null);
    setError(null);
  };
  const send = async (f: File) => {
    clear();
    latest.current = f;
    setFile(f);
    const form = new FormData();
    form.append('file', f);
    try {
      const meta = await api<Upload>('/api/uploads', { form });
      if (latest.current === f) setToken(meta.token);
    } catch (e) {
      if (latest.current === f) setError(isApiError(e) ? e.message : 'The upload did not reach the server.');
    }
  };
  return { file, token, found: found.data, error: error ?? found.error?.message ?? null, send, clear };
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
        'flex flex-1 flex-col items-center justify-center gap-4 rounded-card border border-dashed p-6 text-center transition-colors',
        over ? 'border-pine bg-ivory-medium' : 'border-line',
      )}
    >
      <p className="text-sm text-ink-2">{hint}</p>
      <Btn onClick={() => input.current?.click()}>Choose a file</Btn>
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
  return (
    <div className="min-h-0 flex-1">
      <div className="flex items-start gap-3">
        <div className="min-w-0 flex-1">
          <p className="truncate font-medium text-ink" title={doc.file?.name}>{u?.display_name ?? doc.file?.name}</p>
          <p className="text-sm text-ink-2" aria-live="polite">{doc.error ? 'not accepted' : u ? status : 'uploading and checking the file'}</p>
        </div>
        <button type="button" onClick={doc.clear} className="rounded-chip p-1.5 text-ink-2 hover:bg-ivory-medium hover:text-ink" aria-label={`Remove ${doc.file?.name ?? 'file'}`}>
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

function Option({ value, current, onPick, title, note }: { value: string; current: string | undefined; onPick: (v: string) => void; title: string; note?: ReactNode }) {
  return (
    <label className={clsx('flex cursor-pointer items-start gap-3 rounded-card border px-3 py-2.5', current === value ? 'border-pine bg-ivory-medium' : 'border-line bg-white hover:border-pine')}>
      <input type="radio" name="policy" value={value} checked={current === value} onChange={() => onPick(value)} className="mt-1 accent-pine" />
      <span className="min-w-0">
        <span className="block text-sm font-medium text-ink">{title}</span>
        {note && <span className="block text-sm text-ink-2">{note}</span>}
      </span>
    </label>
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
  const policy = useStagedPdf();
  const [picked, setPicked] = useState<string>();
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [again, setAgain] = useState(false);

  // Until somebody chooses, it is the bank's active policy.
  const policies = stored.data?.items;
  const choice = picked ?? (policies && (policies.find((p) => p.status === 'active')?.sha256 ?? NONE));
  const held = policy.found?.stored_policy;
  const chosen = policies?.find((p) => p.sha256 === choice);
  // A choice with no document behind it yet is a missing policy, and the plan has to say so.
  // Nothing stored and nothing chosen is sent as just that, so the reason on record is the true one.
  const asked = choice === UPLOAD && !policy.found ? NONE : picked === undefined && choice === NONE ? null : choice;
  const plan = useComparisonPlan(asked);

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
  const samePdf = !!circular.found && circular.found.sha256 === policy.found?.sha256 && choice === UPLOAD;
  const missing = !circular.found
    ? 'Add the circular to start.'
    : choice === undefined
      ? 'Choose a policy, or go on without one.'
      : choice === UPLOAD && !policy.found
        ? 'Add the policy file, or go on without one.'
        : samePdf
          ? 'The policy and the circular are the same file.'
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
    if (choice === UPLOAD) form.append('policy_token', policy.token ?? '');
    else if (asked) form.append('policy_sha256', asked);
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
  const card = 'flex min-h-[340px] flex-col rounded-card border border-line bg-white p-5';

  return (
    <Scene>
      <div className="mx-auto w-full max-w-[1160px] space-y-5 px-2 py-2 sm:px-6">
        <div>
          <h1 className="font-display text-2xl font-medium tracking-[-0.02em] text-ink">New analysis</h1>
          <p className="mt-1 text-base text-ink-2">Two documents are compared: the bank’s policy and the regulator’s circular.</p>
        </div>

        <div className="grid gap-5 lg:grid-cols-2">
          <section aria-label="The bank’s policy" className={card}>
            <h2 className="mb-3 font-sans text-lg font-medium text-ink">The bank’s policy</h2>
            {waitStored && <Loading wait={waitStored} label="Loading stored policies" size="small" />}
            {stored.isError && <Failure message={stored.error.message} onRetry={() => void stored.refetch()} />}
            <fieldset className="scroll-panel max-h-[190px] space-y-2 p-0.5">
              <legend className="sr-only">Which policy to compare with</legend>
              {policies?.map((p) => (
                <Option
                  key={p.sha256}
                  value={p.sha256}
                  current={choice}
                  onPick={setPicked}
                  title={p.name}
                  note={`version ${p.version}, ${p.status === 'active' ? 'the bank’s active policy' : 'not the active one'}, stored ${fmtDate(p.uploaded_at)}`}
                />
              ))}
              <Option value={UPLOAD} current={choice} onPick={setPicked} title="Upload a policy" />
              <Option value={NONE} current={choice} onPick={setPicked} title="Go on without a policy" note={policies?.length === 0 ? 'No policy is stored yet.' : undefined} />
            </fieldset>
            <div className="mt-3 flex min-h-0 flex-1 flex-col">
              {chosen && <StoredFacts p={chosen} />}
              {choice === UPLOAD &&
                (policy.file ? (
                  <FileFacts
                    doc={policy}
                    status={held ? 'already in the policy store' : 'will be stored when the check starts'}
                    seen={
                      held
                        ? `yes, stored ${fmtDate(held.uploaded_at)}${held.already_read ? ', and it will not be read again' : ''}`
                        : policy.found?.duplicate_of
                          ? `as a circular, on ${fmtDate(policy.found.duplicate_of.created_at)}`
                          : 'no'
                    }
                  />
                ) : (
                  <Drop label="Choose a policy PDF" hint="Drop the policy here, as a PDF." onFile={(f) => void policy.send(f)} />
                ))}
            </div>
          </section>

          <section aria-label="The circular" className={card}>
            <h2 className="mb-3 font-sans text-lg font-medium text-ink">The circular</h2>
            {circular.file ? (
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
              <Drop label="Choose a circular PDF" hint="Drop the circular here, as a PDF. Scanned pages are read too." onFile={sendCircular} />
            )}
          </section>
        </div>

        <section aria-label="Compared against" className="rounded-card border border-line bg-white p-5">
          <h2 className="font-sans text-lg font-medium text-ink">Compared against</h2>
          <p className="mt-1 text-sm text-ink-2">
            {reference.isError
              ? `The live rules could not be read: ${reference.error.message}`
              : rules
                ? rules.length
                  ? `${plural(rules.length, 'live rule')}: ${rules.map((r) => `${r.rule_id} ${r.version}`).join(', ')}`
                  : 'No rule is live.'
                : 'Reading the live rules.'}
          </p>
          {plan.isError && <div className="mt-3"><Failure message={plan.error.message} onRetry={() => void plan.refetch()} /></div>}
          <ul className="mt-3 grid gap-x-6 gap-y-3 md:grid-cols-3">
            {PAIRS.map(([key, name]) => {
              const pair = plan.data?.pairs[key];
              return (
                <li key={key} data-pair={key} className={clsx('border-t-2 pt-2 text-sm', pair?.will_run ? 'border-pine' : 'border-dashed border-line')}>
                  <p className="font-medium text-ink">{name}</p>
                  <p className="text-ink-2">
                    {!pair ? 'not worked out yet' : pair.will_run ? 'will run' : <>will not run: {pair.reason ?? 'the reason was not reported'}</>}
                  </p>
                </li>
              );
            })}
          </ul>
        </section>

        {err && <Failure message={err} />}
        <div className="flex flex-wrap items-center justify-end gap-4">
          <p className="text-sm text-ink-2" role="status">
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
