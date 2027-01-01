// Optional rendered check against an isolated synthetic-data backend.
// Run manually with AQUA_SMOKE_URL pointing at that backend.
const { chromium } = require('playwright-core');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

(async () => {
  const browser = await chromium.launch({channel: process.platform === 'win32' ? 'msedge' : undefined, headless: true});
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), 'aqua-swimmers-'));
  try {
    const page = await browser.newPage({viewport: {width: 1280, height: 800}});
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    // A new installation starts without a roster. Edit a copy of the demo swimmers.
    const roster = path.join(folder, 'swimmers.csv');
    fs.copyFileSync(path.join(__dirname, '../../examples/demo/matching/swimmers.csv'), roster);
    const picked = await page.request.post(new URL('/api/pick_file', process.env.AQUA_SMOKE_URL).href,
      {data: {purpose: 'swimmers', selected_path: roster}});
    assert.equal(picked.status(), 200);
    await page.goto(process.env.AQUA_SMOKE_URL);
    if (await page.getByRole('button', {name: 'Switch to dark mode'}).count()) {
      await page.getByRole('button', {name: 'Switch to dark mode'}).click();
    }
    const editSwimmers = page.getByRole('button', {name: 'Edit swimmers swimmers.csv', exact: true});
    await editSwimmers.click();
    const panel = page.getByRole('dialog');
    await panel.getByLabel('Requires adapted teaching').waitFor();
    await panel.getByLabel('Requires adapted teaching').selectOption('');
    assert.equal(await panel.getByLabel('Requires adapted teaching').inputValue(), '');
    await panel.getByLabel('Requires adapted teaching').selectOption('0');
    await panel.getByLabel('Swimmer type from survey').selectOption('1');
    await panel.getByRole('button', {name: 'Save swimmer', exact: true}).click();
    await panel.getByRole('status').filter({hasText: 'Saved for this run'}).waitFor();
    await page.screenshot({path: '.tmp-swimmer-dark.png'});
    await panel.getByRole('button', {name: 'Close', exact: true}).click();
    await page.getByRole('button', {name: 'Switch to light mode'}).click();
    await editSwimmers.click();
    await panel.getByLabel('Requires adapted teaching').waitFor();
    assert.equal(await panel.getByLabel('Requires adapted teaching').inputValue(), '0');
    assert.equal(await panel.getByLabel('Swimmer type from survey').inputValue(), '1');
    await page.setViewportSize({width: 800, height: 600});
    await page.screenshot({path: '.tmp-swimmer-light.png'});
    assert.equal(await panel.evaluate(el => el.scrollWidth > el.clientWidth), false);
    assert.deepEqual(errors, []);
    console.log('Swimmer editor rendered checks passed: save, reopen, themes, narrow viewport, no page errors.');
  } finally {
    await browser.close();
    fs.rmSync(folder, {recursive: true, force: true});
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
