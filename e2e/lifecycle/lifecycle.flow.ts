// The whole flow in a browser. The steps after the analysis are in steps.ts.
import { expect, test, type Page } from '@playwright/test';
import { resolve } from 'node:path';
import { as, left, ruleLife } from './steps';

const PDF = resolve(__dirname, '../../tests/fixtures/test_circular/test_circular.pdf');
const QUOTE = 'Banks shall not accept collateral security in the case of loans up to Rs. 15 lakh';

test('one circular, from upload to a rolled-back rule', async ({ browser }, info) => {
  const shot = async (page: Page, name: string) => {
    await page.screenshot({ path: info.outputPath(`${name}.png`), fullPage: true });
  };
  let run = '';

  await test.step('the analyst uploads the circular and sees what was found', async () => {
    const page = await as(browser, 'analyst');
    await page.goto('/new');
    await page.getByLabel('Choose a circular PDF').setInputFiles(PDF);
    await page.getByRole('button', { name: 'Start — dive in' }).click();
    await expect(page).toHaveURL(/\/runs\/r-[0-9a-f]+/);
    run = /runs\/(r-[0-9a-f]+)/.exec(page.url())![1]!;
    await expect
      .poll(async () => ((await (await page.request.get(`/api/runs/${run}`)).json()) as { status: string }).status, { timeout: 120_000 })
      .toBe('succeeded');
    await shot(page, '01-live');
    await page.goto(`/runs/${run}?tab=obligations`);
    await page.getByRole('tab', { name: 'Evidence' }).or(page.getByRole('button', { name: 'Evidence' })).click();
    await expect(page.locator('main').getByText(QUOTE).first()).toBeVisible();
    // The page is A4. Its mark must use that size, or it lands on another line.
    await expect(page.getByRole('img', { name: 'Quote highlighted on page 1' })).toHaveAttribute('viewBox', /^0 [\d.]+ 595[.\d]* /);
    await shot(page, '02-obligations');
    await page.goto(`/runs/${run}?tab=comparisons`);
    await expect(page.locator('main').getByText(/No bank policy was compared: no bank policy has been uploaded/).first()).toBeVisible();
    await shot(page, '02b-comparisons');
    await page.goto(`/runs/${run}?tab=changes`);
    await expect(page.getByText('Before → After').first()).toBeVisible();
    await shot(page, '03-changes');
    await expect(page.getByRole('button', { name: /^accept$/i })).toHaveCount(0);
    await page.context().close();
  });

  await ruleLife(browser, shot, { run, quote: QUOTE });
  console.log(`Steps no screen reaches:\n  ${left.join('\n  ')}`);
});
