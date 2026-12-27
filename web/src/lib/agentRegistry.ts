// Single source of truth mapping pipeline slots/stages/events -> role labels, icons, and developer-English descriptions.
import type { UiEvent } from '@/api/types';
import { countOf } from './format';
import { notRun, type LiveState, type RoleKey, type StageKey } from './runState';

export type AgentStatus = 'pending' | 'running' | 'completed' | 'failed' | 'skipped';

export interface AgentDef {
  slot: string;
  role: string;
  stage: StageKey | 'run';
  roles: RoleKey[];
  llm?: string;
}

export const AGENT_ORDER: AgentDef[] = [
  { slot: 'ingest', role: 'Source · Document', stage: 'read', roles: ['reader'] },
  { slot: 'a1', role: 'Extractor', stage: 'find', roles: ['first'], llm: 'a1' },
  { slot: 'a2', role: 'Verifier', stage: 'check', roles: ['second'], llm: 'a2' },
  { slot: 'C3', role: 'Grounding · Comparator', stage: 'readers', roles: ['fact', 'gap'] },
  { slot: 'a3', role: 'Advocate', stage: 'opinion', roles: ['advocate'], llm: 'a3' },
  { slot: 'a4', role: 'Challenger', stage: 'opinion', roles: ['challenger'], llm: 'a4' },
  { slot: 'a5', role: 'Adjudicator', stage: 'opinion', roles: ['judge'], llm: 'a5' },
  { slot: 'compare', role: 'Applicability · Diff', stage: 'compare', roles: ['applicability', 'compare'] },
  { slot: 'mid', role: 'Gap Analyst', stage: 'compare', roles: ['drafter'], llm: 'mid' },
  { slot: 'intents', role: 'Change intents', stage: 'changes', roles: [] },
];

export const AGENT_BY_SLOT = Object.fromEntries(AGENT_ORDER.map((a) => [a.slot, a])) as Record<string, AgentDef>;

/** Map a normalised backend UiEvent to its pipeline slot. Unknown slots fall back to role/stage. */
export function eventSlot(e: UiEvent): string {
  const d = (e.detail ?? {}) as Record<string, unknown>;
  switch (e.kind) {
    case 'read_started':
    case 'pages_total':
    case 'page_read':
    case 'page_routed':
    case 'page_ocr_prep':
    case 'page_ocr_started':
    case 'page_ocr_done':
    case 'page_ocr_failed':
    case 'page_failed':
    case 'page_ocr_checked':
    case 'clauses_found':
    case 'read_done':
    case 'read_failed':
    case 'engine_loading':
    case 'engine_ready':
      return 'ingest';
    case 'find_started':
    case 'first_reader_done':
    case 'first_reader_failed':
      return 'a1';
    case 'second_reader_done':
    case 'second_reader_failed':
      return 'a2';
    case 'quote_checked':
      return d.reader === 'second' ? 'a2' : d.reader === 'first' ? 'a1' : 'C3';
    case 'readers_compared':
    case 'coverage_checked':
    case 'run_halted':
      return 'C3';
    case 'debate_requested':
    case 'advocate_done':
      return e.kind === 'advocate_done' ? 'a3' : 'a3';
    case 'challenger_done':
      return 'a4';
    case 'judge_weighed':
    case 'ruling':
      return 'a5';
    case 'applicability':
    case 'numbers_checked':
    case 'conflict_check':
    case 'rule_matched':
    case 'compared':
      return 'compare';
    case 'change_drafted':
      return e.role === 'drafter' ? 'mid' : 'intents';
    case 'run_done':
      return 'C6';
    default:
      if (e.role === 'first') return 'a1';
      if (e.role === 'second') return 'a2';
      if (e.role === 'advocate') return 'a3';
      if (e.role === 'challenger') return 'a4';
      if (e.role === 'judge') return 'a5';
      if (e.role === 'drafter') return 'mid';
      if (e.role === 'audit') return 'C6';
      if (e.role === 'reader') return 'ingest';
      if (e.role === 'gap' || e.role === 'fact') return 'C3';
      if (e.role === 'compare' || e.role === 'applicability') return 'compare';
      if (e.role === 'changes' || e.stage === 'changes') return 'intents';
      if (e.role === 'opinion' || e.stage === 'opinion') return 'opinion';
      return e.role || e.stage || 'C6';
  }
}

const EXTRA_ROLE_LABELS: Record<string, string> = {
  opinion: 'Opinion',
  changes: 'Change intents',
};

