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

async function assertNoOverlapDuringReplay(page: Page) {
  await page.goto(`/runs/${SCANNED}/live`);
  await expect(page.getByRole('button', { name: 'Replay 4×' })).toBeVisible({ timeout: 20_000 });
  await page.getByRole('button', { name: 'Replay 4×' }).click();

  let samples = 0;
  let ocrChecked = false;
  for (let i = 0; i < 20; i++) {
    const res = await page.evaluate(() => {
      const ticker = document.querySelector('[data-workbench-ticker]');
      const body = document.querySelector('[data-workbench-body]');
      if (!ticker || !body) return null;

      const tr = ticker.getBoundingClientRect();
      const br = body.getBoundingClientRect();

      const intersects = (a: DOMRect, b: DOMRect) =>
        a.left < b.right - 0.5 && a.right > b.left + 0.5 && a.top < b.bottom - 0.5 && a.bottom > b.top + 0.5;

      const tickerOverlapsBody = intersects(tr, br);

      const pagesPanel = document.querySelector('[data-pages-panel]');
      const tickerOverlapsPages = pagesPanel ? intersects(tr, pagesPanel.getBoundingClientRect()) : false;

      // Check direct/non-scrolled children of body stay within body bounds
      const outsideChildren: string[] = [];
      for (const el of Array.from(body.children) as HTMLElement[]) {
        const cr = el.getBoundingClientRect();
        if (cr.top < br.top - 1 || cr.bottom > br.bottom + 1 || cr.left < br.left - 1 || cr.right > br.right + 1) {
          outsideChildren.push(`${el.tagName}:${cr.top},${cr.bottom} vs ${br.top},${br.bottom}`);
        }
      }

      const lineNodes = Array.from(ticker.querySelectorAll('[data-ticker-line]')) as HTMLElement[];
      const lineCount = lineNodes.filter((el) => parseFloat(getComputedStyle(el).opacity || '1') > 0.05).length;

      let ocrOutside = false;
      let ocrDebug = '';
      const preview = document.querySelector('[data-ocr-preview]');
      const scan = document.querySelector('[data-ocr-scan]');
      if (preview && scan) {
        const pr = preview.getBoundingClientRect();
        const sr = scan.getBoundingClientRect();
        const ov = getComputedStyle(preview).overflow;
        if (ov !== 'hidden' || sr.top < pr.top - 1 || sr.bottom > pr.bottom + 1) {
          ocrOutside = true;
          ocrDebug = `ov=${ov} pr=(${pr.top.toFixed(1)}..${pr.bottom.toFixed(1)}, h=${pr.height.toFixed(1)}) sr=(${sr.top.toFixed(1)}..${sr.bottom.toFixed(1)})`;
        }
      }

      return {
        tickerOverlapsBody,
        tickerOverlapsPages,
        outsideChildren,
        lineCount,
        hasOcr: Boolean(preview && scan),
        ocrOutside,
        ocrDebug,
      };
    });

    if (res) {
      samples++;
      expect(res.tickerOverlapsBody).toBe(false);
      expect(res.tickerOverlapsPages).toBe(false);
      expect(res.outsideChildren).toEqual([]);
      expect(res.lineCount).toBeLessThanOrEqual(2); // at most 1 entering + 1 exiting during 160ms transition
      expect(res.lineCount).toBeGreaterThanOrEqual(1);
      if (res.hasOcr) {
        ocrChecked = true;
        expect(res.ocrOutside, res.ocrDebug).toBe(false);
      }
    }
    await page.waitForTimeout(200);
  }

  expect(samples).toBeGreaterThan(0);
  expect(ocrChecked).toBe(true);
}

for (const [w, h] of [[1280, 720], [1440, 900], [1920, 1080]] as const) {
  test(`Workbench ticker has no overlap and single line at ${w}x${h}`, async ({ page }) => {
    await page.setViewportSize({ width: w, height: h });
    await signIn(page);
    await assertNoOverlapDuringReplay(page);
  });
}

for (const scale of [1.25, 1.5] as const) {
  test(`Workbench ticker has no overlap at ${Math.round(scale * 100)}% display scaling`, async ({ browser }) => {
    const ctx = await browser.newContext({
      viewport: { width: 1280, height: 800 },
      deviceScaleFactor: scale,
    });
    const page = await ctx.newPage();
    await signIn(page);
    await assertNoOverlapDuringReplay(page);
    await ctx.close();
  });
}
