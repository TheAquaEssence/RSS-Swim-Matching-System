// Run against a fresh disposable backend with AQUA_SMOKE_URL.
const assert = require("node:assert/strict");
const { chromium } = require("playwright-core");
const example = require("../../backend/tests/fixtures/jackrabbit-v3.json");

async function check() {
  const browser = await chromium.launch({ channel: process.platform === "win32" ? "msedge" : undefined, headless: true });
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.goto(process.env.AQUA_SMOKE_URL);
    const picker = page.locator("#jackrabbitImportFileInput");
    const panel = page.locator("#jackrabbitEvidence");
    async function upload(data) {
      const response = page.waitForResponse("**/api/jackrabbit/import");
      await picker.setInputFiles({
        name: "aqua_essence_jackrabbit_export.json",
        mimeType: "application/json",
        buffer: Buffer.from(JSON.stringify(data)),
      });
      assert.equal((await response).status(), 200);
      await page.locator("#jackrabbitImportButton:not([aria-busy])").waitFor();
    }
    await upload(example);
    assert.equal(await panel.isVisible(), true);
    assert.match(await panel.innerText(), /2 affected records, 3 distinct failures/);
    assert.match(await panel.innerText(), /000102 — Skill Level, Special Needs/);
    assert.match(await page.locator("#jackrabbitImportStatus").innerText(), /unchanged/);
    const next = structuredClone(example);
    next.evidence.retry = null;
    await upload(next);
    assert.match(await panel.innerText(), /summary unavailable/);
    assert.doesNotMatch(await panel.innerText(), /3 distinct failures/);
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
}

check().catch(error => { console.error(error); process.exitCode = 1; });
