import { Check, MinusCircle, Scan, XCircle } from 'lucide-react';
import type { Comparison, RequirementRow } from '@/api/types';
import { Pill, type Tone } from '@/components/ui';

export const REQ_TONE: Record<RequirementRow['status'], Tone> = {
  confirmed: 'success',
  needs_review: 'review',
  set_aside: 'danger',
};

export function ReqStatus({ r }: { r: Pick<RequirementRow, 'status' | 'status_label' | 'status_tooltip'> }) {
  const short = r.status === 'confirmed' ? 'Confirmed' : r.status === 'needs_review' ? 'Needs your review' : 'Set aside';
  return (
    <Pill tone={REQ_TONE[r.status]} tip={`${r.status_label}. ${r.status_tooltip}`}>
      {short}
    </Pill>
  );
}

export function NumbersPill({ r }: { r: Pick<RequirementRow, 'numbers' | 'numbers_label'> }) {
  if (r.numbers === 'match') return <Pill tone="success" tip="The amount or limit was read twice, independently, and both readings match.">{r.numbers_label}</Pill>;
  if (r.numbers === 'mismatch') return <Pill tone="danger" icon={XCircle} tip="The two readings of the number do not match.">{r.numbers_label}</Pill>;
  if (r.numbers === 'no_numbers') return <Pill tone="neutral" icon={MinusCircle} tip="This requirement has no amount or limit to check.">{r.numbers_label}</Pill>;
  return <Pill tone="neutral" dashed tip="This check did not run for this item.">{r.numbers_label}</Pill>;
}

export function SourcePill({ source, doubleCheck }: { source: RequirementRow['source']; doubleCheck?: boolean }) {
  if (!source) return <span className="text-ink-500">—</span>;
  if (source === 'scanned')
    return (
      <Pill tone={doubleCheck ? 'review' : 'neutral'} icon={Scan} tip={doubleCheck ? 'Scanned page — please double-check the wording.' : 'Read from a scanned page with OCR.'}>
        Scanned
      </Pill>
    );
  return <Pill tone="neutral" icon={Check} tip="Read from the PDF’s own digital text.">Digital</Pill>;
}

export function ComparisonPill({ c }: { c: Comparison }) {
  const tone: Tone = c.state === 'differences' ? 'danger' : c.state === 'not_checked' ? 'neutral' : 'success';
  return (
    <Pill tone={tone} dashed={c.state === 'not_checked'} tip={c.tooltip}>
      {c.state === 'differences' ? `${c.differences} difference${c.differences === 1 ? '' : 's'}` : c.state === 'not_checked' ? 'Not checked' : c.state === 'partial' ? 'Partly checked' : 'No differences'}
    </Pill>
  );
}
