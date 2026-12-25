// The branch drawing applied to the three things people have to decide on: a dispute between the
// readers, the three comparisons, and where a rule version stands in its life.
import type { components } from '@/api/schema';
import type { Obligation } from '@/api/types';
import { fmtDateTime, formatThreshold } from '@/lib/format';
import { humanLabel, replaceRawIdsInText } from '@/lib/labels';
import { Branches, type BranchEdge, type BranchNode, type BranchState } from './Branches';

const text = (v: unknown): string | null => {
  if (v === null || v === undefined || v === '' || (Array.isArray(v) && !v.length)) return null;
  if (typeof v === 'object') return formatThreshold(v as Record<string, unknown>) ?? JSON.stringify(v);
  return String(v);
};

// ------------------------------------------------------------------ a dispute being settled

const FIELDS = ['subject', 'action', 'condition', 'threshold', 'exceptions', 'effective_date', 'quote'] as const;
const RULING: Record<string, string> = { APPLIES: 'It applies', DOES_NOT_APPLY: 'It does not apply', UNCERTAIN: 'Cannot be decided' };

function Reading({ reading, other }: { reading: Record<string, unknown> | null; other: Record<string, unknown> | null }) {
  if (!reading) return <p>This reader did not report this obligation.</p>;
  return (
    <dl className="grid grid-cols-[120px_minmax(0,1fr)] gap-x-4 gap-y-2">
      {FIELDS.map((f) => {
        const mine = text(reading[f]);
        const differs = other !== null && mine !== text(other[f]);
        return (
          <div key={f} className="contents">
            <dt className="text-ink-2">{humanLabel(f).label}</dt>
            <dd className="break-words">
              {mine ?? <span className="text-ink-2">Not stated</span>}
              {differs && <span className="ml-2 rounded-chip bg-pending-bg px-1.5 text-xs text-pending-fg">Differs</span>}
            </dd>
          </div>
        );
      })}
    </dl>
  );
}

export function DisputeBranches({ o }: { o: Obligation }) {
  const d = (o.debate ?? {}) as Record<string, unknown>;
  const said = (key: string) => (typeof d[key] === 'string' && d[key] ? replaceRawIdsInText(d[key]) : null);
  const forIt = said('advocate_argument');
  const against = said('challenger_argument');
  const why = said('reasoning');
  const ruling = o.a5_ruling;
  const reader = (r: Obligation['a1']): BranchState => (r ? 'done' : 'empty');
  const words = (t: string | null) => <p className="max-w-prose whitespace-pre-line">{t ?? 'No words were recorded.'}</p>;
  const nodes: BranchNode[] = [
    { id: 'a1', col: 0, row: 0, label: 'First reader', state: reader(o.a1), sub: o.a1 ? 'Reported it' : 'Did not report it', detail: <Reading reading={o.a1} other={o.a2} /> },
    { id: 'a2', col: 0, row: 1, label: 'Second reader', state: reader(o.a2), sub: o.a2 ? 'Reported it' : 'Did not report it', detail: <Reading reading={o.a2} other={o.a1} /> },
    { id: 'a3', col: 1, row: 0, label: 'Argues for', state: forIt ? 'done' : 'not-recorded', sub: forIt && 'Argued', detail: words(forIt) },
    { id: 'a4', col: 1, row: 1, label: 'Argues against', state: against ? 'done' : 'not-recorded', sub: against && 'Argued', detail: words(against) },
    {
      id: 'a5',
      col: 2,
      row: 0.5,
      label: 'Decision',
      state: !ruling ? 'not-recorded' : ruling.toUpperCase() === 'UNCERTAIN' ? 'differs' : 'done',
      sub: ruling && (RULING[ruling.toUpperCase()] ?? humanLabel(ruling).label),
      detail: (
        <>
          {words(why)}
          <p className="mt-3 text-xs text-ink-2">Confidence: {o.a5_confidence ?? 'not reported'}</p>
        </>
      ),
    },
  ];
  const edges: BranchEdge[] = [
    { from: 'a1', to: 'a3' },
    { from: 'a1', to: 'a4' },
    { from: 'a2', to: 'a3' },
    { from: 'a2', to: 'a4' },
    { from: 'a3', to: 'a5' },
    { from: 'a4', to: 'a5' },
  ];
  return <Branches label="How this dispute was settled" size="compact" nodes={nodes} edges={edges} />;
}

