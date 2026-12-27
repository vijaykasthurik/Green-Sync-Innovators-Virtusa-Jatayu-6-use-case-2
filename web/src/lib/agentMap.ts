// The six agents and the checks between them, each placed in one state from what the run reported.
import { PALETTE } from '@/theme/palette';
import type { UiEvent } from '@/api/types';
import { notRun, type LiveState } from './runState';

export type MapState = 'waiting' | 'working' | 'done' | 'blocked' | 'not-run';
export type MapId = 'ingest' | 'a1' | 'c1a' | 'a2' | 'c1b' | 'c3' | 'a3' | 'a4' | 'a5' | 'c2' | 'c4' | 'c5' | 'a6' | 'c6';

export interface MapNode {
  id: MapId;
  code: string;
  name: string;
  hue: string;
  state: MapState;
  /** What the step produced, or why it did not. */
  text: string | null;
}

const CHECK = '#343A40';
const AGENTS = PALETTE.agents;
export const MAP_META: Record<MapId, [code: string, name: string, hue: string]> = {
  ingest: ['', 'Read document', CHECK],
  a1: ['A1', 'Extractor', AGENTS.a1.light],
  c1a: ['C1', 'Grounding', CHECK],
  a2: ['A2', 'Blind Verifier', AGENTS.a2.light],
  c1b: ['C1', 'Grounding', CHECK],
  c3: ['C3', 'Coverage', CHECK],
  a3: ['A3', 'Advocate', AGENTS.a3.light],
  a4: ['A4', 'Challenger', AGENTS.a4.light],
  a5: ['A5', 'Adjudicator', AGENTS.a5.light],
  c2: ['C2', 'Numbers', CHECK],
  c4: ['C4', 'Applicability', CHECK],
  c5: ['C5', 'Diff', CHECK],
  a6: ['A6', 'Gap Analyst', AGENTS.a6.light],
  c6: ['C6', 'Audit', CHECK],
};

export const eventsOf = (events: UiEvent[], kind: string) => events.filter((e) => e.kind === kind);
export const detailOf = (e: UiEvent) => (e.detail ?? {}) as Record<string, unknown>;

export function agentMap(s: LiveState, events: UiEvent[]): Record<MapId, MapNode> {
  const over = s.phase.status === 'done';
  const stopped = s.stopped !== null || s.phase.status === 'failed' || s.phase.status === 'cancelled';
  const out = {} as Record<MapId, MapNode>;

  const put = (id: MapId, state: MapState, text: string | null = null) => {
    const [code, name, hue] = MAP_META[id];
    out[id] = { id, code, name, hue, state, text };
  };
  /** A step with nothing reported for it: still to come, or never going to happen. */
  const idle = (id: MapId, why = 'nothing was reported for this step') => {
    if (stopped) put(id, 'not-run', notRun(s.stopped));
    else if (over) put(id, 'not-run', `Did not run: ${why}`);
    else put(id, 'waiting');
  };
  const step = (id: MapId, has: boolean, finished: boolean, text: string, why?: string) => {
    if (!has) idle(id, why);
    else if (finished || over) put(id, 'done', text);
    else if (stopped) put(id, 'blocked', s.stopped ?? text);
    else put(id, 'working', text);
  };

  const read = s.stages.read;
  if (read.status === 'failed') put('ingest', 'blocked', read.reason);
  else step('ingest', read.status === 'active' || read.status === 'done' || s.pagesRead > 0, read.status === 'done',
    `${s.pagesRead}${s.totalPages ? ` of ${s.totalPages}` : ''} pages read`);

  for (const [id, check, role, key, count, stage] of [
    ['a1', 'c1a', 'first', 'first', s.firstCount, 'find'],
    ['a2', 'c1b', 'second', 'second', s.secondCount, 'check'],
  ] as const) {
    const st = s.roles[role].state;
    if (st === 'failed') put(id, 'blocked', s.stages[stage].reason ?? s.stopped ?? (s.roles[role].text || null));
    else step(id, st !== 'idle', st === 'done', count === null ? 'reading' : `${count} found`);
    const quotes = s.requirements.filter((r) => r[key]);
    step(check, quotes.length > 0 || st === 'done', st === 'done', `${quotes.filter((q) => q.found).length} of ${quotes.length} quotes found`);
  }

  if (eventsOf(events, 'run_halted').length) put('c3', 'blocked', s.stopped);
  else step('c3', s.agreed !== null || s.coverage.done, s.agreed !== null,
    s.agreed === null ? 'comparing' : `${s.agreed} agreed, ${s.needsReview.length} disputed`);

  const noDispute = 'no obligation was disputed';
  for (const [id, key] of [['a3', 'advocate'], ['a4', 'challenger'], ['a5', 'judge']] as const) {
    const done = s.debates.filter((d) => d[key] === 'done').length;
    const busy = s.debates.some((d) => d[key] === 'working');
    step(id, done > 0 || busy, !busy && done === s.debates.length, `${done} of ${s.debates.length} disputes`, noDispute);
  }

  const settled = s.analysisDone;
  const numbers = eventsOf(events, 'numbers_checked');
  const mismatched = numbers.filter((e) => detailOf(e).match !== true).length;
  step('c2', numbers.length > 0, settled, `${numbers.length} checked, ${mismatched} did not match`);

  const applies = new Map(eventsOf(events, 'applicability').map((e) => [e.clause ?? String(e.seq), detailOf(e).result]));
  const tally = (v: string) => [...applies.values()].filter((x) => x === v).length;
  const unknown = tally('UNKNOWN');
  const applyText = `${tally('TRUE')} yes, ${tally('FALSE')} no, ${unknown} unknown`;
  if (unknown > 0) put('c4', 'blocked', `${applyText}. Unknown blocks.`);
  else step('c4', applies.size > 0, settled, applyText);

  const compared = eventsOf(events, 'compared');
  const differences = Object.values(s.pairs).reduce((n, p) => n + p.differences, 0);
  step('c5', compared.length > 0, settled, `${compared.length} compared, ${differences} differences`);

  const drafted = eventsOf(events, 'change_drafted');
  const intents = s.changes.reduce((n, c) => n + c.count, 0);
  step('a6', drafted.length > 0, settled, `${intents} advisory`);

  step('c6', s.sealed > 0, over, `${s.sealed} steps sealed`);
  return out;
}
