// Profiling (work order §8.7): the live run screen must stay smooth while 200 requirements stream in.
// The stream is appended to a run's events.jsonl in the isolated E2E data dir while the page is
// open, so it travels the real path (file -> SSE -> reducer -> render). Rows reuse the wording of
// the real recorded run, varied by index; this run exists only in the throwaway E2E data dir.
import { expect, test } from '@playwright/test';
import { appendFileSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';

const PW = process.env.E2E_PASSWORD ?? 'e2e-password-123';
const RUN = 'r-00000000000000ff';
const dir = resolve(__dirname, '..', 'storage', 'e2e-api', 'runs', RUN);
const recorded = JSON.parse(readFileSync(resolve(__dirname, '..', 'web', 'tests', 'fixtures', 'digital-events.json'), 'utf8')) as Record<string, unknown>[];

test.skip(!process.env.E2E_PERF, 'profiling runs on its own: make perf (E2E_PERF=1)');
test.afterAll(() => rmSync(dir, { recursive: true, force: true }));

test('live screen keeps ~60 fps while 200 requirements stream in', async ({ page, browserName }) => {
  test.skip(browserName !== 'chromium', 'frame timing measured in Chromium');
  test.setTimeout(120_000);
  mkdirSync(resolve(dir, 'backend'), { recursive: true });
  const now = new Date().toISOString();
  writeFileSync(resolve(dir, 'job.json'), JSON.stringify({
    run_id: RUN, display_name: 'profiling-stream.pdf', sha256: 'p'.repeat(64), size_bytes: 1, pages: 2,
    page_counts: {}, created_by: 'perf', created_by_name: 'Profiler', created_at: now, queued_at: now,
    started_at: now, status: 'running', pid: process.pid, events_seq: 0, audit_cursor: 0, trace_id: null, error: null,
    reference: { policy_included: false, policy_reason: 'profiling', rules_included: true },
  }));
  writeFileSync(resolve(dir, 'events.jsonl'), '');
  // Head of the real stream: lifecycle + reading + first reader started.
  const head = recorded.filter((e) => ['run', 'read'].includes(String(e.stage)) && e.kind !== 'run_done');
  const findStart = recorded.find((e) => e.kind === 'find_started');
  const quote = recorded.find((e) => e.kind === 'quote_checked') as Record<string, unknown>;
  let seq = 0;
  const write = (e: Record<string, unknown>) => {
    seq += 1;
    appendFileSync(resolve(dir, 'events.jsonl'), JSON.stringify({ ...e, seq, ts: new Date().toISOString() }) + '\n');
  };
  for (const e of head) write(e);
  if (findStart) write(findStart);

  await page.goto('/signin');
  await page.getByLabel('E-mail').fill('analyst@e2e.test');
  await page.getByLabel('Password').fill(PW);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page).toHaveURL(/\/$/);
  await page.goto(`/runs/${RUN}/live`);
  await expect(page.getByLabel('Read: done')).toBeVisible();
  await page.getByRole('tab', { name: '2' }).click();

  await page.evaluate(() => {
    const w = window as unknown as { __frames: number[] };
    w.__frames = [];
    let last = performance.now();
    const tick = (t: number) => {
      w.__frames.push(t - last);
      last = t;
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  });

  const detail = quote.detail as Record<string, unknown>;
  for (let i = 1; i <= 200; i++) {
    write({
      ...quote,
      clause: `Clause ${Math.ceil(i / 4)}(${'abcd'[i % 4]})`,
      detail: { ...detail, reader: 'first', quote: `${String(detail.quote)} [${i}]`, clause_id: `PERF::${i}` },
    });
    await page.waitForTimeout(40); // ~25 new rows per second
  }
  await expect(page.getByText('200 quotes found so far.', { exact: false })).toBeVisible({ timeout: 20_000 });
  await page.waitForTimeout(500);

  const frames = await page.evaluate(() => (window as unknown as { __frames: number[] }).__frames.slice(5));
  const avg = frames.reduce((a, b) => a + b, 0) / frames.length;
  const sorted = [...frames].sort((a, b) => a - b);
  const p95 = sorted[Math.floor(sorted.length * 0.95)] ?? 0;
  const long = frames.filter((f) => f > 50).length;
  const report = { frames: frames.length, avg_ms: +avg.toFixed(2), fps: +(1000 / avg).toFixed(1), p95_ms: +p95.toFixed(1), long_frames_over_50ms: long };
  console.log('PERF', JSON.stringify(report));
  writeFileSync(resolve(__dirname, '..', 'docs', 'ui-prod-evidence', 'perf-200-requirements.json'), JSON.stringify(report, null, 2));
  expect(report.fps).toBeGreaterThan(55);
  expect(report.p95_ms).toBeLessThan(25);
});