// ------------------------------------------------------------------ circular, policy and rule

interface DiffRow {
  field: string;
  left?: unknown;
  right?: unknown;
}
type Strand = 'circular' | 'policy' | 'rule';
const STRANDS: { id: Strand; label: string }[] = [
  { id: 'circular', label: 'Circular' },
  { id: 'policy', label: 'Bank policy' },
  { id: 'rule', label: 'Live rule' },
];
const PAIRS: { key: string; left: Strand; right: Strand }[] = [
  { key: 'circular_vs_policy', left: 'circular', right: 'policy' },
  { key: 'policy_vs_rule', left: 'policy', right: 'rule' },
  { key: 'circular_vs_rule', left: 'circular', right: 'rule' },
];
const NAME = { circular: 'the circular', policy: 'the bank policy', rule: 'the live rule' };

/** The three strands of one obligation, one step per field on which any two of them part. */
export function ComparisonBranches({ o }: { o: Obligation }) {
  const diff = o.diff;
  if (!diff) return <p className="text-sm text-ink-2">Nothing was compared for this obligation.</p>;
  const pairs = PAIRS.map((p) => ({
    ...p,
    status: String(diff[`${p.key}_status`] ?? 'not_recorded'),
    rows: (diff[p.key] ?? []) as DiffRow[],
  }));
  const compared = pairs.filter((p) => p.status === 'compared');
  const fields = [...new Set(compared.flatMap((p) => p.rows.map((r) => r.field)))];

  const strand = (id: Strand) => {
    const mine = pairs.filter((p) => p.left === id || p.right === id);
    return { on: mine.some((p) => p.status === 'compared'), why: humanLabel(mine[0]?.status).label };
  };
  /** What a strand says on a field: read from a difference, or known because it matched one. */
  const value = (id: Strand, field: string) => {
    for (const p of compared) {
      const row = p.rows.find((r) => r.field === field);
      if (row && (p.left === id || p.right === id)) return { known: true, text: text(p.left === id ? row.left : row.right) };
    }
    return { known: false, text: null };
  };

  const nodes: BranchNode[] = [{ id: 'start', col: 0, row: 1, label: 'Requirement', state: 'done', sub: o.id, detail: <p>“{o.quote}”</p> }];
  const edges: BranchEdge[] = [];
  STRANDS.forEach(({ id, label }, row) => {
    const { on, why } = strand(id);
    nodes.push({ id, col: 1, row, label, state: on ? 'done' : 'skipped', sub: on ? 'Compared' : why });
    edges.push({ from: 'start', to: id });
    let before: string = id;
    if (!on) return;
    fields.forEach((field, i) => {
      const parts = compared.filter((p) => (p.left === id || p.right === id) && p.rows.some((r) => r.field === field));
      // Two strands can agree and the third part from both. The mark goes on the one that parts: a
      // strand is measured against those before it, and the circular comes first.
      const apart = parts.some((p) => p.right === id);
      const v = value(id, field);
      const node = `${id}-${field}`;
      const others = parts.map((p) => NAME[p.left === id ? p.right : p.left]);
      nodes.push({
        id: node,
        col: 2 + i,
        row,
        label: humanLabel(field).label,
        state: apart ? 'differs' : 'done',
        sub: v.known ? (v.text ?? 'Not stated') : 'No difference',
        detail: (
          <>
            <p>{v.known ? (v.text ?? `${label} does not state this.`) : 'It matched what it was compared with.'}</p>
            {others.length > 0 && <p className="mt-2 text-ink-2">Differs from {others.join(' and ')}.</p>}
          </>
        ),
      });
      edges.push({ from: before, to: node, tone: apart ? 'differs' : 'plain' });
      before = node;
    });
    if (!fields.length) {
      nodes.push({ id: `${id}-same`, col: 2, row, label: 'No difference', state: 'done', sub: 'Every field matches' });
      edges.push({ from: before, to: `${id}-same` });
    }
  });
  const missed = pairs.filter((p) => p.status !== 'compared');
  return (
    <div className="space-y-4">
      <Branches label={`Circular, policy and rule for ${o.id}`} size="compact" nodes={nodes} edges={edges} />
      {missed.length > 0 && (
        <ul className="space-y-1 text-xs text-ink-2">
          {missed.map((p) => (
            <li key={p.key}>
              Not compared, {NAME[p.left]} with {NAME[p.right]}: {humanLabel(p.status).label.toLowerCase()}.
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ a rule's life

export type RulePath = components['schemas']['RulePath'];
type Step = RulePath['steps'][number];

const STEP: Record<string, [label: string, col: number, row: number]> = {
  draft: ['Draft', 0, 1],
  backtest: ['Backtest', 1, 1],
  compliance: ['Compliance', 2, 0],
  risk: ['Risk', 2, 1],
  it: ['IT', 2, 2],
  shadow: ['Shadow', 3, 1],
};
const STEP_STATE: Record<Step['state'], BranchState> = {
  not_run: 'waiting',
  not_recorded: 'not-recorded',
  working: 'working',
  done: 'done',
  blocked: 'differs',
  refused: 'failed',
};

function stepWord(s: Step): string | null {
  const signed = ['compliance', 'risk', 'it'].includes(s.key);
  if (s.state === 'done') return signed ? 'Signed' : s.key.startsWith('stage-') ? 'Reached' : s.key === 'rollback' ? 'Rolled back' : null;
  if (s.state === 'refused') return signed ? 'Rejected' : 'Gave no result';
  if (s.state === 'blocked') return 'Blocks the next step';
  if (s.state === 'not_run') return signed ? 'Not signed yet' : s.key === 'rollback' ? 'Not used' : s.key.startsWith('stage-') ? 'Not reached' : null;
  return null;
}

export function RulePathBranches({ path }: { path: RulePath }) {
  const stages = path.steps.filter((s) => s.key.startsWith('stage-'));
  const place = (key: string): [string, number, number] =>
    STEP[key] ?? (key === 'rollback' ? ['Rollback', 4 + stages.length, 1] : [`${key.slice(6)}%`, 4 + stages.findIndex((s) => s.key === key), 1]);
  const nodes = path.steps.map((s): BranchNode => {
    const [label, col, row] = place(s.key);
    return {
      id: s.key,
      label,
      col,
      row,
      state: STEP_STATE[s.state],
      sub: stepWord(s),
      here: s.key === path.current,
      detail:
        s.note || s.at || s.by ? (
          <>
            {s.note && <p>{s.note}</p>}
            {(s.by || s.at) && <p className="mt-1 text-xs text-ink-2">{[s.by, s.at && fmtDateTime(s.at)].filter(Boolean).join(', ')}</p>}
          </>
        ) : undefined,
    };
  });
  const line = ['shadow', ...stages.map((s) => s.key), 'rollback'];
  const edges: BranchEdge[] = [
    { from: 'draft', to: 'backtest' },
    ...['compliance', 'risk', 'it'].flatMap((leg) => [{ from: 'backtest', to: leg }, { from: leg, to: 'shadow' }]),
    ...line.slice(1).map((to, i) => ({ from: line[i] ?? 'shadow', to })),
  ];
  return <Branches label={`The path of ${path.rule_id} version ${path.version}`} size="compact" nodes={nodes} edges={edges} />;
}
