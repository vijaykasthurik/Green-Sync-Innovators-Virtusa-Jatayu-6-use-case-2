// How long a step took, read from the times of the run's own events. Never estimated.
import type { UiEvent } from '@/api/types';
import { fmtDuration } from './format';

/** The first event of a kind, within one dispute when `clause` is given. */
export function eventAt(events: UiEvent[] | undefined, kind: string, clause?: string | null): number | null {
  const e = events?.find((x) => x.kind === kind && (clause === undefined || x.clause === clause));
  const t = e ? Date.parse(e.ts) : NaN;
  return Number.isNaN(t) ? null : t;
}

export function between(from: number | string | null | undefined, to: number | string | null | undefined): string | null {
  if (from === null || from === undefined || to === null || to === undefined) return null;
  const a = typeof from === 'number' ? from : Date.parse(from);
  const b = typeof to === 'number' ? to : Date.parse(to);
  if (Number.isNaN(a) || Number.isNaN(b) || b < a) return null;
  return b - a < 1000 ? 'under a second' : fmtDuration((b - a) / 1000);
}

/** The finding made by dispute number n is what the run's events call Dn. */
export function disputeOf(obligationId: string): string | null {
  const m = /disputed-(\d+)/.exec(obligationId);
  return m ? `D${m[1]}` : null;
}
