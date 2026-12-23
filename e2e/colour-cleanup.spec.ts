import { expect, test, type Page } from '@playwright/test';

const PW = process.env.E2E_PASSWORD ?? 'e2e-password-123';
const DIGITAL = 'r-00000000000000d1';

async function signIn(page: Page) {
  await page.goto('/signin');
  await page.getByLabel('E-mail').fill('analyst@e2e.test');
  await page.getByLabel('Password').fill(PW);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page).toHaveURL(/\/$/);
}

test('Colour discipline audit, single aligned toolbar, and no duplicate filters across Review & Page inspector', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await signIn(page);

  // 1. Obligations tab: toolbar alignment + single status filter group
  await page.goto(`/runs/${DIGITAL}?tab=obligations`);
  await expect(page.locator('[data-obligations-toolbar="true"]')).toBeVisible({ timeout: 15_000 });
  await page.waitForTimeout(250);

  const filterGroups = await page.locator('[role="radiogroup"][aria-label="Filter obligations by status"]').count();
  expect(filterGroups).toBe(1);
  await expect(page.getByRole('tablist', { name: 'Run views' }).getByText('Verified')).toHaveCount(0);

  const toolbarCheck = await page.evaluate(() => {
    const tb = document.querySelector('[data-obligations-toolbar="true"]')?.getBoundingClientRect();
    const rg = document.querySelector('[role="radiogroup"]')?.getBoundingClientRect();
    const search = document.querySelector('input[aria-label="Search obligations"]')?.getBoundingClientRect();
    const sort = document.querySelector('select[aria-label="Sort obligations"]')?.getBoundingClientRect();
    const pagesCol = document.querySelector('[data-obligations-toolbar="true"] + div > div:first-child')?.getBoundingClientRect();
    const detailCol = document.querySelector('[data-obligations-toolbar="true"] + div > div:last-child')?.getBoundingClientRect();
    if (!tb || !rg || !search || !sort || !pagesCol || !detailCol) return null;
    return {
      rgTopDiff: Math.abs(rg.top - search.top),
      sortTopDiff: Math.abs(sort.top - search.top),
      heightDiff1: Math.abs(rg.height - search.height),
      heightDiff2: Math.abs(sort.height - search.height),
      leftEdgeDiff: Math.abs(tb.left - pagesCol.left),
      rightEdgeDiff: Math.abs(tb.right - detailCol.right),
    };
  });
  expect(toolbarCheck).not.toBeNull();
  if (toolbarCheck) {
    expect(toolbarCheck.rgTopDiff).toBeLessThanOrEqual(2);
    expect(toolbarCheck.sortTopDiff).toBeLessThanOrEqual(2);
    expect(toolbarCheck.heightDiff1).toBeLessThanOrEqual(2);
    expect(toolbarCheck.heightDiff2).toBeLessThanOrEqual(2);
    expect(toolbarCheck.leftEdgeDiff).toBeLessThanOrEqual(2);
    expect(toolbarCheck.rightEdgeDiff).toBeLessThanOrEqual(2);
  }

  // 2. Colour audit across all 5 Review tabs + Page inspector
  const routes = [
    `/runs/${DIGITAL}?tab=obligations`,
    `/runs/${DIGITAL}?tab=comparisons`,
    `/runs/${DIGITAL}?tab=changes`,
    `/runs/${DIGITAL}?tab=gaps`,
    `/runs/${DIGITAL}?tab=audit`,
    `/runs/${DIGITAL}/pages/1`,
  ];

  for (const url of routes) {
    await page.goto(url);
    await page.getByRole('button', { name: 'Pipeline replay' }).waitFor({ timeout: 15_000 });
    await page.waitForTimeout(250);

    const audit = await page.evaluate(() => {
      const thickLeftBorders: string[] = [];
      const brandFills: string[] = [];
      for (const el of Array.from(document.querySelectorAll('main *')) as HTMLElement[]) {
        const r = el.getBoundingClientRect();
        if (r.width === 0 || r.height === 0) continue;
        if (r.width <= 12 && r.height <= 12) continue;
        if (el.closest('svg')) continue;
        const st = getComputedStyle(el);
        const blw = parseFloat(st.borderLeftWidth || '0');
        if (blw > 1.6 && el.tagName !== 'BLOCKQUOTE') {
          thickLeftBorders.push(`${el.tagName}.${el.className.slice(0, 40)}:${blw}`);
        }
        if (r.top >= 0 && r.bottom <= window.innerHeight && st.backgroundColor === 'rgb(235, 219, 188)') {
          brandFills.push(`${el.tagName}:${el.textContent?.slice(0, 20)}`);
        }
      }
      return { thickLeftBorders, brandFills };
    });

    expect(audit.thickLeftBorders, `thick left border on ${url}`).toEqual([]);
    expect(audit.brandFills.length, `multiple brand fills on ${url}: ${audit.brandFills.join(', ')}`).toBeLessThanOrEqual(1);
  }

  // 3. Comparisons drawer opens with visible close button even when page is scrolled, and closes cleanly
  await page.goto(`/runs/${DIGITAL}?tab=comparisons`);
  await page.getByText('Action differs').first().waitFor({ timeout: 15_000 });
  await page.evaluate(() => window.scrollTo(0, 200));
  await page.getByText('Action differs').first().click();
  const closeBtn = page.getByRole('button', { name: 'Close comparison detail' });
  await expect(closeBtn).toBeVisible();
  const btnBox = await closeBtn.boundingBox();
  expect(btnBox && btnBox.y >= 72).toBe(true);
  await closeBtn.click();
  await expect(closeBtn).toHaveCount(0);
});
