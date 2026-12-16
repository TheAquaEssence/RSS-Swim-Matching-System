// Manual rendered check against a synthetic backend prepared by test_run_lifecycle.ready_run.
const { chromium } = require('playwright-core');
const assert = require('node:assert/strict');

(async () => {
  assert.ok(process.env.AQUA_SMOKE_URL, 'Set AQUA_SMOKE_URL to an isolated synthetic backend');
  const browser = await chromium.launch({channel: 'msedge', headless: true});
  try {
    const page = await browser.newPage({viewport: {width: 1280, height: 800}});
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(process.env.AQUA_SMOKE_URL);
    await page.locator('#generateButton').click();
    const dialog = page.getByRole('dialog', {name: 'Existing instructor assignments'});
    await dialog.waitFor();
    assert.match(await dialog.innerText(), /00301/);
    await page.screenshot({path: '.tmp-assignment-choice.png'});
    await dialog.getByRole('button', {name: 'Cancel', exact: true}).click();
    await page.getByText('Matching cancelled. Existing assignments were not changed.', {exact: true}).waitFor();
    await page.locator('#generateButton').click();
    await dialog.getByRole('button', {name: 'Reassign instructors', exact: true}).click();
    await page.locator('#results-body tr').first().waitFor();
    const count = await page.locator('#results-body tr').count();
    assert.ok(count > 0);
    await page.reload();
    await page.locator('#results-body tr').first().waitFor();
    assert.equal(await page.locator('#results-body tr').count(), count);
    await page.locator('#dataSettingsNavLink').click();
    await page.locator('#historyBrowseButton').waitFor();
    await page.locator('#historyClearButton').click();
    await page.waitForFunction(() => document.getElementById('historyFileMeta').textContent === 'No file selected');
    // A newer job can lack an optional export. A rejected job has no exports.
    await page.evaluate(async () => {
      const result = await (await fetch('/api/latest_generation_result')).json();
      delete result.result_files.pdf;
      renderResults(result);
    });
    assert.equal(await page.locator('#reopenPdfButton').evaluate(btn => btn.onclick === null), true);
    assert.equal(await page.locator('#downloadFilledClassesButton').evaluate(btn => !!btn.onclick), true);
    await page.evaluate(() => {
      localStorage.setItem('aqua_last_pdf_url', '/jobs/old/matching_report.pdf');
      localStorage.setItem('aqua_last_filled_classes_url', '/jobs/old/classes_filled.csv');
    });
    await page.route('**/api/latest_generation_result', route =>
      route.fulfill({json: {ok: true, has_result: false}}));
    const stale = [];
    page.on('request', request => {
      if (request.url().includes('/jobs/old/')) stale.push(request.url());
    });
    await page.reload();
    await page.waitForFunction(() => !!window.AquaHistory);
    assert.deepEqual(stale, []);
    for (const id of ['reopenPdfButton', 'downloadFilledClassesButton']) {
      assert.equal(await page.locator('#' + id).evaluate(btn => btn.onclick === null && btn.classList.contains('hidden')), true);
    }
    assert.deepEqual(errors, []);
    console.log('Rendered lifecycle checks passed: assignment dialog, cancel, reassign, result reload, history controls.');
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
