// Each role walks every screen it is offered, and the ones it can reach by a link in a check.
// On each: it loads, nothing is cut off sideways at four widths, and every stop of the Tab key shows.
import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';

const PW = process.env.E2E_PASSWORD ?? 'e2e-password-123';
const RUN = 'r-00000000000000d2';
const CHECK = [`/runs/${RUN}?tab=obligations`, `/runs/${RUN}?tab=comparisons`, `/runs/${RUN}?tab=changes`, `/runs/${RUN}?tab=gaps`, `/runs/${RUN}?tab=audit`, `/runs/${RUN}/pages/1`, `/runs/${RUN}/live`];
const WORK = ['/', '/new', '/drafts', '/users', '/dashboard', ...CHECK];
const SCREENS: Record<string, string[]> = {
  analyst: WORK,
  approver: WORK,
  admin: [...WORK, '/admin'],
  compliance: ['/', '/sign', ...CHECK],
  risk: ['/', '/sign'],
  it: ['/', '/sign'],
  viewer: ['/', '/dashboard', ...CHECK],
};
// 720 is what a 1440 window shows at 200% zoom.
const WIDTHS = [1920, 1440, 1024, 720];

async function settled(page: Page) {
  await expect(page.locator('main')).toBeVisible();
  await expect(page.locator('main [role="status"][aria-label^="Loading"]')).toHaveCount(0);
  await page.waitForTimeout(400);
}

/** What is wider than the window, and what a keyboard reaches without showing it. */
async function tabStops(page: Page): Promise<string[]> {
  const hidden: string[] = [];
  await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur());
  let first = '';
  for (let i = 0; i < 40; i++) {
    await page.keyboard.press('Tab');
    const at = await page.evaluate(async () => {
      const el = document.activeElement as HTMLElement | null;
      // A ring may fade in: read it once it has arrived, not on its first frame.
      await Promise.all((el?.getAnimations() ?? []).filter((a) => a instanceof CSSTransition).map((a) => a.finished.catch(() => {})));
      if (!el || el === document.body) return null;
      const css = getComputedStyle(el);
      const ring = (css.outlineStyle !== 'none' && parseFloat(css.outlineWidth) > 0) || css.boxShadow !== 'none';
      const name = `${el.tagName} ${(el.getAttribute('aria-label') ?? el.textContent ?? '').trim().slice(0, 40)}`;
      const r = el.getBoundingClientRect();
      return { name, ring, key: `${name}@${Math.round(r.x)},${Math.round(r.y + window.scrollY)}` };
    });
    if (!at || at.key === first) break;
    first ||= at.key;
    if (!at.ring) hidden.push(at.name);
  }
  return hidden;
}

for (const [role, screens] of Object.entries(SCREENS)) {
  test(`${role} walks every screen`, async ({ page }) => {
    test.setTimeout(240_000);
    await page.emulateMedia({ reducedMotion: 'reduce' });
    const wrong: string[] = [];
    page.on('pageerror', (e) => wrong.push(`${page.url()}: ${e.message}`));
    page.on('response', (r) => r.status() >= 400 && wrong.push(`${page.url()}: ${r.status()} ${r.url()}`));
    await page.goto('/signin');
    await page.getByLabel('Email').fill(`${role}@e2e.test`);
    await page.getByLabel('Password').fill(PW);
    await page.getByRole('button', { name: 'Sign in' }).click();
    await expect(page).not.toHaveURL(/signin/);
    wrong.length = 0; // asking who is signed in, before anyone is, is refused: that is not a fault

    // No link in the menu may lead to a refusal.
    await settled(page);
    for (const href of await page.locator('header nav a, nav a').evaluateAll((as) => as.map((a) => a.getAttribute('href') ?? ''))) {
      const path = href.split('?')[0];
      if (path && !screens.some((s) => s.split('?')[0] === path)) wrong.push(`the menu offers ${href}`);
    }

    for (const url of screens) {
      await page.setViewportSize({ width: 1440, height: 900 });
      await page.goto(url);
      await settled(page);
      await expect(page.getByText(/^This area is for/)).toHaveCount(0);
      for (const name of await tabStops(page)) wrong.push(`${url}: focus cannot be seen on ${name}`);
      const { violations } = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']).analyze();
      for (const v of violations) wrong.push(`${url}: ${v.id} on ${v.nodes[0]?.target.join(' ')}`);
      for (const width of WIDTHS) {
        await page.setViewportSize({ width, height: 900 });
        await page.waitForTimeout(120);
        const over = await page.evaluate(() => {
          const w = document.documentElement.clientWidth;
          if (document.documentElement.scrollWidth <= w + 1) return null;
          const el = [...document.querySelectorAll('body *')].find((e) => e.getBoundingClientRect().right > w + 1);
          return `${document.documentElement.scrollWidth - w}px, ${el?.tagName}.${String(el?.className).slice(0, 60)}`;
        });
        if (over) wrong.push(`${url} at ${width}: wider than the window by ${over}`);
      }
      if (process.env.E2E_SHOTS) await page.screenshot({ path: `${process.env.E2E_SHOTS}/${role}${url.replace(/\W+/g, '-')}.png`, fullPage: true });
    }
    expect(wrong).toEqual([]);
  });
}
