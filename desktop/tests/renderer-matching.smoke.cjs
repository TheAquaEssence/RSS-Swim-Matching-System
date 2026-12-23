"use strict";

// Slot selection and matching in source Electron against the real local service and worker, with synthetic records only.
// Build first: npm --prefix renderer run build
// Usage: node desktop/tests/renderer-matching.smoke.cjs [screenshot-folder]
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const os = require("node:os");
const path = require("node:path");
const { _electron: electron } = require("playwright-core");
const { inspectLayout } = require("./layout_inspection.cjs");

const shots = process.argv[2] && path.resolve(process.argv[2]);
const csv = (...rows) => rows.join("\r\n") + "\r\n";
const LESSONS = [
  // id, days, start, end, instructor, program, swimmers
  ["00201", "Mon", "04:00 PM", "04:30 PM", "00301", "RSS", ["00101", "00102"]],
  ["00202", "Mon", "04:00 PM", "04:30 PM", "00301", "RSS", ["00103"]],
  ["00203", "Mon", "04:15 PM", "04:45 PM", "", "RSS", ["00104"]],
  ["00204", "Mon", "04:30 PM", "05:00 PM", "00302", "RSS", ["00105"]],
  ["00205", "Mon", "05:00 PM", "05:30 PM", "", "RSS", ["00106"]],
  ["00206", '"Mon, Wed"', "06:00 PM", "06:30 PM", "", "RSS", ["00107"]],
  ["00207", "Tue", "04:00 PM", "04:30 PM", "", "RSS", ["00108"]],
  ["00208", "Thu", "04:00 PM", "04:30 PM", "", "RSS", ["00109"]],
  ["00209", "Fri", "04:00 PM", "04:30 PM", "", "", ["00110"]],
];
const files = (lessons) => ({
  "jackrabbit_students.csv": csv(
    "Student ID,Student First Name,Student Last Name,Family,Status,DOB,Age,Current Classes,Skill Level,Notes,Special Needs,Notes Capture Status,Special Needs Capture Status",
    ...lessons.flatMap(([, , , , , , ids]) => ids.map((id) => `${id},Swimmer${id},Example,Family,Active,1/1/2018,"8 yrs, 0 mths",Lesson,,,,blank,blank`))),
  "jackrabbit_classes.csv": csv(
    "Class ID,Class,instructor_id,Instructors,Days,Start Time,End Time,Location,Status,Session,Start Date,End Date,Cat 1,Open,Size",
    ...lessons.map(([id, days, start, end, instructor, program, ids]) =>
      `${id},Lesson ${id},${instructor},,${days},${start},${end},Pool,Active,Fall 2026,9/1/2026,12/1/2026,${program},1,${ids.length}`)),
  "jackrabbit_staff.csv": csv("Staff ID,Name,Status,Position,Instructor"),
  "jackrabbit_pairings.csv": csv("swimmer_id,class_id,instructor_id,class_name,session,status",
    ...lessons.flatMap(([id, , , , , , ids]) => ids.map((swimmer) => `${swimmer},${id},,Lesson ${id},,active`))),
});
const bundle = (lessons = LESSONS) => JSON.stringify({
  format: "aqua-essence-jackrabbit-export", format_version: 2, exported_at: "2026-09-01T12:00:00Z",
  exporter: { name: "Jackrabbit Exporter", version: "1.1.0" }, files: files(lessons),
});
const POOL = csv(
  "instructor_id,first_name,last_name,primary_color_id,secondary_color_id,primary_style_id,secondary_style_id,is_team_captain,can_teach_NL,can_teach_babies,can_teach_adults,can_teach_adapted",
  "00301,Synthetic,One,1,2,1,2,0,0,1,1,1", "00302,Synthetic,Two,2,1,2,1,0,0,1,1,1");
const file = (name, text) => ({ name, mimeType: name.endsWith(".json") ? "application/json" : "text/csv", buffer: Buffer.from(text) });

