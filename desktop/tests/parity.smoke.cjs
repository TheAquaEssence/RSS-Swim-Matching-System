"use strict";

// Source and packaged Electron use identical synthetic scenarios in disposable profiles.
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const os = require("node:os");
const path = require("node:path");
const { _electron: electron } = require("playwright-core");
const { match, separate } = require("./parity/matching.cjs");
const { layouts, inspectReview, correctAndFinalize } = require("./parity/review.cjs");
const { files } = require("./parity/reports.cjs");

async function launch(profile, executablePath, task) {
  const start = performance.now();
  const app = await electron.launch({
    executablePath: executablePath || require("electron"), chromiumSandbox: true,
    args: executablePath ? [] : [path.resolve(__dirname, "..")],
    env: { ...process.env, AQUA_USER_DATA: profile },
  });
  try {
    const page = await app.firstWindow({ timeout: 45000 });
    const errors = [];
    page.on("pageerror", error => errors.push(error.name));
    page.on("console", message => { if (message.text().includes("Content Security Policy")) errors.push("CSP"); });
    await page.locator('footer[data-connection="ready"]').waitFor();
    const ms = Math.round(performance.now() - start);
    const active = await app.evaluate(({ app }) => app.getPath("userData"));
    assert.equal(path.relative(await fs.realpath(active), await fs.realpath(profile)), "");
    assert.equal((await fetch(page.url())).status, 401);
    assert.equal(await page.evaluate(() => fetch("/app.js").then(response => response.status)), 404);
    assert.equal(await page.evaluate(() => [...document.styleSheets].some(
      sheet => sheet.href === location.origin + "/assets/renderer.css" && sheet.cssRules.length > 0)), true);
    const memory = await app.evaluate(({ app }) =>
      app.getAppMetrics().reduce((sum, metric) => sum + metric.memory.workingSetSize, 0));
    const bytes = await page.evaluate(() => [...performance.getEntriesByType("resource")]
      .filter(entry => ["script", "link", "css"].includes(entry.initiatorType))
      .reduce((sum, entry) => sum + entry.decodedBodySize, 0));
    console.log("React", { ms, electronWorkingSetKiB: memory, resourceBytes: bytes });
    page.setDefaultTimeout(15000);
    await page.setViewportSize({ width: 1366, height: 768 });
    const main = page.locator("main");
    const button = name => main.getByRole("button", { name, exact: true });
    const report = () => page.evaluate(async () => (await fetch("/api/weekly")).json());
    const result = await task({ profile, app, page, main, button, report });
    assert.deepEqual(errors, []);
    return result;
  } finally {
    await app.close();
  }
}

// Ignore run identifiers, revisions and elapsed time. Compare decisions, members and review facts.
function decisions(now) {
  return now.slots.map(({ weekdays, start, status, membership, assigned_groups, results, finalized, corrections }) =>
    ({ weekdays, start, status, membership, assigned_groups, results, finalized, corrections }));
}

async function exercise(mode, executablePath) {
  const profile = await fs.mkdtemp(path.join(os.tmpdir(), "aqua-parity-"));
  try {
    const output = await launch(profile, executablePath, async ctx => {
      if (mode === "database") await layouts(ctx, "launch");
      if (mode === "files") return separate(ctx);
      const matched = await match(ctx, mode);
      const before = decisions(matched);
      if (mode !== "database") return { before };
      console.log("Pause, partial failure and retry passed");
      await inspectReview(ctx);
      const final = await correctAndFinalize(ctx, matched);
      console.log("Correction, regeneration and finalization passed");
      return { before, after: decisions(final), files: await files(ctx, final) };
    });
    if (mode === "database") {
      await launch(profile, executablePath, async ctx => {
        await ctx.page.getByRole("navigation", { name: "Matching steps" }).getByRole("button", { name: /Finalize/ }).click();
        await ctx.main.getByText(/They can be downloaded, not changed/).waitFor();
        assert.equal(await ctx.main.getByRole("checkbox").count(), 0);
        await ctx.button("View reports").click();
        const restored = await ctx.report();
        assert.equal(restored.readonly, true);
        assert.deepEqual(decisions(restored), output.after);
        assert.deepEqual((await files(ctx, restored, true)).final, output.files.final);
      });
    }
    return output;
  } finally {
    await fs.rm(profile, { recursive: true, force: true, maxRetries: 5 });
  }
}

async function run() {
  for (const mode of ["database", "files", "v3", "csv", "none", "terms"]) {
    console.log("Checking", mode);
    await exercise(mode);
    console.log("Workflow passed", mode);
  }
}

module.exports = { exercise };
if (require.main === module) run().catch(error => { console.error(error); process.exitCode = 1; });
