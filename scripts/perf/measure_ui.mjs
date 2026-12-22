// Browser-side perf harness. Opens each page of a finished run in a fresh page load and records
// every network request, time to first meaningful content, time to fully loaded, and the number of
// React commits (render passes) via a DevTools-hook stub (works with the production build).
//
//   node scripts/perf/measure_ui.mjs <base_url> <out.json> <label=run_id> [<label=run_id> ...]
//   env: PERF_REPEAT (default 3 measured views per page, after 1 warm-up), PERF_EMAIL, PERF_PASSWORD
//
// Definitions (page clock, ms since navigation start):
//   first content - first animation frame where <main> holds >= 40 chars of visible text, no
//                   route-level loading placeholder, and the page's own content marker is present
//   fully loaded  - all non-stream requests finished AND no skeleton (.animate-pulse) in <main>
//                   AND (inspector) the page image has decoded; the later of those moments
//   render        - fully loaded minus the end of the last data request (client work after data)
import { createRequire } from 'node:module';
import { writeFileSync } from 'node:fs';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const require = createRequire(resolve(here, '../../web/package.json'));
const { chromium } = require('playwright');

const [base, outFile, ...runArgs] = process.argv.slice(2);
const runs = runArgs.map((a) => a.split('='));
const REPEAT = Number(process.env.PERF_REPEAT ?? 3);
const EMAIL = process.env.PERF_EMAIL ?? 'analyst@e2e.test';
const PASSWORD = process.env.PERF_PASSWORD ?? 'e2e-password-123';

const TABS = ['obligations', 'comparisons', 'changes', 'gaps', 'audit'];
function pagesFor(id) {
  return [
    { name: 'Command Center', url: `/?run=${id}` },
    { name: 'Live analysis (replay)', url: `/runs/${id}/live` },
    ...TABS.map((t) => ({ name: `Review: ${t}`, url: `/runs/${id}?tab=${t}` })),
    { name: 'Page inspector p1', url: `/runs/${id}/pages/1`, image: true },
    { name: 'Page inspector p3', url: `/runs/${id}/pages/3`, image: true },
  ];
}

