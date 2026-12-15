import * as Dialog from '@radix-ui/react-dialog';
import { motion } from 'framer-motion';
import { ArrowLeft, FileSearch, Gavel, ThumbsDown, ThumbsUp, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { useRequirement } from '@/api/queries';
import type { RequirementDetail } from '@/api/types';
import { Button, ErrorCard, LoadingBlock, Pill, Technical } from '@/components/ui';
import { NumbersPill, ReqStatus, SourcePill } from './statusPills';
import { PdfViewer } from './PdfViewer';

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="border-t border-line py-5">
      <h3 className="mb-2 text-sm font-semibold uppercase tracking-wide text-ink-500">{title}</h3>
      {children}
    </section>
  );
}

function Readers({ d }: { d: RequirementDetail }) {
  if (!d.first_reader && !d.second_reader) return null;
  const rows: [string, string | null | undefined, string | null | undefined][] = [
    ['What', d.first_reader?.action, d.second_reader?.action],
    ['About', d.first_reader?.subject, d.second_reader?.subject],
    ['Limit', d.first_reader?.threshold, d.second_reader?.threshold],
    ['Condition', d.first_reader?.condition, d.second_reader?.condition],
    ['From', d.first_reader?.effective_date, d.second_reader?.effective_date],
  ];
  const differs = new Set(d.differences.map((x) => x.field.toLowerCase()));
  return (
    <Section title="First vs second reader">
      {d.differences.length > 0 && (
        <p className="mb-3 text-sm text-ink-700">
          The readers differ on: <span className="font-medium">{d.differences.map((x) => x.field).join(', ')}</span>.
        </p>
      )}
      <div className="overflow-hidden rounded-lg border border-line">
        <table className="w-full text-sm">
          <thead className="bg-subtle text-left text-ink-500">
            <tr>
              <th className="w-24 px-3 py-2 font-medium"> </th>
              <th className="px-3 py-2 font-medium">First reader</th>
              <th className="px-3 py-2 font-medium">Second reader</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(([label, a, b]) => {
              const diff = (a ?? '') !== (b ?? '') || differs.has(label.toLowerCase());
              return (
                <tr key={label} className={diff ? 'bg-review-bg' : undefined}>
                  <th scope="row" className="px-3 py-2 text-left font-medium text-ink-500">{label}</th>
                  <td className="px-3 py-2 align-top text-ink-900">{a ?? <span className="text-ink-500">not stated</span>}</td>
                  <td className="px-3 py-2 align-top text-ink-900">{b ?? <span className="text-ink-500">not stated</span>}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {!d.second_reader && <p className="mt-2 text-sm text-ink-500">Only the first reader listed this requirement.</p>}
    </Section>
  );
}

function DebateView({ d }: { d: RequirementDetail }) {
  if (!d.debate) return null;
  const items = [
    { icon: ThumbsUp, who: 'Advocate', text: d.debate.advocate },
    { icon: ThumbsDown, who: 'Challenger', text: d.debate.challenger },
    { icon: Gavel, who: 'Judge', text: d.debate.judge },
  ];
  return (
    <Section title="Second opinion">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <Pill tone={d.debate.ruling === 'applies' ? 'accent' : 'review'} tip="The Judge’s ruling is a recommendation. A person still decides disputed items.">
          {d.debate.ruling_label ?? 'Ruling recorded'}
        </Pill>
        {typeof d.debate.confidence === 'number' && <span className="text-sm text-ink-500">Judge is {Math.round(d.debate.confidence * 100)}% sure</span>}
      </div>
      <ol className="space-y-3">
        {items.map(({ icon: Icon, who, text }) =>
          text ? (
            <li key={who} className="rounded-lg border border-line p-3">
              <div className="mb-1 flex items-center gap-2 text-sm font-medium text-ink-900">
                <Icon className="h-4 w-4 text-accent" aria-hidden /> {who}
              </div>
              <p className="text-sm text-ink-700">{text}</p>
            </li>
          ) : null,
        )}
      </ol>
    </Section>
  );
}

export function RequirementDrawer({ runId, rid, onClose }: { runId: string; rid: string | null; onClose: () => void }) {
  const q = useRequirement(runId, rid);
  const [showDoc, setShowDoc] = useState(false);
  const opener = useRef<HTMLElement | null>(null);
  useEffect(() => {
    if (rid && document.activeElement instanceof HTMLElement) opener.current = document.activeElement;
  }, [rid]);
  const d = q.data;
  return (
    <Dialog.Root
      open={!!rid}
      onOpenChange={(o) => {
        if (!o) {
          setShowDoc(false);
          onClose();
        }
      }}
    >
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-ink-900/20" />
        <Dialog.Content
          asChild
          aria-describedby={undefined}
          onCloseAutoFocus={(e) => {
            // Return focus to the row that opened the drawer (it was opened by state, not a trigger).
            if (opener.current?.isConnected) {
              e.preventDefault();
              opener.current.focus();
            }
          }}
        >
          <motion.div
            initial={{ x: 40, opacity: 0 }}
            animate={{ x: 0, opacity: 1 }}
            transition={{ duration: 0.25, ease: 'easeOut' }}
            className="fixed inset-y-0 right-0 z-50 flex w-full max-w-[720px] flex-col bg-white shadow-pop"
          >
            <div className="flex items-center justify-between border-b border-line px-6 py-4">
              {showDoc ? (
                <Button size="sm" variant="ghost" icon={ArrowLeft} onClick={() => setShowDoc(false)}>
                  Back to requirement
                </Button>
              ) : (
                <Dialog.Title className="text-lg font-semibold">Requirement {rid}</Dialog.Title>
              )}
              {showDoc && <Dialog.Title className="sr-only">Circular, page {d?.page}</Dialog.Title>}
              <Dialog.Close className="rounded-lg p-2 text-ink-500 hover:bg-subtle" aria-label="Close">
                <X className="h-5 w-5" aria-hidden />
              </Dialog.Close>
            </div>
            <div className="flex-1 overflow-y-auto px-6 pb-8">
              {q.isLoading && <div className="pt-6"><LoadingBlock /></div>}
              {q.isError && <div className="pt-6"><ErrorCard message={q.error.message} onRetry={() => void q.refetch()} /></div>}
              {d && showDoc && (
                <div className="pt-5">
                  <PdfViewer url={`/api/runs/${encodeURIComponent(runId)}/document`} page={d.page ?? 1} boxes={d.highlights} scanned={d.source === 'scanned'} />
                </div>
              )}
              {d && !showDoc && (
                <>
                  <div className="flex flex-wrap items-center gap-2 pt-5">
                    <ReqStatus r={d} />
                    <NumbersPill r={d} />
                    <SourcePill source={d.source} doubleCheck={d.scanned_double_check} />
                    {d.needs_approval && <Pill tone="review" tip="A person must confirm this item before any change is made.">Needs your approval</Pill>}
                  </div>
                  <p className="mt-4 text-lg font-medium text-ink-900">{d.plain}</p>
                  {d.applies && (
                    <p className="mt-2 text-sm text-ink-700">
                      Applies to your bank: <span className="font-medium">{d.applies}</span>
                      {d.applies_reason ? ` — ${d.applies_reason}` : ''}
                    </p>
                  )}
                  <Section title={d.page ? `From the circular, page ${d.page}` : 'From the circular'}>
                    <blockquote className="rounded-lg border-l-4 border-accent bg-accent-soft px-4 py-3 text-ink-900">“{d.quote}”</blockquote>
                    {d.page && d.highlights.length > 0 && (
                      <Button className="mt-3" size="sm" icon={FileSearch} onClick={() => setShowDoc(true)}>
                        Show in document
                      </Button>
                    )}
                  </Section>
                  <Section title="Checks">
                    <ul className="space-y-2">
                      {d.checks.map((c) => (
                        <li key={c.code} className="flex items-start justify-between gap-3 text-sm">
                          <span className="text-ink-900">{c.label}</span>
                          <Pill
                            tone={c.state === 'passed' ? 'success' : c.state === 'failed' ? 'danger' : 'neutral'}
                            dashed={c.state === 'not_run'}
                            tip={c.detail ?? undefined}
                          >
                            {c.state === 'passed' ? 'Yes' : c.state === 'failed' ? 'No' : c.state === 'not_applicable' ? 'Not needed' : 'Not run'}
                          </Pill>
                        </li>
                      ))}
                    </ul>
                  </Section>
                  <Readers d={d} />
                  <DebateView d={d} />
                  {d.change_ids.length > 0 && (
                    <Section title="Suggested changes">
                      <Link to={`/runs/${encodeURIComponent(runId)}/changes`} className="text-accent hover:underline">
                        {d.change_ids.length} suggested change{d.change_ids.length === 1 ? '' : 's'} for this requirement
                      </Link>
                    </Section>
                  )}
                  <div className="border-t border-line pt-4">
                    <Technical text={JSON.stringify({ ...d.technical, char_start: d.char_start, char_end: d.char_end }, null, 2)} />
                  </div>
                </>
              )}
            </div>
          </motion.div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
