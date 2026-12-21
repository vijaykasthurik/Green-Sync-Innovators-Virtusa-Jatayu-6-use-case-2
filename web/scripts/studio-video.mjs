// Screen recordings for the report: scene transitions, and a full flow with a REAL backend run.
// node scripts/studio-video.mjs <baseUrl> <outDir> <email> <password> <digitalRunId> <pdf>
import { chromium } from '@playwright/test';
import { mkdirSync, renameSync } from 'node:fs';

const [base, out, email, password, dig, pdf] = process.argv.slice(2);
mkdirSync(out, { recursive: true });
const size = { width: 1440, height: 900 };
const b = await chromium.launch({ headless: false, args: ['--window-position=-2400,0'] });

async function signedIn(name) {
  const ctx = await b.newContext({ viewport: size, recordVideo: { dir: out, size } });
  const p = await ctx.newPage();
  await p.goto(base + '/signin');
  await p.getByLabel('E-mail').fill(email);
  await p.getByLabel('Password').fill(password);
  await p.getByRole('button', { name: 'Sign in' }).click();
  await p.waitForURL(base + '/');
  await p.mouse.move(700, 400);
  return { ctx, p, name };
}
async function done({ ctx, p, name }) {
  const v = p.video();
  await ctx.close();
  if (v) renameSync(await v.path(), `${out}/${name}.webm`);
}
const pause = (p, ms) => p.waitForTimeout(ms);

// 1. Scene transitions (zoom in / out, palette jump)
{
  const s = await signedIn('01-transitions');
  const { p } = s;
  await p.goto(`${base}/?run=${dig}`); await pause(p, 3000);
  await p.getByRole('button', { name: 'Comparisons' }).click(); await pause(p, 3000);
  await p.keyboard.press('Escape'); await pause(p, 2200);
  await p.getByRole('button', { name: /Page 1:/ }).click(); await pause(p, 3500);
  await p.locator('svg[aria-label^="Overlay"] rect').nth(4).hover(); await pause(p, 1500);
  await p.keyboard.press('Escape'); await pause(p, 2200);
  await p.getByRole('button', { name: 'Open command palette' }).click(); await pause(p, 600);
  await p.getByPlaceholder(/Jump to a run/).pressSequentially('F-001', { delay: 90 }); await pause(p, 500);
  await p.keyboard.press('Enter'); await pause(p, 3000);
  await p.keyboard.press('ArrowRight'); await pause(p, 1800);
  await p.keyboard.press('Escape'); await pause(p, 1800);
  await p.keyboard.press('Escape'); await pause(p, 2000);
  await done(s);
}

// 2. Full flow with a real run: drop -> dive -> live pipeline -> surface -> review
{
  const s = await signedIn('02-full-flow-real-run');
  const { p } = s;
  await pause(p, 2500);
  await p.getByRole('button', { name: 'New analysis' }).click(); await pause(p, 1500);
  await p.getByLabel('Choose a circular PDF').setInputFiles(pdf);
  await p.getByText(/native \(TEXT_ONLY\)/).waitFor(); await pause(p, 3500);
  await p.getByRole('button', { name: /Start — dive in/ }).click();
  const again = p.getByRole('button', { name: 'Run again' });
  await p.waitForTimeout(1200);
  if (await again.isVisible()) await again.click();
  await p.waitForURL(/\/runs\/r-[0-9a-f]{16}\/live$/);
  console.log('run', p.url());
  await p.waitForURL(/\/runs\/r-[0-9a-f]{16}$/, { timeout: 15 * 60_000 });
  await pause(p, 2500);
  await p.getByRole('button', { name: /F-001/ }).first().click(); await pause(p, 3500);
  await p.keyboard.press('Escape'); await pause(p, 1500);
  await p.getByRole('tab', { name: 'Change intents' }).click(); await pause(p, 2500);
  await p.getByRole('tab', { name: 'Audit' }).click(); await pause(p, 2500);
  await done(s);
}
await b.close();
console.log('videos in', out);
