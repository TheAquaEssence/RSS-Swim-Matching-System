"use strict";

// Finalize & export in source Electron, with synthetic records only. Reads the files the app really saves.
// Build first: npm --prefix renderer run build
// Usage: node desktop/tests/renderer-finalize.smoke.cjs [folder-for-screenshots-and-files]
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const os = require("node:os");
const path = require("node:path");
const zlib = require("node:zlib");
const { _electron: electron } = require("playwright-core");
const { inspectLayout } = require("./layout_inspection.cjs");

const shots = process.argv[2] && path.resolve(process.argv[2]);
const csv = (...rows) => rows.join("\r\n") + "\r\n";
const SECRET = "PRIVATE-NOTE-MARKER";
const POOL = Array.from({ length: 8 }, (_, n) => `0030${n + 1}`);
// Monday, Wednesday and Friday are complete. Tuesday has one booking too many, and nobody can teach the adult on Thursday.
const DAYS = [["Mon", 2], ["Tue", 9], ["Wed", 8], ["Thu", 1], ["Fri", 2]];
const LESSONS = DAYS.flatMap(([day, count], index) => Array.from({ length: count }, (_, n) => ({ id: `002${index}${n}`, day, swimmer: `001${index}${n}` })));
const ADULT = "00130";
const file = (name, text) => ({ name, mimeType: name.endsWith(".json") ? "application/json" : "text/csv", buffer: Buffer.from(text) });
const bundle = JSON.stringify({
  format: "aqua-essence-jackrabbit-export", format_version: 2, exported_at: "2026-09-01T12:00:00Z",
  exporter: { name: "Jackrabbit Exporter", version: "1.1.0" },
  files: {
    "jackrabbit_students.csv": csv(
      "Student ID,Student First Name,Student Last Name,Family,Status,DOB,Age,Current Classes,Skill Level,Notes,Special Needs,Notes Capture Status,Special Needs Capture Status",
      ...LESSONS.map(({ swimmer }) => `${swimmer},Swimmer${swimmer},Example,Family,Active,${swimmer === ADULT ? "1/1/1990" : "1/1/2018"},,Lesson,,${SECRET},,captured,blank`)),
    "jackrabbit_classes.csv": csv(
      "Class ID,Class,instructor_id,Instructors,Days,Start Time,End Time,Location,Status,Session,Start Date,End Date,Cat 1,Open,Size",
      ...LESSONS.map(({ id, day }) => `${id},Lesson ${id},,,${day},04:00 PM,04:30 PM,Pool,Active,Fall 2026,8/31/2026,12/4/2026,RSS,1,1`)),
    "jackrabbit_staff.csv": csv("Staff ID,Name,Status,Position,Instructor"),
    "jackrabbit_pairings.csv": csv("swimmer_id,class_id,instructor_id,class_name,session,status",
      ...LESSONS.map(({ id, swimmer }) => `${swimmer},${id},,Lesson ${id},,active`)),
  },
});
const pool = csv(
  "instructor_id,first_name,last_name,primary_color_id,secondary_color_id,primary_style_id,secondary_style_id,is_team_captain,can_teach_NL,can_teach_babies,can_teach_adults,can_teach_adapted",
  ...POOL.map((id) => `${id},Teacher${id},Synthetic,1,2,1,2,0,0,1,0,1`));

/** Quoted fields, doubled quotes and CRLF. */
function parseCsv(text) {
  const rows = [[""]];
  let quoted = false;
  for (let i = 0; i < text.length; i += 1) {
    const char = text[i];
    const row = rows.at(-1);
    if (quoted && char === '"' && text[i + 1] === '"') { row[row.length - 1] += '"'; i += 1; }
    else if (char === '"') quoted = !quoted;
    else if (!quoted && char === ",") row.push("");
    else if (!quoted && char === "\r" && text[i + 1] === "\n") { rows.push([""]); i += 1; }
    else row[row.length - 1] += char;
  }
  assert.deepEqual(rows.pop(), [""], "the file ends with a line break");
  const [fields, ...values] = rows;
  return values.map((row) => Object.fromEntries(fields.map((field, n) => [field, row[n]])));
}

