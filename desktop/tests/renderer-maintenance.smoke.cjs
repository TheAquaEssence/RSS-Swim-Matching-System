"use strict";

// Maintenance, explanations and recovered results in source Electron, with synthetic records only.
// Build first: npm --prefix renderer run build. Usage: node desktop/tests/renderer-maintenance.smoke.cjs [screenshot-folder]
// Every file it edits is a copy inside a temporary profile.
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const fs = require("node:fs/promises");
const os = require("node:os");
const path = require("node:path");
const { _electron: electron } = require("playwright-core");
const { inspectLayout } = require("./layout_inspection.cjs");

const ROOT = path.resolve(__dirname, "../..");
const shots = require.main === module && process.argv[2] && path.resolve(process.argv[2]);
const TOOLS = ["Prior results", "Explanations", "Instructor profiles", "Instructor file", "Swimmer details", "Assessments",
  "Teaching history", "Rankings", "Reference tables", "Settings"];
const PROFILES = [
  "instructor_id,first_name,last_name,primary_color_id,secondary_color_id,primary_style_id,secondary_style_id,"
    + "is_team_captain,can_teach_babies,can_teach_adults,can_teach_adapted",
  "0901,Ada,Synthetic,1,2,3,4,0,1,1,",
  "901,Bo,Synthetic,2,3,4,5,0,0,1,1", "",
].join("\n");

async function launchApp(executablePath, profile, run) {
  const application = await electron.launch({
    executablePath: executablePath || require("electron"), args: executablePath ? [] : [path.resolve(__dirname, "..")],
    chromiumSandbox: true, env: { ...process.env, AQUA_USER_DATA: profile },
  });
  try {
    const page = await application.firstWindow({ timeout: 45000 });
    const active = await application.evaluate(({ app }) => app.getPath("userData"));
    assert.equal(path.relative(await fs.realpath(active), await fs.realpath(profile)), "");
    page.setDefaultTimeout(executablePath ? 30000 : 8000);
    const errors = [];
    // The browser logs each failed request. This test causes those on purpose. Policy and script errors still count.
    page.on("console", (message) => {
      if (message.type() === "error" && !message.text().startsWith("Failed to load resource:")) errors.push(message.text());
    });
    page.on("pageerror", (error) => errors.push(error.message));
    await page.locator('footer[data-connection="ready"]').waitFor({ timeout: 20000 });
    await run(page, application);
    assert.equal(await page.locator("style").count(), 0, "a style element was injected");
    assert.deepEqual(errors, []);
  } finally {
    await application.close();
  }
}

// Import and matching belong to other steps, so this prepares them through the same local service.
const post = (page, url, body) => page.evaluate(async ([to, value]) => {
  const response = await fetch(to, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(value) });
  return { status: response.status, body: await response.json() };
}, [url, body]);

const button = (page, name) => page.getByRole("button", { name, exact: typeof name === "string" });
const announced = (page, text) => page.locator("[data-announcer]").filter({ hasText: text }).first().waitFor({ state: "attached" });

async function openTool(page, name) {
  await button(page, "Tools").focus();
  await page.keyboard.press("Enter");
  await page.getByRole("menuitem", { name, exact: true }).press("Enter");
  await page.locator("h1:visible").filter({ hasText: name }).waitFor();
  assert.equal(await page.evaluate(() => document.activeElement.textContent), name, "the page heading did not take focus");
}

async function checkLayouts(page) {
  let lowest = Infinity;
  for (const theme of ["light", "dark"]) {
    const toggle = button(page, `Use ${theme} theme`);
    if (await toggle.count()) await toggle.click();
    for (const [width, height] of [[1366, 768], [980, 768]]) {
      await page.setViewportSize({ width, height });
      for (const name of TOOLS) {
        await openTool(page, name);
        await page.getByText(/^Loading/).filter({ visible: true }).first().waitFor({ state: "detached" });
        if (await page.locator("aside:visible").count()) await button(page, "Close details").press("Enter");
        const record = page.locator('[class*="_records_"] button:visible').first();
        const states = await record.count() ? ["list", "record"] : ["list"];
        for (const state of states) {
          if (state === "record") {
            await record.press("Enter");
            await page.getByText(/^Loading/).filter({ visible: true }).first().waitFor({ state: "detached" });
          }
          await page.mouse.move(0, 0);
          const { problems, lowest: contrast } = await page.evaluate(inspectLayout);
          if (shots) await page.screenshot({ path: path.join(shots, `${name.replaceAll(" ", "-").toLowerCase()}-${state}-${width}-${theme}.png`) });
          const squeezed = await page.evaluate(() => [...document.querySelectorAll('[class*="_recordDetail_"], td')]
            .filter((element) => element.checkVisibility() && element.textContent.length > 12 && element.clientWidth < 60)
            .map((element) => element.textContent));
          problems.push(...squeezed.map((text) => `squeezed: ${text}`));
          assert.deepEqual(problems, [], `${name} ${state} ${width} ${theme}`);
          lowest = Math.min(lowest, contrast);
        }
        if (states.length > 1) {
          await page.keyboard.press("Escape");
          await page.locator("aside:visible").waitFor({ state: "detached" });
          assert.equal(await record.evaluate((element) => element === document.activeElement), true, `${name} lost its place`);
        }
      }
    }
  }
  // 1366 pixels at 200% scaling. Panels replace the list and nothing scrolls sideways.
  await page.setViewportSize({ width: 683, height: 384 });
  for (const name of TOOLS) {
    await openTool(page, name);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true, `${name} at 200%`);
  }
  await page.setViewportSize({ width: 1366, height: 768 });
  console.log("Ten views in both themes at three widths. Lowest text contrast", lowest.toFixed(2));
}