export interface AgentRecord {
  slot: string;
  role: string;
  status: AgentStatus;
  reason?: string;
  startedAt: string | null;
  endedAt: string | null;
  lastEvent: UiEvent | null;
  eventCount: number;
  description: string;
  progress: { current: number; total: number } | null;
}

/** Generate developer-English one-line description from the latest event, dropping any missing fields. */
export function describeAgentEvent(slot: string, s: LiveState, e: UiEvent | null): string {
  if (!e) {
    if (slot === 'C6' && s.sealed > 0) return `Appending events · ${s.sealed} sealed in hash chain`;
    return '';
  }
  const d = (e.detail ?? {}) as Record<string, unknown>;
  const clause = (typeof d.clause_id === 'string' && d.clause_id) || e.clause || null;
  const ob = (typeof d.obligation_id === 'string' && d.obligation_id) || e.clause || null;

  switch (slot) {
    case 'ingest': {
      if (e.kind === 'page_read' && e.page) {
        const pt = s.pages[e.page - 1];
        const parts = [`Reading page ${e.page}${s.totalPages ? `/${s.totalPages}` : ''}`];
        if (pt && pt.kind !== 'unknown') parts.push(`route=${pt.kind === 'digital' ? 'native' : pt.kind}`);
        if (typeof d.fragments === 'number') parts.push(`${d.fragments} fragments`);
        return parts.join(' · ');
      }
      if (e.kind === 'page_ocr_started' && e.page) return `Running OCR on page ${e.page}${s.totalPages ? `/${s.totalPages}` : ''}`;
      if (e.kind === 'read_done') return `Ingested ${s.pagesRead} pages · ${countOf(s.clauses, 'clauses segmented')}`;
      return e.message;
    }
    case 'a1': {
      if (e.kind === 'quote_checked') return `Grounding quote${clause ? ` in ${clause}` : ''} · ${d.found ? 'pass' : 'fail'}`;
      if (e.kind === 'first_reader_done') return `Extracted ${countOf(s.firstCount, 'obligations with exact quotes')}`;
      return clause ? `Extracting obligations from ${clause}` : e.message;
    }
    case 'a2': {
      if (e.kind === 'quote_checked') return `Verifying quote${clause ? ` in ${clause}` : ''} independently · ${d.found ? 'pass' : 'fail'}`;
      if (e.kind === 'second_reader_done') return `Independent read complete · ${countOf(s.secondCount, 'obligations')}`;
      return clause ? `Re-reading ${clause} independently of a1` : 'Re-reading text independently of a1';
    }
    case 'C3': {
      if (e.kind === 'readers_compared') return `Compared a1 vs a2 · ${countOf(s.agreed, 'agreed')}`;
      if (e.kind === 'coverage_checked') return `Coverage check complete · ${countOf(s.coverage.flagged, 'flagged clauses')}`;
      return ob ? `Comparing a1 vs a2 on ${ob}` : e.message;
    }
    case 'a3':
      return ob ? `Arguing for ${ob}` : e.message;
    case 'a4':
      return ob ? `Arguing against ${ob}` : e.message;
    case 'a5': {
      const ruling = typeof d.ruling === 'string' ? d.ruling : null;
      return ob ? `Ruling on ${ob}${ruling ? ` · ${ruling}` : ''}` : e.message;
    }
    case 'compare': {
      if (e.kind === 'numbers_checked') return `Double-reading numbers${ob ? ` in ${ob}` : ''} · ${e.message}`;
      if (e.kind === 'compared') return `Compared ${ob ?? 'obligation'} against policy & rules`;
      return e.message;
    }
    case 'mid':
      return e.kind === 'change_drafted'
        ? `Drafted ${typeof d.count === 'number' ? d.count : ''} change intent${d.count === 1 ? '' : 's'}${ob ? ` for ${ob}` : ''}`.trim()
        : e.message;
    case 'intents':
      return s.changes.length ? `${s.changes.length} change intent${s.changes.length === 1 ? '' : 's'} raised · human_review_required=true` : e.message;
    case 'C6':
      return `Appending event ${e.seq} · ${s.sealed} sealed`;
    default:
      return e.message;
  }
}

/** Real progress counts only; returns null if no real numerator/denominator is available. */
export function agentProgress(slot: string, s: LiveState): { current: number; total: number } | null {
  switch (slot) {
    case 'ingest':
      return s.totalPages ? { current: s.pagesRead, total: s.totalPages } : null;
    case 'a3':
      return s.debates.length ? { current: s.debates.filter((d) => d.advocate === 'done').length, total: s.debates.length } : null;
    case 'a4':
      return s.debates.length ? { current: s.debates.filter((d) => d.challenger === 'done').length, total: s.debates.length } : null;
    case 'a5':
      return s.debates.length ? { current: s.debates.filter((d) => d.judge === 'done').length, total: s.debates.length } : null;
    default:
      return null;
  }
}

