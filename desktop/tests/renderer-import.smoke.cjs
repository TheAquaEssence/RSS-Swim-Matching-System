"use strict";

// Guided import in source Electron against the real local service, with synthetic records only.
// Build first: npm --prefix renderer run build
// Usage: node desktop/tests/renderer-import.smoke.cjs [screenshot-folder]
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const os = require("node:os");
const path = require("node:path");
const { _electron: electron } = require("playwright-core");

const shots = process.argv[2] && path.resolve(process.argv[2]);
const csv = (...rows) => rows.join("\r\n") + "\r\n";
const HISTORY = "swimmer_id,instructor_id,session,num_sessions";
const student = (id, name, capture = "blank") =>
  `${id},${name},Example,Family,Active,1/1/2018,"8 yrs, 0 mths",Lesson,,,,blank,${capture}`;
const lesson = (id, name, days, start, end, category, size) =>
  `${id},${name},,,${days},${start},${end},Pool,Active,Fall 2026,9/1/2026,12/1/2026,${category},1,${size}`;
const FILES = {
  "jackrabbit_students.csv": csv(
    "Student ID,Student First Name,Student Last Name,Family,Status,DOB,Age,Current Classes,Skill Level,Notes,Special Needs,Notes Capture Status,Special Needs Capture Status",
    student("00101", "Ada"), student("00102", "Bo"), student("00103", "Cy"),
    student("00104", "Di", "failed"), student("00105", "Ed"), student("00106", "Flo")),
  "jackrabbit_classes.csv": csv(
    "Class ID,Class,instructor_id,Instructors,Days,Start Time,End Time,Location,Status,Session,Start Date,End Date,Cat 1,Open,Size",
    lesson("00201", "Pair", "Mon", "04:00 PM", "04:30 PM", "RSS spring 26/winter 27", 2),
    lesson("00202", "Pair with one", "Mon", "04:00 PM", "04:30 PM", "RSS", 2),
    lesson("00203", "Longer", "Mon", "04:30 PM", "05:15 PM", "RSS", 1),
    lesson("00204", "Beginner", "Tue", "04:00 PM", "04:30 PM", "", 1),
    lesson("00205", "Water Fitness", "Tue", "04:00 PM", "04:30 PM", "Water Fitness", 1)),
  "jackrabbit_staff.csv": csv("Staff ID,Name,Status,Position,Instructor"),
  "jackrabbit_pairings.csv": csv("swimmer_id,class_id,instructor_id,class_name,session,status",
    "00101,00201,,Pair,,active", "00102,00201,,Pair,,active", "00103,00202,,Pair with one,,active",
    "00104,00203,,Longer,,active", "00105,00204,,Beginner,,active", "00106,00205,,Water Fitness,,active",
    "00101,00190,00301,,Spring,archived"),
};
const only = (name, ids, column) => {
  const [header, ...rows] = FILES[name].trimEnd().split("\r\n");
  return csv(header, ...rows.filter((row) => ids.includes(row.split(",")[column])));
};
const oneSlot = {
  ...FILES,
  "jackrabbit_students.csv": only("jackrabbit_students.csv", ["00101", "00102", "00103"], 0),
  "jackrabbit_classes.csv": only("jackrabbit_classes.csv", ["00201", "00202"], 0),
  "jackrabbit_pairings.csv": only("jackrabbit_pairings.csv", ["00201", "00202"], 1),
};
const bundle = (files = FILES) => JSON.stringify({
  format: "aqua-essence-jackrabbit-export", format_version: 2, exported_at: "2026-09-01T12:00:00Z",
  exporter: { name: "Jackrabbit Exporter", version: "1.1.0" }, files,
});
const pool = (adapted = "1") => csv(
  "instructor_id,first_name,last_name,primary_color_id,secondary_color_id,primary_style_id,secondary_style_id,is_team_captain,can_teach_NL,can_teach_babies,can_teach_adults,can_teach_adapted",
  `00301,Synthetic,One,1,2,1,2,0,0,1,1,${adapted}`, "00302,Synthetic,Two,2,1,2,1,0,0,0,0,0");
const file = (name, text) => ({ name, mimeType: name.endsWith(".json") ? "application/json" : "text/csv", buffer: Buffer.from(text) });