/** The printed text of each page, read from the saved bytes. */
function parsePdf(bytes) {
  const raw = bytes.toString("latin1");
  assert.match(raw, /^%PDF-1\.\d/);
  assert.match(raw, /%%EOF\s*$/);
  const pages = [];
  for (const [, body] of raw.matchAll(/stream\r?\n([\s\S]*?)~>\s*endstream/g)) {
    const packed = [];
    const digits = body.replace(/\s/g, "").replaceAll("z", "!!!!!");
    for (let i = 0; i < digits.length; i += 5) {
      const group = digits.slice(i, i + 5);
      const value = [...group.padEnd(5, "u")].reduce((sum, char) => sum * 85 + char.charCodeAt(0) - 33, 0);
      packed.push(...[24, 16, 8, 0].map((shift) => Math.floor(value / 2 ** shift) % 256).slice(0, group.length - 1));
    }
    const text = zlib.inflateSync(Buffer.from(packed)).toString("latin1");
    pages.push([...text.matchAll(/\(((?:\\.|[^\\)])*)\) Tj/gs)].map(([, value]) =>
      value.replace(/\\(\d{3})/g, (_, code) => String.fromCharCode(parseInt(code, 8))).replace(/\\(.)/g, "$1")));
  }
  assert.ok(pages.length, "no page was read");
  return pages;
}

async function launch(profile, name, steps) {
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
    await page.setViewportSize({ width: 1366, height: 768 });
    const main = page.locator("main");
    const button = (label, scope = main) => scope.getByRole("button", { name: label, exact: true });
    const report = () => page.evaluate(async () => (await fetch("/api/weekly")).json());
    const go = (step) => page.getByRole("navigation", { name: "Matching steps" }).getByRole("button", { name: step }).click();
    const use = (theme) => page.evaluate((label) => document.querySelector(`button[aria-label="${label}"]`)?.click(), `Use ${theme} theme`);
    const layouts = async (label) => {
      for (const [width, height] of [[1440, 900], [1366, 768], [980, 768]]) {
        for (const theme of ["light", "dark"]) {
          await page.setViewportSize({ width, height });
          await use(theme);
          await page.mouse.move(0, 0);
          if (shots) await page.screenshot({ path: path.join(shots, `finalize-${label}-${width}-${theme}.png`) });
          assert.deepEqual((await page.evaluate(inspectLayout)).problems, [], `${label} ${width} ${theme}`);
        }
      }
      await use("light");
      await page.setViewportSize({ width: 1366, height: 768 });
    };

    // Only the choice of a place is replaced. The app's own download handler checks and saves the file.
    const folder = path.join(profile, "saved");
    await fs.mkdir(folder, { recursive: true });
    const asked = [];
    let count = 0;
    const answer = (choice) => application.evaluate(({ dialog }, value) => {
      globalThis.offered = undefined;
      dialog.showSaveDialog = async (...args) => { globalThis.offered = args.at(-1).defaultPath; return value; };
    }, choice);
    const offered = async () => {
      for (let tries = 0; tries < 80; tries += 1) {
        const value = await application.evaluate(() => globalThis.offered);
        if (value) return path.basename(value);
        await new Promise((resolve) => { setTimeout(resolve, 50); });
      }
      throw new Error("no save dialog opened");
    };
    // Every report request, with the reply the page showed.
    let shown;
    page.on("response", async (reply) => {
      const url = new URL(reply.url());
      if (/report/.test(url.pathname)) asked.push(url.pathname + url.search);
      if (url.pathname.includes("/report-preview/") && reply.ok()) shown = reply.json().catch(() => undefined);
    });
    const download = async (format, owner = "management") => {
      const format_ = main.getByLabel("Format", { exact: true });
      await format_.selectOption(format);
      const press = button(`Download ${format.toUpperCase()} for ${owner}`);
      await main.locator('[aria-label="Report preview"][aria-busy="false"] table').waitFor();
      const target = path.join(folder, `${count += 1}.${format}`);
      await answer({ canceled: false, filePath: target });
      await press.click();
      const suggested = await offered();
      let bytes = Buffer.alloc(0);
      for (let tries = 0; ; tries += 1) {
        bytes = await fs.readFile(target).catch(() => Buffer.alloc(0));
        if (format === "pdf" ? /%%EOF\s*$/.test(bytes.toString("latin1")) : bytes.toString().endsWith("\r\n")) break;
        assert.ok(tries < 80, "the download was not saved");
        await new Promise((resolve) => { setTimeout(resolve, 50); });
      }
      if (shots) await fs.copyFile(target, path.join(shots, `${count}-${suggested}`));
      await button(`Download ${format.toUpperCase()} for ${owner}`).waitFor();
      return { suggested, bytes, preview: await shown };
    };
    /** Both files hold the rows on screen, in the same order. */
    const both = async (owner) => {
      const table = await download("csv", owner);
      const rows = parseCsv(table.bytes.toString("utf8"));
      assert.deepEqual(rows, table.preview.rows.map(({ values }) => values));
      const sheet = await download("pdf", owner);
      const pages = parsePdf(sheet.bytes);
      const printed = pages.flat().join(" ");
      let at = 0;
      for (const row of rows) {
        at = printed.indexOf(row.swimmer_1_name, at);
        assert.ok(at >= 0, `${row.swimmer_1_name} is missing or out of order`);
      }
      for (const text of [table.bytes.toString("utf8"), printed, JSON.stringify(table.preview)]) {
        assert.ok(!text.includes(SECRET), "a note was exported");
        assert.doesNotMatch(text, /accommodation|medical|special.needs/i);
      }
      return { rows, pages, printed, names: [table.suggested, sheet.suggested], preview: table.preview };
    };
    await steps({ page, main, button, report, go, layouts, both, answer, offered, folder, asked });
    assert.deepEqual(problems, []);
    assert.equal(await page.locator("style").count(), 0);
    // Neither an address nor stored browser data names a person or a booking.
    assert.doesNotMatch(asked.join() + await page.evaluate(() => location.href + JSON.stringify({ ...localStorage })), /00[123]\d\d|Swimmer|Teacher/);
    console.log(`Finalize passed: ${name}`);
  } catch (error) {
    if (shots) await application.windows()[0]?.screenshot({ path: path.join(shots, `finalize-${name}-failure.png`) }).catch(() => {});
    throw error;
  } finally {
    await application.close();
  }
}