/** Build the ordered agent state map from LiveState + normalised events. */
export function buildAgentRecords(s: LiveState, events: UiEvent[]): AgentRecord[] {
  const bySlot = new Map<string, { first: UiEvent | null; last: UiEvent | null; count: number }>();
  for (const e of events) {
    const slot = eventSlot(e);
    const cur = bySlot.get(slot);
    if (!cur) bySlot.set(slot, { first: e, last: e, count: 1 });
    else {
      cur.last = e;
      cur.count += 1;
    }
  }

  const runStopped = s.stopped !== null || s.phase.status === 'failed' || s.phase.status === 'cancelled';
  const stoppedReason = notRun(s.stopped);

  const out: AgentRecord[] = AGENT_ORDER.map((def) => {
    const evInfo = bySlot.get(def.slot);
    let status: AgentStatus = 'pending';
    let reason: string | undefined;

    if (def.stage !== 'run' && s.stages[def.stage].status === 'failed') {
      status = 'failed';
      reason = s.stages[def.stage].reason ?? undefined;
    } else if (def.stage !== 'run' && s.stages[def.stage].status === 'skipped') {
      status = 'skipped';
      reason = s.stages[def.stage].reason ?? undefined;
    } else if ((def.slot === 'a3' || def.slot === 'a4' || def.slot === 'a5') && s.analysisDone && !s.debates.length) {
      status = 'skipped';
      reason = 'no disputed obligations';
    } else if (def.slot === 'intents') {
      if (s.changes.length > 0) status = s.analysisDone ? 'completed' : 'running';
      else if (s.analysisDone) {
        status = 'skipped';
        reason = 'no change intents drafted';
      }
    } else if (def.slot === 'C6') {
      if (s.phase.status === 'done') status = 'completed';
      else if (s.phase.status === 'failed') status = 'failed';
      else if (s.phase.status === 'cancelled') {
        status = 'skipped';
        reason = stoppedReason;
      } else if (s.sealed > 0) status = 'running';
    } else {
      const roleStates = def.roles.map((r) => s.roles[r].state);
      if (roleStates.includes('failed')) status = 'failed';
      else if (roleStates.includes('working')) status = 'running';
      else if (def.stage !== 'run' && s.stages[def.stage].status === 'active') status = 'running';
      else if (roleStates.includes('done') || (def.stage !== 'run' && s.stages[def.stage].status === 'done')) status = 'completed';
    }

    if (status === 'pending' && runStopped) {
      status = 'skipped';
      reason = stoppedReason;
    }

    const stageStarted = def.stage !== 'run' ? s.stages[def.stage]?.startedAt : null;
    const stageEnded = def.stage !== 'run' ? s.stages[def.stage]?.endedAt : null;
    const firstTs = evInfo?.first?.ts ?? stageStarted ?? null;
    const lastTs = evInfo?.last?.ts ?? stageEnded ?? null;

    let startedAt = firstTs;
    if (firstTs && stageStarted && Date.parse(stageStarted) < Date.parse(firstTs)) {
      startedAt = stageStarted;
    }
    let endedAt: string | null = null;
    if (status === 'completed' || status === 'failed') {
      endedAt = lastTs;
      if (lastTs && stageEnded && Date.parse(stageEnded) > Date.parse(lastTs)) {
        endedAt = stageEnded;
      }
    }

    return {
      slot: def.slot,
      role: def.role,
      status,
      reason,
      startedAt,
      endedAt,
      lastEvent: evInfo?.last ?? null,
      eventCount: evInfo?.count ?? 0,
      description: describeAgentEvent(def.slot, s, evInfo?.last ?? null),
      progress: agentProgress(def.slot, s),
    };
  });

  // Include any unknown slots emitted by future backend events
  for (const [slot, evInfo] of bySlot.entries()) {
    if (AGENT_BY_SLOT[slot] || slot === 'run' || slot === 'C6') continue;
    out.push({
      slot,
      role: EXTRA_ROLE_LABELS[slot] ?? slot,
      status: s.phase.status === 'done' ? 'completed' : s.phase.status === 'failed' ? 'failed' : 'running',
      startedAt: evInfo.first?.ts ?? null,
      endedAt: s.phase.status === 'done' ? (evInfo.last?.ts ?? null) : null,
      lastEvent: evInfo.last,
      eventCount: evInfo.count,
      description: evInfo.last?.message ?? '',
      progress: null,
    });
  }

  return out;
}
