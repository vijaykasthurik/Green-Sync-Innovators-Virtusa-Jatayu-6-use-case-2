// Live run events over SSE, or via the read-only history endpoint for finished runs.
// If the stream drops or stays silent, the stored events are read instead, and the screen says so.
import { useEffect, useMemo, useState } from 'react';
import { initialState, reduce, type LiveState } from '@/lib/runState';
import type { UiEvent } from './types';

/** A change in how events are reaching this screen. Said in the log, never invented as a run event. */
export interface StreamNote {
  at: string;
  text: string;
  /** The last event held when this happened, so the note sits in the right place. */
  afterSeq: number;
}

export interface RunEventsResult {
  state: LiveState;
  events: UiEvent[];
  connected: boolean;
  ended: boolean;
  notes: StreamNote[];
}

/** With nothing from the stream for this long, the stored events are asked for as well. */
export const QUIET_MS = 4000;
const POLL_MS = 2000;
const BATCH_MS = 120;

export function useRunEvents(runId: string | undefined, finished = false): RunEventsResult {
  const [events, setEvents] = useState<UiEvent[]>([]);
  const [state, setState] = useState<LiveState>(initialState);
  const [connected, setConnected] = useState(false);
  const [ended, setEnded] = useState(false);
  const [notes, setNotes] = useState<StreamNote[]>([]);

  useEffect(() => {
    if (!runId) return;
    let alive = true;
    // Everything here belongs to this subscription only, so a re-run can never inherit a stale timer.
    let lastSeq = 0;
    let pending: UiEvent[] = [];
    let timer: number | null = null;
    setEvents([]);
    setState(initialState());
    setEnded(false);
    setConnected(false);
    setNotes([]);

    const flush = () => {
      if (timer !== null) window.clearTimeout(timer);
      timer = null;
      const batch = pending;
      pending = [];
      if (!alive || !batch.length) return;
      setEvents((prev) => prev.concat(batch));
      setState((prev) => reduce(prev, batch));
    };
    /** Take events from either source once each, in order. */
    const take = (list: UiEvent[]) => {
      let added = 0;
      for (const ev of list) {
        if (ev.seq <= lastSeq) continue;
        lastSeq = ev.seq;
        pending.push(ev);
        added += 1;
      }
      // A timer, not an animation frame: frames stop in a hidden tab and the log would stand still.
      if (added && timer === null) timer = window.setTimeout(flush, BATCH_MS);
      return added;
    };

    // Finished runs load stored events via read-only GET (no live SSE stream).
    if (finished) {
      void fetch(`/api/studio/runs/${encodeURIComponent(runId)}/events`, { credentials: 'include' })
        .then(async (res) => {
          if (!res.ok) throw new Error(`HTTP ${res.status}`);
          return (await res.json()) as UiEvent[];
        })
        .then((list) => {
          if (!alive) return;
          take(list);
          flush();
          setEnded(true);
        })
        .catch(() => {
          if (!alive) return;
          setNotes([{ at: new Date().toISOString(), text: 'The stored record of this check could not be loaded.', afterSeq: 0 }]);
          setEnded(true);
        });
      return () => {
        alive = false;
        if (timer !== null) window.clearTimeout(timer);
      };
    }

    let down = false;
    let over = false;
    let polling = false;
    let heardAt = Date.now();
    const note = (text: string) =>
      setNotes((prev) => (prev[prev.length - 1]?.text === text ? prev : [...prev, { at: new Date().toISOString(), text, afterSeq: lastSeq }]));

    const es = new EventSource(`/api/runs/${encodeURIComponent(runId)}/events`, { withCredentials: true });
    es.addEventListener('open', () => {
      setConnected(true);
      if (down) note('The live connection is back.');
      down = false;
    });
    es.addEventListener('error', () => {
      setConnected(false);
      if (!down && !over) note('The live connection dropped. What is shown is the last known state.');
      down = true;
    });
    es.addEventListener('ui', (msg) => {
      heardAt = Date.now();
      try {
        take([JSON.parse((msg as MessageEvent<string>).data) as UiEvent]);
      } catch {
        /* malformed line: ignored, the next event still applies */
      }
    });
    const finish = () => {
      over = true;
      flush();
      setEnded(true);
      es.close();
    };
    es.addEventListener('end', finish);

    const poll = window.setInterval(() => {
      if (over || polling || (!down && Date.now() - heardAt < QUIET_MS)) return;
      polling = true;
      void fetch(`/api/runs/${encodeURIComponent(runId)}/events/log?after=${lastSeq}`, { credentials: 'include' })
        .then(async (res) => {
          if (!res.ok) throw new Error(`HTTP ${res.status}`);
          const list = (await res.json()) as UiEvent[];
          if (!alive || !Array.isArray(list)) return;
          // Only worth saying when the stored record held something the stream had not delivered.
          if (take(list)) note('The live stream is not delivering. Reading the stored events instead.');
        })
        .catch(() => {
          if (alive && down) note('The service cannot be reached. Trying again.');
        })
        .finally(() => {
          polling = false;
        });
    }, POLL_MS);

    return () => {
      alive = false;
      es.close();
      window.clearInterval(poll);
      if (timer !== null) window.clearTimeout(timer);
    };
  }, [runId, finished]);

  return useMemo(() => ({ state, events, connected, ended, notes }), [state, events, connected, ended, notes]);
}
