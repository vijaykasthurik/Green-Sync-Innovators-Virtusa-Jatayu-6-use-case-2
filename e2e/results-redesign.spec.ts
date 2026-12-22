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

test('Bugs A & B: Live <-> Review <-> Page inspector navigation, reload, back/forward, and unknown run', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));

  await signIn(page);

  // Finished run on Live: should NOT open live SSE stream, uses history endpoint
  let sseRequested = false;
  page.on('request', (req) => {
    if (req.url().endsWith(`/api/runs/${SCANNED}/events`)) sseRequested = true;
  });

  await page.goto(`/runs/${SCANNED}/live`);
  await expect(page.getByRole('button', { name: 'Open results' })).toBeVisible({ timeout: 20_000 });
  expect(sseRequested).toBe(false);

  // Open results -> Review loads
  await page.getByRole('button', { name: 'Open results' }).click();
  await expect(page).toHaveURL(new RegExp(`/runs/${SCANNED}`));
  await expect(page.getByRole('tab', { name: /Obligations/ })).toBeVisible();

  // Reload on Review works
  await page.reload();
  await expect(page.getByRole('tab', { name: /Obligations/ })).toBeVisible();

  // Pipeline replay -> Live graph loads
  await page.getByRole('button', { name: 'Pipeline replay' }).click();
  await expect(page).toHaveURL(new RegExp(`/runs/${SCANNED}/live`));
  await expect(page.locator('[data-dag-node="a1"]')).toBeVisible({ timeout: 20_000 });

  // Browser back & forward
  await page.goBack();
  await expect(page).toHaveURL(new RegExp(`/runs/${SCANNED}`));
  await page.goForward();
  await expect(page).toHaveURL(new RegExp(`/runs/${SCANNED}/live`));

  // Unknown run shows "Run not found" empty state, never crashes
  await page.goto('/runs/does-not-exist-999');
  await expect(page.getByText('Run not found')).toBeVisible();
  await page.goto('/runs/does-not-exist-999/live');
  await expect(page.getByText('Run not found')).toBeVisible();

  expect(errors).toEqual([]);
});

for (const [label, vp, scale] of [
  ['1280x800', { width: 1280, height: 800 }, 1],
  ['1440x900', { width: 1440, height: 900 }, 1],
  ['1920x1080', { width: 1920, height: 1080 }, 1],
  ['125% scaling', { width: 1280, height: 800 }, 1.25],
] as const) {
  test(`All Review tabs and Page inspector have no horizontal overflow at ${label}`, async ({ browser }) => {
    const ctx = await browser.newContext({ viewport: vp, deviceScaleFactor: scale });
    const page = await ctx.newPage();
    await signIn(page);

    for (const tab of ['obligations', 'comparisons', 'changes', 'gaps', 'audit'] as const) {
      await page.goto(`/runs/${SCANNED}?tab=${tab}`);
      await expect(page.getByRole('button', { name: 'Pipeline replay' })).toBeVisible({ timeout: 15_000 });
      await page.waitForTimeout(250);
      const check = await page.evaluate(() => {
        const nav = document.querySelector('header')?.getBoundingClientRect();
        const h1 = document.querySelector('main h1')?.getBoundingClientRect();
        const headerCard = document.querySelector('main h1')?.closest('.rounded-\\[12px\\], .rounded-\\[16px\\]')?.getBoundingClientRect();
        const overflowX = document.documentElement.scrollWidth > window.innerWidth + 1;
        const innerVScrolls: string[] = [];
        for (const el of Array.from(document.querySelectorAll('*')) as HTMLElement[]) {
          if (el === document.documentElement || el === document.body) continue;
          if (el.closest('[role="dialog"], aside, [cmdk-list]')) continue;
          const st = getComputedStyle(el);
          if ((st.overflowY === 'auto' || st.overflowY === 'scroll') && el.scrollHeight > el.clientHeight + 2) {
            innerVScrolls.push(el.className.slice(0, 60));
          }
        }
        return {
          overflowX,
          innerVScrolls,
          headerTopOk: Boolean(nav && (headerCard ? headerCard.top : h1?.top ?? 0) >= nav.bottom + 16),
        };
      });
      expect(check.overflowX, `overflowX on tab=${tab} at ${label}`).toBe(false);
      expect(check.innerVScrolls, `innerVScrolls on tab=${tab} at ${label}`).toEqual([]);
      expect(check.headerTopOk, `headerTopOk on tab=${tab} at ${label}`).toBe(true);

      // Scroll to bottom and verify sticky navbar + tabs bar stay visible
      await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
      await page.waitForTimeout(150);
      const stickyCheck = await page.evaluate(() => {
        const nav = document.querySelector('header')?.getBoundingClientRect();
        const tablist = document.querySelector('[role="tablist"][aria-label="Run views"]')?.getBoundingClientRect();
        return {
          navVisible: Boolean(nav && nav.top >= -1 && nav.bottom <= 74),
          tabsVisible: Boolean(nav && tablist && tablist.top >= nav.bottom && tablist.bottom <= window.innerHeight),
        };
      });
      expect(stickyCheck.navVisible, `navVisible after scroll on tab=${tab} at ${label}`).toBe(true);
      expect(stickyCheck.tabsVisible, `tabsVisible after scroll on tab=${tab} at ${label}`).toBe(true);
    }

    await page.goto(`/runs/${SCANNED}/pages/1`);
    await expect(page.getByText('Page 1 of')).toBeVisible({ timeout: 15_000 });
    await page.waitForTimeout(250);
    const inspCheck = await page.evaluate(() => {
      const nav = document.querySelector('header')?.getBoundingClientRect();
      const headerCard = document.querySelector('main h1')?.closest('.rounded-\\[12px\\], .rounded-\\[16px\\]')?.getBoundingClientRect();
      const overflowX = document.documentElement.scrollWidth > window.innerWidth + 1;
      const innerVScrolls: string[] = [];
      for (const el of Array.from(document.querySelectorAll('*')) as HTMLElement[]) {
        if (el === document.documentElement || el === document.body) continue;
        if (el.closest('[role="dialog"], aside, [cmdk-list]')) continue;
        const st = getComputedStyle(el);
        if ((st.overflowY === 'auto' || st.overflowY === 'scroll') && el.scrollHeight > el.clientHeight + 2) {
          innerVScrolls.push(el.className.slice(0, 60));
        }
      }
      return {
        overflowX,
        innerVScrolls,
        headerTopOk: Boolean(nav && headerCard && headerCard.top >= nav.bottom + 16),
      };
    });
    expect(inspCheck.overflowX, `overflowX on Page inspector at ${label}`).toBe(false);
    expect(inspCheck.innerVScrolls, `innerVScrolls on Page inspector at ${label}`).toEqual([]);
    expect(inspCheck.headerTopOk, `headerTopOk on Page inspector at ${label}`).toBe(true);

    await ctx.close();
  });
}

test('Review & Page inspector replace raw UPLOAD- ids in visible prose', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await signIn(page);

  for (const tab of ['obligations', 'comparisons', 'changes', 'gaps'] as const) {
    await page.goto(`/runs/${SCANNED}?tab=${tab}`);
    await expect(page.getByRole('button', { name: 'Pipeline replay' })).toBeVisible({ timeout: 15_000 });
    await page.waitForTimeout(250);
    const text = await page.locator('main').innerText();
    expect(text, `raw UPLOAD- id found on tab=${tab}`).not.toMatch(/UPLOAD-[0-9a-fA-Z_-]+::/);
  }
});
