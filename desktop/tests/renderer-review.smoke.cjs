"use strict";

// Review of real results in source Electron, against the local service and worker, with synthetic records only.
// Build first: npm --prefix renderer run build
// Usage: node desktop/tests/renderer-review.smoke.cjs [screenshot-folder]
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const os = require("node:os");
const path = require("node:path");
const { _electron: electron } = require("playwright-core");
const { inspectLayout } = require("./layout_inspection.cjs");

const shots = process.argv[2] && path.resolve(process.argv[2]);
const csv = (...rows) => rows.join("\r\n") + "\r\n";
// Both instructors have the adapted permission, because blank needs count as unknown. Neither can teach adults.
const LESSONS = [
  // id, days, start, end, instructor, program, swimmers
  ["00201", "Mon", "04:00 PM", "04:30 PM", "00301", "RSS", ["00101", "00102"]],
  ["00202", "Mon", "04:00 PM", "04:30 PM", "", "RSS", ["00103"]],
  ["00203", "Mon", "04:00 PM", "04:30 PM", "", "RSS", ["00104"]],
  ["00204", "Mon", "05:00 PM", "05:30 PM", "", "RSS", ["00105"]],
  ["00205", "Tue", "04:00 PM", "04:30 PM", "", "RSS", ["00106"]],
];
const BORN = { "00102": "6/1/2015", "00105": "1/1/1990" };
const NEEDS = { "00105": "Yes" };
const files = (lessons, born) => ({
  "jackrabbit_students.csv": csv(
    "Student ID,Student First Name,Student Last Name,Family,Status,DOB,Age,Current Classes,Skill Level,Notes,Special Needs,Notes Capture Status,Special Needs Capture Status",
    ...[...new Set(lessons.flatMap(([, , , , , , ids]) => ids))].map((id) => `${id},Swimmer${id},Example,Family,Active,${born[id] ?? "1/1/2018"},,Lesson,,,${NEEDS[id] ?? ""},blank,${NEEDS[id] ? "captured" : "blank"}`)),
  "jackrabbit_classes.csv": csv(
    "Class ID,Class,instructor_id,Instructors,Days,Start Time,End Time,Location,Status,Session,Start Date,End Date,Cat 1,Open,Size",
    ...lessons.map(([id, days, start, end, instructor, program, ids]) =>
      `${id},Lesson ${id},${instructor},,${days},${start},${end},Pool,Active,Fall 2026,9/1/2026,12/1/2026,${program},1,${ids.length}`)),
  "jackrabbit_staff.csv": csv("Staff ID,Name,Status,Position,Instructor"),
  "jackrabbit_pairings.csv": csv("swimmer_id,class_id,instructor_id,class_name,session,status",
    ...lessons.flatMap(([id, , , , , , ids]) => ids.map((swimmer) => `${swimmer},${id},,Lesson ${id},,active`))),
});
const bundle = (lessons = LESSONS, born = {}) => JSON.stringify({
  format: "aqua-essence-jackrabbit-export", format_version: 2, exported_at: "2026-09-01T12:00:00Z",
  exporter: { name: "Jackrabbit Exporter", version: "1.1.0" }, files: files(lessons, { ...BORN, ...born }),
});
const POOL = csv(
  "instructor_id,first_name,last_name,primary_color_id,secondary_color_id,primary_style_id,secondary_style_id,is_team_captain,can_teach_NL,can_teach_babies,can_teach_adults,can_teach_adapted",
  "00301,Synthetic,One,1,2,1,2,0,0,1,0,1", "00302,Synthetic,Two,2,1,2,1,0,0,1,0,1");
const file = (name, text) => ({ name, mimeType: name.endsWith(".json") ? "application/json" : "text/csv", buffer: Buffer.from(text) });