async function checkProfiles(page) {
  await openTool(page, "Instructor profiles");
  await page.locator('input[aria-label="Import profiles…"]').setInputFiles({ name: "staff.csv", mimeType: "text/csv", buffer: Buffer.from(PROFILES) });
  await button(page, "Save 2 profiles").press("Enter");
  const ada = button(page, /Ada Synthetic 0901/);
  await ada.press("Enter");
  await page.getByRole("group", { name: "Adapted needs" }).getByLabel("No", { exact: true }).press("Space");

  // A lost reply cannot tell whether the save happened, and the draft stays.
  await page.route("**/api/instructors/0901", (route) => route.abort());
  await button(page, "Save profile").press("Enter");
  await page.getByRole("alert").filter({ hasText: "Could not confirm the result" }).waitFor();
  await page.unroute("**/api/instructors/0901");

  // Another writer, such as the original app, changes the same profile first.
  const other = await page.evaluate(async () => (await fetch("/api/instructors/0901", {
    method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ last_name: "Changed" }) })).status);
  assert.equal(other, 200);
  await button(page, "Save profile").press("Enter");
  await page.getByRole("alert").filter({ hasText: "changed after you opened it" }).waitFor();
  await page.keyboard.press("Escape");
  await page.getByRole("dialog", { name: "Discard unsaved changes?" }).waitFor();
  await page.keyboard.press("Escape");
  await button(page, "Reload saved data").press("Enter");
  await button(page, "Discard changes").press("Enter");
  await page.getByRole("complementary", { name: "Ada Changed" }).waitFor();
  await page.getByRole("group", { name: "Adapted needs" }).getByLabel("No", { exact: true }).press("Space");
  await button(page, "Save profile").press("Enter");
  await announced(page, "Profile saved.");
  assert.equal(await page.evaluate(() => history.state.unsaved), false);
  console.log("Profile import, lost reply, outdated edit, discard and save");
}

async function checkReferences(page) {
  await openTool(page, "Reference tables");
  await button(page, /^Blue/).press("Enter");
  await page.getByLabel("Color name").fill("Blue renamed");
  await button(page, "Save colors").press("Enter");
  await announced(page, "Colors saved.");
  await openTool(page, "Rankings");
  await button(page, "Move Blue renamed down").press("Enter");
  assert.equal(await page.evaluate(() => document.activeElement.getAttribute("aria-label")), "Move Blue renamed down");
  await page.keyboard.press("Tab");
  await button(page, "Save color rankings").press("Enter");
  await announced(page, "Rankings saved.");
  console.log("Reference edit and keyboard ranking");
}

