// Profiling (work order §9.5): Live Pipeline >= 55 fps while 200 clauses stream in.
// The stream is appended to a run's events.jsonl in the throwaway E2E data dir while the page is
// open, so it travels the real path (file -> SSE -> reducer -> graph/console/particles). Wording is
// taken from the real recorded run and varied by index. Runs only with E2E_PERF=1.
import { expect, test } from '@playwright/test';
import { appendFileSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';

const PW = process.env.E2E_PASSWORD ?? 'e2e-password-123';
const recorded = JSON.parse(readFileSync(resolve(__dirname, '..', 'web', 'tests', 'fixtures', 'digital-events.json'), 'utf8')) as Record<string, unknown>[];
const results: Record<string, unknown> = {};

test.skip(!process.env.E2E_PERF, 'profiling runs on its own: E2E_PERF=1');
// PERF_HEADED=1: a real (GPU-composited) browser window, placed off-screen; default is headless software rendering.
if (process.env.PERF_HEADED) test.use({ headless: false, launchOptions: { args: ['--window-position=-2400,0'] } });
test.afterAll(() => {
  const f = resolve(__dirname, '..', 'docs', 'ui-studio-evidence', 'perf-live-200-clauses.json');
  let prev: Record<string, unknown> = {};
  try {
    prev = JSON.parse(readFileSync(f, 'utf8')) as Record<string, unknown>;
  } catch {
    prev = {};
  }
  writeFileSync(f, JSON.stringify({ ...prev, ...results }, null, 2));
});

for (const webgl of [true, false]) {
  test(`live pipeline keeps >=55 fps with 200 clauses streaming (webgl=${webgl})`, async ({ page, browserName }) => {
    test.skip(browserName !== 'chromium', 'frame timing measured in Chromium');
    test.setTimeout(180_000);
    const RUN = webgl ? 'r-00000000000000f1' : 'r-00000000000000f0';
    const dir = resolve(__dirname, '..', 'storage', 'e2e-api', 'runs', RUN);
    rmSync(dir, { recursive: true, force: true });
    mkdirSync(resolve(dir, 'backend'), { recursive: true });
    const now = new Date().toISOString();
    writeFileSync(resolve(dir, 'job.json'), JSON.stringify({
      run_id: RUN, display_name: 'profiling-200-clauses.pdf', sha256: 'p'.repeat(64), size_bytes: 1, pages: 2, page_counts: {},
      created_by: 'perf', created_by_name: 'Profiler', created_at: now, queued_at: now, started_at: now, status: 'running',
      pid: process.pid, events_seq: 0, audit_cursor: 0, trace_id: null, error: null,
      reference: { policy_included: false, policy_reason: 'profiling', rules_included: true },
    }));
    writeFileSync(resolve(dir, 'events.jsonl'), '');
    let seq = 0;
    const write = (e: Record<string, unknown>) => {
      seq += 1;
      appendFileSync(resolve(dir, 'events.jsonl'), JSON.stringify({ ...e, seq, ts: new Date().toISOString() }) + '\n');
    };
    for (const e of recorded.filter((x) => ['run', 'read'].includes(String(x.stage)) && x.kind !== 'run_done')) write(e);
    write(recorded.find((x) => x.kind === 'find_started') as Record<string, unknown>);
    write(recorded.find((x) => x.kind === 'first_reader_done') as Record<string, unknown>);

    await page.goto('/signin');
    await page.getByLabel('E-mail').fill('analyst@e2e.test');
    await page.getByLabel('Password').fill(PW);
    await page.getByRole('button', { name: 'Sign in' }).click();
    await expect(page).toHaveURL(/\/$/);
    await page.goto(`/runs/${RUN}/live${webgl ? '' : '?webgl=0'}`);
    await expect(page.getByRole('button', { name: /track_a Document intelligence: done/ })).toBeVisible();
    await page.mouse.move(400, 300);
    await page.waitForTimeout(1500);

    await page.evaluate(() => {
      const w = window as unknown as { __f: number[] };
      w.__f = [];
      let last = performance.now();
      const tick = (t: number) => {
        w.__f.push(t - last);
        last = t;
        requestAnimationFrame(tick);
      };
      requestAnimationFrame(tick);
    });
    const quote = recorded.find((x) => x.kind === 'quote_checked') as Record<string, unknown>;
    const detail = quote.detail as Record<string, unknown>;
    for (let i = 1; i <= 200; i++) {
      write({ ...quote, clause: `Clause ${Math.ceil(i / 4)}(${'abcd'[i % 4]})`, detail: { ...detail, reader: i % 2 ? 'first' : 'second', quote: `${String(detail.quote)} [${i}]`, clause_id: `PERF::${i}` } });
      await page.waitForTimeout(40);
    }
    await expect(page.getByText(`${seq} events`)).toBeVisible({ timeout: 20_000 });
    await page.waitForTimeout(800);
    const frames = await page.evaluate(() => (window as unknown as { __f: number[] }).__f.slice(5));
    const avg = frames.reduce((a, b) => a + b, 0) / frames.length;
    const sorted = [...frames].sort((a, b) => a - b);
    const r = { frames: frames.length, fps: +(1000 / avg).toFixed(1), p95_ms: +(sorted[Math.floor(sorted.length * 0.95)] ?? 0).toFixed(1), long_frames_over_50ms: frames.filter((f) => f > 50).length };
    const mode = process.env.PERF_HEADED ? 'headed_gpu' : 'headless_software';
    results[`${mode}_webgl_${webgl}`] = { ...r, mode, renderer: webgl ? 'WebGL' : 'static mesh fallback' };
    console.log('PERF', webgl, JSON.stringify(r));
    rmSync(dir, { recursive: true, force: true });
    expect(r.fps).toBeGreaterThanOrEqual(55);
  });
}