/** Each part has its own app and private profile, so they can run at the same time. */
async function run(part, steps) {
  const profile = await fs.mkdtemp(path.join(os.tmpdir(), "aqua-review-"));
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
    const row = (id) => main.getByRole("button", { name: new RegExp(`^Swimmer${id} Example`), exact: false }).and(main.locator("[aria-expanded]"));
    const panel = main.getByRole("complementary", { name: "Booking details" });
    const summary = () => main.locator("section:not([hidden]) header dl > div").evaluateAll((items) =>
      Object.fromEntries(items.map((item) => [item.querySelector("dt").textContent, item.querySelector("dd").textContent])));
    // What the service itself says about the listed slots, weighted by assessed swimmers.
    const expected = (slots) => {
      const total = (key) => slots.reduce((sum, { score_summary: scores }) => sum + scores[key], 0);
      const weight = slots.reduce((sum, { score_summary: scores }) => sum + scores.assessed_swimmers * (scores.average_compatibility ?? 0), 0);
      return {
        "Bookings assigned": `${total("assigned_bookings")} of ${total("assigned_bookings") + total("unassigned_bookings")}`,
        "Swimmers assigned": `${total("assigned_swimmers")} of ${total("assigned_swimmers") + total("unassigned_swimmers")}`,
        Assessed: `${total("assessed_swimmers")} of ${total("assigned_swimmers")}`,
        Compatibility: total("assessed_swimmers") ? `${Number((weight / total("assessed_swimmers")).toFixed(1))}%` : "Insufficient information",
      };
    };
    const available = main.getByRole("checkbox", { name: /instructors are available/ });
    const seen = (text) => main.getByText(text).filter({ visible: true }).first().waitFor();
    const report = () => page.evaluate(async () => (await fetch("/api/weekly")).json());
    const finished = async () => {
      await page.locator("footer progress").waitFor();
      await page.locator("footer progress").waitFor({ state: "detached", timeout: 60000 });
      return report();
    };
    const shot = async (name) => { if (shots) await page.screenshot({ path: path.join(shots, `review-${name}.png`) }); };
    // By script, because an open dialog makes the header inert.
    const use = (theme) => page.evaluate((label) => document.querySelector(`button[aria-label="${label}"]`)?.click(), `Use ${theme} theme`);
    const layouts = async (name) => {
      for (const [width, height] of [[1440, 900], [1366, 768], [980, 768]]) {
        for (const theme of ["light", "dark"]) {
          await page.setViewportSize({ width, height });
          await use(theme);
          await page.mouse.move(0, 0);
          assert.deepEqual((await page.evaluate(inspectLayout)).problems, [], `${name} ${width} ${theme}`);
          await shot(`${name}-${width}-${theme}`);
        }
      }
      await use("light");
      await page.setViewportSize({ width: 1366, height: 768 });
    };
    await page.setViewportSize({ width: 1366, height: 768 });
    await steps({ page, main, button, choose, row, panel, summary, expected, available, seen, report, finished, shot, layouts, profile });
    assert.deepEqual(problems, []);
    assert.equal(await page.locator("style").count(), 0);
    console.log(`Review passed: ${part}`);
  } catch (error) {
    if (shots) await application.windows()[0]?.screenshot({ path: path.join(shots, `review-${part}-failure.png`) }).catch(() => {});
    throw error;
  } finally {
    await application.close();
    await fs.rm(profile, { recursive: true, force: true, maxRetries: 5 });
  }
}

