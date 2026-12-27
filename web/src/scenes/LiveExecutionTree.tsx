import clsx from 'clsx';
import ELK from 'elkjs/lib/elk.bundled.js';
import { AnimatePresence, motion, useReducedMotion } from 'framer-motion';
import { Check, Minus, Plus, RotateCcw, ShieldCheck, X } from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import type { Metrics, RunSummary, UiEvent } from '@/api/types';
import type { AgentRecord, AgentStatus } from '@/lib/agentRegistry';
import { countOf } from '@/lib/format';
import { EASE } from '@/lib/motion';
import type { LiveState } from '@/lib/runState';
import { liveFacts, liveLink, STATE_OF } from '@/lib/liveBranches';
import { PALETTE } from '@/theme/palette';
import { BRANCH_STATE, BranchMark, branchPath, edgeLine, Facts, type BranchState } from '@/ui/Branches';
import { Btn, Chip, Label, Mono } from '@/ui/kit';
import { EdgeHoverTooltip } from './EdgeHoverTooltip';

export interface DagNodeData {
  id: string;
  label: string;
  sub?: string;
  slot?: string;
  role?: string;
  status: AgentStatus | 'disputed';
  tone?: 'brand' | 'disputed' | 'failed' | 'skipped' | 'ok';
  detail?: Record<string, unknown>;
  w: number;
  h: number;
}

export interface DagEdgeData {
  id: string;
  source: string;
  target: string;
  tone: 'brand' | 'disputed' | 'failed' | 'skipped' | 'ok';
  flowLabel: string;
  count?: number;
  fields?: string[];
  sample?: Record<string, unknown>[];
}

interface LaidNode extends DagNodeData {
  x: number;
  y: number;
}

const elk = new ELK();

function measureWidth(label: string, sub?: string, isRoot?: boolean): number {
  if (isRoot) return 220;
  const labelW = label.length * 8.2;
  const subW = sub ? sub.length * 7.2 + 10 : 0;
  return Math.max(124, Math.ceil(28 + 8 + 16 + 18 + labelW + subW));
}

