// Studio E2E over REAL recorded backend runs (seeded by e2e/seed_api_data.py). No AI calls.
import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';
import { resolve } from 'node:path';

const PW = process.env.E2E_PASSWORD ?? 'e2e-password-123';
const DIGITAL = 'r-00000000000000d1'; // started by analyst
const SCANNED = 'r-000000000000005c'; // started by approver
const PDF = resolve(__dirname, '..', 'tests', 'fixtures', 'track_a', 'pdfs', 'rbi_msme_amendment_2026.pdf');

async function signIn(page: Page, who: string) {
  await page.goto('/signin');
  await page.getByLabel('Email').fill(`${who}@e2e.test`);
  await page.getByLabel('Password').fill(PW);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page).toHaveURL(/\/$/);
}

function errors(page: Page) {
  const out: string[] = [];
  page.on('pageerror', (e) => out.push(String(e)));
  // Firefox logs a font fetch cancelled by navigation (NS_BINDING_ABORTED = 2152398850) as an error;
  // that is not a failure. A missing font (404 etc.) still reports a different status and is kept.
  page.on('console', (m) => m.type() === 'error' && !/downloadable font: download failed.*status=2152398850/.test(m.text()) && out.push(m.text()));
  return out;
}

async function axe(page: Page) {
  await page.waitForTimeout(900); // settle scene transitions so contrast is measured at rest
  const r = await new AxeBuilder({ page }).analyze();
  const bad = r.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical');
  expect(bad.map((v) => `${v.id}: ${v.nodes.slice(0, 4).map((n) => n.target.join(' ')).join(' | ')}`)).toEqual([]);
}

async function noPageScroll(page: Page) {
  const [sh, ih] = await page.evaluate(() => [document.documentElement.scrollHeight, window.innerHeight]);
  expect(sh).toBeLessThanOrEqual(ih);
}

test('Command Center: real KPIs, run switch, no page scroll', async ({ page }) => {
  const errs = errors(page);
  await signIn(page, 'analyst');
  await page.goto(`/?run=${SCANNED}`);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('rbi_msme_amendment_2026_scanned.pdf');
  await expect(page.getByText('trace_id=run-20261215T111635Z')).toBeVisible();
  await expect(page.getByText('7/7 quotes grounded')).toBeVisible();
  await expect(page.getByText('verified · 118')).toBeVisible();
  await axe(page);
  await page.getByTitle('Switch run').click();
  await page.getByRole('menuitem', { name: /rbi_msme_amendment_2026\.pdf.*run-20261215T111121Z/ }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('rbi_msme_amendment_2026.pdf');
  await expect(page.getByText('trace_id=run-20261215T111121Z')).toBeVisible();
  expect(errs).toEqual([]);
});

test('cmd-K palette jumps to an obligation; Esc zooms out', async ({ page }) => {
  await signIn(page, 'analyst');
  await page.goto(`/runs/${DIGITAL}`);
  await page.getByRole('button', { name: 'Open command palette' }).click();
  await page.getByPlaceholder(/Jump to a run/).fill('F-002');
  // Enter takes whatever is selected, so wait for the run's obligations to be listed.
  await expect(page.getByRole('option', { name: /^F-002/ })).toHaveAttribute('aria-selected', 'true');
  await page.keyboard.press('Enter');
  await expect(page).toHaveURL(new RegExp(`/runs/${DIGITAL}/obligations/F-002$`));
  await expect(page.locator('#ob-F-002')).toHaveAttribute('aria-current', 'true');
  await expect(page.getByText('Requirement', { exact: true }).first()).toBeVisible();
  await page.keyboard.press('ArrowDown');
  await expect(page).toHaveURL(/obligations\/F-003(\?tab=obligations)?$/);
  await page.keyboard.press('Escape');
  await expect(page).toHaveURL(new RegExp(`/runs/${DIGITAL}$`));
});

test('New Analysis: validation facts and sha256 from the API', async ({ page }) => {
  await signIn(page, 'analyst');
  await page.goto('/new');
  await expect(page.getByText('Compared against')).toBeVisible();
  await page.getByLabel('Choose a circular PDF').setInputFiles(PDF);
  await expect(page.getByText('validated')).toBeVisible();
  await expect(page.getByText(/^[0-9a-f]{64}$/)).toBeVisible();
  await expect(page.getByText(/Same sha256 analysed/)).toBeVisible();
  await noPageScroll(page);
  await axe(page);
});

test('Live Pipeline: rebuilt from the real event stream, survives refresh', async ({ page }) => {
  await signIn(page, 'analyst');
  await page.goto(`/runs/${SCANNED}/live`);
  await expect(page.getByRole('button', { name: /a1 Extractor: done/ })).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText(/C6 · 118 events · chain ok/)).toBeVisible();
  await expect(page.getByText('pages 2/2')).toBeVisible();
  await page.getByRole('button', { name: 'Logs', exact: true }).click();
  const log = page.getByRole('log', { name: 'Event console' });
  await expect(log).toContainText('readers_compared');
  await expect(log).not.toContainText(/typhoon|ocria|nvidia|rapidocr/i);
  await page.getByRole('button', { name: 'a5', exact: true }).click();
  await expect(log).not.toContainText('page_read');
  await page.keyboard.press('Escape');
  await noPageScroll(page);
  await axe(page);
  await page.goto(`/runs/${SCANNED}/live`); // refresh: state replays, scene resumes
  await expect(page.getByRole('button', { name: /a5 Adjudicator: done/ })).toBeVisible({ timeout: 20_000 });
});

