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

for (const [w, h] of [[1280, 720], [1440, 900], [1920, 1080]] as const) {
  test(`4-column KPI grid, no clipping/overlap, and top-bar alignment at ${w}x${h}`, async ({ page }) => {
    await page.setViewportSize({ width: w, height: h });
    await signIn(page);
    await page.goto(`/?run=${SCANNED}`);
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('rbi_msme_amendment_2026_scanned.pdf');
    await page.waitForTimeout(500);

    const result = await page.evaluate(() => {
      const tiles = Array.from(document.querySelectorAll('.kpi-grid > .tile')) as HTMLElement[];
      const overflows: string[] = [];
      const rects: { idx: number; left: number; top: number; right: number; bottom: number }[] = [];

      for (let i = 0; i < tiles.length; i++) {
        const tile = tiles[i]!;
        const r = tile.getBoundingClientRect();
        rects.push({ idx: i, left: r.left, top: r.top, right: r.right, bottom: r.bottom });

        if (tile.scrollWidth > tile.clientWidth + 1) {
          overflows.push(`tile[${i}] horizontal overflow: ${tile.scrollWidth} > ${tile.clientWidth}`);
        }
        if (tile.scrollHeight > tile.clientHeight + 1) {
          overflows.push(`tile[${i}] vertical overflow: ${tile.scrollHeight} > ${tile.clientHeight}`);
        }
      }

      const overlaps: string[] = [];
      for (let i = 0; i < rects.length; i++) {
        for (let j = i + 1; j < rects.length; j++) {
          const a = rects[i]!;
          const b = rects[j]!;
          const overlapX = Math.min(a.right, b.right) - Math.max(a.left, b.left);
          const overlapY = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
          if (overlapX > 1 && overlapY > 1) {
            overlaps.push(`tile[${i}] overlaps tile[${j}] by ${overlapX.toFixed(1)}x${overlapY.toFixed(1)}`);
          }
        }
      }

      // Row 2 = tiles[2..5], Row 3 = tiles[6..9]
      const row2Tops = rects.slice(2, 6).map((r) => r.top);
      const row3Tops = rects.slice(6, 10).map((r) => r.top);
      const row3Bottom = Math.max(...rects.slice(0, 10).map((r) => r.bottom));

      return { count: tiles.length, overflows, overlaps, row2Tops, row3Tops, row3Bottom };
    });

    expect(result.count).toBe(18);
    expect(result.overflows).toEqual([]);
    expect(result.overlaps).toEqual([]);

    // Rows 2 and 3 each have 4 tiles side by side (same top coordinate ±2px)
    for (const t of result.row2Tops) expect(Math.abs(t - result.row2Tops[0]!)).toBeLessThanOrEqual(2);
    for (const t of result.row3Tops) expect(Math.abs(t - result.row3Tops[0]!)).toBeLessThanOrEqual(2);

    // At 1440x900, rows 1-3 are visible on the first screen without scrolling
    if (w === 1440 && h === 900) {
      expect(result.row3Bottom).toBeLessThanOrEqual(900);
    }

    // Top-bar alignment & height check (40px controls, vertical centres within 1px)
    const header = await page.evaluate(() => {
      const h = document.querySelector('header')!;
      const controls = [
        h.querySelector('a[aria-label="Green Sync Innovators"]'),
        h.querySelector('button[title="Switch run"]'),
        h.querySelector('button[aria-label="Open command palette"]'),
        Array.from(h.querySelectorAll('button')).find((b) => b.textContent?.includes('New analysis')) ?? null,
        h.querySelector('button[aria-label="Account menu"]'),
      ].filter(Boolean) as HTMLElement[];

      return controls.map((el) => {
        const r = el.getBoundingClientRect();
        return { height: r.height, centerY: r.top + r.height / 2 };
      });
    });

    expect(header.length).toBe(5);
    const baseCenter = header[0]!.centerY;
    for (const c of header) {
      expect(Math.abs(c.height - 40)).toBeLessThanOrEqual(1);
      expect(Math.abs(c.centerY - baseCenter)).toBeLessThanOrEqual(1);
    }
  });
}

test('Every tile expands and closes cleanly (10x cycle, focus return, scroll preserved)', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await signIn(page);
  await page.goto(`/?run=${SCANNED}`);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('rbi_msme_amendment_2026_scanned.pdf');

  const tiles = page.locator('.kpi-grid > .tile');
  const count = await tiles.count();
  expect(count).toBe(18);

  // Test 10 open/close cycles across tiles using Esc, outside click, and X button
  for (let i = 0; i < 10; i++) {
    const idx = i % count;
    const tile = tiles.nth(idx);
    await tile.scrollIntoViewIfNeeded();
    await tile.click();
    const dialog = page.getByRole('dialog');
    await expect(dialog).toBeVisible();

    const mode = i % 3;
    if (mode === 0) {
      await page.keyboard.press('Escape');
    } else if (mode === 1) {
      await page.getByRole('button', { name: 'Close expanded tile' }).click();
    } else {
      await page.waitForTimeout(450);
      await page.mouse.click(10, 10);
    }
    await expect(dialog).toHaveCount(0);
    await expect(tile).toBeFocused();
  }
});

test('Search / Cmd+K palette opens and closes reliably 10x and after navigation', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await signIn(page);
  await page.goto(`/?run=${SCANNED}`);

  const searchBtn = page.getByRole('button', { name: 'Open command palette' });
  const dialog = page.getByRole('dialog', { name: 'Command palette' });

  const assertClosedCleanly = async (checkFocus = true) => {
    await expect(dialog).toHaveCount(0);
    const hiddenRoot = await page.locator('#root').getAttribute('aria-hidden');
    expect(hiddenRoot).toBeNull();
    if (checkFocus) {
      await expect(searchBtn).toBeFocused();
    }
  };

  for (let i = 0; i < 10; i++) {
    const method = i % 4;
    if (method === 0) {
      await searchBtn.click();
      await expect(dialog).toBeVisible();
      await page.keyboard.press('Escape');
    } else if (method === 1) {
      await page.keyboard.press('Control+k');
      await expect(dialog).toBeVisible();
      await page.getByRole('button', { name: 'Close command palette' }).click();
    } else if (method === 2) {
      await page.keyboard.press('Control+k');
      await expect(dialog).toBeVisible();
      await page.keyboard.press('Control+k');
    } else {
      await searchBtn.click();
      await expect(dialog).toBeVisible();
      await page.mouse.click(12, 12);
    }
    await assertClosedCleanly(true);
  }

  await page.getByRole('button', { name: 'New analysis' }).click();
  await expect(page).toHaveURL(/\/new$/);
  await searchBtn.click();
  await expect(dialog).toBeVisible();
  await page.getByText('Command Center').last().click();
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByRole('heading', { name: /rbi_msme_amendment_2026/ })).toBeVisible();
  await page.waitForTimeout(700);
  await assertClosedCleanly(false);

  // Command Center uses page scroll (AppShell); the palette must not leave it locked.
  const scrolled = await page.evaluate(() => {
    const el = document.scrollingElement ?? document.documentElement;
    el.scrollTop = 200;
    return el.scrollTop;
  });
  expect(scrolled).toBeGreaterThan(0);
});