function buildDag(
  s: LiveState,
  r: RunSummary | undefined,
  m: Metrics | undefined,
  agents: AgentRecord[],
): { nodes: DagNodeData[]; edges: DagEdgeData[] } {
  const bySlot = Object.fromEntries(agents.map((a) => [a.slot, a])) as Record<string, AgentRecord>;
  const stOf = (slot: string): AgentStatus => bySlot[slot]?.status ?? 'pending'; // not reported is not finished

  const nativeCount =
    s.pages.length > 0
      ? s.pages.filter((p) => p.kind === 'digital').length
      : m?.pages_total != null && m?.ocr_pages != null
        ? Math.max(0, m.pages_total - m.ocr_pages)
        : 0;
  const ocrCount =
    s.pages.length > 0
      ? s.pages.filter((p) => p.kind === 'scanned' || p.kind === 'mixed').length
      : (m?.ocr_pages ?? 0);
  const verifiedKnown = m?.verified ?? s.agreed;
  const verifiedN = verifiedKnown ?? 0;
  const disputedN = m?.disputed ?? s.needsReview.length;
  const quarantinedN = m?.quarantined ?? s.setAside;
  const flaggedCount = m?.coverage_flags ?? s.coverage.flagged;
  const coverageMeasured = m?.coverage_flags != null || s.coverage.done;
  const flagged = flaggedCount ?? 0; // for the colour; a missing number is written out as missing
  const gapTone = flagged > 0 ? 'disputed' : flaggedCount === null ? 'skipped' : 'ok';

  const nodes: DagNodeData[] = [];
  const edges: DagEdgeData[] = [];
  const addNode = (n: Omit<DagNodeData, 'w' | 'h'>, isRoot = false) => {
    nodes.push({ ...n, w: measureWidth(n.label, n.sub, isRoot), h: 36 });
  };

  addNode(
    {
      id: 'root',
      label: r?.display_name ?? 'circular.pdf',
      status: s.phase.status === 'failed' ? 'failed' : 'completed',
      tone: s.phase.status === 'failed' ? 'failed' : 'brand',
      detail: { run_id: r?.run_id, check_id: r?.check_id, pages: s.totalPages },
    },
    true,
  );

  addNode({
    id: 'ingest',
    label: 'Track A ingest',
    sub: `${nativeCount} native · ${ocrCount} OCR`,
    slot: 'ingest',
    role: 'Document intelligence',
    status: stOf('ingest'),
    tone: stOf('ingest') === 'failed' ? 'failed' : 'brand',
    detail: { pages_read: s.pagesRead, total_pages: s.totalPages, native: nativeCount, ocr: ocrCount },
  });
  edges.push({
    id: 'e-root-ingest',
    source: 'root',
    target: 'ingest',
    tone: 'brand',
    flowLabel: `${s.totalPages ?? s.pagesRead} pages · PDF bytes`,
    count: s.totalPages ?? s.pagesRead,
    fields: ['page', 'pdf_bytes'],
    sample: s.pages.slice(0, 3).map((p) => ({ page: p.page, route: p.kind, confidence: p.confidence })),
  });

  addNode({
    id: 'clauses',
    label: 'clauses',
    sub: String(s.clauses ?? '—'),
    status: stOf('ingest'),
    tone: 'brand',
    detail: { clauses: s.clauses },
  });
  edges.push({
    id: 'e-ingest-clauses',
    source: 'ingest',
    target: 'clauses',
    tone: 'brand',
    flowLabel: `${countOf(s.clauses, 'clauses')} · text + offsets`,
    count: s.clauses ?? undefined,
    fields: ['clause_id', 'text', 'char_start', 'char_end'],
  });

  addNode({
    id: 'a1',
    label: 'a1 Extractor',
    sub: s.firstCount != null ? `${s.firstCount} found` : undefined,
    slot: 'a1',
    role: 'Extractor',
    status: stOf('a1'),
    tone: stOf('a1') === 'failed' ? 'failed' : 'brand',
    detail: { count: s.firstCount, last: bySlot.a1?.description },
  });
  edges.push({
    id: 'e-clauses-a1',
    source: 'clauses',
    target: 'a1',
    tone: 'brand',
    flowLabel: `${countOf(s.clauses, 'clauses')} · text + offsets`,
    count: s.clauses ?? undefined,
    fields: ['clause_id', 'text', 'offsets'],
  });

  addNode({
    id: 'a2',
    label: 'a2 Blind Verifier',
    sub: s.secondCount != null ? `${s.secondCount} found` : undefined,
    slot: 'a2',
    role: 'Blind Verifier',
    status: stOf('a2'),
    tone: stOf('a2') === 'failed' ? 'failed' : 'brand',
    detail: { count: s.secondCount, last: bySlot.a2?.description },
  });
  edges.push({
    id: 'e-clauses-a2',
    source: 'clauses',
    target: 'a2',
    tone: 'brand',
    flowLabel: `${countOf(s.clauses, 'clauses')} · independent`,
    count: s.clauses ?? undefined,
    fields: ['clause_id', 'text', 'offsets'],
  });

  addNode({
    id: 'mid',
    label: 'mid Gap Analyst',
    sub: s.coverage.done ? countOf(s.coverage.flagged, 'flags') : undefined,
    slot: 'mid',
    role: 'Gap Analyst (A6)',
    status: stOf('mid'),
    tone: stOf('mid') === 'skipped' ? 'skipped' : 'brand',
    detail: { flagged: s.coverage.flagged },
  });
  edges.push({
    id: 'e-clauses-mid',
    source: 'clauses',
    target: 'mid',
    tone: 'brand',
    flowLabel: `${countOf(s.clauses, 'clauses')} · gap scan`,
    count: s.clauses ?? undefined,
    fields: ['clause_id', 'text'],
  });

  const runStopped = ['failed', 'cancelled'].includes(s.phase.status);
  const gapsSkipped = !coverageMeasured && (stOf('mid') === 'skipped' || runStopped);
  addNode({
    id: 'gaps',
    label: 'Review (gap flags)',
    sub: gapsSkipped ? 'did not run' : coverageMeasured ? countOf(flaggedCount, 'flagged') : 'not checked yet',
    status: gapsSkipped ? 'skipped' : flagged > 0 ? 'disputed' : flaggedCount === null ? 'pending' : 'completed',
    tone: gapTone,
    detail: { flagged_clauses: flaggedCount },
  });
  edges.push({
    id: 'e-mid-gaps',
    source: 'mid',
    target: 'gaps',
    tone: gapTone,
    flowLabel: gapsSkipped ? 'did not run' : coverageMeasured ? countOf(flaggedCount, 'flagged clauses') : 'not checked yet',
    count: flaggedCount ?? undefined,
    fields: ['clause_id', 'status', 'reason'],
  });

  addNode({
    id: 'C3',
    label: 'C1 · C2 · C3',
    slot: 'C3',
    role: 'Comparator · coverage',
    status: stOf('C3'),
    tone: stOf('C3') === 'failed' ? 'failed' : 'brand',
    detail: { agreed: s.agreed, requirements_checked: s.requirements.length },
  });
  edges.push({
    id: 'e-a1-C3',
    source: 'a1',
    target: 'C3',
    tone: 'brand',
    flowLabel: `${countOf(s.firstCount, 'obligations')} · quote, action, threshold`,
    count: s.firstCount ?? undefined,
    fields: ['quote', 'action', 'subject', 'threshold'],
    sample: s.requirements.filter((q) => q.first).slice(0, 3).map((q) => ({ clause: q.clause, quote: q.quote.slice(0, 60), grounded: q.found })),
  });
  edges.push({
    id: 'e-a2-C3',
    source: 'a2',
    target: 'C3',
    tone: 'brand',
    flowLabel: `${countOf(s.secondCount, 'obligations')} · quote, action, threshold`,
    count: s.secondCount ?? undefined,
    fields: ['quote', 'action', 'subject', 'threshold'],
    sample: s.requirements.filter((q) => q.second).slice(0, 3).map((q) => ({ clause: q.clause, quote: q.quote.slice(0, 60), grounded: q.found })),
  });

  addNode({
    id: 'compare',
    label: 'Comparison engine (C4 · C5)',
    slot: 'compare',
    role: 'Comparison engine',
    status: stOf('compare'),
    tone: stOf('compare') === 'failed' ? 'failed' : 'brand',
  });

  if ((verifiedN > 0 || disputedN === 0) && (verifiedKnown !== null || !runStopped)) {
    const verSkipped = verifiedKnown === null && stOf('C3') === 'skipped';
    addNode({
      id: 'verified',
      label: 'VERIFIED',
      sub: verifiedKnown === null ? (verSkipped ? 'did not run' : 'not counted yet') : String(verifiedN),
      status: verifiedKnown === null ? (verSkipped ? 'skipped' : 'pending') : 'completed',
      tone: verSkipped ? 'skipped' : 'ok',
      detail: { count: verifiedKnown },
    });
    edges.push({
      id: 'e-C3-verified',
      source: 'C3',
      target: 'verified',
      tone: verSkipped ? 'skipped' : 'ok',
      flowLabel: verifiedKnown === null ? 'not counted' : `${verifiedN} obligations · a1 = a2`,
      count: verifiedKnown ?? undefined,
      fields: ['obligation_id', 'quote', 'action', 'threshold'],
    });
    edges.push({
      id: 'e-verified-compare',
      source: 'verified',
      target: 'compare',
      tone: verSkipped ? 'skipped' : 'ok',
      flowLabel: verifiedKnown === null ? 'not counted' : `${verifiedN} verified obligations`,
      count: verifiedKnown ?? undefined,
      fields: ['obligation_id', 'requirement'],
    });
  }

  if (disputedN > 0) {
    addNode({
      id: 'disputed',
      label: 'DISPUTED',
      sub: String(disputedN),
      status: 'disputed',
      tone: 'disputed',
      detail: { count: disputedN },
    });
    edges.push({
      id: 'e-C3-disputed',
      source: 'C3',
      target: 'disputed',
      tone: 'disputed',
      flowLabel: `${disputedN} obligations · a1 ≠ a2 fields`,
      count: disputedN,
      fields: ['obligation_id', 'field_conflicts'],
      sample: s.debates.slice(0, 3).map((d) => ({ ref: d.ref, clause: d.clause, ruling: d.ruling })),
    });

    addNode({
      id: 'a3',
      label: 'a3 Advocate',
      slot: 'a3',
      role: 'Advocate',
      status: stOf('a3'),
      tone: stOf('a3') === 'failed' ? 'failed' : 'disputed',
      detail: { debates: s.debates.length, last: bySlot.a3?.description },
    });
    addNode({
      id: 'a4',
      label: 'a4 Challenger',
      slot: 'a4',
      role: 'Challenger',
      status: stOf('a4'),
      tone: stOf('a4') === 'failed' ? 'failed' : 'disputed',
      detail: { debates: s.debates.length, last: bySlot.a4?.description },
    });
    addNode({
      id: 'a5',
      label: 'a5 Adjudicator',
      slot: 'a5',
      role: 'Adjudicator',
      status: stOf('a5'),
      tone: stOf('a5') === 'failed' ? 'failed' : 'disputed',
      detail: { rulings: s.debates.map((d) => ({ ref: d.ref, ruling: d.ruling, confidence: d.confidence })) },
    });

    edges.push({ id: 'e-disp-a3', source: 'disputed', target: 'a3', tone: 'disputed', flowLabel: `${disputedN} disputed items`, count: disputedN, fields: ['obligation_id', 'a1', 'a2'] });
    edges.push({ id: 'e-disp-a4', source: 'disputed', target: 'a4', tone: 'disputed', flowLabel: `${disputedN} disputed items`, count: disputedN, fields: ['obligation_id', 'a1', 'a2'] });
    edges.push({ id: 'e-a3-a5', source: 'a3', target: 'a5', tone: 'disputed', flowLabel: `${s.debates.length} advocate briefs`, count: s.debates.length, fields: ['argument', 'evidence'] });
    edges.push({ id: 'e-a4-a5', source: 'a4', target: 'a5', tone: 'disputed', flowLabel: `${s.debates.length} challenger briefs`, count: s.debates.length, fields: ['counterargument', 'gaps'] });
    edges.push({ id: 'e-a5-compare', source: 'a5', target: 'compare', tone: 'disputed', flowLabel: `${s.debates.length} rulings`, count: s.debates.length, fields: ['ruling', 'confidence'] });
  }

  if (quarantinedN > 0) {
    addNode({
      id: 'quarantined',
      label: 'QUARANTINED',
      sub: String(quarantinedN),
      status: 'failed',
      tone: 'failed',
      detail: { count: quarantinedN },
    });
    edges.push({
      id: 'e-C3-quarantined',
      source: 'C3',
      target: 'quarantined',
      tone: 'failed',
      flowLabel: `${quarantinedN} ungrounded`,
      count: quarantinedN,
      fields: ['obligation_id', 'reason'],
    });
  }

  // Comparisons
  const compRows = m
    ? Object.entries(m.comparisons).map(([k, p]) => ({
        key: k,
        compared: p.compared,
        differences: p.differences,
        reason: Object.keys(p.statuses).find((st) => st !== 'compared') ?? 'not_compared',
      }))
    : (['circular_policy', 'circular_rule', 'policy_rule'] as const).map((k) => {
        const p = s.pairs[k];
        return {
          key: k.replace('_', '_vs_'),
          compared: p.compared,
          differences: p.differences,
          reason: p.reasons[0] ?? 'not_compared',
        };
      });

  const diffSources: string[] = [];
  for (const c of compRows) {
    const id = `comp-${c.key}`;
    const compareStopped = stOf('compare') === 'skipped' || runStopped;
    // Before the comparison ends, nothing compared only means it has not got there yet.
    const pending = !m && !compareStopped && c.compared === 0 && s.stages.compare.status !== 'done' && s.stages.compare.status !== 'skipped';
    const skipped = c.compared === 0;
    const hasDiff = c.differences > 0;
    addNode({
      id,
      label: c.key,
      sub: compareStopped && c.compared === 0 ? 'did not run' : pending ? 'not run yet' : skipped ? 'not_compared' : hasDiff ? `${c.differences} diff` : 'clean',
      status: compareStopped && c.compared === 0 ? 'skipped' : pending ? 'pending' : skipped ? 'skipped' : hasDiff ? 'disputed' : 'completed',
      tone: skipped ? 'skipped' : hasDiff ? 'disputed' : 'ok',
      detail: c,
    });
    edges.push({
      id: `e-compare-${id}`,
      source: 'compare',
      target: id,
      tone: skipped ? 'skipped' : hasDiff ? 'disputed' : 'ok',
      flowLabel: skipped ? c.reason : hasDiff ? `${c.differences} diffs` : `${c.compared} clean`,
      count: skipped ? 0 : c.differences || c.compared,
      fields: skipped ? ['reason'] : ['field', 'left', 'right'],
    });
    if (hasDiff) diffSources.push(id);
  }

  if (s.changes.length > 0 || diffSources.length > 0) {
    const types = Array.from(new Set(s.changes.flatMap((c) => c.types)));
    addNode({
      id: 'intents',
      label: 'Change intents',
      sub: String(s.changes.length),
      slot: 'intents',
      role: 'Change intents',
      status: stOf('intents'),
      tone: s.changes.length ? 'brand' : 'skipped',
      detail: { count: s.changes.length, types, items: s.changes },
    });
    for (const src of diffSources) {
      edges.push({
        id: `e-${src}-intents`,
        source: src,
        target: 'intents',
        tone: 'brand',
        flowLabel: `${s.changes.length} ${types.join(', ') || 'intents'}`,
        count: s.changes.length,
        fields: ['id', 'type', 'current_state', 'required_state'],
        sample: s.changes.slice(0, 3).map((c) => ({ ref: c.ref, count: c.count, types: c.types })),
      });
    }
  }

  return { nodes, edges };
}

