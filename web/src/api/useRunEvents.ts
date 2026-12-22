// Run events: stored history first (one GET, starts immediately, in parallel with the run summary),
// then — only for a run that is still going — the live SSE stream resumed after the last stored
// event. Every event is kept, in order, exactly once (dedupe by seq).
import { useEffect, useMemo, useRef, useState } from 'react';
import { initialState, reduce, type LiveState } from '@/lib/runState';
import type { UiEvent } from './types';

export interface RunEventsResult {
  state: LiveState;
  events: UiEvent[];
  connected: boolean;
  ended: boolean;
}

/**
 * @param finished true = run already finished (history only), false = still going (history + live
 *   stream), undefined = status not known yet (history starts now; the stream decision waits).
 */
export function useRunEvents(runId: string | undefined, finished: boolean | undefined = false): RunEventsResult {
  const [events, setEvents] = useState<UiEvent[]>([]);
  const [connected, setConnected] = useState(false);
  const [ended, setEnded] = useState(false);
  const [history, setHistory] = useState<{ runId: string; lastSeq: number } | null>(null);
  const pending = useRef<UiEvent[]>([]);
  const frame = useRef<number | null>(null);
  const flushed = useRef(false);
  const lastSeq = useRef(0);
  const streamed = useRef(false);
  const [state, setState] = useState<LiveState>(initialState);

  // 1. Stored history — does not depend on the run's status.
  useEffect(() => {
    if (!runId) return;
    setEvents([]);
    setState(initialState());
    setEnded(false);
    setConnected(false);
    setHistory(null);
    pending.current = [];
    flushed.current = false;
    lastSeq.current = 0;
    streamed.current = false;
    let alive = true;
    void fetch(`/api/studio/runs/${encodeURIComponent(runId)}/events`, { credentials: 'include' })
      .then(async (res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return (await res.json()) as UiEvent[];
      })
      .then((list) => {
        if (!alive) return;
        lastSeq.current = list.at(-1)?.seq ?? 0;
        setEvents(list);
        setState(reduce(initialState(), list));
        setHistory({ runId, lastSeq: lastSeq.current });
      })
      .catch(() => {
        // History unavailable: fall back to the stream from the first event.
        if (alive) setHistory({ runId, lastSeq: 0 });
      });
    return () => {
      alive = false;
    };
  }, [runId]);

  // 2. Finished run: history is everything. Running run: resume the live stream after it.
  const histReady = history !== null && history.runId === runId;
  useEffect(() => {
    if (!runId || !histReady || finished === undefined) return;
    if (finished) {
      setConnected(false);
      if (!streamed.current) {
        setEnded(true);
        return;
      }
      // The run finished while we were streaming: the stream may not have delivered the last
      // events yet. Fetch whatever comes after the last one we have, then mark the end.
      let alive = true;
      void fetch(`/api/runs/${encodeURIComponent(runId)}/events/log?after=${lastSeq.current}`, { credentials: 'include' })
        .then(async (res) => (res.ok ? ((await res.json()) as UiEvent[]) : []))
        .catch(() => [] as UiEvent[])
        .then((rest) => {
          if (!alive) return;
          const fresh = rest.filter((e) => e.seq > lastSeq.current);
          if (fresh.length) {
            lastSeq.current = fresh.at(-1)?.seq ?? lastSeq.current;
            setEvents((prev) => prev.concat(fresh));
            setState((prev) => reduce(prev, fresh));
          }
          setEnded(true);
        });
      return () => {
        alive = false;
      };
    }
    streamed.current = true;
    const es = new EventSource(`/api/runs/${encodeURIComponent(runId)}/events?after=${lastSeq.current}`, {
      withCredentials: true,
    });
    const flush = () => {
      frame.current = null;
      flushed.current = true;
      const batch = pending.current;
      pending.current = [];
      if (!batch.length) return;
      setEvents((prev) => prev.concat(batch));
      setState((prev) => reduce(prev, batch));
    };
    es.addEventListener('open', () => setConnected(true));
    es.addEventListener('error', () => setConnected(false));
    es.addEventListener('ui', (msg) => {
      try {
        const ev = JSON.parse((msg as MessageEvent<string>).data) as UiEvent;
        if (ev.seq <= lastSeq.current) return; // already in the history
        lastSeq.current = ev.seq;
        pending.current.push(ev);
        if (frame.current === null) {
          frame.current = flushed.current
            ? window.setTimeout(flush, 120)
            : requestAnimationFrame(flush);
        }
      } catch {
        /* malformed line: ignored, the next event still applies */
      }
    });
    es.addEventListener('end', () => {
      flush();
      setEnded(true);
      es.close();
    });
    return () => {
      es.close();
      if (frame.current !== null) {
        cancelAnimationFrame(frame.current);
        window.clearTimeout(frame.current);
        frame.current = null;
      }
      // Anything received but not yet drawn is kept: the next stream resumes after lastSeq.
      if (pending.current.length) {
        const batch = pending.current;
        pending.current = [];
        setEvents((prev) => prev.concat(batch));
        setState((prev) => reduce(prev, batch));
      }
    };
  }, [runId, histReady, finished]);

  return useMemo(() => ({ state, events, connected, ended }), [state, events, connected, ended]);
}