async function finalize({ page, main, button, report, go, layouts, both, answer, offered, folder }) {
  const dialog = page.getByRole("dialog");
  const gone = () => dialog.waitFor({ state: "detached" });
  const choose = (name, value) => page.getByLabel(`${name} input`, { exact: true }).setInputFiles(value);
  await choose("Choose Jackrabbit bundle", file("export.json", bundle));
  await choose("Choose available instructors", file("pool.csv", pool));
  await button("Check files").click();
  await button("Select slots").click();
  for (const box of await main.getByRole("checkbox", { name: /^Slot \d+, / }).all()) await box.check();
  await button("Check selection").click();
  await main.getByRole("checkbox", { name: /instructors are available/ }).check();
  await main.getByRole("button", { name: /^Match slots/ }).click();
  await page.locator("footer progress").waitFor();
  await page.locator("footer progress").waitFor({ state: "detached", timeout: 60000 });
  // Every booking of this export has optional warnings. Acknowledge them for all but three on Wednesday and the two open ones.
  await page.evaluate(async (skipped) => {
    const now = await (await fetch("/api/weekly")).json();
    const post = async (route, value) => {
      const reply = await fetch(`/api/weekly/${now.id}/${route}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(value) });
      if (!reply.ok) throw new Error(`${route} ${reply.status}`);
      return reply.json();
    };
    const scope = Object.fromEntries(now.slots.map(({ index, results }) => [index,
      Object.entries(results).filter(([id, { instructor }]) => instructor && !skipped.includes(id)).map(([id]) => id)]).filter(([, ids]) => ids.length));
    const plan = await post("review", { action: "acknowledge", scope, issue: "all", version: now.version });
    await post("confirm", { token: plan.token, apply: true });
  }, ["00220", "00221", "00222"]);
  await page.reload();
  const before = await report();
  assert.ok(before.slots.every(({ results }) => Object.values(results).every(({ lock }) => !lock)), "acknowledging locked a booking");
  assert.deepEqual(before.slots.map(({ assigned_groups }) => assigned_groups), [2, 8, 8, 0, 2]);

  // Accepting everything in Review takes what is assigned and has no open warning. It is only previewed here.
  await go(/Review/);
  await button("Bulk actions").click();
  await dialog.getByLabel("Bookings", { exact: true }).selectOption({ label: "All matched bookings (22)" });
  await dialog.getByLabel("Action", { exact: true }).selectOption("accept");
  await layouts("bulk");
  await button("Preview change", dialog).click();
  await dialog.getByText("17 of 22 bookings will be locked as confirmed. 3 stay under review. 2 are unassigned. No warning is acknowledged.").waitFor();
  await layouts("accept");
  await button("Cancel", dialog).click();
  await gone();
  assert.deepEqual(await report(), before);
  await layouts("review");

  // Three of five slots are ready. The other two may be asked for, and the service refuses them.
  await button("Finalize & export").click();
  await button("Finalize slots 1, 3 and 5…").waitFor();
  await layouts("ready");
  for (const slot of [2, 4]) await main.getByRole("checkbox", { name: new RegExp(`^Slot ${slot}, `) }).check();
  await button("Finalize slots 1, 2, 3, 4 and 5…").click();
  await dialog.getByRole("region", { name: "2 slots not finalized" }).waitFor();
  await layouts("preview");
  await button("Cancel", dialog).click();
  await gone();
  assert.deepEqual(await report(), before);

  // Draft files say so everywhere, and still show the two open bookings.
  await button("Reports").click();
  const whole = await both();
  assert.deepEqual(whole.names, ["management-assignment-draft.csv", "management-assignment-draft.pdf"]);
  assert.equal(whole.rows.length, 22);
  assert.equal(whole.rows.filter(({ status }) => status === "Unassigned").length, 2);
  assert.ok(whole.rows.every(({ class_id, swimmer_1_id }) => /^00\d{3}$/.test(class_id) && /^00\d{3}$/.test(swimmer_1_id)));
  // The export has birth dates only. Files give the ages that Review shows.
  assert.deepEqual([...new Set(whole.rows.map(({ swimmer_1_age }) => swimmer_1_age))].sort(), ["36", "8"]);
  assert.ok(whole.pages.length > 1);
  whole.pages.forEach((text, index) => {
    assert.ok(text.includes(`Page ${index + 1}`));
    assert.ok(text.some((line) => /^Assignment schedule . Draft$/.test(line)), `page ${index + 1} does not say it is a draft`);
  });
  await layouts("reports");
  assert.deepEqual(await report(), before);

  // A cancelled save writes nothing and leaves the page usable.
  const saved = (await fs.readdir(folder)).length;
  await answer({ canceled: true, filePath: "" });
  await button("Download PDF for management").click();
  await offered();
  await button("Download PDF for management").waitFor();
  assert.equal((await fs.readdir(folder)).length, saved);

  // Finalize the ready three. The others keep every detail.
  await button("Finalize", main.getByRole("group", { name: "Finalize and export" })).click();
  await button("Select 3 ready slots").click();
  await button("Finalize slots 1, 3 and 5…").click();
  await button("Finalize slots 1, 3 and 5", dialog).click();
  await gone();
  const after = await report();
  assert.deepEqual(after.slots.map((slot) => !!slot.finalized), [true, false, true, false, true]);
  for (const index of [1, 3]) assert.deepEqual(after.slots[index], before.slots[index]);
  for (const index of [0, 2, 4]) {
    for (const [id, booking] of Object.entries(after.slots[index].results)) {
      const { instructor, lock, issues } = before.slots[index].results[id];
      assert.deepEqual([booking.instructor, booking.lock, booking.issues], [instructor, lock, issues]);
    }
  }
  await layouts("finalized");

  // From open work to its booking and back.
  await main.getByRole("region", { name: /^Acknowledge/ }).getByRole("button").first().click();
  const panel = main.getByRole("complementary", { name: "Booking details" });
  await panel.waitFor();
  await layouts("issue");
  await button("Back to Finalize & export", panel).click();

  // Finalized slots are the default now.
  await button("Reports").click();
  const final = await both();
  assert.deepEqual(final.names, ["management-assignment-finalized.csv", "management-assignment-finalized.pdf"]);
  assert.equal(final.rows.length, 12);
  assert.ok(final.rows.every(({ review_state }) => review_state === "Finalized"));
  assert.doesNotMatch(final.printed, /Draft/);
  const grouped = main.getByLabel("Group by", { exact: true });
  await grouped.selectOption("instructor");
  const byPerson = await both();
  assert.deepEqual(byPerson.rows.map(({ class_id }) => class_id).sort(), final.rows.map(({ class_id }) => class_id).sort());
  assert.deepEqual(byPerson.rows.map(({ instructor_name }) => instructor_name), byPerson.rows.map(({ instructor_name }) => instructor_name).sort());
  await grouped.selectOption("time");

  // One slot, then one day.
  await main.getByLabel("Include", { exact: true }).selectOption("slots");
  await main.getByRole("checkbox", { name: /^Slot 5, / }).check();
  assert.deepEqual((await both()).rows.map(({ class_id }) => class_id), ["00240", "00241"]);
  await main.getByRole("checkbox", { name: /^Slot 5, / }).uncheck();
  await main.getByRole("checkbox", { name: /^Tuesday/ }).check();
  await main.getByText("None of these slots is finalized.").waitFor();
  await main.getByLabel("Finalized slots only").uncheck();
  assert.equal((await both()).rows.length, 9);
  await layouts("scope");
  await main.getByLabel("Include", { exact: true }).selectOption("all");

  await main.getByLabel("Report", { exact: true }).selectOption("unassigned");
  const open = await both();
  assert.equal(open.rows.length, 2);
  assert.ok(open.rows.every(({ reason, next_step }) => reason && next_step));
  await main.getByLabel("Report", { exact: true }).selectOption("analysis");
  assert.equal((await both()).rows.length, 22);
  await layouts("analysis");

  // One instructor's copy has nobody else in it, and nothing that identifies a record.
  await main.getByLabel("For", { exact: true }).selectOption("0");
  const mine = Object.values(after.slots).flatMap(({ results }) => Object.entries(results).filter(([, { instructor }]) => instructor === POOL[0]).map(([id]) => id));
  const own = await both("Teacher00301 Synthetic");
  assert.deepEqual(own.names, ["individual-assignment-draft.csv", "individual-assignment-draft.pdf"]);
  assert.deepEqual(own.rows.map(({ swimmer_1_name }) => swimmer_1_name).sort(), mine.map((id) => `Swimmer001${id.slice(3)} Example`).sort());
  assert.deepEqual(Object.keys(own.rows[0]).filter((key) => /_id|lock|score|reason|class/.test(key)), []);
  assert.doesNotMatch(own.printed, /Teacher0030[2-8]|Unassigned|Incomplete|\(00\d{3}\)|\b002\d\d\b/);
  assert.match(own.printed, /Assignment schedule for Teacher00301 Synthetic/);
  await layouts("individual");

  // Bookings chosen in Review become exactly that file.
  await go(/Review/);
  await main.getByRole("checkbox", { name: "Select Swimmer00100 Example", exact: true }).check();
  await button("Act on 1 selected").click();
  await dialog.getByLabel("Action", { exact: true }).selectOption("export");
  await button("Preview change", dialog).click();
  await button("Use 1 booking", dialog).click();
  await main.getByLabel("For", { exact: true }).selectOption("");
  assert.deepEqual((await both()).rows.map(({ class_id }) => class_id), ["00200"]);
  assert.deepEqual(await report(), after);
}

/** After a restart the results can be downloaded, never changed. */
async function recovered({ main, button, report, go, layouts, both }) {
  const before = await report();
  assert.equal(before.readonly, true);
  await go(/Finalize/);
  await main.getByText(/They can be downloaded, not changed/).waitFor();
  assert.equal(await main.getByRole("checkbox").count(), 0);
  await layouts("recovered");
  await button("View reports").click();
  const final = await both();
  assert.equal(final.rows.length, 12);
  assert.ok(final.rows.every(({ review_state }) => review_state === "Finalized"));
  assert.deepEqual(await report(), before);
}

async function run() {
  const profile = await fs.mkdtemp(path.join(os.tmpdir(), "aqua-finalize-"));
  if (shots) await fs.mkdir(shots, { recursive: true });
  try {
    await launch(profile, "files", finalize);
    await launch(profile, "restart", recovered);
  } finally {
    await fs.rm(profile, { recursive: true, force: true, maxRetries: 5 });
  }
}

run().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
