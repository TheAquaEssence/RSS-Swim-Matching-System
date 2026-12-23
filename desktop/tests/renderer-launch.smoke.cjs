"use strict";

// Source Electron only. No development server or pre-existing application data.
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const os = require("node:os");
const path = require("node:path");
const { _electron: electron } = require("playwright-core");

async function launch(profile, preview) {
  const start = performance.now();
  const application = await electron.launch({
    executablePath: require("electron"),
    args: [path.resolve(__dirname, ".."), ...(preview ? [] : ["--legacy-renderer"])],
    chromiumSandbox: true,
    env: { ...process.env, AQUA_USER_DATA: profile },
  });
  try {
    const page = await application.firstWindow({ timeout: 45000 });
    if (preview) {
      await page.locator('footer[data-connection="ready"]').waitFor();
    } else {
      await page.locator("#matchingNavLink").waitFor();
      await page.locator("#hostStatusText").filter({ hasText: "Host: online" }).waitFor({ state: "attached" });
    }
    const elapsed = Math.round(performance.now() - start);
    assert.equal(application.windows().length, 1);
    assert.equal(await application.evaluate(({ app }) => app.getPath("userData")), profile);
    assert.match(page.url(), /^http:\/\/127\.0\.0\.1:\d+\/$/);
    const preferences = await application.evaluate(({ BrowserWindow }) => {
      const { sandbox, contextIsolation, nodeIntegration } =
        BrowserWindow.getAllWindows()[0].webContents.getLastWebPreferences();
      return { sandbox, contextIsolation, nodeIntegration };
    });
    assert.deepEqual(preferences, { sandbox: true, contextIsolation: true, nodeIntegration: false });
    assert.equal(await page.evaluate(() => typeof window.AquaDesktop.dialogs.openInputFile), "function");
    assert.equal((await fetch(page.url())).status, 401);
    if (preview) {
      assert.equal(await page.locator("#matchingNavLink").count(), 0);
      assert.equal(await page.evaluate(() => [...performance.getEntriesByType("resource")]
        .every(({ name }) => new URL(name).origin === location.origin)), true);
      const focused = () => page.evaluate(() => document.activeElement.textContent.trim());
      assert.equal(await page.locator('[aria-current="step"]').textContent(), "1Import");
      assert.equal(await page.locator("h1:visible").textContent(), "Import files");
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
      await page.keyboard.press("Tab");
      assert.equal(await focused(), "Skip to main content");
      await page.keyboard.press("Enter");
      await page.keyboard.press("Tab");
      assert.equal(await focused(), "Check files");
      await page.getByRole("button", { name: "Tools" }).press("Enter");
      await page.getByRole("menuitem", { name: "Return to the original app…" }).press("Enter");
      await page.getByRole("dialog", { name: "Return to the original app" }).waitFor();
      await page.keyboard.press("Escape");
      await page.getByRole("dialog").waitFor({ state: "detached" });
      assert.equal(await focused(), "Tools");
      assert.equal(await page.locator("style").count(), 0);
    }
    console.log(preview ? "Preview" : "Legacy", elapsed, "ms");
  } finally {
    await application.close();
  }
}

async function main() {
  const profile = await fs.mkdtemp(path.join(os.tmpdir(), "aqua-renderer-"));
  try {
    await launch(profile, false);
    await launch(profile, true);
    await launch(profile, false);
  } finally {
    await fs.rm(profile, { recursive: true, force: true, maxRetries: 5 });
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