/** Each part has its own app and private profile, so they can run at the same time. */
async function run(part, steps) {
  const profile = await fs.mkdtemp(path.join(os.tmpdir(), "aqua-matching-"));
  if (shots) await fs.mkdir(shots, { recursive: true });
  const application = await electron.launch({
    executablePath: require("electron"),
    args: [path.resolve(__dirname, ".."), "--react-renderer"],
    chromiumSandbox: true,
    env: { ...process.env, AQUA_USER_DATA: profile },
  });
  try {
    const page = await application.firstWindow({ timeout: 45000 });
    page.setDefaultTimeout(8000);
    const problems = [];
    page.on("pageerror", (error) => problems.push(error.message));
    page.on("console", (message) => { if (/Content Security Policy|Warning:/.test(message.text())) problems.push(message.text()); });
    await page.locator('footer[data-connection="ready"]').waitFor();
    const main = page.locator("main");
    const button = (name, scope = main) => scope.getByRole("button", { name, exact: true });
    const choose = (name, value) => page.getByLabel(`${name} input`, { exact: true }).setInputFiles(value);
    const slot = (number) => main.getByRole("checkbox", { name: new RegExp(`^Slot ${number},`) });
    const row = (number) => main.locator(`[data-slot="${number - 1}"]`);
    const available = main.getByRole("checkbox", { name: /instructors are available/ });
    const dialog = page.getByRole("dialog");
    const seen = (text) => main.getByText(text).filter({ visible: true }).first().waitFor();
    const report = () => page.evaluate(async () => (await fetch("/api/weekly")).json());
    const finished = async () => {
      await page.locator("footer progress").waitFor();
      await page.locator("footer progress").waitFor({ state: "detached", timeout: 60000 });
      return report();
    };
    const shot = async (name) => { if (shots) await page.screenshot({ path: path.join(shots, `matching-${name}.png`) }); };
    const layouts = async (name) => {
      for (const [width, height] of [[1440, 900], [1366, 768], [980, 768]]) {
        for (const theme of ["light", "dark"]) {
          await page.setViewportSize({ width, height });
          await page.getByRole("button", { name: `Use ${theme} theme` }).click({ timeout: 300 }).catch(() => {});
          await page.mouse.move(0, 0);
          assert.deepEqual((await page.evaluate(inspectLayout)).problems, [], `${name} ${width} ${theme}`);
          await shot(`${name}-${width}-${theme}`);
        }
      }
      await page.getByRole("button", { name: "Use light theme" }).click();
      await page.setViewportSize({ width: 1366, height: 768 });
    };
    await page.setViewportSize({ width: 1366, height: 768 });
    await steps({ page, main, button, choose, slot, row, available, dialog, seen, report, finished, shot, layouts, profile });
    assert.deepEqual(problems, []);
    assert.equal(await page.locator("style").count(), 0);
    console.log(`Slot matching passed: ${part}`);
  } catch (error) {
    if (shots) await application.windows()[0]?.screenshot({ path: path.join(shots, `matching-${part}-failure.png`) }).catch(() => {});
    throw error;
  } finally {
    await application.close();
    await fs.rm(profile, { recursive: true, force: true, maxRetries: 5 });
  }
}

async function bundleSlots({ page, main, button, choose, slot, row, available, dialog, seen, report, finished, shot, layouts }) {
  // Import a bundle with staggered starts, a recurring booking and one held slot.
  await choose("Choose Jackrabbit bundle", file("export.json", bundle()));
  await choose("Choose available instructors", file("pool.csv", POOL));
  await button("Check files").click();
  await button("Select slots").waitFor();
  await main.getByRole("button", { name: /^Confirm starts…/ }).click();
  await dialog.getByRole("checkbox").first().check();
  await dialog.getByRole("button", { name: /^Confirm/ }).click();
  await dialog.waitFor({ state: "detached" });
  await button("Select slots").click();
  const slots = (await report()).slots;
  const at = (id) => slots.findIndex(({ membership }) => membership && id in membership) + 1;
  const [first, quarter, half, five, recurring, tuesday, thursday] =
    ["00201", "00203", "00204", "00205", "00206", "00207", "00208"].map(at);
  await seen("Monday and Wednesday");
  await seen("1 slot held until Import is complete");
  assert.equal(await button("Check selection").getAttribute("aria-disabled"), "true");

  // Overlap is decided by lesson time. Touching lessons stay available.
  await slot(first).check();
  assert.equal(await slot(quarter).isDisabled(), true);
  await seen(`Overlaps slot ${first}`);
  assert.equal(await slot(half).isEnabled(), true);
  await slot(half).check();

  // Nothing is chosen in advance, and each slot needs its own answer.
  assert.equal(await main.locator('input[type="radio"]:checked').count(), 0);
  await main.getByLabel("Keep all 2", { exact: true }).check();
  await seen("Also kept for booking 00202. Reassign one of them.");
  assert.equal(await button("Check selection").getAttribute("aria-disabled"), "true");
  await main.getByLabel("Reassign this assignment").check();
  await button("Check selection").click();
  await seen("0 kept, 1 to reassign, 2 cannot be kept.");
  assert.equal(await available.isDisabled(), true);
  await layouts("conflict");
  await main.getByLabel("Booking 00202", { exact: true }).selectOption("reassign");
  await button("Check selection").click();
  await seen("1 kept, 2 to reassign.");
  const chosen = `${first} and ${half}`;
  assert.equal(await button(`Match slots ${chosen}`).getAttribute("aria-disabled"), "true");
  await available.check();
  await layouts("ready");

  // Data saved after the confirmation needs another check and confirmation.
  await page.evaluate(() => { location.hash = ""; });
  await choose("Update saved history…", file("history.csv", csv("swimmer_id,instructor_id,session,num_sessions", "00101,00301,Spring,4")));
  await button("Save 1 relationship…").click();
  await dialog.getByRole("button", { name: "Save 1 relationship", exact: true }).click();
  await dialog.waitFor({ state: "detached" });
  await page.evaluate(() => { location.hash = "slots"; });
  await seen("Saved data changed after these files were checked.");
  assert.equal(await available.isChecked(), false);
  await button("Check selection").click();
  await available.check();
  await button(`Match slots ${chosen}`).click();
  let now = await finished();
  assert.deepEqual([now.slots[first - 1].exported, now.slots[half - 1].exported, now.slots[quarter - 1].exported], [true, true, false]);
  assert.equal(now.slots[first - 1].results["00201"].instructor, "00301");
  assert.notEqual(now.slots[first - 1].results["00202"].instructor, "00301");
  await row(first).getByText("2 of 2 assigned").waitFor();
  assert.equal(await slot(quarter).isDisabled(), true);
  const done = JSON.stringify(now.slots[first - 1]);

  // Stop between slots. Finished work stays, and the rest needs a new check and confirmation.
  await page.waitForTimeout(5000); // The service allows one run every five seconds.
  for (const number of [five, recurring, tuesday, thursday]) await slot(number).check();
  await button("Check selection").click();
  await available.check();
  await main.getByRole("button", { name: /^Match slots/ }).click();
  await page.locator("footer").getByText(/^Matching slot/).waitFor();
  await page.locator("footer").getByRole("button", { name: "Stop after this slot" }).click();
  await page.locator("footer").getByText(/^Finishing slot/).waitFor();
  await shot("stopping");
  await page.reload(); // The service finishes the active slot, before or after the page returns.
  await page.waitForFunction(async () => (await (await fetch("/api/weekly")).json()).phase === "paused");
  await page.locator("footer progress").waitFor({ state: "detached" });
  now = await report();
  assert.equal(now.phase, "paused");
  const waiting = now.slots.filter(({ status }) => status === "ready").length;
  assert.ok(waiting > 0 && waiting < 4, `${waiting} slots waiting`);
  assert.equal(JSON.stringify(now.slots[first - 1]), done);
  await page.evaluate(() => { location.hash = "slots"; });
  await seen(new RegExp(`^${waiting} slots? not started`));
  assert.equal(await main.locator("[data-slot] input:checked").count(), waiting);
  await shot("stopped");
  const refused = await page.evaluate(async ({ id }) => (await fetch(`/api/weekly/${id}/run`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ confirmed: true, revision: "0".repeat(32) }),
  })).status, now);
  assert.equal(refused, 409);
  await page.waitForTimeout(4000);
  await button("Check selection").click();
  await available.check();
  await main.getByRole("button", { name: /^Match slot/ }).click();
  now = await finished();
  assert.equal(now.phase, "finished");
  assert.equal(now.slots.filter(({ exported }) => exported).length, 6);
  assert.equal(JSON.stringify(now.slots[first - 1]), done);
  await button("Review results").waitFor();
  await layouts("finished");
}

