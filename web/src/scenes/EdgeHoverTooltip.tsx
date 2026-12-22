import { useReducedMotion } from 'framer-motion';
import { useLayoutEffect, useRef, useState } from 'react';
import { PALETTE } from '@/theme/palette';

export interface EdgeTooltipPayload {
  id: string;
  flowLabel: string;
  count?: number;
  fields?: string[];
}

export interface EdgeNodeBox {
  id: string;
  x: number;
  y: number;
  w: number;
  h: number;
}

export function formatEdgeTooltipText(edge: EdgeTooltipPayload): { line1: string; line2: string } {
  const raw = edge.flowLabel.trim();
  if (raw === 'not_compared_missing_policy') {
    return { line1: 'Not compared – no policy uploaded', line2: raw };
  }
  if (raw.startsWith('not_compared_')) {
    const reason = raw.slice('not_compared_'.length).replace(/_/g, ' ').trim();
    return { line1: `Not compared – ${reason || 'skipped'}`, line2: raw };
  }
  if (raw === '[]' || raw === 'compared_no_difference' || raw.toLowerCase().includes('no difference')) {
    return { line1: 'Compared – no difference', line2: raw };
  }

  const base = raw.replace(/_/g, ' ');
  const extraFields =
    edge.fields && edge.fields.length > 0 && !edge.fields.some((f) => raw.includes(f))
      ? ` · ${edge.fields.map((f) => f.replace(/_/g, ' ')).join(', ')}`
      : '';
  return {
    line1: `${base}${extraFields}`,
    line2: raw,
  };
}

function rectsOverlap(
  a: { left: number; top: number; right: number; bottom: number },
  b: { left: number; top: number; right: number; bottom: number },
  margin = 4,
): boolean {
  return a.left < b.right + margin && a.right > b.left - margin && a.top < b.bottom + margin && a.bottom > b.top - margin;
}

export function EdgeHoverTooltip({
  edge,
  anchorGraph,
  pan,
  zoom,
  nodes,
  containerSize,
}: {
  edge: EdgeTooltipPayload | null;
  anchorGraph: { x: number; y: number } | null;
  pan: { x: number; y: number };
  zoom: number;
  nodes: EdgeNodeBox[];
  containerSize: { w: number; h: number };
}) {
  const reducedMotion = useReducedMotion();
  const tipRef = useRef<HTMLDivElement>(null);
  const [pos, setPos] = useState<{ left: number; top: number; ready: boolean }>({ left: -9999, top: -9999, ready: false });

  useLayoutEffect(() => {
    if (!edge || !anchorGraph || !tipRef.current) {
      setPos({ left: -9999, top: -9999, ready: false });
      return;
    }

    const w = tipRef.current.offsetWidth || 200;
    const h = tipRef.current.offsetHeight || 48;
    const cw = containerSize.w || 1200;
    const ch = containerSize.h || 600;
    const ax = pan.x + anchorGraph.x * zoom;
    const ay = pan.y + anchorGraph.y * zoom;

    const nodeRects = nodes.map((n) => ({
      left: pan.x + n.x * zoom,
      top: pan.y + n.y * zoom,
      right: pan.x + (n.x + n.w) * zoom,
      bottom: pan.y + (n.y + n.h) * zoom,
    }));

    const pad = 8;
    const offsets = [12, 28, 48, 72, 100, 140, 180];
    const rawCandidates: { left: number; top: number }[] = [];
    for (const offset of offsets) {
      rawCandidates.push(
        { left: ax - w / 2, top: ay - h - offset }, // above
        { left: ax - w / 2, top: ay + offset }, // below
        { left: ax - w - offset, top: ay - h / 2 }, // left
        { left: ax + offset, top: ay - h / 2 }, // right
      );
    }

    const clamp = (c: { left: number; top: number }) => ({
      left: Math.max(pad, Math.min(cw - w - pad, c.left)),
      top: Math.max(pad, Math.min(ch - h - pad, c.top)),
    });

    const fitsViewport = (c: { left: number; top: number }) =>
      c.left >= pad && c.left + w <= cw - pad && c.top >= pad && c.top + h <= ch - pad;

    const clearsNodes = (c: { left: number; top: number }) => {
      const box = { left: c.left, top: c.top, right: c.left + w, bottom: c.top + h };
      return !nodeRects.some((nr) => rectsOverlap(box, nr));
    };

    const fallbackBand = [
      { left: ax - w / 2, top: pad },
      { left: ax - w / 2, top: ch - h - pad },
      { left: pad, top: pad },
      { left: cw - w - pad, top: pad },
      { left: pad, top: ch - h - pad },
      { left: cw - w - pad, top: ch - h - pad },
    ];

    const chosen =
      rawCandidates.find((c) => fitsViewport(c) && clearsNodes(c)) ??
      rawCandidates.map(clamp).find((c) => clearsNodes(c)) ??
      fallbackBand.map(clamp).find((c) => clearsNodes(c)) ??
      clamp(rawCandidates[0] ?? { left: pad, top: pad });

    setPos({ left: chosen.left, top: chosen.top, ready: true });
  }, [edge, anchorGraph, pan, zoom, nodes, containerSize]);

  if (!edge || !anchorGraph) return null;

  const { line1, line2 } = formatEdgeTooltipText(edge);

  return (
    <div
      ref={tipRef}
      data-edge-tooltip="true"
      role="tooltip"
      style={{
        position: 'absolute',
        zIndex: 50,
        pointerEvents: 'none',
        left: pos.left,
        top: pos.top,
        backgroundColor: PALETTE.ink900,
        color: '#FFFFFF',
        fontSize: '13px',
        padding: '8px 12px',
        borderRadius: '8px',
        boxShadow: '0 8px 24px rgba(11,27,63,.25)',
        maxWidth: '320px',
        opacity: pos.ready ? 1 : 0,
        transition: reducedMotion ? 'none' : 'opacity 100ms ease-out',
      }}
      className="whitespace-normal break-words"
    >
      <div data-edge-tooltip-line1="true" className="font-medium leading-snug text-white">
        {line1}
      </div>
      <div data-edge-tooltip-line2="true" className="mono mt-0.5 text-[12px] leading-snug text-ink-300">
        {line2}
      </div>
    </div>
  );
}