test('Page Inspector: metrics, bbox hover, page tick persists', async ({ page }, info) => {
  // Both browser projects share one seeded server: each ticks its own page.
  const [p, other, key, to] = info.project.name === 'firefox' ? [2, 1, 'ArrowLeft', /pages\/1$/] : [1, 2, 'ArrowRight', /pages\/2$/];
  await signIn(page, 'analyst');
  await page.goto(`/runs/${DIGITAL}/pages/${p}`);
  await expect(page.getByText('Trustworthy native text')).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText('Native text').first()).toBeVisible();
  await page.locator('svg[aria-label^="Overlay"] rect').nth(1).hover();
  await expect(page.getByRole('dialog', { name: 'Fragment details' }).or(page.getByText(/confidence=/))).toBeVisible();
  await page.getByRole('button', { name: 'Mark reviewed' }).click();
  await expect(page.getByRole('button', { name: 'Reviewed' })).toBeVisible();
  await page.goto(page.url()); // fresh load: the tick comes back from the API
  await expect(page.getByRole('button', { name: 'Reviewed' })).toBeVisible({ timeout: 30_000 });
  await page.keyboard.press(key);
  await expect(page).toHaveURL(to);
  expect(other).toBeGreaterThan(0);
  await axe(page);
});

test('Run review → accept a change as a second user → audit shows the decision', async ({ page }, info) => {
  const cid = info.project.name === 'firefox' ? 'CH-002' : 'CH-001';
  await signIn(page, 'analyst');
  await page.goto(`/runs/${DIGITAL}?tab=changes`);
  await expect(page.getByText(/another approver must decide|Only an approver/).first()).toBeVisible();
  await page.getByRole('button', { name: 'Account menu' }).click();
  await page.getByRole('menuitem', { name: 'Sign out' }).click();
  await expect(page).toHaveURL(/signin$/);
  await signIn(page, 'approver2');
  await page.goto(`/runs/${DIGITAL}?tab=changes`);
  const card = page.locator('article', { hasText: cid });
  await expect(card.getByText('Before → After (structured diff)')).toBeVisible();
  await card.getByLabel('Decision note').fill('matches clause 3(a)');
  await card.getByRole('button', { name: 'Accept' }).click();
  await expect(card.getByText(/Decision recorded — approved/)).toBeVisible();
  await page.getByRole('tab', { name: /Audit/ }).click();
  await expect(page.getByText('verify_chain() = true')).toBeVisible();
  await expect(page.getByText(new RegExp(`${cid}: approved`))).toBeVisible();
  await page.getByRole('tab', { name: /Comparisons/ }).click();
  await expect(page.getByText('No policy clause to compare').first()).toBeVisible();
  await axe(page);
});

test('an accepted change that cannot become a rule draft says so, and why', async ({ page }, info) => {
  // In the seeded rule store v8 already lets loans up to 20 lakh go without collateral, so the
  // mandate has nothing left to change. CH-005 is only a permission. Neither may invent a draft.
  const [cid, why] = info.project.name === 'firefox'
    ? ['CH-005', /bank's own decision/]
    : ['CH-002', /already does what the circular says/];
  await signIn(page, 'approver');
  await page.goto('/runs/r-00000000000000d2?tab=changes');
  const card = page.locator('article', { hasText: cid });
  await card.getByRole('button', { name: 'Accept' }).click();
  await expect(card.getByText(/Decision recorded — approved/)).toBeVisible();
  const draft = card.getByRole('region', { name: 'Rule draft' });
  await expect(draft.getByText('The change was accepted. No rule draft could be generated.')).toBeVisible();
  await expect(draft.getByText(why)).toBeVisible();
  await expect(draft.getByRole('button')).toHaveCount(0);
  await axe(page);
  await page.getByRole('tab', { name: /Audit/ }).click();
  await expect(page.getByText(why).first()).toBeVisible();
});

test('reduced motion: no 3D canvas, every scene still works', async ({ browser }) => {
  const ctx = await browser.newContext({ reducedMotion: 'reduce' });
  const page = await ctx.newPage();
  await signIn(page, 'analyst');
  await expect(page.locator('canvas')).toHaveCount(0);
  await page.goto(`/runs/${SCANNED}/live`);
  await expect(page.getByText(/C6 · 118 events · chain ok/)).toBeVisible({ timeout: 20_000 });
  await page.goto(`/runs/${DIGITAL}/obligations/F-001`);
  await expect(page.getByText('Requirement', { exact: true }).first()).toBeVisible();
  await ctx.close();
});

test('WebGL disabled: static mesh fallback, app fully works', async ({ page }) => {
  await signIn(page, 'analyst');
  await page.goto(`/new?webgl=0`);
  await expect(page.locator('canvas')).toHaveCount(0);
  await expect(page.locator('.mesh')).toHaveCount(1);
  await page.getByLabel('Choose a circular PDF').setInputFiles(PDF);
  await expect(page.getByText(/^[0-9a-f]{64}$/)).toBeVisible();
});
