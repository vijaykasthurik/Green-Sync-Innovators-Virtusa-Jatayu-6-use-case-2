// Live run events over SSE. The server replays from the start, then streams live; the browser's
// EventSource sends Last-Event-ID on reconnect, so a dropped connection resumes exactly.
import { useEffect, useMemo, useRef, useState } from 'react';
import { initialState, reduce, type LiveState } from '@/lib/runState';
import type { UiEvent } from './types';

export interface RunEventsResult {
  state: LiveState;
  events: UiEvent[];
  connected: boolean;
  ended: boolean;
}

export function useRunEvents(runId: string | undefined): RunEventsResult {
  const [events, setEvents] = useState<UiEvent[]>([]);
  const [connected, setConnected] = useState(false);
  const [ended, setEnded] = useState(false);
  const pending = useRef<UiEvent[]>([]);
  const frame = useRef<number | null>(null);
  const flushed = useRef(false);
  const [state, setState] = useState<LiveState>(initialState);

  useEffect(() => {
    if (!runId) return;
    setEvents([]);
    setState(initialState());
    setEnded(false);
    pending.current = [];
    flushed.current = false;
    const es = new EventSource(`/api/runs/${encodeURIComponent(runId)}/events`, {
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
        pending.current.push(ev);
        // Batch renders: the first batch (replay) on the next frame, then at most ~8 per second while
        // live events stream. Every event still lands within ~120 ms; nothing is simulated.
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
      }
    };
  }, [runId]);

  return useMemo(() => ({ state, events, connected, ended }), [state, events, connected, ended]);
}
