"use strict";

// Source Electron only. Each renderer starts from identical synthetic inputs in a different empty profile.
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const os = require("node:os");
const path = require("node:path");
const { _electron: electron } = require("playwright-core");
const { match, separate } = require("./parity/matching.cjs");
const { layouts, inspectReview, correctAndFinalize } = require("./parity/review.cjs");
const { files } = require("./parity/reports.cjs");

async function launch(profile, react, task) {
  const start = performance.now();
  const app = await electron.launch({
    executablePath: require("electron"), chromiumSandbox: true,
    args: [path.resolve(__dirname, ".."), ...(react ? [] : ["--legacy-renderer"])],
    env: { ...process.env, AQUA_USER_DATA: profile },
  });
  try {
    const page = await app.firstWindow({ timeout: 45000 });
    const errors = [];
    page.on("pageerror", error => errors.push(error.name));
    page.on("console", message => { if (message.text().includes("Content Security Policy")) errors.push("CSP"); });
    if (react) await page.locator('footer[data-connection="ready"]').waitFor();
    else await page.locator("#hostStatusText").filter({ hasText: "Host: online" }).waitFor({ state: "attached" });
    const ms = Math.round(performance.now() - start);
    assert.equal(await app.evaluate(({ app }) => app.getPath("userData")), profile);
    const memory = await app.evaluate(({ app }) =>
      app.getAppMetrics().reduce((sum, metric) => sum + metric.memory.workingSetSize, 0));
    const bytes = await page.evaluate(() => [...performance.getEntriesByType("resource")]
      .filter(entry => ["script", "link", "css"].includes(entry.initiatorType))
      .reduce((sum, entry) => sum + entry.decodedBodySize, 0));
    console.log(react ? "React" : "Legacy", { ms, electronWorkingSetKiB: memory, resourceBytes: bytes });
    page.setDefaultTimeout(15000);
    await page.setViewportSize({ width: 1366, height: 768 });
    const main = page.locator("main");
    const button = name => main.getByRole("button", { name, exact: true });
    const report = () => page.evaluate(async () => (await fetch("/api/weekly")).json());
    const result = await task({ profile, react, app, page, main, button, report });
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

async function exercise(react, mode) {
  const profile = await fs.mkdtemp(path.join(os.tmpdir(), "aqua-parity-"));
  try {
    const output = await launch(profile, react, async ctx => {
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
      // Always relaunch with the rollback switch, including rollback from the preview.
      await launch(profile, false, async ctx => {
        await ctx.page.locator("#weeklyNavLink").press("Enter");
        await ctx.page.locator("#reviewNotice").filter({ hasText: /Read only/ }).waitFor();
        const restored = await ctx.report();
        assert.equal(restored.readonly, true);
        assert.deepEqual(decisions(restored), output.after);
        assert.equal(await ctx.page.locator("#reviewActions button").count(), 0);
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
    const legacy = await exercise(false, mode);
    const preview = await exercise(true, mode);
    assert.deepEqual(preview, legacy, `Renderer mismatch: ${mode}`);
    console.log("Parity passed", mode);
  }
}

run().catch(error => { console.error(error); process.exitCode = 1; });