async function checkSettings(page, application, profile) {
  await openTool(page, "Settings");
  const dialog = (result) => application.evaluate(({ dialog: native }, value) => {
    native.showOpenDialog = async () => value;
  }, result);
  await dialog({ canceled: true, filePaths: [] });
  await button(page, "Choose styles file").press("Enter");
  await page.waitForFunction(() => !document.querySelector('[aria-label="Choose styles file"]').ariaDisabled);
  assert.equal(await button(page, "Use the default styles file").count(), 0);
  const chosen = path.join(profile, "chosen styles.csv");
  await fs.copyFile(path.join(ROOT, "data/source/instructor_styles.csv"), chosen);
  await dialog({ canceled: false, filePaths: [chosen] });
  await button(page, "Choose styles file").press("Enter");
  if (process.platform === "win32") {
    await button(page, "Use the default styles file").press("Enter");
    await announced(page, "Styles file reset.");
  } else {
    // The bridge contract accepts only Windows paths, so a path from this system must change nothing.
    await page.getByRole("alert").waitFor();
    assert.equal(await button(page, "Use the default styles file").count(), 0);
  }

  // A selected file that disappears is reported. The rest of the app stays usable.
  const lost = path.join(profile, "lost.csv");
  await fs.copyFile(path.join(ROOT, "data/source/instructor_styles.csv"), lost);
  assert.equal((await post(page, "/api/pick_file", { purpose: "instructor_styles", selected_path: lost })).status, 200);
  await fs.rm(lost);
  await openTool(page, "Reference tables");
  await page.getByRole("combobox", { name: "Table" }).selectOption("instructor_styles");
  await page.getByRole("alert").filter({ hasText: "Could not load styles" }).waitFor();
  assert.equal((await post(page, "/api/reset_file", { purpose: "instructor_styles" })).status, 200);
  await button(page, "Try again").press("Enter");
  await button(page, /Technique Driven/).waitFor();
  await page.getByRole("combobox", { name: "Table" }).selectOption("personality_colors");
  console.log("Native file dialog and a missing source");
}

async function checkDownload(page, application, folder) {
  const target = path.join(folder, "saved assignments.csv");
  await application.evaluate(({ dialog }, filePath) => {
    dialog.showSaveDialog = async () => ({ canceled: false, filePath });
  }, target);
  await openTool(page, "Prior results");
  await page.getByRole("link", { name: "Download assignments CSV" }).press("Enter");
  for (let tries = 0; ; tries += 1) {
    const text = await fs.readFile(target, "utf8").catch(() => "");
    if (text.includes("\n")) break;
    assert.ok(tries < 50, "the download was not saved");
    await new Promise((resolve) => { setTimeout(resolve, 100); });
  }
  console.log("Native save dialog");
}

/** Everything saved above is there after a restart, wherever the data folder now is. */
async function checkSaved(page) {
  await openTool(page, "Instructor profiles");
  await button(page, /Ada Changed 0901/).waitFor();
  await button(page, /Bo Synthetic 901/).waitFor();
  await openTool(page, "Reference tables");
  await button(page, /^Blue renamed/).waitFor();
  await openTool(page, "Rankings");
  await page.getByRole("list").filter({ hasText: "Blue renamed" }).waitFor();
  await openTool(page, "Prior results");
  await page.getByRole("heading", { name: "Latest single slot" }).waitFor();
  await button(page, "Open explanations").press("Enter");
  await page.getByRole("list", { name: "Explained bookings" }).getByRole("button").first().press("Enter");
  await page.getByRole("complementary").getByRole("table", { name: "Other instructors" }).or(
    page.getByRole("region", { name: "Other instructors" })).first().waitFor();
}

async function main(executablePath) {
  const launch = (profile, run) => launchApp(executablePath, profile, run);
  const tracked = () => execFileSync("git", ["status", "--porcelain", "--", "data", "examples"], { cwd: ROOT, encoding: "utf8" });
  const before = tracked();
  const folder = await fs.mkdtemp(path.join(os.tmpdir(), "aqua-renderer-maintenance-"));
  const profile = path.join(folder, "first");
  const moved = path.join(folder, "moved");
  const inputs = path.join(folder, "inputs");
  if (shots) await fs.mkdir(shots, { recursive: true });
  await fs.cp(path.join(ROOT, "examples/demo/matching"), inputs, { recursive: true });
  try {
    await launch(profile, async (page) => {
      for (const purpose of ["classes", "swimmers", "instructors", "historical_pairings"]) {
        const picked = await post(page, "/api/pick_file", { purpose, selected_path: path.join(inputs, `${purpose}.csv`) });
        assert.equal(picked.status, 200, JSON.stringify(picked.body));
      }
      const matched = await post(page, "/api/generate", {});
      assert.equal(matched.status, 200);
      await checkProfiles(page);
      await checkReferences(page);
      await checkLayouts(page);
    });
    await launch(profile, async (page, application) => {
      await checkSaved(page);
      await checkDownload(page, application, folder);
      await checkSettings(page, application, folder);
    });
    console.log("Restart kept profiles, references, rankings and the latest result");
    await fs.rename(profile, moved);
    await launch(moved, checkSaved);
    await assert.rejects(fs.access(profile), "the old location was written again");
    console.log("Moved data folder");
    assert.equal(tracked(), before, "a tracked file changed");
  } finally {
    await fs.rm(folder, { recursive: true, force: true, maxRetries: 5 });
  }
}

module.exports = { checkMaintenance: main };
if (require.main === module) main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
