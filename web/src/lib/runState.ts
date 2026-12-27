// Pure reducer: normalised backend events -> live run state. Same events => same state, so a
// refresh/replay rebuilds the screen exactly. Every state change comes from a real event; where a
// role is shown "working" before its own event arrives, it is because the backend's code always
// runs that role next (documented in docs/ui-prod-report.md, "Honesty notes").
import type { UiEvent } from '@/api/types';

export const STAGES = ['read', 'find', 'check', 'readers', 'opinion', 'compare', 'changes'] as const;
export type StageKey = (typeof STAGES)[number];
export type StageStatus = 'waiting' | 'active' | 'done' | 'failed' | 'skipped';

export const ROLE_KEYS = [
  'reader',
  'first',
  'second',
  'fact',
  'advocate',
  'challenger',
  'judge',
  'gap',
  'applicability',
  'compare',
  'drafter',
  'audit',
] as const;
export type RoleKey = (typeof ROLE_KEYS)[number];
export type RoleState = 'idle' | 'working' | 'done' | 'failed';

export interface PageTile {
  page: number;
  read: boolean;
  kind: 'digital' | 'scanned' | 'mixed' | 'empty' | 'unknown';
  ocr: 'none' | 'running' | 'done' | 'failed';
  warn: boolean;
  confidence: number | null;
}

export interface LiveRequirement {
  key: string;
  clause: string | null;
  quote: string;
  first: boolean;
  second: boolean;
  found: boolean;
  seq: number;
}

export interface Debate {
  ref: string;
  label: string;
  clause: string | null;
  advocate: 'waiting' | 'working' | 'done';
  challenger: 'waiting' | 'working' | 'done';
  judge: 'waiting' | 'working' | 'done';
  ruling: string | null;
  rulingLabel: string | null;
  confidence: number | null;
}

export type PairKey = 'circular_policy' | 'circular_rule' | 'policy_rule';
export interface PairState {
  compared: number;
  differences: number;
  notCompared: number;
  reasons: string[];
}

export interface LiveChange {
  ref: string;
  count: number;
  types: string[];
  seq: number;
}

/** Said for every step that will never run. "Not run yet" would promise it is coming. */
export const NOT_RUN = 'Did not run — the check stopped earlier';
export const notRun = (reason: string | null | undefined) => (reason ? `${NOT_RUN}: ${reason}` : NOT_RUN);

export interface RunPhase {
  status: 'queued' | 'starting' | 'running' | 'done' | 'failed' | 'cancelled';
  message: string;
  startedAt: string | null;
  endedAt: string | null;
  policyIncluded: boolean | null;
  policyReason: string | null;
}

export interface LiveState {
  lastSeq: number;
  stages: Record<StageKey, { status: StageStatus; startedAt: string | null; endedAt: string | null; reason: string | null }>;
  pages: PageTile[];
  totalPages: number | null;
  /** The page the reading engine last reported working on. */
  currentPage: number | null;
  /** Why the check stopped before its end, once it has. */
  stopped: string | null;
  pagesRead: number;
  failedPages: { page: number; reason: string }[];
  scannedDone: number;
  scannedTotal: number;
  clauses: number | null;
  requirements: LiveRequirement[];
  firstCount: number | null;
  secondCount: number | null;
  agreed: number | null;
  readersAgree: boolean | null;
  setAside: number;
  needsReview: string[];
  coverage: { flagged: number | null; done: boolean };
  debates: Debate[];
  pairs: Record<PairKey, PairState>;
  rulesMatched: number;
  changes: LiveChange[];
  roles: Record<RoleKey, { state: RoleState; text: string }>;
  phase: RunPhase;
  sealed: number;
  analysisDone: boolean;
  preparingPolicy: boolean;
}

const emptyPair = (): PairState => ({ compared: 0, differences: 0, notCompared: 0, reasons: [] });

