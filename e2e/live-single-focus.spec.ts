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

test('Live analysis: single Workbench, click-to-focus, Follow live, logs button, and C3 dot colours', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await signIn(page);
  await page.goto(`/runs/${SCANNED}/live`);
  await expect(page.getByRole('button', { name: 'Replay 4×' })).toBeVisible({ timeout: 20_000 });

  await page.getByRole('button', { name: 'Replay 4×' }).click();
  await expect(page.locator('[data-workbench="true"]')).toHaveCount(1);

  // Wait until at least ingest is done and a1 or a2 is running
  await expect(page.getByRole('button', { name: /ingest Document intelligence: done/ })).toBeVisible({ timeout: 10_000 });

  // Pending node is disabled
  const pendingNode = page.getByRole('button', { name: /intents Change intents: pending/ });
  if (await pendingNode.count()) {
    await expect(pendingNode).toBeDisabled();
  }

  // Click finished ingest node -> shows ingest COMPLETED, logs drawer is NOT open, URL has ?step=ingest
  await page.getByRole('button', { name: /ingest Document intelligence: done/ }).click();
  await expect(page).toHaveURL(/\?step=ingest/);
  await expect(page.locator('[data-workbench-strip="true"]')).toContainText('ingest');
  await expect(page.locator('[data-workbench-strip="true"]')).toContainText('COMPLETED');
  await expect(page.getByRole('log', { name: 'Event console' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: /Follow live/ })).toBeVisible();

  // Wait briefly; pinned step must not jump away
  await page.waitForTimeout(800);
  await expect(page.locator('[data-workbench-strip="true"]')).toContainText('ingest');

  // Click View logs -> opens logs drawer
  await page.getByRole('button', { name: 'View logs' }).click();
  await expect(page.getByRole('log', { name: 'Event console' })).toBeVisible();
  await page.keyboard.press('Escape');

  // Click Follow live -> removes ?step and returns to live follow mode
  await page.getByRole('button', { name: /Follow live/ }).click();
  await expect(page).not.toHaveURL(/\?step=/);

  // Jump to C3 once completed (or wait for C3) via ?step=C3 or clicking C3 when done
  const c3Btn = page.getByRole('button', { name: /C3 Comparator/ }).first();
  await expect(c3Btn).toBeVisible({ timeout: 15_000 });
  await expect(c3Btn).toBeEnabled({ timeout: 15_000 });
  await c3Btn.click();
  await expect(page.locator('[data-c3-counts="true"]')).toBeVisible();

  const colors = await page.evaluate(() => {
    const agreed = document.querySelector('[data-c3-dot="agreed"]');
    const disputed = document.querySelector('[data-c3-dot="disputed"]');
    const quarantined = document.querySelector('[data-c3-dot="quarantined"]');
    return {
      agreed: agreed ? getComputedStyle(agreed).backgroundColor : null,
      disputed: disputed ? getComputedStyle(disputed).backgroundColor : null,
      quarantined: quarantined ? getComputedStyle(quarantined).backgroundColor : null,
    };
  });
  expect(colors.agreed).toBe('rgb(5, 150, 105)');
  expect(colors.disputed).toBe('rgb(217, 119, 6)');
  expect(colors.quarantined).toBe('rgb(225, 29, 72)');
});