const INIT = () => {
  // Count React commits without changing app code: React calls this hook if it exists.
  let commits = 0;
  window.__REACT_DEVTOOLS_GLOBAL_HOOK__ = {
    supportsFiber: true,
    isDisabled: false,
    renderers: new Map(),
    inject(r) { const id = this.renderers.size + 1; this.renderers.set(id, r); return id; },
    onCommitFiberRoot() { commits++; },
    onCommitFiberUnmount() {},
    onPostCommitFiberRoot() {},
    checkDCE() {},
  };
  const st = { firstContent: null, skelGone: null, imgDone: null };
  window.__perf = st;
  window.__commits = () => commits;
  const tick = () => {
    const main = document.querySelector('main');
    const now = performance.now();
    if (main) {
      const loading = main.querySelector('[role="status"][aria-label="Loading"]');
      const txt = (main.innerText || '').trim().length;
      if (st.firstContent == null && !loading && txt >= 40) st.firstContent = now;
      const skel = main.querySelectorAll('.animate-pulse').length;
      if (st.firstContent != null) {
        if (skel === 0 && st.skelGone == null) st.skelGone = now;
        if (skel > 0) st.skelGone = null;
      }
      const img = main.querySelector('img[alt$=" of the circular"]');
      if (img && img.complete && img.naturalWidth > 0 && st.imgDone == null) st.imgDone = now;
    }
    requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
};

function isStream(url) {
  return /\/events(\?|$)/.test(url) && !url.includes('/events/log');
}

async function measure(page, base, spec) {
  const reqs = [];
  const started = new Map();
  const onReq = (r) => started.set(r, Date.now());
  const onDone = async (r) => {
    const resp = await r.response().catch(() => null);
    const t = r.timing();
    let bytes = null;
    try { const s = await r.sizes(); bytes = s.responseBodySize; } catch { /* aborted */ }
    reqs.push({ url: r.url().replace(base, ''), type: r.resourceType(), status: resp?.status() ?? null,
      start: t.startTime, ms: t.responseEnd >= 0 ? t.responseEnd : null, bytes });
  };
  page.on('request', onReq);
  page.on('requestfinished', onDone);
  page.on('requestfailed', onDone);

  const navStart = Date.now();
  await page.goto(base + spec.url, { waitUntil: 'commit' });
  // Settle: wait until no non-stream request has been in flight for 600 ms (max 20 s).
  let quietSince = Date.now();
  const deadline = Date.now() + 20000;
  for (;;) {
    await page.waitForTimeout(100);
    const pending = [...started.keys()].filter((r) => !isStream(r.url())).length - reqs.filter((x) => !isStream(x.url)).length;
    if (pending > 0) quietSince = Date.now();
    const st = await page.evaluate(() => window.__perf);
    const ready = st.firstContent != null && st.skelGone != null && (!spec.image || st.imgDone != null);
    if ((ready && Date.now() - quietSince > 600) || Date.now() > deadline) break;
  }
  const st = await page.evaluate(() => window.__perf);
  const commits = await page.evaluate(() => window.__commits());
  const nav = await page.evaluate(() => performance.timeOrigin);
  page.off('request', onReq); page.off('requestfinished', onDone); page.off('requestfailed', onDone);

  // request times relative to page clock: playwright timing.startTime is epoch ms
  const rel = reqs.map((r) => ({ ...r, startRel: r.start - nav, endRel: r.ms != null ? r.start - nav + r.ms : null }));
  const data = rel.filter((r) => r.url.startsWith('/api/') && !isStream(r.url));
  const lastDataEnd = Math.max(0, ...data.map((r) => r.endRel ?? 0));
  const lastAnyEnd = Math.max(0, ...rel.filter((r) => !isStream(r.url)).map((r) => r.endRel ?? 0));
  const fully = Math.max(st.skelGone ?? 0, lastAnyEnd, spec.image ? st.imgDone ?? 0 : 0);
  const counts = {};
  for (const r of rel) if (!isStream(r.url)) counts[r.url] = (counts[r.url] ?? 0) + 1;
  const dups = Object.entries(counts).filter(([, n]) => n > 1).map(([u, n]) => ({ url: u, n }));
  return {
    page: spec.name, url: spec.url, wallMs: Date.now() - navStart,
    firstContentMs: st.firstContent, fullyLoadedMs: fully, renderAfterDataMs: Math.max(0, fully - lastDataEnd),
    commits, requests: rel.length, apiRequests: data.length, duplicates: dups,
    biggest: rel.reduce((a, b) => ((b.bytes ?? 0) > (a?.bytes ?? -1) ? b : a), null),
    slowest: data.reduce((a, b) => ((b.ms ?? 0) > (a?.ms ?? -1) ? b : a), null),
    totalBytes: rel.reduce((s, r) => s + (r.bytes ?? 0), 0),
    reqs: rel,
  };
}

async function inspectorSwitch(page, base, id) {
  // In-app page switch 1 -> 2 (first visit of page 2) and 2 -> 1 (revisit), timed to image decode.
  await page.goto(`${base}/runs/${id}/pages/1`);
  for (let i = 0; i < 200 && !(await page.evaluate(() => window.__perf.imgDone != null)); i++) await page.waitForTimeout(100);
  await page.waitForTimeout(800);
  const out = [];
  for (const target of [2, 1]) {
    const t = await page.evaluate(async (n) => {
      const t0 = performance.now();
      const tab = [...document.querySelectorAll('[role="tab"]')].find((b) => { const l = b.getAttribute('aria-label') || ''; return l === `Page ${n}` || l.startsWith(`Page ${n}:`); });
      if (!tab) return null;
      tab.click();
      return await new Promise((res) => {
        const check = () => {
          const img = document.querySelector(`main img[alt="Page ${n} of the circular"]`);
          if (img && img.complete && img.naturalWidth > 0) res(performance.now() - t0);
          else requestAnimationFrame(check);
        };
        check();
        setTimeout(() => res(-1), 15000);
      });
    }, target);
    out.push({ to: target, ms: t });
    await page.waitForTimeout(500);
  }
  return out;
}

const median = (xs) => { const s = xs.filter((x) => x != null).sort((a, b) => a - b); return s.length ? s[Math.floor(s.length / 2)] : null; };

// PERF_COLD=1: every view gets a brand-new browser context (empty HTTP cache, no JS/asset reuse)
// = a first visit. Default: one context per server reused (repeat visits, cached assets).
// A/B: pass "<old_base>,<new_base>" as base_url; views alternate old/new so both see the same
// machine conditions. Output: byBase[<base>].runs[...] (and runs = first base, for tables.py).
const COLD = process.env.PERF_COLD === '1';
const bases = base.split(',');
const browser = await chromium.launch();
async function freshPage(b) {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  await ctx.addInitScript(INIT);
  const login = await ctx.request.post(`${b}/api/auth/login`, { data: { email: EMAIL, password: PASSWORD } });
  if (!login.ok()) throw new Error(`login ${login.status()}`);
  return ctx.newPage();
}
const shared = {};
for (const b of bases) shared[b] = COLD ? null : await freshPage(b);
const pageFor = async (b) => {
  if (!COLD) return shared[b];
  if (shared[b]) await shared[b].context().close();
  shared[b] = await freshPage(b);
  return shared[b];
};
const result = { base, bases, when: new Date().toISOString(), repeat: REPEAT, cold: COLD, byBase: {} };
for (const b of bases) result.byBase[b] = { runs: {} };
for (const [label, id] of runs) {
  const rows = Object.fromEntries(bases.map((b) => [b, []]));
  const only = process.env.PERF_PAGES ? new RegExp(process.env.PERF_PAGES, 'i') : null; // e.g. PERF_PAGES='Live|Review: audit'
  for (const spec of pagesFor(id).filter((p) => !only || only.test(p.name))) {
    if (!COLD) for (const b of bases) await measure(await pageFor(b), b, spec); // warm-up (not counted)
    const views = Object.fromEntries(bases.map((b) => [b, []]));
    for (let i = 0; i < REPEAT; i++) for (const b of bases) views[b].push(await measure(await pageFor(b), b, spec));
    for (const b of bases) {
      const vs = views[b];
      const m = (k) => median(vs.map((v) => v[k]));
      rows[b].push({ page: spec.name, url: spec.url, firstContentMs: m('firstContentMs'), fullyLoadedMs: m('fullyLoadedMs'),
        renderAfterDataMs: m('renderAfterDataMs'), commits: m('commits'), requests: m('requests'), apiRequests: m('apiRequests'),
        totalBytes: m('totalBytes'), duplicates: vs[0].duplicates, biggest: vs[0].biggest, slowest: vs[0].slowest,
        views: vs.map(({ reqs, ...v }) => v), reqsFirstView: vs[0].reqs });
      console.log(`${bases.length > 1 ? b.replace('http://127.0.0.1:', ':') + ' | ' : ''}${label} | ${spec.name} | first ${m('firstContentMs')?.toFixed(0)} ms | full ${m('fullyLoadedMs')?.toFixed(0)} ms | req ${m('requests')} | dup ${vs[0].duplicates.length} | commits ${m('commits')}`);
    }
  }
  const sws = Object.fromEntries(bases.map((b) => [b, []]));
  if (!only || only.test('inspector switch')) for (let i = 0; i < REPEAT; i++) for (const b of bases) sws[b].push(await inspectorSwitch(await pageFor(b), b, id));
  for (const b of bases) {
    const sw = sws[b].length ? [0, 1].map((k) => ({ to: sws[b][0][k]?.to, ms: median(sws[b].map((x) => x[k]?.ms)) })) : [];
    console.log(`${bases.length > 1 ? b.replace('http://127.0.0.1:', ':') + ' | ' : ''}${label} | inspector switch | ${JSON.stringify(sw)}`);
    result.byBase[b].runs[label] = { runId: id, pages: rows[b], inspectorSwitch: sw };
  }
}
result.runs = result.byBase[bases[0]].runs;
writeFileSync(outFile, JSON.stringify(result, null, 1));
await browser.close();
