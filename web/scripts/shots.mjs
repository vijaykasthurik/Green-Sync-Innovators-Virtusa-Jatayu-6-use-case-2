// Visual review loop: screenshot every screen at 1440×900 and 1366×768.
// node scripts/shots.mjs <baseUrl> <email> <password> <outDir> <runId> [approverEmail]
import { chromium } from '@playwright/test';
import { mkdirSync } from 'node:fs';

const [base = 'http://127.0.0.1:8000', email, password, out = 'shots', runId, approver] = process.argv.slice(2);
mkdirSync(out, { recursive: true });
const sizes = [
  [1440, 900],
  [1366, 768],
];

async function session(browser, who, w, h) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  const errors = [];
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()));
  page.on('pageerror', (e) => errors.push(String(e)));
  await page.goto(`${base}/signin`);
  await page.getByLabel('E-mail').fill(who);
  await page.getByLabel('Password').fill(password);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await page.waitForURL(`${base}/`);
  return { ctx, page, errors };
}

const browser = await chromium.launch();
for (const [w, h] of sizes) {
  const tag = `${w}x${h}`;
  {
    const ctx = await browser.newContext({ viewport: { width: w, height: h } });
    const p = await ctx.newPage();
    await p.goto(`${base}/signin`);
    await p.waitForTimeout(400);
    await p.screenshot({ path: `${out}/01-signin-${tag}.png` });
    await ctx.close();
  }
  const { ctx, page, errors } = await session(browser, email, w, h);
  const shot = async (name, url, wait = 900, fn) => {
    if (url) await page.goto(`${base}${url}`);
    await page.waitForTimeout(wait);
    if (fn) await fn(page);
    await page.screenshot({ path: `${out}/${name}-${tag}.png` });
  };
  await shot('02-home', '/');
  await shot('03-new-check', '/new');
  if (runId) {
    await shot('04-live-run', `/runs/${runId}/live`, 2500);
    await shot('05-results', `/runs/${runId}`, 1500);
    await shot('06-drawer', null, 1200, async (p) => {
      await p.getByRole('row').nth(1).click();
      await p.waitForTimeout(1200);
    });
    await shot('07-pdf', null, 2500, async (p) => {
      const b = p.getByRole('button', { name: 'Show in document' });
      if (await b.count()) await b.click();
      await p.waitForTimeout(2500);
    });
    await page.keyboard.press('Escape');
    await shot('08-changes', `/runs/${runId}/changes`, 1200);
    await shot('10-audit', `/runs/${runId}/audit`, 1500);
  }
  await shot('09-runs', '/runs');
  await shot('11-reference', '/reference');
  await shot('12-how-it-works', '/how-it-works');
  if (errors.length) console.log(`[${tag}] console errors:`, errors);
  await ctx.close();
  if (approver && runId) {
    const s = await session(browser, approver, w, h);
    await s.page.goto(`${base}/runs/${runId}/changes`);
    await s.page.waitForTimeout(1200);
    await s.page.screenshot({ path: `${out}/08b-changes-approver-${tag}.png` });
    await s.ctx.close();
  }
}
await browser.close();
console.log('done');
