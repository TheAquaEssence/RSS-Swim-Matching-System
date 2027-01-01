// Manual rendered check against a synthetic backend prepared by roster_support.ready_run.
const { chromium } = require('playwright-core');
const assert = require('node:assert/strict');

async function expectStep(page, state, current) {
  const workflow = page.locator('#matchingWorkflow');
  await page.locator(`#matchingWorkflow[data-state="${state}"]`).waitFor();
  assert.deepEqual(await workflow.locator('[aria-current]').evaluateAll(steps =>
    steps.map(step => [step.dataset.step, step.getAttribute('aria-current')])), [[current, 'step']]);
  const markers = await workflow.locator('[data-step] > span').evaluateAll(elements =>
    elements.map(marker => [marker.parentElement.dataset.step, getComputedStyle(marker).backgroundColor]));
  const active = markers.find(([step]) => step === current)[1];
  const inactive = markers.filter(([step]) => step !== current).map(([, color]) => color);
  assert.equal(inactive[0], inactive[1]);
  assert.notEqual(active, inactive[0]);
}

const noResult = route => route.fulfill({json: {ok: true, has_result: false}});
const latestResultUrl = '**/api/latest_generation_result';
const generateUrl = '**/api/generate';

async function expectStatus(page, state, message) {
  await page.locator(`#generationFeedback[data-state="${state}"]`).waitFor();
  assert.equal(await page.locator('#generationStatus').innerText(), message);
}

async function checkLifecycle(browser, theme) {
  const page = await browser.newPage({colorScheme: theme, viewport: {width: 800, height: 600}});
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  try {
    // Start in Sources even if the other theme has already generated a result.
    await page.route(latestResultUrl, noResult, {times: 1});
    const initialResult = page.waitForResponse(latestResultUrl);
    await page.goto(process.env.AQUA_SMOKE_URL);
    await initialResult;
    await page.waitForFunction(expected => document.documentElement.dataset.theme === expected, theme);
    await expectStep(page, 'sources', 'sources');

    // Only explicit clock advances should count toward elapsed time, even on a slow solver.
    const start = Date.now();
    await page.clock.install({time: start});
    await page.clock.pauseAt(start + 60_000);

    let release;
    const pending = new Promise(resolve => { release = resolve; });
    let requests = 0;
    page.on('request', request => {
      if (request.url().endsWith('/api/generate')) requests += 1;
    });
    await page.route(generateUrl, async route => {
      await pending;
      await route.continue();
    }, {times: 1});
    const generate = page.locator('#generateButton');
    await generate.click();
    await expectStep(page, 'generating', 'generate');
    await expectStatus(page, 'generating', 'Matching request in progress…');
    assert.equal(await page.locator('#matchingView #generationStatus').isVisible(), true);
    const elapsed = page.locator('#generationElapsed');
    assert.equal(await elapsed.innerText(), 'Elapsed 0:00');
    await page.clock.fastForward(2200);
    assert.equal(await elapsed.innerText(), 'Elapsed 0:02');
    assert.equal(await generate.isDisabled(), true);
    await generate.dispatchEvent('click');
    assert.equal(requests, 1);
    release();

    const dialog = page.getByRole('dialog', {name: 'Existing instructor assignments'});
    const cancel = dialog.getByRole('button', {name: 'Cancel', exact: true});
    await dialog.waitFor();
    assert.match(await dialog.innerText(), /00301/);
    await expectStep(page, 'assignment-choice', 'sources');
    const paused = await elapsed.innerText();
    await page.clock.fastForward(4000);
    assert.equal(await elapsed.innerText(), paused);
    await cancel.click();
    await page.getByText('Matching cancelled. Existing assignments were not changed.', {exact: true}).waitFor();
    await expectStep(page, 'cancelled', 'sources');
    assert.equal(await page.locator('#resultsNavLink').getAttribute('aria-disabled'), 'true');

    await generate.click();
    await dialog.waitFor();
    let confirm;
    const confirming = new Promise(resolve => { confirm = resolve; });
    await page.route(generateUrl, async route => {
      await confirming;
      await route.continue();
    }, {times: 1});
    await dialog.getByRole('button', {name: 'Reassign instructors', exact: true}).click();
    await expectStatus(page, 'generating', 'Matching request in progress…');
    assert.equal(await elapsed.innerText(), 'Elapsed 0:00');
    await page.clock.fastForward(2100);
    confirm();
    await page.locator('#results-body tr').first().waitFor();
    await expectStatus(page, 'succeeded', 'Matching result ready.');
    assert.equal(await page.locator('#results-section #generationStatus').isVisible(), true);
    const finished = await elapsed.innerText();
    assert.equal(finished, 'Elapsed 0:02');
    await page.clock.fastForward(3100);
    assert.equal(await elapsed.innerText(), finished);
    const count = await page.locator('#results-body tr').count();
    await page.locator('#matchingNavLink').click();
    await expectStep(page, 'succeeded', 'review');

    await page.route(generateUrl, route => route.fulfill({
      status: 422, json: {ok: false, error_kind: 'invalid_input', error: 'Synthetic invalid input'},
    }), {times: 1});
    await generate.click();
    await page.getByText('Synthetic invalid input', {exact: true}).waitFor();
    await expectStep(page, 'failed', 'sources');
    await expectStatus(page, 'failed', 'Matching attempt failed.');
    assert.equal(await page.locator('#results-body tr').count(), count);

    await page.route(generateUrl, route => route.fulfill({
      status: 500, json: {ok: false, error_kind: 'solver_timeout', error: 'Solver timed out'},
    }), {times: 1});
    await generate.click();
    await expectStep(page, 'timed-out', 'sources');
    await expectStatus(page, 'timed-out', 'Matching worker timed out.');
    assert.equal(await elapsed.innerText(), 'Elapsed 0:00');

    await page.route(generateUrl, route => route.abort('aborted'), {times: 1});
    await generate.click();
    await expectStatus(page, 'unconfirmed', 'Matching result could not be confirmed.');
    assert.match(await page.locator('#output').innerText(), /worker may still be running/);

    // The backend enforces a five-second generation limit.
    await page.waitForTimeout(5100);
    await generate.click();
    await cancel.click();
    await expectStep(page, 'cancelled', 'sources');
    await page.locator('#resultsNavLink').click();
    await page.locator('#results-body tr').first().waitFor();
    assert.equal(await page.locator('#results-body tr').count(), count);

    await page.clock.resume();
    await page.reload();
    await page.locator('#results-body tr').first().waitFor();
    assert.equal(await page.locator('#results-body tr').count(), count);
    await page.locator('#matchingNavLink').click();
    await expectStep(page, 'recovered', 'review');
    await expectStatus(page, 'recovered', 'Previous matching result restored.');
    assert.equal(await elapsed.isHidden(), true);
    assert.deepEqual(errors, []);
  } finally {
    await page.close();
  }
}

