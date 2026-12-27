// The live run as branches: which step feeds which, and what each one has produced so far.
import { PALETTE } from '@/theme/palette';
import type { BranchEdge, BranchNode, BranchState, StepFacts, StepLink } from '@/ui/Branches';
import { AGENT_BY_SLOT, type AgentRecord, type AgentStatus } from './agentRegistry';
import { inspectorUrl, reviewUrl } from './routes';
import { NOT_RUN, type LiveState } from './runState';
import { between } from './stepTimes';

export const STATE_OF: Record<AgentStatus, BranchState> = {
  pending: 'waiting',
  running: 'working',
  completed: 'done',
  failed: 'failed',
  skipped: 'skipped',
};

const PLACE: Record<string, [col: number, row: number, label: string]> = {
  ingest: [0, 0.5, 'Read document'],
  a1: [1, 0, 'First reader'],
  a2: [1, 1, 'Second reader'],
  C3: [2, 0.5, 'Compare readers'],
  a3: [3, 0, 'Argues for'],
  a4: [3, 1, 'Argues against'],
  a5: [4, 0.5, 'Decides'],
  compare: [5, 0.5, 'Policy and rules'],
  mid: [6, 0, 'Writes changes'],
  intents: [6, 1, 'Changes'],
};
const EDGES: [string, string][] = [
  ['ingest', 'a1'], ['ingest', 'a2'], ['a1', 'C3'], ['a2', 'C3'], ['C3', 'a3'], ['C3', 'a4'],
  ['a3', 'a5'], ['a4', 'a5'], ['a5', 'compare'], ['compare', 'mid'], ['compare', 'intents'],
];

const some = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

/** What a step has produced, from the run's own events. null: nothing to say beyond its state. */
export function produced(slot: string, s: LiveState): { text: string; count: number } | null {
  const pairs = Object.values(s.pairs);
  const compared = pairs.reduce((n, p) => n + p.compared, 0);
  switch (slot) {
    case 'ingest':
      return s.pagesRead
        ? { text: `${s.pagesRead}${s.totalPages ? ` of ${s.totalPages}` : ''} pages${s.clauses === null ? '' : `, ${some(s.clauses, 'clause')}`}`, count: s.pagesRead }
        : null;
    case 'a1':
      return s.firstCount === null ? null : { text: `${s.firstCount} found`, count: s.firstCount };
    case 'a2':
      return s.secondCount === null ? null : { text: `${s.secondCount} found`, count: s.secondCount };
    case 'C3':
      return s.agreed === null ? null : { text: `${s.agreed} agree, ${s.needsReview.length} disputed`, count: s.agreed + s.needsReview.length };
    case 'a3':
    case 'a4':
    case 'a5': {
      const key = slot === 'a3' ? 'advocate' : slot === 'a4' ? 'challenger' : 'judge';
      if (!s.debates.length) return null;
      return { text: `${s.debates.filter((d) => d[key] === 'done').length} of ${s.debates.length} disputes`, count: s.debates.length };
    }
    case 'compare': {
      const differences = pairs.reduce((n, p) => n + p.differences, 0);
      return compared ? { text: some(differences, 'difference'), count: differences } : null;
    }
    case 'intents':
      return s.changes.length ? { text: some(s.changes.length, 'change'), count: s.changes.length } : null;
    default:
      return null;
  }
}

/** What a step of a live run was given, what it has made, and how long it took. */
export function liveFacts(slot: string, agents: AgentRecord[], s: LiveState): StepFacts | undefined {
  const a = agents.find((x) => x.slot === slot);
  if (!a || a.status === 'pending' || a.status === 'skipped') return undefined;
  const given = EDGES.filter(([, to]) => to === slot).map(([from]) => {
    const what = produced(from, s)?.text;
    const who = PLACE[from]?.[2] ?? from;
    return what ? `${who}: ${what}` : `${who}: nothing recorded`;
  });
  const span = between(a.startedAt, a.endedAt);
  return {
    received: slot === 'ingest' ? 'The uploaded circular' : given.join('; ') || null,
    produced: a.status === 'failed' ? 'Nothing: the step failed' : (produced(slot, s)?.text ?? (a.status === 'running' ? 'Not finished' : 'Nothing recorded')),
    took: a.status === 'running' ? 'Still working' : (span ?? 'Not recorded'),
  };
}

/** The screen that shows what a step made, once the run has results to show. */
export function liveLink(slot: string, runId: string, finished: boolean): StepLink | undefined {
  if (!finished) return undefined;
  if (slot === 'ingest') return { to: inspectorUrl(runId), label: 'See the pages as they were read' };
  if (slot === 'compare') return { to: reviewUrl(runId, 'comparisons'), label: 'Open the comparisons' };
  if (slot === 'mid' || slot === 'intents') return { to: reviewUrl(runId, 'changes'), label: 'Open the suggested changes' };
  if (['a1', 'a2', 'C3', 'a3', 'a4', 'a5'].includes(slot)) return { to: reviewUrl(runId, 'obligations'), label: 'Open the requirements' };
  return undefined;
}

export function liveBranches(agents: AgentRecord[], s?: LiveState): { nodes: BranchNode[]; edges: BranchEdge[] } {
  let extra = 7;
const AGENT_HUE: Record<string, string> = {
  a1: PALETTE.agents.a1.light,
  a2: PALETTE.agents.a2.light,
  a3: PALETTE.agents.a3.light,
  a4: PALETTE.agents.a4.light,
  a5: PALETTE.agents.a5.light,
  mid: PALETTE.agents.a6.light,
};

  const nodes = agents.map((a): BranchNode => {
    const [col, row, label] = PLACE[a.slot] ?? [extra++, 0.5, a.role];
    const made = s ? produced(a.slot, s) : null;
    const state = STATE_OF[a.status];
    return {
      id: a.slot,
      col,
      row,
      label,
      state: state === 'done' && made?.count === 0 ? 'empty' : state,
      accent: a.status !== 'pending' && a.status !== 'skipped' ? AGENT_HUE[a.slot] : undefined,
      sub:
        a.status === 'failed'
          ? 'Failed, routed to escalation'
          : a.status === 'skipped'
            ? a.reason?.startsWith(NOT_RUN)
              ? a.reason
              : `Not run: ${a.reason ?? 'the reason was not reported'}`
            : (made?.text ?? null),
      name: `${AGENT_BY_SLOT[a.slot]?.role ?? a.role}: ${a.status === 'completed' ? 'done' : a.status}`,
    };
  });
  const has = new Set(nodes.map((n) => n.id));
  const edges = EDGES.filter(([a, b]) => has.has(a) && has.has(b)).map(([from, to]) => ({ from, to }));
  // Nothing was disputed: the readers' answer went straight on.
  if (s?.analysisDone && !s.debates.length && has.has('C3') && has.has('compare')) edges.push({ from: 'C3', to: 'compare' });
  return { nodes, edges };
}
