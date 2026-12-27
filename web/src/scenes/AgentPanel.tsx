// What one agent or check did, from the run's events and its stored requirements. Nothing is
// written here that the record does not carry; where a text is missing the panel says so.
import type { ReactNode } from 'react';
import { agentMap, detailOf, eventsOf, type MapId } from '@/lib/agentMap';
import type { LiveState, LiveRequirement } from '@/lib/runState';
import type { Obligation, UiEvent } from '@/api/types';

const NOT_RECORDED = 'The text was not recorded.';
const flat = (t: string) => t.replace(/\s+/g, ' ').trim();
const str = (v: unknown) => (typeof v === 'string' && v.trim() ? v : null);

function Item({ title, children }: { title: ReactNode; children: ReactNode }) {
  return (
    <li className="rounded-lg border border-hair p-3">
      <div className="mono mb-1 text-[11px] text-[#6C747C]">{title}</div>
      <div className="break-words text-[13px] leading-relaxed text-ink">{children}</div>
    </li>
  );
}

const Note = ({ children }: { children: ReactNode }) => <p className="text-xs text-[#6C747C]">{children}</p>;

function Quote({ row, obligations, live }: { row: LiveRequirement; obligations: Obligation[]; live: boolean }) {
  const ob = obligations.find((o) => flat(o.quote) === flat(row.quote));
  const where =
    ob && ob.page !== null
      ? `page ${ob.page}${ob.char_start !== null && ob.char_end !== null ? ` · offsets ${ob.char_start}–${ob.char_end}` : ' · offsets not recorded'}`
      : live
        ? 'page and offsets are shown when the check finishes'
        : 'page and offsets not recorded';
  return (
    <>
      <p>“{row.quote}”</p>
      <p className="mono mt-1 text-[11px] text-[#6C747C]">{where}</p>
      <p className={row.found ? 'text-xs text-[#1B6B45]' : 'text-xs text-[#A32D2D]'}>
        {row.found ? 'Found in the document' : 'Not found in the document'}
      </p>
    </>
  );
}