export function initialState(): LiveState {
  const stages = {} as LiveState['stages'];
  for (const s of STAGES) stages[s] = { status: 'waiting', startedAt: null, endedAt: null, reason: null };
  const roles = {} as LiveState['roles'];
  for (const r of ROLE_KEYS) roles[r] = { state: 'idle', text: '' };
  return {
    lastSeq: 0,
    stages,
    pages: [],
    totalPages: null,
    currentPage: null,
    stopped: null,
    pagesRead: 0,
    failedPages: [],
    scannedDone: 0,
    scannedTotal: 0,
    clauses: null,
    requirements: [],
    firstCount: null,
    secondCount: null,
    agreed: null,
    readersAgree: null,
    setAside: 0,
    needsReview: [],
    coverage: { flagged: null, done: false },
    debates: [],
    pairs: { circular_policy: emptyPair(), circular_rule: emptyPair(), policy_rule: emptyPair() },
    rulesMatched: 0,
    changes: [],
    roles,
    phase: {
      status: 'queued',
      message: 'Waiting to start',
      startedAt: null,
      endedAt: null,
      policyIncluded: null,
      policyReason: null,
    },
    sealed: 0,
    analysisDone: false,
    preparingPolicy: false,
  };
}

const NOT_COMPARED: Record<string, string> = {
  not_compared_missing_policy: 'no bank policy was included',
  not_compared_missing_rule: 'no system rule found',
  not_compared_missing_both: 'no bank policy or system rule found',
  not_compared_missing_circular: 'the requirement could not be read',
  skipped: 'it conflicts with a requirement already in force',
};

function str(v: unknown): string | null {
  return typeof v === 'string' ? v : null;
}
function num(v: unknown): number | null {
  return typeof v === 'number' && Number.isFinite(v) ? v : null;
}

function setStage(s: LiveState, k: StageKey, status: StageStatus, ts: string, reason?: string) {
  const cur = s.stages[k];
  if (cur.status === 'done' || cur.status === 'failed') return;
  s.stages[k] = {
    status,
    startedAt: cur.startedAt ?? ts,
    endedAt: status === 'done' || status === 'failed' || status === 'skipped' ? ts : null,
    reason: reason ?? cur.reason,
  };
}
function startStage(s: LiveState, k: StageKey, ts: string) {
  if (s.stages[k].status === 'waiting') setStage(s, k, 'active', ts);
}
function role(s: LiveState, k: RoleKey, state: RoleState, text: string) {
  s.roles[k] = { state, text };
}
function tile(s: LiveState, page: number): PageTile {
  let t = s.pages[page - 1];
  while (s.pages.length < page) {
    s.pages.push({ page: s.pages.length + 1, read: false, kind: 'unknown', ocr: 'none', warn: false, confidence: null });
  }
  t = s.pages[page - 1] as PageTile;
  return t;
}
function debate(s: LiveState, ref: string): Debate {
  let d = s.debates.find((x) => x.ref === ref);
  if (!d) {
    const n = /^D(\d+)$/.exec(ref);
    d = {
      ref,
      label: n ? `Disputed item ${n[1]}` : `Item ${s.debates.length + 1}`,
      clause: null,
      advocate: 'waiting',
      challenger: 'waiting',
      judge: 'waiting',
      ruling: null,
      rulingLabel: null,
      confidence: null,
    };
    s.debates.push(d);
  }
  return d;
}