for (const [label, vp, scale] of [
  ['1280x800', { width: 1280, height: 800 }, 1],
  ['1440x900', { width: 1440, height: 900 }, 1],
  ['1920x1080', { width: 1920, height: 1080 }, 1],
  ['125% scaling', { width: 1280, height: 800 }, 1.25],
] as const) {
  test(`Live single Workbench has no clipped text or inner scrollbars at ${label}`, async ({ browser }) => {
    const ctx = await browser.newContext({ viewport: vp, deviceScaleFactor: scale });
    const page = await ctx.newPage();
    await signIn(page);
    await page.goto(`/runs/${SCANNED}/live`);
    await expect(page.getByRole('button', { name: 'Replay 4×' })).toBeVisible({ timeout: 20_000 });
    await page.getByRole('button', { name: 'Replay 4×' }).click();
    await expect(page.locator('[data-workbench="true"]')).toHaveCount(1);
    await page.waitForTimeout(900);

    const check = await page.evaluate(() => {
      const wb = document.querySelector('[data-workbench="true"]') as HTMLElement | null;
      const body = document.querySelector('[data-workbench-body="true"]') as HTMLElement | null;
      const strip = document.querySelector('[data-workbench-strip="true"]') as HTMLElement | null;
      const ticker = document.querySelector('[data-workbench-ticker="true"]') as HTMLElement | null;
      if (!wb || !body || !strip || !ticker) return null;

      const innerVScrolls: string[] = [];
      for (const el of Array.from(body.querySelectorAll('*')) as HTMLElement[]) {
        const st = getComputedStyle(el);
        if ((st.overflowY === 'auto' || st.overflowY === 'scroll') && el.scrollHeight > el.clientHeight + 2) {
          innerVScrolls.push(el.className.slice(0, 50));
        }
      }
      return {
        wbCount: document.querySelectorAll('[data-workbench="true"]').length,
        innerVScrolls,
        stripClipped: strip.scrollWidth > strip.clientWidth + 1,
        tickerClipped: ticker.scrollWidth > ticker.clientWidth + 1,
      };
    });

    expect(check).not.toBeNull();
    if (check) {
      expect(check.wbCount).toBe(1);
      expect(check.innerVScrolls).toEqual([]);
      expect(check.stripClipped).toBe(false);
      expect(check.tickerClipped).toBe(false);
    }
    await ctx.close();
  });
}

test('Completion flow: ends on graph (even after mid-run click), ?step=changes opens drawer, Graph|Steps toggle, and real durations', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await signIn(page);

  // (c) Open /live?step=changes on a finished run -> graph directly with Change intents drawer open
  await page.goto(`/runs/${SCANNED}/live?step=changes`);
  await expect(page.locator('[data-dag-node="a1"]')).toBeVisible({ timeout: 20_000 });
  await expect(page.getByRole('button', { name: 'Close node detail' })).toBeVisible();
  await page.getByRole('button', { name: 'Close node detail' }).click();

  // (d) Graph | Steps toggle works & (e) completed steps show real duration (not 00:00 for multi-second steps)
  await page.getByRole('button', { name: 'Steps', exact: true }).click();
  await expect(page.locator('[data-workbench="true"]')).toHaveCount(1);
  await page.getByRole('button', { name: /ingest Document intelligence: done/ }).click();
  const ingestStrip = await page.locator('[data-workbench-strip="true"]').innerText();
  expect(ingestStrip).toContain('COMPLETED');
  expect(ingestStrip).toMatch(/\d{2}:\d{2}/);
  expect(ingestStrip).not.toContain('00:00');
  await page.getByRole('button', { name: 'Graph', exact: true }).click();
  await expect(page.locator('[data-dag-node="a1"]')).toBeVisible();

  // (a) Replay with no click -> ends on graph
  await page.getByRole('button', { name: 'Replay 4×' }).click();
  await expect(page.locator('[data-dag-node="a1"]')).toBeVisible({ timeout: 35_000 });

  // (b) Replay, click a step mid-run -> still ends on graph and strips ?step=
  await page.getByRole('button', { name: 'Replay 4×' }).click();
  await page.getByRole('button', { name: /ingest Document intelligence: done/ }).waitFor({ timeout: 15_000 });
  await page.getByRole('button', { name: /ingest Document intelligence: done/ }).click();
  await expect(page).toHaveURL(/\?step=ingest/);
  await expect(page.locator('[data-dag-node="a1"]')).toBeVisible({ timeout: 35_000 });
  await expect(page).not.toHaveURL(/\?step=/);
});