export function AgentPanel({
  id,
  state,
  events,
  obligations,
  onClose,
}: {
  id: MapId;
  state: LiveState;
  events: UiEvent[];
  obligations: Obligation[];
  onClose: () => void;
}) {
  const node = agentMap(state, events)[id];
  const live = state.phase.status !== 'done';
  const name = (r: LiveRequirement) => r.clause ?? 'clause not recorded';
  let items: ReactNode[] = [];
  let notes: string[] = [];

  if (id === 'a1' || id === 'c1a' || id === 'c1b') {
    const key = id === 'c1b' ? 'second' : 'first';
    items = state.requirements
      .filter((r) => r[key])
      .map((r) => (
        <Item key={r.key} title={name(r)}>
          <Quote row={r} obligations={obligations} live={live} />
        </Item>
      ));
  } else if (id === 'a2') {
    items = state.requirements
      .filter((r) => r.second)
      .map((r) => (
        <Item key={r.key} title={name(r)}>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <div className="text-[11px] font-medium text-[#1F6F8B]">A1</div>
              {r.first ? <p>“{r.quote}”</p> : <Note>A1 did not list this wording.</Note>}
            </div>
            <div>
              <div className="text-[11px] font-medium text-[#4A5FA8]">A2</div>
              <Quote row={r} obligations={obligations} live={live} />
            </div>
          </div>
        </Item>
      ));
    notes = ['A2 reads the same pages and is never given A1’s output. The two are placed side by side only where the wording is identical.'];
  } else if (id === 'c3') {
    items = state.requirements.map((r) => (
      <Item key={r.key} title={`${name(r)} · ${r.first && r.second ? 'both readers' : `only ${r.first ? 'A1' : 'A2'}`}`}>
        “{r.quote}”
      </Item>
    ));
    if (state.agreed !== null) notes.push(`Agreed: ${state.agreed}. Disputed: ${state.needsReview.length}.`);
  } else if (id === 'a3' || id === 'a4') {
    const argued = eventsOf(events, id === 'a3' ? 'advocate_done' : 'challenger_done');
    items = argued.map((e) => {
      const said = str(detailOf(e).argument);
      const forIt = str(eventsOf(events, 'advocate_done').filter((a) => a.clause === e.clause).map((a) => detailOf(a).argument).pop());
      return (
        <Item key={e.seq} title={e.clause ?? 'item not recorded'}>
          {id === 'a4' && (
            <blockquote className="mb-2 border-l-2 border-[#1B6B45] pl-2 text-xs text-[#343A40]">
              <span className="font-medium text-[#1B6B45]">A3’s argument, as recorded: </span>
              {forIt ?? NOT_RECORDED}
            </blockquote>
          )}
          {said ?? NOT_RECORDED}
        </Item>
      );
    });
    notes = ['The record keeps only the start of each argument (its first 200 characters).'];
    if (id === 'a4') notes.push('The pipeline gives A4 the whole of A3’s argument. The record does not store what A4 was given.');
  } else if (id === 'a5') {
    items = eventsOf(events, 'ruling').map((e) => {
      const d = detailOf(e);
      return (
        <Item key={e.seq} title={e.clause ?? 'item not recorded'}>
          <p className="font-medium">{e.message}</p>
          <p className="mono text-[11px] text-[#6C747C]">
            confidence {typeof d.confidence === 'number' ? d.confidence.toFixed(2) : 'not recorded'}
          </p>
          <p>{str(d.reasoning) ?? NOT_RECORDED}</p>
        </Item>
      );
    });
  } else if (id === 'c2') {
    items = eventsOf(events, 'numbers_checked').map((e) => (
      <Item key={e.seq} title={e.clause ?? 'item not recorded'}>
        {e.message}
      </Item>
    ));
    notes = ['The record says whether the two readings agreed. It does not carry the two figures.'];
  } else if (id === 'c4') {
    items = eventsOf(events, 'applicability').map((e) => {
      const missing = detailOf(e).missing;
      return (
        <Item key={e.seq} title={e.clause ?? 'item not recorded'}>
          <p>{e.message}</p>
          {Array.isArray(missing) && missing.length > 0 && <Note>Missing: {missing.join(', ')}</Note>}
        </Item>
      );
    });
    notes = ['The record carries the result and any missing bank details, not each condition that was evaluated.'];
  } else if (id === 'c5') {
    items = eventsOf(events, 'compared').map((e) => {
      const pairs = (detailOf(e).pairs ?? {}) as Record<string, { status?: string; differences?: number }>;
      return (
        <Item key={e.seq} title={e.clause ?? 'item not recorded'}>
          {[['circular_policy', 'Circular and policy'], ['circular_rule', 'Circular and rule'], ['policy_rule', 'Policy and rule']].map(([k, label]) => {
            const p = pairs[k as string];
            return (
              <p key={k}>
                {label}: {p?.status === 'compared' ? `${p.differences ?? 0} differences` : (p?.status?.replace(/_/g, ' ') ?? 'not recorded')}
              </p>
            );
          })}
        </Item>
      );
    });
  } else if (id === 'a6') {
    items = eventsOf(events, 'change_drafted').map((e) => {
      const types = detailOf(e).types;
      return (
        <Item key={e.seq} title={`${e.clause ?? 'item not recorded'} · advisory`}>
          <p>{e.message}</p>
          {Array.isArray(types) && types.length > 0 && <Note>{types.join(', ').replace(/_/g, ' ')}</Note>}
        </Item>
      );
    });
    notes = ['Advisory only. Nothing here is executed.'];
  } else if (id === 'c6') {
    notes = [`${state.sealed} steps have been added to the hash-chained record.`];
  }

  return (
    <section aria-label={`${node.code} ${node.name}`} data-agent-panel={id} className="rounded-card border border-line bg-white p-5">
      <div className="mb-3 flex items-start justify-between gap-3 border-b border-hair pb-3" style={{ borderBottomColor: node.hue }}>
        <div>
          <h2 className="text-lg font-medium" style={{ color: node.hue }}>
            <span className="mono mr-2">{node.code}</span>
            {node.name}
          </h2>
          {node.text && <p className="text-xs text-[#343A40]">{node.text}</p>}
        </div>
        <button type="button" onClick={onClose} className="shrink-0 text-xs font-medium text-ink hover:underline">
          ← Follow live
        </button>
      </div>
      <div className="space-y-2">
        {notes.map((n) => (
          <Note key={n}>{n}</Note>
        ))}
        {items.length > 0 ? (
          <ul className="space-y-2">{items}</ul>
        ) : (
          id !== 'c6' && <Note>{node.state === 'waiting' || node.state === 'working' ? 'Nothing recorded yet.' : (node.text ?? 'Nothing was recorded.')}</Note>
        )}
      </div>
    </section>
  );
}