/** Apply one event. Mutates a draft copy made by `reduce`. */
function apply(s: LiveState, e: UiEvent) {
  const d = (e.detail ?? {}) as Record<string, unknown>;
  const ts = e.ts;
  if (e.stage !== 'run') s.sealed += 1;
  if (e.stage === 'read' && e.page) s.currentPage = e.page;
  if (s.phase.status === 'queued' || s.phase.status === 'starting') {
    if (e.stage !== 'run') s.phase.status = 'running';
  }
  switch (e.kind) {
    // ---- lifecycle
    case 'run_queued':
      s.phase.status = 'queued';
      s.phase.message = 'Waiting to start';
      s.phase.policyIncluded = typeof d.policy_included === 'boolean' ? d.policy_included : null;
      s.phase.policyReason = str(d.policy_reason);
      if (num(d.pages)) s.totalPages = num(d.pages);
      break;
    case 'run_started':
      s.phase.status = 'starting';
      s.phase.startedAt = ts;
      s.phase.message = 'Check started';
      // What is compared is fixed when the run starts, not when it was queued.
      if (typeof d.policy_included === 'boolean') {
        s.phase.policyIncluded = d.policy_included;
        s.phase.policyReason = str(d.policy_reason);
      }
      break;
    case 'engine_loading':
      s.phase.message = 'Starting the reading engine';
      role(s, 'reader', 'working', 'Starting the reading engine');
      break;
    case 'engine_ready':
      s.phase.status = 'running';
      s.phase.message = 'Reading engine ready';
      break;
    case 'run_done':
      s.phase.status = 'done';
      s.phase.endedAt = ts;
      s.phase.message = 'Check complete';
      for (const k of STAGES) {
        const st = s.stages[k];
        if (st.status === 'active') setStage(s, k, 'done', ts);
        else if (st.status === 'waiting') setStage(s, k, 'skipped', ts, s.stopped ? notRun(s.stopped) : 'Not needed for this circular');
      }
      for (const r of ROLE_KEYS) if (s.roles[r].state === 'working') s.roles[r].state = 'done';
      role(s, 'audit', 'done', `Sealed ${s.sealed} steps`);
      break;
    case 'run_failed':
    case 'run_cancelled': {
      s.phase.status = e.kind === 'run_failed' ? 'failed' : 'cancelled';
      s.phase.endedAt = ts;
      s.phase.message = e.message;
      s.stopped = s.stopped ?? e.message;
      const active = STAGES.find((k) => s.stages[k].status === 'active');
      if (active) setStage(s, active, 'failed', ts, e.message);
      else if (e.kind === 'run_failed') {
        const next = STAGES.find((k) => s.stages[k].status === 'waiting');
        if (next) setStage(s, next, 'failed', ts, e.message);
      }
      for (const k of STAGES) if (s.stages[k].status === 'waiting') setStage(s, k, 'skipped', ts, notRun(s.stopped));
      for (const r of ROLE_KEYS) if (s.roles[r].state === 'working') s.roles[r] = { state: 'failed', text: 'Stopped' };
      break;
    }

    // ---- read
    case 'read_started':
      startStage(s, 'read', ts);
      role(s, 'reader', 'working', 'Opening the circular');
      break;
    case 'pages_total': {
      const n = num(d.pages);
      if (n) {
        s.totalPages = n;
        tile(s, n);
      }
      role(s, 'reader', 'working', e.message);
      break;
    }
    case 'page_read':
      if (e.page) {
        const t = tile(s, e.page);
        if (!t.read) s.pagesRead += 1;
        t.read = true;
        role(s, 'reader', 'working', `Page ${e.page} of ${s.totalPages ?? '?'}`);
      }
      break;
    case 'page_routed':
      if (e.page) {
        const t = tile(s, e.page);
        const kind = str(d.route) as PageTile['kind'] | null;
        t.kind = kind ?? 'unknown';
        if (t.kind === 'scanned' || t.kind === 'mixed') s.scannedTotal += 1;
        else if (!t.read) {
          t.read = true;
          s.pagesRead += 1;
        }
      }
      break;
    case 'page_ocr_prep':
    case 'page_ocr_started':
      if (e.page) {
        tile(s, e.page).ocr = 'running';
        role(s, 'reader', 'working', `Reading scanned page ${e.page} (OCR)`);
      }
      break;
    case 'page_ocr_done':
      if (e.page) {
        const t = tile(s, e.page);
        if (t.ocr !== 'done') s.scannedDone += 1;
        t.ocr = 'done';
        if (!t.read) {
          t.read = true;
          s.pagesRead += 1;
        }
      }
      break;
    case 'page_ocr_failed':
    case 'page_failed':
      if (e.page) {
        const t = tile(s, e.page);
        t.ocr = t.kind === 'scanned' ? 'failed' : t.ocr;
        t.warn = true;
        if (!t.read) {
          t.read = true;
          s.pagesRead += 1;
        }
        const reason = str(d.reason) ?? e.message;
        if (!s.failedPages.some((fp) => fp.page === e.page)) {
          s.failedPages.push({ page: e.page, reason });
        }
      }
      break;
    case 'page_ocr_checked':
      if (e.page) {
        const t = tile(s, e.page);
        const c = num(d.confidence);
        if (c !== null) t.confidence = t.confidence === null ? c : Math.min(t.confidence, c);
        if (e.status === 'warning' || (c !== null && c < 0.85)) t.warn = true;
      }
      break;
    case 'clauses_found':
      s.clauses = num(d.clauses);
      break;
    case 'read_done':
      setStage(s, 'read', 'done', ts);
      s.clauses = num(d.clauses) ?? s.clauses;
      role(s, 'reader', 'done', e.message);
      s.preparingPolicy = s.phase.policyIncluded === true;
      break;
    case 'read_failed':
      setStage(s, 'read', 'failed', ts, e.message);
      role(s, 'reader', 'failed', e.message);
      break;

    // ---- find & check
    case 'find_started':
      s.preparingPolicy = false;
      startStage(s, 'find', ts);
      role(s, 'first', 'working', e.message);
      // Both readers start together (machine.run_layer3). Only the first one's answer is recorded first.
      role(s, 'second', 'working', 'Reading the same text separately');
      break;
    case 'first_reader_done':
      setStage(s, 'find', 'done', ts);
      s.firstCount = num(d.count);
      s.setAside += num(d.set_aside) ?? 0;
      role(s, 'first', 'done', e.message);
      startStage(s, 'check', ts);
      break;
    case 'first_reader_failed':
      setStage(s, 'find', 'failed', ts, e.message);
      role(s, 'first', 'failed', e.message);
      if (s.roles.second.state === 'working') role(s, 'second', 'failed', 'Stopped, its answer was not used');
      break;
    case 'quote_checked': {
      if (s.preparingPolicy) break; // the bank's policy being read, not this circular
      const reader = str(d.reader);
      const quote = str(d.quote) ?? '';
      const clauseId = str(d.clause_id) ?? '';
      const key = `${clauseId}::${quote.replace(/\s+/g, ' ').trim()}`;
      const found = d.found === true;
      let row = s.requirements.find((r) => r.key === key);
      if (!row) {
        row = { key, clause: e.clause ?? null, quote, first: false, second: false, found, seq: e.seq };
        s.requirements.push(row);
      }
      if (reader === 'first') row.first = true;
      else row.second = true;
      row.found = row.found || found;
      if (!found) s.setAside += 1;
      role(s, 'fact', 'working', `${found ? 'Wording found' : 'Wording not found'} · ${e.clause ?? 'clause'}`);
      break;
    }
    case 'second_reader_done':
      setStage(s, 'check', 'done', ts);
      s.secondCount = num(d.count);
      s.setAside += num(d.set_aside) ?? 0;
      role(s, 'second', 'done', e.message);
      role(s, 'fact', 'done', `${s.requirements.length} quotes checked`);
      startStage(s, 'readers', ts);
      break;
    case 'second_reader_failed':
      setStage(s, 'check', 'failed', ts, e.message);
      role(s, 'second', 'failed', e.message);
      break;

    // ---- compare readers
    case 'readers_compared':
      startStage(s, 'readers', ts);
      s.agreed = num(d.agreed);
      s.readersAgree = d.agree === true;
      s.firstCount = num(d.first_count) ?? s.firstCount;
      s.secondCount = num(d.second_count) ?? s.secondCount;
      setStage(s, 'readers', 'done', ts);
      break;
    case 'coverage_checked':
      s.coverage = { flagged: num(d.flagged), done: true };
      role(s, 'gap', 'done', e.message);
      setStage(s, 'readers', 'done', ts);
      break;
    case 'run_halted':
      setStage(s, 'readers', 'failed', ts, e.message);
      s.phase.status = 'failed';
      s.phase.endedAt = ts;
      s.phase.message = e.message;
      s.stopped = e.message;
      for (const k of STAGES) {
        if (s.stages[k].status === 'waiting') setStage(s, k, 'skipped', ts, notRun(e.message));
      }
      for (const r of ROLE_KEYS) if (s.roles[r].state === 'working') s.roles[r] = { state: 'failed', text: 'Stopped' };
      break;

    // ---- per requirement: second opinion, compare, changes
    case 'applicability':
      startStage(s, 'opinion', ts);
      role(s, 'applicability', 'working', `${e.message} · ${e.clause ?? ''}`.trim());
      break;
    case 'needs_person':
      break;
    case 'debate_requested':
      if (e.clause) {
        const dd = debate(s, e.clause);
        dd.advocate = 'working';
        if (/^D\d+$/.test(e.clause) && !s.needsReview.includes(e.clause)) s.needsReview.push(e.clause);
      }
      startStage(s, 'opinion', ts);
      role(s, 'advocate', 'working', `Arguing why it applies · ${e.clause ?? ''}`.trim());
      break;
    case 'advocate_done':
      if (e.clause) {
        const dd = debate(s, e.clause);
        dd.advocate = 'done';
        dd.challenger = 'working';
      }
      role(s, 'advocate', 'done', e.message);
      role(s, 'challenger', 'working', `Arguing why it may not apply · ${e.clause ?? ''}`.trim());
      break;
    case 'challenger_done':
      if (e.clause) {
        const dd = debate(s, e.clause);
        dd.challenger = 'done';
        dd.judge = 'working';
      }
      role(s, 'challenger', 'done', e.message);
      role(s, 'judge', 'working', `Weighing both sides · ${e.clause ?? ''}`.trim());
      break;
    case 'judge_weighed':
      if (e.clause) {
        const c = str(d.clause);
        if (c) debate(s, e.clause).clause = c;
      }
      break;
    case 'ruling':
      if (e.clause) {
        const dd = debate(s, e.clause);
        dd.judge = 'done';
        dd.ruling = str(d.ruling);
        dd.rulingLabel = e.message;
        dd.confidence = num(d.confidence);
      }
      role(s, 'judge', 'done', e.message);
      break;
    case 'disputed_continues':
    case 'disputed_closed':
      if (e.clause && /^D\d+$/.test(e.clause) && !s.needsReview.includes(e.clause)) s.needsReview.push(e.clause);
      break;
    case 'numbers_checked':
      startStage(s, 'compare', ts);
      role(s, 'fact', 'working', `${e.message} · ${e.clause ?? ''}`.trim());
      break;
    case 'conflict_check':
      startStage(s, 'compare', ts);
      role(s, 'compare', 'working', e.message);
      break;
    case 'rule_matched':
      startStage(s, 'compare', ts);
      if (d.matched === true) s.rulesMatched += 1;
      role(s, 'compare', 'working', e.message);
      break;
    case 'compared': {
      startStage(s, 'compare', ts);
      const pairs = (d.pairs ?? {}) as Record<string, { status?: string; differences?: number }>;
      for (const k of ['circular_policy', 'circular_rule', 'policy_rule'] as PairKey[]) {
        const p = pairs[k];
        if (!p) continue;
        const st = s.pairs[k];
        if (p.status === 'compared') {
          st.compared += 1;
          st.differences += p.differences ?? 0;
        } else {
          st.notCompared += 1;
          const r = NOT_COMPARED[p.status ?? ''] ?? 'not compared';
          if (!st.reasons.includes(r)) st.reasons.push(r);
        }
      }
      role(s, 'compare', 'working', `Compared ${e.clause ?? 'requirement'}`);
      // The backend always drafts suggested changes right after this comparison.
      startStage(s, 'changes', ts);
      role(s, 'drafter', 'working', `Drafting suggested changes · ${e.clause ?? ''}`.trim());
      break;
    }
    case 'change_drafted': {
      const n = num(d.count) ?? 0;
      if (n > 0 && e.clause) {
        s.changes.push({ ref: e.clause, count: n, types: (d.types as string[]) ?? [], seq: e.seq });
      }
      role(s, 'drafter', 'done', e.message);
      break;
    }
    case 'analysis_done':
      s.analysisDone = true;
      for (const k of ['opinion', 'compare', 'changes'] as StageKey[]) {
        if (s.stages[k].status === 'active') setStage(s, k, 'done', ts);
        else if (s.stages[k].status === 'waiting') {
          setStage(s, k, 'skipped', ts, k === 'opinion' ? 'No disputed items needed a second opinion' : 'Nothing to compare');
        }
      }
      for (const r of ['applicability', 'fact', 'compare', 'drafter', 'advocate', 'challenger', 'judge'] as RoleKey[]) {
        if (s.roles[r].state === 'working') s.roles[r].state = 'done';
      }
      break;
    default:
      break;
  }
  if (s.phase.status === 'running' || s.phase.status === 'starting') {
    role(s, 'audit', 'working', `Sealed ${s.sealed} steps`);
  }
}

export function reduce(state: LiveState, events: UiEvent[]): LiveState {
  if (!events.some((e) => e.seq > state.lastSeq)) return state; // nothing new (e.g. reconnect replay)
  const s: LiveState = structuredClone(state);
  for (const e of events) {
    if (e.seq <= s.lastSeq) continue;
    apply(s, e);
    s.lastSeq = e.seq;
  }
  return s;
}

export function activeStageIndex(s: LiveState): number {
  let idx = -1;
  STAGES.forEach((k, i) => {
    if (s.stages[k].status === 'active' || s.stages[k].status === 'done' || s.stages[k].status === 'failed') idx = i;
  });
  return idx;
}

export function currentStage(s: LiveState): StageKey | null {
  const active = [...STAGES].reverse().find((k) => s.stages[k].status === 'active');
  if (active) return active;
  const failed = STAGES.find((k) => s.stages[k].status === 'failed');
  if (failed) return failed;
  const done = [...STAGES].reverse().find((k) => s.stages[k].status === 'done');
  return done ?? null;
}