async function bundleReview({ page, main, button, choose, row, panel, summary, expected, available, seen, report, finished, shot, layouts }) {
  await choose("Choose Jackrabbit bundle", file("export.json", bundle()));
  await choose("Choose available instructors", file("pool.csv", POOL));
  await button("Check files").click();
  await button("Select slots").waitFor();
  // Four assessed swimmers of this import. The second check reads them, with a history file in several states.
  await page.evaluate(async () => {
    for (const [id, type] of [["00101", "2"], ["00103", "1"], ["00104", "3"], ["00106", "5"]]) {
      const reply = await fetch(`/api/assessments/${id}`, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ swimmer_type_id: type, assessment_date: "2026-08-01" }) });
      if (!reply.ok) throw new Error(`Assessment ${reply.status}`);
    }
  });
  await page.getByLabel("Teaching history", { exact: true }).selectOption("csv");
  await choose("Choose history file", file("history.csv", csv(
    "swimmer_id,instructor_id,session,num_sessions", "00101,00301,Spring,4", "00102,00301,Spring,3", "00102,00309,Winter,2", "00103,00309,Spring,6")));
  await button("Check files").click();
  await button("Select slots").click();
  // Results stay blocked until one slot has them.
  assert.equal(await page.getByRole("navigation", { name: "Matching steps" }).getByRole("button", { name: /Review/ }).getAttribute("aria-disabled"), "true");
  for (const name of await main.getByRole("checkbox", { name: /^Slot \d+, Monday/ }).all()) await name.check();
  await main.getByLabel("Booking 00201", { exact: true }).selectOption("keep").catch(() => main.getByLabel("Keep this assignment").check());
  await button("Check selection").click();
  await available.check();
  await main.getByRole("button", { name: /^Match slots/ }).click();
  let now = await finished();
  const monday = now.slots.filter(({ exported }) => exported);
  assert.equal(monday.length, 2);

  // From the header, before anything is released. Reading works and offers a way back.
  await page.getByRole("navigation", { name: "Matching steps" }).getByRole("button", { name: /Review/ }).click();
  await row("00101").waitFor();
  assert.deepEqual(await summary(), expected(monday));
  assert.match(await page.evaluate(() => location.href), /#review$/);
  await layouts("list");

  // Two instructors, three bookings. Nobody is free, but everybody is qualified.
  const short = Object.entries(monday[0].results).find(([, { instructor }]) => !instructor);
  const sid = monday[0].membership[short[0]][0];
  assert.equal(short[1].eligible, 2);
  await main.getByRole("button", { name: /^Unassigned/ }).click();
  await main.getByRole("searchbox").fill(sid);
  await row(sid).click();
  await panel.getByText("2 qualified, 0 free").waitFor();
  assert.ok((await panel.textContent()).includes(short[1].reason));
  await layouts("shortage");
  const link = panel.locator('[data-follow="00201"]');
  await link.click();
  await panel.getByRole("heading", { level: 2, name: /Swimmer00101/ }).waitFor();
  const kept = await panel.textContent();
  assert.match(kept, /Kept/);
  assert.match(kept, /Swimmer00101 Example.*Confirmed: Synthetic One, 4 lessons reported/);
  assert.match(kept, /Swimmer00102 Example.*Disputed.*Instructor 00309, Winter/);
  assert.match(kept, /Pair, one of two assessed/);
  assert.match(kept, /Over 2 years apart/);
  assert.match(kept, /History file/);
  assert.doesNotMatch(kept, /confidence/i);
  await layouts("pair");
  await panel.getByRole("button", { name: /^Back to/ }).click();
  await panel.getByRole("heading", { level: 2, name: new RegExp(sid) }).waitFor();
  assert.equal(await link.evaluate((element) => element === document.activeElement), true);
  assert.equal(await main.getByRole("searchbox").inputValue(), sid);
  await page.keyboard.press("Escape");
  await panel.waitFor({ state: "detached" });
  assert.equal(await row(sid).evaluate((element) => element === document.activeElement), true);
  assert.doesNotMatch(await page.evaluate(() => location.href + JSON.stringify({ ...localStorage })), /0010\d|0020\d|Swimmer/);
  await main.getByRole("searchbox").fill("");

  // An adult who needs adapted teaching. No supplied instructor has that permission.
  assert.equal(monday[1].results["00204"].eligible, 0);
  await row("00105").click();
  await panel.getByText("0 qualified, 0 free").waitFor();
  assert.match(await panel.textContent(), /Nobody qualified.*Adult and adapted qualifications/s);
  await shot("nobody-qualified");
  await page.keyboard.press("Escape");
  await main.getByRole("button", { name: /^All bookings/ }).click();

  // A checked slot that is not matched keeps the results readable, and can be left out here.
  await page.evaluate(() => { location.hash = "slots"; });
  await main.getByRole("checkbox", { name: /^Slot \d+, Tuesday/ }).check();
  await button("Check selection").click();
  await available.waitFor();
  await page.getByRole("navigation", { name: "Matching steps" }).getByRole("button", { name: /Review/ }).click();
  await seen("1 selected slot not matched yet.");
  assert.notEqual((await report()).phase, "finished");
  await layouts("waiting");
  await button("Leave 1 slot unmatched").click();
  await main.getByText("1 selected slot not matched yet.").waitFor({ state: "detached" });
  now = await report();
  assert.equal(now.phase, "finished");
  assert.deepEqual(now.slots.filter(({ exported }) => exported).map(({ results }) => results), monday.map(({ results }) => results));

  // Changed inputs stop the evidence, never the results.
  await page.route("**/review-evidence**", (route) => route.fulfill({ status: 409, json: { error: "Inputs changed. Preview the import again." } }));
  await page.reload();
  await seen("Swimmers are listed by ID.");
  await main.getByRole("button", { name: /^Swimmer 00101/ }).waitFor();
  assert.deepEqual(await summary(), expected(monday));
  await page.unroute("**/review-evidence**");
  await button("Load details again").click();
  await row("00101").waitFor();
}

