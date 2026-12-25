// The flow drawing, by keyboard only, wherever it is used: every step that opens can be reached,
// shows where the focus is, opens to what the step was given and made, and nothing spills sideways.
import { expect, test, type Page } from '@playwright/test';

const PW = process.env.E2E_PASSWORD ?? 'e2e-password-123';
const RUN = 'r-00000000000000d2';
// 720 is what a 1440 window shows at 200% zoom.
const WIDTHS = [1920, 1440, 1024, 720];

async function signIn(page: Page, role: string) {
  await page.goto('/signin');
  await page.getByLabel('Email').fill(`${role}@e2e.test`);
  await page.getByLabel('Password').fill(PW);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page).not.toHaveURL(/signin/);
}

/** Tab forward from where the focus is until every step of the drawing has had it. */
async function walkByKeyboard(page: Page, drawing: string) {
  const ids = await page.locator(drawing).locator('button[data-branch-node]:not([disabled])').evaluateAll((all) => all.map((b) => b.getAttribute('data-branch-node')!));
  expect(ids.length, 'the drawing has steps that open').toBeGreaterThan(0);
  await page.locator(drawing).locator(`button[data-branch-node="${ids[0]}"]`).focus();
  await page.keyboard.press('Shift+Tab');
  const reached = new Set<string>();
  for (let i = 0; i < ids.length + 2 && reached.size < ids.length; i++) {
    await page.keyboard.press('Tab');
    const at = await page.evaluate(async () => {
      const el = document.activeElement as HTMLElement;
      await Promise.all(el.getAnimations().filter((a) => a instanceof CSSTransition).map((a) => a.finished.catch(() => {})));
      const css = getComputedStyle(el);
      return { id: el.getAttribute('data-branch-node'), ring: css.outlineStyle !== 'none' && parseFloat(css.outlineWidth) > 0 };
    });
    if (!at.id) continue;
    expect(at.ring, `focus can be seen on ${at.id}`).toBe(true);
    reached.add(at.id);
  }
  expect([...reached].sort()).toEqual([...ids].sort());
  return ids;
}

/** Enter opens the step; what it was given and made is there to read; Enter closes it again. */
async function openEach(page: Page, drawing: string, ids: string[]) {
  for (const id of ids) {
    const node = page.locator(drawing).locator(`button[data-branch-node="${id}"]`);
    await node.focus();
    await page.keyboard.press('Enter');
    await expect(node).toHaveAttribute('aria-expanded', 'true');
    const panel = page.locator(`[id="${await node.getAttribute('aria-controls')}"]`);
    await expect(panel).toBeVisible();
    expect((await panel.innerText()).length, `${id} opens to something`).toBeGreaterThan(20);
    await page.keyboard.press('Enter');
    await expect(node).toHaveAttribute('aria-expanded', 'false');
  }
}

async function fits(page: Page) {
  for (const width of WIDTHS) {
    await page.setViewportSize({ width, height: 900 });
    await page.waitForTimeout(300);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), `${width}px`).toBeLessThanOrEqual(0);
  }
  await page.setViewportSize({ width: 1440, height: 900 });
}

test.beforeEach(async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.emulateMedia({ reducedMotion: 'reduce' });
});

test('three comparisons: each strand and step by keyboard, with a way to the page', async ({ page }) => {
  await signIn(page, 'analyst');
  await page.goto(`/runs/${RUN}?tab=comparisons`);
  const drawing = '[data-branches]';
  await expect(page.locator(drawing).first()).toBeVisible();
  await openEach(page, drawing, await walkByKeyboard(page, drawing));
  await page.locator('[data-branch-node="circular"]').click();
  await expect(page.locator('[data-step-facts]')).toContainText('Not timed on its own');
  await expect(page.getByRole('link', { name: /See it on page/ })).toHaveAttribute('href', new RegExp(`/runs/${RUN}/pages/`));
  await fits(page);
});

test('a dispute: who argued what, how long each took, by keyboard', async ({ page }) => {
  await signIn(page, 'analyst');
  await page.goto(`/runs/${RUN}?tab=obligations`);
  await page.getByRole('button', { name: /^Debate/ }).or(page.getByRole('tab', { name: /^Debate/ })).first().click();
  const drawing = '[data-branches]';
  await expect(page.locator(drawing).first()).toBeVisible();
  await openEach(page, drawing, await walkByKeyboard(page, drawing));
  await page.locator('[data-branch-node="a3"]').click();
  // The time comes from the run's own events.
  await expect(page.locator('[data-step-facts]')).toContainText(/\d+ (s|min)\b.* after it was asked/);
  await fits(page);
});

test("a rule's life: what each step was handed, and the screen where it is done", async ({ page }) => {
  await signIn(page, 'admin');
  await page.goto('/admin');
  const drawing = '[data-branches] >> nth=0';
  await expect(page.locator(drawing)).toBeVisible();
  await openEach(page, drawing, await walkByKeyboard(page, drawing));
  await page.locator(drawing).locator('[data-branch-node="draft"]').click();
  await expect(page.locator('[data-step-facts]').first()).toContainText('Received');
  await fits(page);
});

test('the live steps: a step opened by keyboard says what it was given and took', async ({ page }) => {
  await signIn(page, 'analyst');
  await page.goto(`/runs/${RUN}/live`);
  await page.getByRole('button', { name: 'Steps', exact: true }).click();
  const node = page.locator('[data-live-map] [data-branch-node="a1"]');
  await node.focus();
  await page.keyboard.press('Enter');
  const about = page.getByRole('region', { name: 'About this step' });
  await expect(about).toContainText('Read document:');
  await expect(about).toContainText('Time');
  await expect(about.getByRole('link', { name: 'Open the requirements' })).toBeVisible();
  await fits(page);
});