async function main() {
  const profile = await fs.mkdtemp(path.join(os.tmpdir(), "aqua-import-"));
  const application = await electron.launch({
    executablePath: require("electron"),
    args: [path.resolve(__dirname, ".."), "--react-renderer"],
    chromiumSandbox: true,
    env: { ...process.env, AQUA_USER_DATA: profile },
  });
  try {
    const page = await application.firstWindow({ timeout: 45000 });
    page.setDefaultTimeout(10000);
    const problems = [];
    page.on("pageerror", (error) => problems.push(error.message));
    page.on("console", (message) => { if (/Content Security Policy|Warning:/.test(message.text())) problems.push(message.text()); });
    await page.locator('footer[data-connection="ready"]').waitFor();
    const button = (name, exact = true) => page.getByRole("button", { name, exact });
    const choose = (name, value) => page.getByLabel(`${name} input`, { exact: true }).setInputFiles(value);
    const dialog = page.getByRole("dialog");
    const confirm = async (name) => {
      await dialog.getByRole("button", { name, exact: true }).click();
      await dialog.waitFor({ state: "detached" });
    };
    const seen = (text) => page.locator("main").getByText(text).filter({ visible: true }).first().waitFor();
    const shot = async (name) => { if (shots) await page.screenshot({ path: path.join(shots, `import-${name}.png`) }); };
    const report = () => page.evaluate(async () => (await fetch("/api/weekly")).json());
    const resize = (width, height) => page.setViewportSize({ width, height });
    await resize(1366, 768);

    // One saved profile with an unknown permission that the file can fill.
    await page.evaluate(async (text) => {
      const reply = await fetch("/api/instructors/import/apply", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ csv: text, accepted_ids: ["00301"] }),
      });
      if (!reply.ok) throw new Error(await reply.text());
    }, pool(""));

    // The bundle path. Nothing is sent until both files are chosen.
    assert.equal(await button("Check files").getAttribute("aria-disabled"), "true");
    await shot("empty");
    await choose("Choose Jackrabbit bundle", file("export.json", bundle()));
    await choose("Choose available instructors", file("pool.csv", pool()));
    await button("Check files").click();
    await seen("3 bookings");
    await seen("Adapted requirement unknown");
    await seen("Lesson time adjusted");
    await shot("checked");
    const first = await report();

    await button("Confirm program… Booking 00204, Tuesday 16:00").click();
    await dialog.getByText("Cancel to keep it held").waitFor();
    await shot("question");
    await confirm("Include as Ready Set Swim");
    await seen("4 bookings");
    assert.notEqual((await report()).version, first.version);

    // Saving file values is a separate confirmation. A later disagreement waits for a choice.
    await page.getByRole("button", { name: /^Save \d+ file values?…$/ }).click();
    await dialog.getByRole("button", { name: /^Save \d+ values?$/ }).click();
    await dialog.waitFor({ state: "detached" });
    await choose("Change available instructors", file("pool.csv", pool("0")));
    await button("Check files").click();
    await dialog.getByText("Answers, history changes and results").waitFor();
    await confirm("Replace import");
    await page.getByLabel("Teaches adapted for Synthetic One").selectOption("incoming");
    await shot("profiles");
    await button("Apply 1 choice…").click();
    await confirm("Apply 1 choice");
    await seen("3 bookings");

    // A rejected file keeps the last checked import.
    const valid = await report();
    await choose("Change Jackrabbit bundle", file("broken.json", "Zzmarker"));
    await button("Check files").click();
    if (await dialog.count()) await confirm("Replace import");
    await seen("The last checked import is still open.");
    assert.deepEqual(await report(), valid);
    assert.doesNotMatch(await page.locator("main").innerText(), /Zzmarker/);
    await shot("rejected");
    await button("Keep checked files").click();
    await page.locator("main").getByRole("button", { name: "Select slots" }).waitFor();
    assert.deepEqual(await report(), valid);
    await choose("Change Jackrabbit bundle", file("export.json", bundle()));

    // Update saved history, then use it. The enrollment link never replaces the counted lessons.
    await choose("Update saved history…", file("history.csv", csv(HISTORY, "00101,00301,Spring,4", "00102,00302,Spring,3")));
    await page.getByRole("heading", { name: "Update saved history" }).waitFor();
    assert.equal(await page.evaluate(() => document.activeElement.textContent), "Update saved history");
    await button("Save 2 relationships…").click();
    await confirm("Save 2 relationships");
    await seen("2 relationships saved.");
    await button("Return to files").click();
    await choose("Update saved history…", file("history.csv", csv(HISTORY, "00101,00301,Spring,6", "00102,00302,Spring,3")));
    await seen("1 different value");
    await page.getByLabel("Value for swimmer 00101, instructor 00301, Spring").selectOption("incoming");
    await button("Save 1 relationship…").waitFor();
    await shot("history-update");
    await button("Close without saving").click();
    await button("Check files").click();
    if (await dialog.count()) await confirm("Replace import");
    await button("Review 2 of 5 swimmers with counted lessons…").or(button("Review 2 of 6 swimmers with counted lessons…"))
      .or(button("Review 2 of 4 swimmers with counted lessons…")).click();
    await page.getByLabel("Use for swimmer 00101, instructor 00301, Spring").selectOption("exclude");
    await shot("history");
    await button("Apply 1 change…").click();
    await confirm("Apply 1 change");
    await seen("Left out of this run");
    await button("Return to files").click();

    // A history file covers one run only.
    await page.getByLabel("Teaching history", { exact: true }).selectOption("csv");
    await choose("Choose history file", file("one-run.csv", csv(HISTORY, "00103,00301,Winter,2")));
    await button("Check files").click();
    await confirm("Replace import");
    await page.waitForFunction(async () => (await (await fetch("/api/weekly")).json()).history_source === "csv");
    const sessions = await page.evaluate(async () => (await (await fetch("/api/sessions")).json()).sessions);
    assert.deepEqual(sessions.map(({ label, pairing_count }) => [label, pairing_count]), [["Spring", 2]]);
    await page.locator("main").getByRole("button", { name: "Select slots" }).waitFor();
    await choose("Change Jackrabbit bundle", file("export.json", bundle()));
    assert.equal(await page.getByLabel("Teaching history", { exact: true }).inputValue(), "database");

    // Assessments are linked by ID. A name match is only offered.
    await choose("Choose assessment file", file("assessments.csv", csv(
      "Student ID,First Name,Last Name,DOB,Swimmer Type,Assessment Date", "00101,,,,1,", ",Bo,Example,2018-01-01,2,", ",Cy,Other,,1,")));
    await button("Save 1 assessment…").waitFor();
    await page.getByLabel("Swimmer for line 3").selectOption("00102");
    await button("Save 2 assessments…").waitFor();
    await shot("assessments");
    await button("Save 2 assessments…").click();
    await confirm("Save 2 assessments");
    await seen("2 assessments saved.");
    await button("Return to files").click();
    await seen("2 of");

    for (const [width, height] of [[1440, 900], [980, 768]]) {
      await resize(width, height);
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth
        && document.body.scrollHeight <= innerHeight + 1), true, `overflow at ${width}`);
      await shot(`checked-${width}`);
    }
    await button("Use dark theme").click();
    await shot("dark");
    await button("Use light theme").click();
    await resize(1366, 768);

    // Separate files use the native dialog and the existing single-slot selection.
    await page.getByLabel("Import from").selectOption("files");
    await button("Choose class list file").waitFor();
    await shot("files-empty");
    await choose("Fill from a Jackrabbit bundle…", file("aqua_essence_jackrabbit_export.json", bundle(oneSlot)));
    await button("Change class list file").waitFor();
    await shot("files");
    const settings = () => page.evaluate(async () => (await (await fetch("/api/settings")).json()).last_selected_files);
    const selected = await settings();
    const picked = path.join(profile, "pool.csv");
    await fs.writeFile(picked, pool());
    await application.evaluate(({ dialog: native }, target) => {
      native.showOpenDialog = async () => ({ canceled: false, filePaths: [target] });
    }, picked);
    if (process.platform === "win32") {
      await page.getByLabel("Require the exporter's evidence file").check();
      await button("Change available instructors file").click();
      await seen("The files above are the current selection.");
      assert.deepEqual(await settings(), selected);
      await page.getByLabel("Require the exporter's evidence file").uncheck();
      await button("Change available instructors file").click();
    } else {
      // The renderer accepts Windows paths only. Elsewhere, prove the refusal and select through the service.
      await button("Change available instructors file").click();
      await seen("The files above are the current selection.");
      assert.deepEqual(await settings(), selected);
      await page.evaluate((selected_path) => fetch("/api/pick_file", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ purpose: "instructors", selected_path }),
      }), picked);
      await page.getByLabel("Fill blanks from saved profiles").filter({ visible: true }).click();
    }
    await shot("files-rejected");
    await seen(/^2 instructors/);
    await seen("pool.csv");
    // Windows can expand the temporary directory from its 8.3 alias when saving the selection.
    assert.equal(await fs.realpath((await settings()).instructors), await fs.realpath(picked));
    await button("Review history", false).click();
    await page.getByLabel("Use for swimmer 00101, instructor 00301, Spring").selectOption("exclude");
    await button("Apply 1 change…").click();
    await confirm("Apply 1 change");
    await button("Return to files").click();
    await button("Change class list file").click();
    await dialog.getByText("will be discarded").waitFor();
    await confirm("Cancel");
    await shot("files-ready");

    // The checked bundle survives a reload. Its files must be chosen again.
    const kept = await report();
    await page.reload();
    await seen("export.json").catch(() => {});
    await page.locator("main").getByRole("button", { name: "Select slots" }).waitFor();
    assert.deepEqual(await report(), kept);
    await shot("reloaded");
    assert.deepEqual(problems, []);
    assert.equal(await page.locator("style").count(), 0);
    console.log("Guided import passed");
  } catch (error) {
    if (shots) await application.windows()[0]?.screenshot({ path: path.join(shots, "import-failure.png") }).catch(() => {});
    throw error;
  } finally {
    await application.close();
    await fs.rm(profile, { recursive: true, force: true, maxRetries: 5 });
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