// One pair and two single lessons. The pair's second swimmer also has a Tuesday lesson, on other dates.
const SHARED = [
  LESSONS[0], LESSONS[1],
  ["00205", "Tue", "04:00 PM", "04:30 PM", "", "RSS", ["00102"]],
  ["00206", "Wed", "04:00 PM", "04:30 PM", "", "RSS", ["00106"]],
];

/** Corrections, locks, acknowledgement, undo and matching again, through the service's own routes. */
async function corrections({ page, main, button, choose, row, panel, available, seen, report, finished, shot, layouts }) {
  const dialog = page.getByRole("dialog");
  const titled = (name) => page.getByRole("dialog", { name, exact: true });
  const gone = () => dialog.waitFor({ state: "detached" });
  const region = (name) => dialog.getByRole("region", { name, exact: true });
  // Matching twice within a few seconds is refused by the service.
  const pause = () => page.waitForTimeout(5200);
  const send = (body) => page.evaluate(async (edit) => {
    const now = await (await fetch("/api/weekly")).json();
    const post = async (route, value) => {
      const reply = await fetch(`/api/weekly/${now.id}/${route}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(value) });
      if (!reply.ok) throw new Error(`${route} ${reply.status}`);
      return reply.json();
    };
    const plan = await post("review", { ...edit, version: now.version });
    return post("confirm", { token: plan.token, apply: true });
  }, body);
  const correct = async (value, name = "Swimmer00102 Example") => {
    await button(`Correct details for ${name}`, panel).click();
    await titled(`Correct details for ${name}`).getByLabel("Birth date", { exact: true }).fill(value);
    await button("Preview correction", dialog).click();
    await titled("Preview correction").waitFor();
  };

  await choose("Choose Jackrabbit bundle", file("export.json", bundle(SHARED, { "00102": "6/1/2017", "00103": "" })));
  await choose("Choose available instructors", file("pool.csv", POOL));
  await button("Check files").click();
  await button("Select slots").click();
  for (const box of await main.getByRole("checkbox", { name: /^Slot \d+, / }).all()) await box.check();
  await main.getByLabel("Booking 00201", { exact: true }).selectOption("keep").catch(() => main.getByLabel("Keep this assignment").check());
  await button("Check selection").click();
  await available.check();
  await main.getByRole("button", { name: /^Match slots/ }).click();
  const first = await finished();
  const at = (weekday, now = first) => now.slots.find((slot) => slot.weekday === weekday);
  const [monday, tuesday, wednesday] = ["Monday", "Tuesday", "Wednesday"].map((day) => at(day));
  await page.getByRole("navigation", { name: "Matching steps" }).getByRole("button", { name: /Review/ }).click();
  await row("00101").click();

  // An unknown birth date starts empty.
  await row("00103").click();
  await button("Correct details for Swimmer00103 Example", panel).click();
  assert.equal(await dialog.getByLabel("Birth date", { exact: true }).inputValue(), "");
  await layouts("correction");
  await button("Cancel", dialog).click();
  await gone();

  // The preview gives each slot its own age, and cancelling changes nothing.
  await row("00101").click();
  await correct("2024-03-05");
  const ages = await region("Ages and qualifications").locator("tbody tr").allTextContents();
  assert.match(ages.find((text) => text.includes("Monday") && text.includes("Swimmer00102")), /9 y, .*2 y 6 m, adapted/);
  assert.doesNotMatch(ages.find((text) => text.includes("Monday") && text.includes("Swimmer00102")).split("2 y 6 m")[1], /baby/);
  assert.match(ages.find((text) => text.includes("Tuesday")), /2 y 5 m, baby/);
  assert.match(ages.find((text) => text.includes("Swimmer00101")), /No change/);
  assert.match(await region("Warnings when matched again").textContent(), /New.*Over 2 years apart/i);
  await layouts("correction-preview");
  await button("Cancel", dialog).click();
  await gone();
  assert.deepEqual(await report(), first);

  // Applied, only the swimmer's two slots are outdated. Undo restores all of it in one step.
  await correct("2024-03-05");
  await button("Apply correction", dialog).click();
  await gone();
  let now = await report();
  assert.deepEqual([at("Monday", now).stale, at("Tuesday", now).stale, at("Wednesday", now).stale], [true, true, false]);
  await seen(/A correction made slots \d and \d outdated/);
  await layouts("outdated");
  await button("Undo last change…").click();
  assert.match(await region("Details").textContent(), /Mar 5, 2024.*Jun 1, 2017/);
  await button("Undo last change", dialog).click();
  await gone();
  assert.deepEqual((await report()).slots, first.slots);
  await correct("2024-03-05");
  await button("Apply correction", dialog).click();
  await gone();

  await row("00103").click();
  await correct("2018-02-02", "Swimmer00103 Example");
  await button("Apply correction", dialog).click();
  await gone();
  await row("00101").click();

  // Both slots are matched again, once. The kept instructor and the other slot stay.
  await pause();
  await main.getByRole("button", { name: /^Match slots \d and \d again…$/ }).click();
  await titled("Match again").waitFor();
  await layouts("match-again");
  await button("Preview new results", dialog).click();
  await titled("Preview new results").waitFor();
  await layouts("results-preview");
  await main.page().getByRole("button", { name: /^Replace slots/ }).click();
  await gone();
  now = await report();
  assert.equal(now.slots.some(({ stale }) => stale), false);
  assert.equal(at("Monday", now).results["00201"].instructor, "00301");
  assert.equal(at("Monday", now).results["00201"].lock, monday.results["00201"].lock);
  assert.ok(at("Monday", now).results["00201"].issues.some(({ code, text }) => code.startsWith("pair_age/") && text.includes("more than two years apart")));
  assert.deepEqual(at("Wednesday", now), wednesday);
  // Nobody was qualified while the age was unknown.
  assert.deepEqual([monday.results["00202"].instructor, at("Monday", now).results["00202"].instructor], ["", "00302"]);

  // One acknowledgement, only for the warning that was read.
  const open = panel.getByRole("button", { name: /^Acknowledge / });
  const before = await open.count();
  await open.first().click();
  await panel.getByText("Acknowledged", { exact: true }).first().waitFor();
  assert.equal(await open.count(), before - 1);
  assert.equal(await panel.getByRole("heading", { level: 2 }).evaluate((element) => element === document.activeElement), true);

  // Another instructor, then its lock.
  await row("00106").click();
  await button("Change instructor…", panel).click();
  await dialog.getByRole("radio").first().check();
  await layouts("instructors");
  await pause();
  await button("Preview change", dialog).click();
  await titled("Preview instructor change").waitFor();
  await layouts("instructor-preview");
  await button("Change instructor", dialog).click();
  await gone();
  now = await report();
  const moved = at("Wednesday", now).results["00206"];
  assert.notEqual(moved.instructor, wednesday.results["00206"].instructor);
  assert.equal(moved.lock, "Manual choice");
  assert.equal(await button("Change instructor…", panel).getAttribute("aria-disabled"), "true");
  await pause();
  await button("Unlock…", panel).click();
  await titled("Preview unlock").waitFor();
  await layouts("unlock");
  await button("Unlock 1 booking", dialog).click();
  await gone();
  await button("Lock", panel).click();
  await button("Unlock…", panel).waitFor();
  await page.keyboard.press("Escape");

  // A bulk change says which selected bookings cannot change.
  await main.getByRole("checkbox", { name: "Select all bookings shown" }).check().catch(async () => {
    for (const box of await main.getByRole("checkbox", { name: /^Select Swimmer/ }).all()) await box.check();
  });
  await main.getByRole("button", { name: /^Act on 4 selected/ }).click();
  await layouts("bulk");
  await button("Preview change", dialog).click();
  await titled("Preview lock").waitFor();
  assert.match(await dialog.textContent(), /bookings? will not change/);
  await layouts("bulk-preview");
  await button("Cancel", dialog).click();
  await gone();

  // The service's own finalized slot offers no change, and a shared correction leaves it alone.
  const tuesdayId = Object.keys(tuesday.results)[0];
  const codes = at("Tuesday", now).results[tuesdayId].issues.filter(({ level, acknowledged }) => level === "required" && !acknowledged);
  if (codes.length) await send({ action: "acknowledge", scope: { [tuesday.index]: [tuesdayId] }, issue: "all" });
  if (!at("Tuesday", now).results[tuesdayId].instructor) throw new Error("Tuesday has no instructor.");
  const final = at("Tuesday", await send({ action: "finalize", scope: { [tuesday.index]: [tuesdayId] } }));
  assert.equal(final.finalized, true);

  // This page still shows the earlier version. Its correction is refused, and its values survive the reload.
  await row("00101").click();
  await button("Correct details for Swimmer00102 Example", panel).click();
  await dialog.getByLabel("Birth date", { exact: true }).fill("1990-01-01");
  await button("Preview correction", dialog).click();
  await dialog.getByText("Results changed. Refresh the review.").waitFor();
  await layouts("conflict");
  await button("Reload results", dialog).click();
  await dialog.getByText(/is finalized and keeps its details/).waitFor();
  assert.equal(await dialog.getByLabel("Birth date", { exact: true }).inputValue(), "1990-01-01");
  await button("Preview correction", dialog).click();
  await titled("Preview correction").waitFor();
  assert.match(await dialog.textContent(), /No longer eligible/);
  await layouts("adult-preview");
  await button("Apply correction", dialog).click();
  await gone();
  now = await report();
  assert.deepEqual(at("Tuesday", now), final);

  // Nobody can teach the pair now. The lost lock is named before and in the preview.
  await pause();
  await main.getByRole("button", { name: /^Match slot \d again…$/ }).click();
  await dialog.getByText(/The locked instructor no longer qualifies/).waitFor();
  await button("Preview new results", dialog).click();
  await titled("Preview new results").waitFor();
  assert.match(await region("Bookings").locator("tbody tr").first().textContent(), /Swimmer00101.*Unassigned/);
  await layouts("loss-preview");
  await button("Keep current results", dialog).click();
  await gone();
  assert.deepEqual(await report(), now);
  await row("00101").click().catch(() => {});
  await main.getByRole("button", { name: new RegExp(`^${tuesday.index + 1} `) }).click();
  await row("00102").click();
  assert.equal(await panel.getByRole("button", { name: /Lock|Unlock|Correct|Acknowledge|instructor…/ }).count(), 0);
  await shot("finalized");
  assert.doesNotMatch(await page.evaluate(() => location.href + JSON.stringify({ ...localStorage })), /0010\d|0020\d|Swimmer|1990/);
}

async function separateFiles({ page, main, button, choose, row, panel, summary, expected, available, seen, layouts, profile }) {
  await page.getByLabel("Import from").selectOption("files");
  await choose("Fill from a Jackrabbit bundle…", file("aqua_essence_jackrabbit_export.json", bundle([LESSONS[0], [...LESSONS[1].slice(0, 4), "00302", ...LESSONS[1].slice(5)]])));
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
  await available.check();
  await button("Match slot").click();
  await main.getByLabel("Booking 00201", { exact: true }).selectOption("keep");
  await main.getByLabel("Booking 00202", { exact: true }).selectOption("reassign");
  await page.waitForTimeout(3000);
  await button("Match slot").click();
  await button("Review results").click();

  // Mixed answers have no single choice. The lock on each booking shows what was kept.
  await row("00101").waitFor();
  const single = await page.evaluate(async () => {
    const { job_id } = await (await fetch("/api/latest_generation_result")).json();
    return job_id ? (await fetch(`/api/weekly/from-run/${job_id}`, { method: "POST" })).json() : null;
  });
  if (single) {
    assert.equal(single.choice, null);
    assert.deepEqual(await summary(), expected(single.slots));
  }
  const cells = (id) => row(id).locator("xpath=ancestor::tr").textContent();
  assert.match(await cells("00101"), /Kept/);
  assert.doesNotMatch(await cells("00103"), /Kept/);
  await row("00103").click();
  assert.match(await panel.textContent(), /No history was chosen for this run/);
  await layouts("files");

  // Separate files use the same changes, on their own review.
  const lock = panel.getByRole("button", { name: /^(Lock|Unlock…)$/ });
  const was = await lock.textContent();
  assert.equal(was, "Lock");
  await lock.click();
  await button("Unlock…", panel).waitFor();
  await button("Undo last change…").click();
  await page.getByRole("dialog", { name: "Undo last change" }).getByRole("button", { name: "Undo last change", exact: true }).click();
  await button("Lock", panel).waitFor();
}

Promise.all([run("bundle", bundleReview), run("files", separateFiles), run("corrections", corrections)]).catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