async function checkRecoveredArtifacts(browser) {
  const page = await browser.newPage({viewport: {width: 1280, height: 800}});
  try {
    await page.goto(process.env.AQUA_SMOKE_URL);
    await expectStep(page, 'recovered', 'review');
    await page.locator('#dataSettingsNavLink').click();
    await page.locator('#historyBrowseButton').waitFor();
    // A one-run history CSV is released after matching, so the button can already be hidden.
    const clearHistory = page.locator('#historyClearButton');
    if (await clearHistory.isVisible()) await clearHistory.click();
    await page.waitForFunction(() => document.getElementById('historyFileMeta').textContent === 'No file selected');
    // Reviewed jobs use the review reports. Original worker downloads would be stale.
    for (const id of ['reopenPdfButton', 'downloadFilledClassesButton']) {
      assert.equal(await page.locator('#' + id).evaluate(btn => btn.onclick === null && btn.classList.contains('hidden')), true);
    }
    assert.equal(await page.getByText('Review bookings and preview alternatives', {exact: true}).count(), 1);
    // Older jobs without booking review can lack an optional export.
    await page.evaluate(async () => {
      const result = await (await fetch('/api/latest_generation_result')).json();
      delete result.summary.assigned_bookings;
      delete result.result_files.pdf;
      renderResults(result);
    });
    assert.equal(await page.locator('#reopenPdfButton').evaluate(btn => btn.onclick === null), true);
    assert.equal(await page.locator('#downloadFilledClassesButton').evaluate(btn => !!btn.onclick), true);
    await page.evaluate(() => {
      localStorage.setItem('aqua_last_pdf_url', '/jobs/old/matching_report.pdf');
      localStorage.setItem('aqua_last_filled_classes_url', '/jobs/old/classes_filled.csv');
    });
    await page.route(latestResultUrl, noResult);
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
  } finally {
    await page.close();
  }
}

(async () => {
  assert.ok(process.env.AQUA_SMOKE_URL, 'Set AQUA_SMOKE_URL to an isolated synthetic backend');
  const browser = await chromium.launch({channel: process.platform === 'win32' ? 'msedge' : undefined, headless: true});
  try {
    for (const theme of ['dark', 'light']) await checkLifecycle(browser, theme);
    await checkRecoveredArtifacts(browser);
    console.log('Rendered lifecycle checks passed in both themes: workflow, status, elapsed time, retries and recovery.');
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