const stateOf = (status: DagNodeData['status']): BranchState => (status === 'disputed' ? 'differs' : STATE_OF[status]);
/** Room for the zoom controls, so the first step is never under them. */
const TOP = 56;

const toneOfEdge = { brand: 'plain', ok: 'plain', disputed: 'differs', failed: 'failed', skipped: 'not-run' } as const;

export function LiveExecutionTree({
  state,
  run,
  metrics,
  agents,
  events,
  initialNodeId,
  auditText,
  onOpenLogs,
}: {
  state: LiveState;
  run: RunSummary | undefined;
  metrics: Metrics | undefined;
  agents: AgentRecord[];
  events: UiEvent[];
  initialNodeId?: string | null;
  /** What checking the audit record found. */
  auditText: string;
  onOpenLogs: (slot: string) => void;
}) {
  const reduce = useReducedMotion();
  const containerRef = useRef<HTMLDivElement>(null);
  const [laidNodes, setLaidNodes] = useState<LaidNode[]>([]);
  const [graphSize, setGraphSize] = useState({ w: 1200, h: 520 });
  const [hoverNodeId, setHoverNodeId] = useState<string | null>(null);
  const [hoverEdgeId, setHoverEdgeId] = useState<string | null>(null);
  const [hoverAnchor, setHoverAnchor] = useState<{ x: number; y: number } | null>(null);
  const hoverShowTimer = useRef<number | null>(null);
  const hoverHideTimer = useRef<number | null>(null);
  const [selectedNode, setSelectedNode] = useState<DagNodeData | null>(null);
  const [selectedEdge, setSelectedEdge] = useState<DagEdgeData | null>(null);
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 24, y: 24 });
  const drag = useRef<{ x: number; y: number } | null>(null);

  const { nodes, edges } = useMemo(() => buildDag(state, run, metrics, agents), [state, run, metrics, agents]);

  const appliedInitialRef = useRef<string | null>(null);
  useEffect(() => {
    if (!initialNodeId || appliedInitialRef.current === initialNodeId || !nodes.length) return;
    const key = initialNodeId.toLowerCase();
    const alias = key === 'changes' ? 'intents' : key;
    const match = nodes.find(
      (n) =>
        n.id.toLowerCase() === key ||
        n.id.toLowerCase() === alias ||
        n.slot?.toLowerCase() === key ||
        n.slot?.toLowerCase() === alias,
    );
    if (match) {
      appliedInitialRef.current = initialNodeId;
      setSelectedNode(match);
    }
  }, [initialNodeId, nodes]);

  const fitToView = (gw: number, gh: number) => {
    const el = containerRef.current;
    if (!el || !gw || !gh) return;
    const cw = el.clientWidth - 48;
    const ch = el.clientHeight - TOP - 90;
    const z = Math.min(1, Math.max(0.35, Math.min(cw / gw, ch / gh)));
    setZoom(Number(z.toFixed(2)));
    setPan({ x: Math.max(20, (el.clientWidth - gw * z) / 2), y: Math.max(TOP, (el.clientHeight - 60 - gh * z) / 2) });
  };

  useEffect(() => {
    let alive = true;
    void elk
      .layout({
        id: 'root-graph',
        layoutOptions: {
          'elk.algorithm': 'layered',
          'elk.direction': 'RIGHT',
          'elk.spacing.nodeNode': '28',
          'elk.layered.spacing.nodeNodeBetweenLayers': '64',
          'elk.padding': '[top=24,left=24,bottom=24,right=24]',
        },
        children: nodes.map((n) => ({ id: n.id, width: n.w, height: n.h })),
        edges: edges.map((e) => ({ id: e.id, sources: [e.source], targets: [e.target] })),
      })
      .then((res) => {
        if (!alive) return;
        const pos = new Map<string, { x: number; y: number }>();
        for (const c of res.children ?? []) {
          pos.set(c.id, { x: c.x ?? 0, y: c.y ?? 0 });
        }
        const next: LaidNode[] = nodes.map((n) => ({
          ...n,
          x: pos.get(n.id)?.x ?? 0,
          y: pos.get(n.id)?.y ?? 0,
        }));
        const maxX = Math.max(...next.map((n) => n.x + n.w), 800);
        const maxY = Math.max(...next.map((n) => n.y + n.h), 400);
        const gw = (res as { width?: number }).width ?? maxX + 24;
        const gh = (res as { height?: number }).height ?? maxY + 24;
        setLaidNodes(next);
        setGraphSize({ w: gw, h: gh });
        fitToView(gw, gh);
      });
    return () => {
      alive = false;
    };
  }, [nodes, edges]);

  const nodeById = useMemo(() => Object.fromEntries(laidNodes.map((n) => [n.id, n])) as Record<string, LaidNode>, [laidNodes]);

  const relatedSet = useMemo(() => {
    if (!hoverNodeId) return null;
    const set = new Set<string>([hoverNodeId]);
    for (const e of edges) {
      if (e.source === hoverNodeId || e.target === hoverNodeId) {
        set.add(e.source);
        set.add(e.target);
      }
    }
    return set;
  }, [hoverNodeId, edges]);

  const clearHoverTimers = () => {
    if (hoverShowTimer.current != null) {
      window.clearTimeout(hoverShowTimer.current);
      hoverShowTimer.current = null;
    }
    if (hoverHideTimer.current != null) {
      window.clearTimeout(hoverHideTimer.current);
      hoverHideTimer.current = null;
    }
  };

  useEffect(() => () => clearHoverTimers(), []);

  const toGraphAnchor = (clientX: number, clientY: number, fallback: { x: number; y: number }) => {
    const el = containerRef.current;
    if (!el || (clientX === 0 && clientY === 0)) return fallback;
    const rect = el.getBoundingClientRect();
    return {
      x: (clientX - rect.left - pan.x) / zoom,
      y: (clientY - rect.top - pan.y) / zoom,
    };
  };

  const handleEdgeEnter = (edgeId: string, clientX: number, clientY: number, fallback: { x: number; y: number }) => {
    if (hoverHideTimer.current != null) {
      window.clearTimeout(hoverHideTimer.current);
      hoverHideTimer.current = null;
    }
    setHoverAnchor(toGraphAnchor(clientX, clientY, fallback));
    if (hoverEdgeId === edgeId) return;
    if (hoverShowTimer.current != null) window.clearTimeout(hoverShowTimer.current);
    hoverShowTimer.current = window.setTimeout(() => {
      hoverShowTimer.current = null;
      setHoverEdgeId(edgeId);
    }, 120);
  };

  const handleEdgeMove = (edgeId: string, clientX: number, clientY: number, fallback: { x: number; y: number }) => {
    if (hoverHideTimer.current != null) {
      window.clearTimeout(hoverHideTimer.current);
      hoverHideTimer.current = null;
    }
    setHoverAnchor(toGraphAnchor(clientX, clientY, fallback));
    if (hoverEdgeId !== edgeId && hoverShowTimer.current == null) {
      hoverShowTimer.current = window.setTimeout(() => {
        hoverShowTimer.current = null;
        setHoverEdgeId(edgeId);
      }, 120);
    }
  };

  const handleEdgeLeave = () => {
    if (hoverShowTimer.current != null) {
      window.clearTimeout(hoverShowTimer.current);
      hoverShowTimer.current = null;
    }
    if (hoverHideTimer.current != null) window.clearTimeout(hoverHideTimer.current);
    hoverHideTimer.current = window.setTimeout(() => {
      hoverHideTimer.current = null;
      setHoverEdgeId(null);
      setHoverAnchor(null);
    }, 150);
  };

  const hoveredEdge = useMemo(() => (hoverEdgeId ? edges.find((e) => e.id === hoverEdgeId) ?? null : null), [hoverEdgeId, edges]);

  return (
    <div ref={containerRef} className="relative flex h-full min-h-[420px] w-full flex-col overflow-hidden rounded-panel border border-line bg-white">
      {/* Top-left controls: zoom + Fit */}
      <div className="glass absolute left-4 top-4 z-20 flex items-center gap-1 rounded-chip px-2 py-1">
        <button type="button" onClick={() => setZoom((z) => Math.max(0.35, z - 0.15))} className="rounded-md p-1 text-ink-2 hover:text-ink" aria-label="Zoom out"><Minus className="h-3.5 w-3.5" /></button>
        <Mono className="w-11 text-center text-xs text-ink-2">{Math.round(zoom * 100)}%</Mono>
        <button type="button" onClick={() => setZoom((z) => Math.min(2, z + 0.15))} className="rounded-md p-1 text-ink-2 hover:text-ink" aria-label="Zoom in"><Plus className="h-3.5 w-3.5" /></button>
        <button type="button" onClick={() => fitToView(graphSize.w, graphSize.h)} className="ml-1 inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-xs text-ink-2 hover:text-ink" aria-label="Fit tree"><RotateCcw className="h-3 w-3" />Fit</button>
      </div>

      {/* Pan & zoom DAG canvas */}
      <div
        className="relative min-h-0 flex-1 cursor-grab overflow-hidden active:cursor-grabbing"
        onWheel={(e) => setZoom((z) => Math.min(2, Math.max(0.5, z - e.deltaY * 0.001)))}
        onPointerDown={(e) => {
          if ((e.target as HTMLElement).closest('button, [data-edge-hit]')) return;
          drag.current = { x: e.clientX - pan.x, y: e.clientY - pan.y };
        }}
        onPointerMove={(e) => { if (drag.current) setPan({ x: e.clientX - drag.current.x, y: e.clientY - drag.current.y }); }}
        onPointerUp={() => { drag.current = null; }}
        onPointerLeave={() => { drag.current = null; }}
      >
        <div
          className="relative origin-top-left"
          style={{ width: graphSize.w, height: graphSize.h, transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})` }}
        >
          <svg width={graphSize.w} height={graphSize.h} className="absolute inset-0 overflow-visible" aria-hidden>
            {edges.map((e) => {
              const src = nodeById[e.source];
              const tgt = nodeById[e.target];
              if (!src || !tgt) return null;
              const sx = src.x + src.w;
              const sy = src.y + src.h / 2;
              const tx = tgt.x;
              const ty = tgt.y + tgt.h / 2;
              const mx = (sx + tx) / 2;
              const pathD = branchPath(sx, sy, tx, ty);
              // A line into a step that has not run has carried nothing yet.
              const line = edgeLine(tgt.status === 'pending' ? 'not-run' : toneOfEdge[e.tone]);
              const isHover = hoverEdgeId === e.id;
              const dimmed = relatedSet && (!relatedSet.has(e.source) || !relatedSet.has(e.target));
              const pathId = `dag-path-${e.id}`;

              return (
                <g key={e.id} opacity={dimmed ? 0.35 : 1}>
                  <path
                    id={pathId}
                    data-dag-edge={e.id}
                    d={pathD}
                    fill="none"
                    stroke={line.stroke}
                    strokeWidth={isHover ? 3 : 1.5}
                    strokeDasharray={line.dash}
                  />
                  {/* Wide invisible hit target for edge hover/click */}
                  <path
                    data-edge-hit="true"
                    d={pathD}
                    fill="none"
                    stroke="transparent"
                    strokeWidth={14}
                    className="cursor-pointer"
                    onMouseEnter={(ev) => handleEdgeEnter(e.id, ev.clientX, ev.clientY, { x: mx, y: (sy + ty) / 2 })}
                    onMouseMove={(ev) => handleEdgeMove(e.id, ev.clientX, ev.clientY, { x: mx, y: (sy + ty) / 2 })}
                    onMouseLeave={handleEdgeLeave}
                    onClick={() => {
                      setSelectedNode(null);
                      setSelectedEdge(e);
                    }}
                  />
                  {/* Work is passing along this line now */}
                  {!reduce && tgt.status === 'running' && src.status === 'completed' && (
                    <circle r={3} fill={PALETTE.pine}>
                      <animateMotion dur="1.4s" repeatCount="indefinite" path={pathD} />
                    </circle>
                  )}
                </g>
              );
            })}
          </svg>

          {laidNodes.map((d) => {
            const dimmed = relatedSet && !relatedSet.has(d.id);
            const statusLabel = d.status === 'completed' ? 'done' : d.status;
            const aria = d.slot && d.role ? `${d.slot} ${d.role}: ${statusLabel}` : `${d.label}: ${statusLabel}`;
            const agentHue =
              d.slot === 'a1'
                ? PALETTE.agents.a1.light
                : d.slot === 'a2'
                  ? PALETTE.agents.a2.light
                  : d.slot === 'a3'
                    ? PALETTE.agents.a3.light
                    : d.slot === 'a4'
                      ? PALETTE.agents.a4.light
                      : d.slot === 'a5'
                        ? PALETTE.agents.a5.light
                        : d.slot === 'mid'
                          ? PALETTE.agents.a6.light
                          : undefined;
            return (
              <button
                key={d.id}
                type="button"
                data-dag-node={d.id}
                aria-label={aria}
                title={d.id === 'root' ? d.label : undefined}
                onMouseEnter={() => setHoverNodeId(d.id)}
                onMouseLeave={() => setHoverNodeId(null)}
                onClick={() => {
                  setSelectedEdge(null);
                  setSelectedNode(d);
                }}
                style={{
                  left: d.x,
                  top: d.y,
                  width: d.w,
                  height: d.h,
                  ...(agentHue && d.status !== 'skipped' ? { borderLeftWidth: 3, borderLeftColor: agentHue } : {}),
                }}
                className={clsx(
                  'absolute flex items-center gap-2 whitespace-nowrap rounded-card border px-[14px] transition-opacity hover:border-pine',
                  BRANCH_STATE[stateOf(d.status)].box,
                  selectedNode?.id === d.id && 'outline outline-2 outline-offset-1 outline-pine',
                  dimmed && 'opacity-40',
                )}
              >
                <BranchMark state={stateOf(d.status)} />
                <span className={clsx('text-[14px] font-medium text-ink', d.id === 'root' && 'truncate')}>{d.label}</span>
                {d.sub && <span className="mono text-[12px] text-ink-3">{d.sub}</span>}
              </button>
            );
          })}
        </div>
      </div>

      {/* Separate C6 audit bottom lane (no edges into it) */}
      <div className="flex shrink-0 items-center justify-between gap-4 border-t border-line bg-surface-subtle/80 px-5 py-2">
        <div className="flex items-center gap-2 text-xs">
          <ShieldCheck className="h-4 w-4 text-ink-2" strokeWidth={1.75} />
          <span className="mono font-medium text-ink">C6 audit</span>
          <span className="text-ink-2">{auditText}</span>
        </div>
        <div className="mono hidden items-center gap-4 text-[11px] text-ink-3 md:flex">
          {['ingest', 'a1', 'a2', 'C3', 'debate', 'compare', 'intents'].map((st) => (
            <span key={st} className="flex items-center gap-1">
              <span className="h-2 w-px bg-line-strong" />
              {st}
            </span>
          ))}
        </div>
      </div>

      {/* Bottom-left one-line legend */}
      <div className="glass pointer-events-none absolute bottom-12 left-4 z-20 flex flex-wrap items-center gap-3 rounded-chip px-3 py-1.5 text-[11px] text-ink-2">
        {(['done', 'working', 'differs', 'failed', 'skipped', 'waiting'] as const).map((st) => (
          <span key={st} className="flex items-center gap-1.5"><BranchMark state={st} className="h-3 w-3" />{BRANCH_STATE[st].word}</span>
        ))}
      </div>

      {/* Right-side Node or Edge detail drawer (420px) */}
      <AnimatePresence>
        {(selectedNode || selectedEdge) && (
          <motion.aside
            initial={{ x: reduce ? 0 : 420 }}
            animate={{ x: 0 }}
            exit={{ x: reduce ? 0 : 420 }}
            transition={{ duration: reduce ? 0.001 : 0.25, ease: EASE }}
            className="absolute inset-y-0 right-0 z-30 flex w-[420px] max-w-[92vw] flex-col border-l border-line bg-white/95 shadow-lift"
          >
            {selectedNode && (
              <>
                <div className="flex items-center justify-between border-b border-line px-5 py-4">
                  <div>
                    <Label>{selectedNode.role ?? 'Execution node'}</Label>
                    <div className="mt-0.5 text-base font-medium text-ink">{selectedNode.label}</div>
                  </div>
                  <button type="button" onClick={() => setSelectedNode(null)} className="rounded-chip border border-line p-1.5 text-ink-2 hover:text-ink" aria-label="Close node detail"><X className="h-4 w-4" /></button>
                </div>
                <div className="scroll-panel min-h-0 flex-1 space-y-4 p-5">
                  <div className="flex items-center gap-2">
                    <Chip s={selectedNode.status === 'failed' ? 'bad' : selectedNode.status === 'disputed' ? 'warn' : selectedNode.status === 'completed' ? 'ok' : selectedNode.status === 'running' ? 'live' : 'idle'} mono>
                      {selectedNode.status}
                    </Chip>
                    {selectedNode.sub && <Mono className="text-xs text-ink-2">{selectedNode.sub}</Mono>}
                  </div>
                  {selectedNode.slot && (
                    <Facts
                      facts={liveFacts(selectedNode.slot, agents, state)}
                      link={run && liveLink(selectedNode.slot, run.run_id, run.status === 'succeeded')}
                    />
                  )}
                  {selectedNode.detail && (
                    <pre className="mono overflow-x-auto rounded-card border border-line bg-surface-subtle p-3 text-xs text-ink-2">
                      {JSON.stringify(selectedNode.detail, null, 2)}
                    </pre>
                  )}
                  {selectedNode.slot && (
                    <Btn size="sm" kind="primary" onClick={() => selectedNode.slot && onOpenLogs(selectedNode.slot)}>
                      Open {selectedNode.slot} logs ({events.filter((e) => e.role === selectedNode.slot || e.stage === selectedNode.slot).length || 'view'})
                    </Btn>
                  )}
                  {selectedNode.status === 'completed' && !selectedNode.slot && (
                    <div className="flex items-center gap-2 text-xs text-ok-ink"><Check className="h-3.5 w-3.5" />Completed in this run</div>
                  )}
                </div>
              </>
            )}

            {selectedEdge && (
              <>
                <div className="flex items-center justify-between border-b border-line px-5 py-4">
                  <div>
                    <Label>Data on this edge</Label>
                    <div className="mono mt-0.5 text-sm font-medium text-ink">
                      {selectedEdge.source} → {selectedEdge.target}
                    </div>
                  </div>
                  <button type="button" onClick={() => setSelectedEdge(null)} className="rounded-chip border border-line p-1.5 text-ink-2 hover:text-ink" aria-label="Close edge detail"><X className="h-4 w-4" /></button>
                </div>
                <div className="scroll-panel min-h-0 flex-1 space-y-4 p-5">
                  <div className="mono text-xs text-ink-2">{selectedEdge.flowLabel}</div>
                  {selectedEdge.count != null && (
                    <div className="rounded-card border border-line bg-surface-subtle p-3">
                      <Label>Count</Label>
                      <div className="mono mt-1 text-xl font-light text-ink">{selectedEdge.count}</div>
                    </div>
                  )}
                  {selectedEdge.fields && selectedEdge.fields.length > 0 && (
                    <div>
                      <Label className="mb-1.5">Fields</Label>
                      <div className="flex flex-wrap gap-1.5">
                        {selectedEdge.fields.map((f) => <Chip key={f} s="info" mono>{f}</Chip>)}
                      </div>
                    </div>
                  )}
                  {selectedEdge.sample && selectedEdge.sample.length > 0 && (
                    <div>
                      <Label className="mb-1.5">Sample items (first {selectedEdge.sample.length})</Label>
                      <pre className="mono overflow-x-auto rounded-card border border-line bg-surface-subtle p-3 text-xs text-ink-2">
                        {JSON.stringify(selectedEdge.sample, null, 2)}
                      </pre>
                    </div>
                  )}
                </div>
              </>
            )}
          </motion.aside>
        )}
      </AnimatePresence>

      {/* Top-layer edge hover tooltip (above all nodes, glass blur, and dots) */}
      <EdgeHoverTooltip
        edge={hoveredEdge}
        anchorGraph={hoverAnchor}
        pan={pan}
        zoom={zoom}
        nodes={laidNodes}
        containerSize={{ w: containerRef.current?.clientWidth ?? 1200, h: containerRef.current?.clientHeight ?? 600 }}
      />
    </div>
  );
}
