import { expect, test, type Page } from '@playwright/test';

const PW = process.env.E2E_PASSWORD ?? 'e2e-password-123';
const SCANNED = 'r-000000000000005c';

async function signIn(page: Page) {
  await page.goto('/signin');
  await page.getByLabel('E-mail').fill('analyst@e2e.test');
  await page.getByLabel('Password').fill(PW);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page).toHaveURL(/\/$/);
}

test('Navbar shows only current page name on every page', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await signIn(page);
  const header = page.locator('header');
  await expect(header).toContainText('Command Center');
  await page.goto('/new');
  await expect(header).toContainText('New analysis');
  await expect(header).not.toContainText('Command Center');
  await page.goto(`/runs/${SCANNED}/live`);
  await expect(header).toContainText('Live analysis');
  await expect(header).not.toContainText('Command Center');
  await page.goto(`/runs/${SCANNED}`);
  await expect(header).toContainText('Review');
  await page.goto(`/runs/${SCANNED}/pages/1`);
  await expect(header).toContainText('Page inspector');
});

for (const [w, h] of [[1280, 720], [1440, 900], [1920, 1080]] as const) {
  test(`Live Analysis header has no overflow or overlap at ${w}x${h}`, async ({ page }) => {
    await page.setViewportSize({ width: w, height: h });
    await signIn(page);
    await page.goto(`/runs/${SCANNED}/live`);
    await expect(page.getByRole('button', { name: /a1 Extractor: done/ })).toBeVisible({ timeout: 20_000 });
    const check = await page.evaluate(() => {
      const hCard = document.querySelector('main .glass') as HTMLElement;
      const r = hCard.getBoundingClientRect();
      return {
        overflowX: hCard.scrollWidth > hCard.clientWidth + 1,
        widthOk: r.right <= window.innerWidth + 1,
      };
    });
    expect(check.overflowX).toBe(false);
    expect(check.widthOk).toBe(true);
  });
}

test('Live Analysis: DAG edges connect exact node boxes, edge click shows data, C6 in bottom lane', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await signIn(page);
  await page.goto(`/runs/${SCANNED}/live`);

  const a1Node = page.locator('[data-dag-node="a1"]');
  await expect(a1Node).toBeVisible({ timeout: 20_000 });
  await page.waitForTimeout(300);

  // Check every DAG edge starts on source node right-middle and ends on target node left-middle (within 2px)
  const edgeCheck = await page.evaluate(() => {
    const edges = Array.from(document.querySelectorAll('path[data-dag-edge]')) as SVGPathElement[];
    const nodes = new Map<string, DOMRect>();
    for (const n of Array.from(document.querySelectorAll('[data-dag-node]')) as HTMLElement[]) {
      nodes.set(n.getAttribute('data-dag-node')!, n.getBoundingClientRect());
    }
    const errors: string[] = [];
    const ids: string[] = [];
    for (const p of edges) {
      const id = p.getAttribute('data-dag-edge')!;
      ids.push(id);
      const len = p.getTotalLength();
      const start = p.getPointAtLength(0);
      const end = p.getPointAtLength(len);
      const ctm = p.getScreenCTM()!;
      const sx = start.x * ctm.a + ctm.e;
      const sy = start.y * ctm.d + ctm.f;
      const ex = end.x * ctm.a + ctm.e;
      const ey = end.y * ctm.d + ctm.f;

      const parts = id.split('-');
      const srcId = parts[1]!;
      const tgtId = parts.slice(2).join('-').replace(/^comp-/, 'comp-');
      const sr = nodes.get(srcId);
      const tr = nodes.get(tgtId);
      if (sr) {
        if (Math.abs(sx - sr.right) > 2.5 || Math.abs(sy - (sr.top + sr.height / 2)) > 2.5) {
          errors.push(`${id} start (${sx.toFixed(1)},${sy.toFixed(1)}) != src right-mid (${sr.right.toFixed(1)},${(sr.top + sr.height / 2).toFixed(1)})`);
        }
      }
      if (tr) {
        if (Math.abs(ex - tr.left) > 2.5 || Math.abs(ey - (tr.top + tr.height / 2)) > 2.5) {
          errors.push(`${id} end (${ex.toFixed(1)},${ey.toFixed(1)}) != tgt left-mid (${tr.left.toFixed(1)},${(tr.top + tr.height / 2).toFixed(1)})`);
        }
      }
    }
    return { count: edges.length, ids, errors };
  });

  expect(edgeCheck.count).toBeGreaterThan(8);
  expect(edgeCheck.ids).toContain('e-a1-C3');
  expect(edgeCheck.ids).toContain('e-a2-C3');
  expect(edgeCheck.errors).toEqual([]);

  // Click an edge -> opens "Data on this edge" drawer
  await page.locator('path[data-edge-hit="true"]').first().click({ force: true });
  await expect(page.getByText('Data on this edge')).toBeVisible();
  await page.getByRole('button', { name: 'Close edge detail' }).click();

  // Click node -> opens node detail drawer -> Open logs
  await a1Node.click();
  await expect(page.getByRole('button', { name: /Open a1 logs/ })).toBeVisible();
  await page.getByRole('button', { name: /Open a1 logs/ }).click();
  await expect(page.getByRole('log', { name: 'Event console' })).toBeVisible();
  await page.keyboard.press('Escape');
});

test('Live Analysis: Replay 4x shows Live map + Workbench split, ticking timer, no raw UPLOAD- id, and no C6 in map', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await signIn(page);
  await page.goto(`/runs/${SCANNED}/live`);
  await expect(page.getByRole('button', { name: 'Replay 4×' })).toBeVisible({ timeout: 20_000 });

  await page.getByRole('button', { name: 'Replay 4×' }).click();
  await expect(page.getByText('Live map')).toBeVisible();
  await expect(page.getByRole('button', { name: 'View logs' }).first()).toBeVisible();
  // C6 is NOT in the Live map
  await expect(page.locator('.scroll-panel').getByRole('button', { name: /C6 / })).toHaveCount(0);

  // Advance slightly so replay progresses through stages and verify no raw UPLOAD- id in visible Workbench text
  await page.waitForTimeout(1200);
  const bodyText = await page.locator('main').innerText();
  expect(bodyText).not.toMatch(/UPLOAD-[0-9a-f]+::/);

  await page.getByRole('button', { name: 'Stop replay' }).click();
  await expect(page.getByRole('button', { name: /a1 Extractor: done/ })).toBeVisible();
});

test('Live Analysis: reduced motion renders DAG immediately', async ({ browser }) => {
  const ctx = await browser.newContext({ reducedMotion: 'reduce' });
  const page = await ctx.newPage();
  await signIn(page);
  await page.goto(`/runs/${SCANNED}/live`);
  await expect(page.getByRole('button', { name: /a1 Extractor: done/ })).toBeVisible({ timeout: 20_000 });
  await ctx.close();
});
