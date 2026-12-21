// Design quality gate: screenshot every Studio scene at 1440x900 and 1920x1080.
// node scripts/studio-shots.mjs <baseUrl> <outDir> <email> <password> <digitalRunId> <scannedRunId> <pdf>
import { chromium } from '@playwright/test';
import { mkdirSync } from 'node:fs';

const [base, out, email, password, dig, scan, pdf] = process.argv.slice(2);
mkdirSync(out, { recursive: true });
const b = await chromium.launch({ args: ['--use-gl=swiftshader', '--enable-webgl', '--ignore-gpu-blocklist'] });
const report = [];
for (const [w, h] of [[1440, 900], [1920, 1080]]) {
  const ctx = await b.newContext({ viewport: { width: w, height: h } });
  const p = await ctx.newPage();
  const errs = [];
  p.on('pageerror', (e) => errs.push(String(e)));
  p.on('console', (m) => m.type() === 'error' && errs.push(m.text()));
  const shot = async (name, url, wait = 3500, act) => {
    if (url) await p.goto(base + url);
    await p.mouse.move(w / 2, h / 2); // arms the 3D layer like a real user would
    await p.waitForTimeout(wait);
    if (act) await act();
    const [sh, ih] = await p.evaluate(() => [document.documentElement.scrollHeight, innerHeight]);
    report.push(`${name}-${w}: pageScroll=${sh > ih}`);
    await p.screenshot({ path: `${out}/${name}-${w}x${h}.png` });
  };
  await shot('01-signin', '/signin', 1500);
  await p.getByLabel('E-mail').fill(email);
  await p.getByLabel('Password').fill(password);
  await p.getByRole('button', { name: 'Sign in' }).click();
  await p.waitForURL(base + '/');
  await shot('02-command-center', `/?run=${scan}`);
  await shot('03-new-analysis', '/new', 2000);
  await shot('04-new-analysis-dropped', null, 4500, async () => {
    await p.getByLabel('Choose a circular PDF').setInputFiles(pdf);
    await p.waitForTimeout(4500);
  });
  await shot('05-live-pipeline', `/runs/${scan}/live`, 5000);
  await shot('06-run-obligation', `/runs/${dig}/obligations/F-001`);
  await shot('07-run-comparisons', `/runs/${dig}?tab=comparisons`);
  await shot('08-run-change-intents', `/runs/${dig}?tab=changes`);
  await shot('09-run-gaps', `/runs/${scan}?tab=gaps`);
  await shot('10-run-audit', `/runs/${dig}?tab=audit`);
  await shot('11-page-inspector-digital', `/runs/${dig}/pages/1`, 5000);
  await shot('12-page-inspector-scanned', `/runs/${scan}/pages/1`, 5000, async () => {
    await p.locator('svg[aria-label^="Overlay"] rect').nth(6).hover();
    await p.waitForTimeout(500);
  });
  await shot('13-palette', `/runs/${dig}`, 2500, async () => {
    await p.getByRole('button', { name: 'Open command palette' }).click();
    await p.getByPlaceholder(/Jump to a run/).fill('F-00');
    await p.waitForTimeout(600);
  });
  report.push(`${w}x${h} console errors: ${errs.length ? JSON.stringify(errs.slice(0, 3)) : 'none'}`);
  await ctx.close();
}
await b.close();
console.log(report.join('\n'));