async function separateFiles({ page, main, button, choose, available, seen, report, shot, layouts, profile }) {
  // A checked bundle stays open behind the separate files.
  await choose("Choose Jackrabbit bundle", file("export.json", bundle()));
  await choose("Choose available instructors", file("pool.csv", POOL));
  await button("Check files").click();
  await button("Select slots").waitFor();
  const open = await report();

  // One slot from separate files. The service lists the assignments before matching.
  await page.getByLabel("Import from").selectOption("files");
  await choose("Fill from a Jackrabbit bundle…", file("aqua_essence_jackrabbit_export.json", bundle(LESSONS.slice(0, 2))));
  await button("Change class list file").waitFor();
  const picked = path.join(profile, "pool.csv");
  await fs.writeFile(picked, POOL);
  await page.evaluate(async (selected_path) => {
    const send = (url, body) => fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    await send("/api/pick_file", { purpose: "instructors", selected_path });
    await send("/api/settings/use_db_instructors", { enabled: false });
  }, picked);
  await page.getByLabel("Teaching history", { exact: true }).selectOption("none");
  await seen(/^2 instructors/);
  await button("Select slots").click();
  await seen("Match one slot");
  await available.check();
  await button("Match slot").click();
  await main.getByLabel("Booking 00201", { exact: true }).selectOption("reassign");
  await main.getByLabel("Booking 00202", { exact: true }).selectOption("keep");
  await layouts("files");
  await page.waitForTimeout(3000);
  await button("Match slot").click();
  await seen(/^Last result: 2 of 2 bookings assigned/);
  const single = await page.evaluate(async () => (await fetch("/api/latest_generation_result")).json());
  const taught = Object.fromEntries(single.matches.map(({ class_id, instructor_id }) => [class_id, instructor_id]));
  assert.deepEqual(taught, { "00201": "00302", "00202": "00301" });
  await shot("files-finished");

  await page.evaluate(() => { location.hash = ""; });
  await page.getByLabel("Import from").selectOption("bundle");
  await button("Select slots").click();
  await seen("Select the slots to match together.");
  assert.deepEqual(await report(), open);
}

Promise.all([run("bundle", bundleSlots), run("files", separateFiles)]).catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
