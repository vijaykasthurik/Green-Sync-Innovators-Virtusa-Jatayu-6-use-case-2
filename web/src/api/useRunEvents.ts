// Live run events over SSE, or via the read-only history endpoint for finished runs.
import { useEffect, useMemo, useRef, useState } from 'react';
import { initialState, reduce, type LiveState } from '@/lib/runState';
import type { UiEvent } from './types';

export interface RunEventsResult {
  state: LiveState;
  events: UiEvent[];
  connected: boolean;
  ended: boolean;
}

export function useRunEvents(runId: string | undefined, finished = false): RunEventsResult {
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

    // Finished runs load stored events via read-only GET (no live SSE stream).
    if (finished) {
      let alive = true;
      void fetch(`/api/studio/runs/${encodeURIComponent(runId)}/events`, { credentials: 'include' })
        .then(async (res) => {
          if (!res.ok) throw new Error(`HTTP ${res.status}`);
          return (await res.json()) as UiEvent[];
        })
        .then((list) => {
          if (!alive) return;
          setEvents(list);
          setState(reduce(initialState(), list));
          setEnded(true);
          setConnected(false);
        })
        .catch(() => {
          if (alive) setEnded(true);
        });
      return () => {
        alive = false;
      };
    }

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
  }, [runId, finished]);

  return useMemo(() => ({ state, events, connected, ended }), [state, events, connected, ended]);
}
