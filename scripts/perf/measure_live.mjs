// Live-run harness: open Live analysis for a run (live or finished) and record, per SSE event,
//   written  - the event's backend timestamp (audit created_at / lifecycle time, events.jsonl "ts")
//   arrived  - when the browser's EventSource delivered it
//   drawn    - the first React commit after arrival (event visible on screen)
// and check delivery: every seq exactly once, in order, same as events.jsonl.
//
//   node scripts/perf/measure_live.mjs <base_url> <run_id> <events.jsonl> <out.json>
// Same machine for backend and browser, so the clocks are the same clock.
import { createRequire } from 'node:module';
import { readFileSync, writeFileSync } from 'node:fs';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const require = createRequire(resolve(here, '../../web/package.json'));
const { chromium } = require('playwright');
const [base, runId, eventsFile, outFile] = process.argv.slice(2);

const INIT = () => {
  const log = { arrivals: [], commits: [], ends: 0 };
  window.__live = log;
  window.__REACT_DEVTOOLS_GLOBAL_HOOK__ = {
    supportsFiber: true, isDisabled: false, renderers: new Map(),
    inject(r) { const id = this.renderers.size + 1; this.renderers.set(id, r); return id; },
    onCommitFiberRoot() { log.commits.push(Date.now()); },
    onCommitFiberUnmount() {}, onPostCommitFiberRoot() {}, checkDCE() {},
  };
  // History (GET .../events or .../events/log) counts as delivered too: the UI loads stored events
  // first and resumes the live stream after them.
  const nativeFetch = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const res = await nativeFetch(input, init);
    const url = typeof input === 'string' ? input : input.url;
    if (/\/events(\/log)?(\?|$)/.test(url)) {
      res.clone().json().then((list) => {
        const at = Date.now();
        for (const d of list) log.arrivals.push({ seq: d.seq, id: String(d.seq), ts: d.ts, at, via: 'history' });
      }).catch(() => {});
    }
    return res;
  };
  const Native = window.EventSource;
  window.EventSource = class extends Native {
    constructor(url, init) {
      super(url, init);
      this.addEventListener('ui', (e) => {
        try { const d = JSON.parse(e.data); log.arrivals.push({ seq: d.seq, id: e.lastEventId, ts: d.ts, at: Date.now(), via: 'stream' }); } catch { /* ignore */ }
      });
      this.addEventListener('end', () => { log.ends++; });
    }
  };
};

const browser = await chromium.launch();
const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
await ctx.addInitScript(INIT);
const login = await ctx.request.post(`${base}/api/auth/login`, { data: { email: process.env.PERF_EMAIL ?? 'analyst@e2e.test', password: process.env.PERF_PASSWORD ?? 'e2e-password-123' } });
if (!login.ok()) throw new Error(`login ${login.status()}`);
const page = await ctx.newPage();
await page.goto(`${base}/runs/${runId}/live`);
// until the stream ends (run finished and all events delivered), max 2 h
// until the stream ends (or, for a finished run, the history has loaded and settled), max 2 h
const finishedAtOpen = process.env.PERF_FINISHED === '1';
for (let i = 0; i < 7200; i++) {
  const st = await page.evaluate(() => ({ ends: window.__live.ends, n: window.__live.arrivals.length }));
  if (st.ends > 0 || (finishedAtOpen && st.n > 0 && i > 3)) break;
  await page.waitForTimeout(1000);
}
await page.waitForTimeout(1500);
const log = await page.evaluate(() => window.__live);
await browser.close();

const fileEvents = readFileSync(eventsFile, 'utf-8').split('\n').filter(Boolean).map((l) => JSON.parse(l));
const got = log.arrivals.map((a) => a.seq);
const want = fileEvents.map((e) => e.seq);
const inOrder = got.every((s, i) => i === 0 || s > got[i - 1]);
const sameSet = got.length === want.length && got.every((s, i) => s === want[i]);
const commits = log.commits;
const lat = [];
for (const a of log.arrivals) {
  const written = Date.parse(a.ts);
  const drawn = commits.find((c) => c >= a.at) ?? null;
  lat.push({ seq: a.seq, writtenToArrived: a.at - written, arrivedToDrawn: drawn != null ? drawn - a.at : null, writtenToDrawn: drawn != null ? drawn - written : null });
}
// Only events that were live when the page was open (replayed history arrives in a burst at load).
const openedAt = log.arrivals.length ? log.arrivals[0].at : 0;
const live = lat.filter((x, i) => Date.parse(log.arrivals[i].ts) >= openedAt);
const pct = (xs, q) => { const s = xs.filter((x) => x != null).sort((a, b) => a - b); return s.length ? s[Math.min(s.length - 1, Math.floor(q * s.length))] : null; };
const summary = {
  runId, eventsInFile: want.length, eventsReceived: got.length, inOrder, identicalToFile: sameSet,
  liveEvents: live.length,
  writtenToDrawnMs: { p50: pct(live.map((x) => x.writtenToDrawn), 0.5), p95: pct(live.map((x) => x.writtenToDrawn), 0.95), max: pct(live.map((x) => x.writtenToDrawn), 1) },
  writtenToArrivedMs: { p50: pct(live.map((x) => x.writtenToArrived), 0.5), p95: pct(live.map((x) => x.writtenToArrived), 0.95) },
  arrivedToDrawnMs: { p50: pct(live.map((x) => x.arrivedToDrawn), 0.5), p95: pct(live.map((x) => x.arrivedToDrawn), 0.95) },
};
console.log(JSON.stringify(summary, null, 1));
writeFileSync(outFile, JSON.stringify({ summary, perEvent: lat }, null, 1));
