"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");
const { fixtures } = require("./fixtures.cjs");

// Native paths are Windows-only. Stage disposable copies through the same selection endpoint
// on both platforms, then generate and open the result in each real renderer.
async function separate({ page, main, button, profile, react }) {
  const folder = path.join(profile, "examples", "demo", "matching");
  await fs.cp(path.resolve(__dirname, "../../../examples/demo/matching"), folder, { recursive: true });
  for (const purpose of ["classes", "swimmers", "instructors", "historical_pairings"]) {
    const status = await page.evaluate(async body => (await fetch("/api/pick_file", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    })).status, { purpose, selected_path: path.join(folder, purpose + ".csv") });
    assert.equal(status, 200);
  }
  await page.reload();
  // No locator focus or mouse after staging. Fail if normal keyboard traversal cannot reach a control.
  const keyAt = async (target, key = "Enter", reverse = false) => {
    await target.and(page.locator(':enabled:not([aria-disabled="true"])')).waitFor({ timeout: 60000 });
    const focused = target.and(page.locator(":focus"));
    for (let n = 0; n < 80; n++) {
      if (await focused.count()) return page.keyboard.press(key);
      await page.keyboard.press(reverse ? "Shift+Tab" : "Tab");
    }
    throw new Error(`Keyboard could not reach ${target}`);
  };
  if (react) {
    await keyAt(page.getByLabel("Import from"), "End");
    await keyAt(button("Select slots"), "Enter", true);
    await keyAt(main.getByRole("checkbox", { name: /instructors are available/ }), "Space");
    await keyAt(button("Match slot"), "Enter", true);
    await keyAt(button("Review results"), "Enter", true);
    await main.locator("tbody button[aria-expanded]").nth(3).waitFor();
  } else {
    await keyAt(page.locator("#generateButton"));
    await page.locator("#results-body tr").nth(3).waitFor({ timeout: 60000 });
  }
  const result = await page.evaluate(async () => (await fetch("/api/latest_generation_result")).json());
  assert.equal(result.history.source, "csv");
  assert.deepEqual(result.unassigned, []);
  const pairs = Object.fromEntries(result.matches.map(m => [m.class_id, m.instructor_id]));
  assert.deepEqual(pairs, { "00201": "1", "00202": "2", "00203": "00303", "00204": "00304" });
  return pairs;
}

async function importFiles({ page, react, profile, main, button, report }, mode) {
  const files = await fixtures(profile, mode);
  const history = mode === "v3" ? "none" : mode === "terms" ? "database" : mode;
  // Seed the same saved relationship even when the operator will override or omit it.
  assert.equal(await page.evaluate(async text => {
    const data = new FormData();
    data.set("file", new File([text], "saved.csv", { type: "text/csv" }));
    return (await fetch("/api/history/import", { method: "POST", body: data })).ok;
  }, files.saved), true);
  const recurring = mode === "database" || mode === "v3";
  if (react) {
    const upload = (label, file) => page.getByLabel(`${label} input`, { exact: true }).setInputFiles(file);
    await upload("Choose Jackrabbit bundle", files.bundle);
    await upload("Choose available instructors", files.profiles);
    await main.getByLabel("Fill blanks from saved profiles").uncheck();
    const source = page.getByLabel("Teaching history", { exact: true });
    assert.equal(await source.inputValue(), "database");
    await source.selectOption(history);
    if (mode === "terms") {
      await button("Choose terms…").click();
      const dialog = page.getByRole("dialog");
      await dialog.getByRole("checkbox", { name: /Winter/ }).uncheck();
      await dialog.getByRole("button", { name: "Use 1 term" }).click();
    }
    if (history === "csv") await upload("Choose history file", files.history);
    await button("Check files").press("Enter");
    if (recurring) {
      await button(/^Confirm starts…/).click();
      const dialog = page.getByRole("dialog");
      await dialog.getByRole("checkbox").first().check();
      await dialog.getByRole("button", { name: /^Confirm/ }).click();
      await dialog.waitFor({ state: "detached" });
    }
    await button("Select slots").press("Enter");
    await main.getByRole("heading", { name: "Select slots" }).waitFor();
  } else {
    await page.locator("#weeklyNavLink").press("Enter");
    await page.locator("#weeklyView h1:focus").waitFor();
    const field = key => page.locator(`#weekForm [name="${key}"]`);
    await field("mode").selectOption("shared");
    await field("profileSource").selectOption("file");
    await field("choice").selectOption("keep");
    assert.equal(await field("history_source").inputValue(), "database");
    await field("history_source").selectOption(history);
    if (mode === "terms") {
      await page.click('#weekForm a[href="#settings-history"]');
      await page.click("#historicalSessionsToggle");
      await page.getByRole("checkbox", { name: /Winter/ }).uncheck();
      await page.locator("#weeklyNavLink").press("Enter");
      await page.locator("#weekHistoryNote").filter({ hasText: /1 chosen terms/ }).waitFor();
    }
    for (const key of history === "csv" ? ["bundle", "profiles", "history"] : ["bundle", "profiles"]) {
      await field(key).setInputFiles(files[key]);
    }
    await page.locator("#weekPreview").press("Enter");
    await page.locator("#weekTitle:focus").waitFor();
    if (recurring) {
      await page.getByText(/^Confirm recurring starts/).click();
      await page.locator("#slotControls fieldset input").first().check();
      await Promise.all([
        page.waitForResponse("**/adjust"),
        page.getByRole("button", { name: "Confirm selected recurring starts" }).click(),
      ]);
      await page.getByText(/^Confirm recurring starts/).waitFor({ state: "hidden" });
    }
  }
  const now = await report();
  assert.equal(now.history_source, history);
  assert.equal(now.selected_session_ids.length, history === "database" ? 1 : 0);
  return now;
}

const slotOf = (report, id) => report.slots.find(slot => Object.hasOwn(slot.membership ?? {}, id));

async function match(ctx, mode) {
  const { page, react, main, button, report, profile } = ctx;
  const full = mode === "database";
  const before = await importFiles(ctx, mode);
  const slot = index => react ? main.getByRole("checkbox", { name: new RegExp(`^Slot ${index + 1},`) })
    : page.locator(`#slotControls section[data-slot="${index}"] > label > input`);
  const check = react ? button("Check selection") : page.locator("#previewChoices");
  const confirm = react ? main.getByRole("checkbox", { name: /instructors are available/ }) : page.locator("#confirmPool");
  const run = react ? button(/^Match slot/) : page.locator("#weekRun");
  const checkSelection = async () => {
    const [reply] = await Promise.all([page.waitForResponse("**/choices"), check.click()]);
    assert.equal(reply.status(), 200);
    return reply.json();
  };
  let last = -Infinity;
  const generate = async (pause = false) => {
    await checkSelection();
    await confirm.and(page.locator(":enabled")).waitFor();
    assert.equal(await confirm.isChecked(), false);
    await confirm.press("Space");
    // Respect the actual service's minimum interval between run starts.
    const remaining = 5200 - (performance.now() - last);
    if (remaining > 0) await page.waitForTimeout(remaining);
    const [started] = await Promise.all([page.waitForResponse("**/run"), run.click()]);
    last = performance.now();
    assert.equal(started.status(), 200);
    if (pause) {
      const stop = page.getByRole("button", { name: react ? "Stop after this slot" : "Pause after slot" });
      const [reply] = await Promise.all([page.waitForResponse("**/pause"), stop.click()]);
      assert.equal(reply.status(), 200);
    }
    const status = react ? page.locator("footer progress") : page.locator("#weekStatus");
    if (react) {
      if (!pause) await status.waitFor();
      await status.waitFor({ state: "hidden", timeout: 90000 });
    } else {
      await status.filter({ hasText: pause ? /Completed slots are preserved/ : /Review generated results/ }).waitFor({ timeout: 90000 });
    }
    const now = await report();
    assert.equal(now.phase, pause ? "paused" : "finished");
    return now;
  };

  if (!full) {
    const target = slotOf(before, mode === "v3" ? "000201" : "00205");
    await slot(target.index).check();
    if (mode === "v3") {
      assert.deepEqual(target.weekdays, ["Monday", "Wednesday"]);
      assert.match(JSON.stringify(before.warnings), /retry/i);
      const retry = await page.evaluate(async id =>
        (await (await fetch(`/api/weekly/${id}/import-summary`)).json()).retry, before.id);
      assert.equal(retry.outcome, "complete");
      assert.equal(retry.files.reduce((sum, file) => sum + file.unresolved, 0), 3);
      if (react) await main.getByLabel("Keep this assignment").check();
    }
    const done = await generate();
    const item = done.slots[target.index];
    assert.equal(item.assigned_groups, 1);
    const booking = Object.values(item.results)[0];
    if (mode === "v3") assert.equal(booking.instructor, "000301");
    if (mode === "csv") assert.equal(booking.instructor, "00302");
    if (mode === "terms") assert.equal(booking.instructor, "00301");
    if (mode === "none") assert.deepEqual(booking.history, {});
    assert.equal(booking.origin === "continuity", mode === "csv" || mode === "terms");
    return done;
  }

  assert.equal(before.slots.length, 6);
  const first = slotOf(before, "00201").index;
  const overlap = slotOf(before, "00203").index;
  const retry = slotOf(before, "00206").index;
  assert.deepEqual(slotOf(before, "00204").weekdays, ["Monday", "Wednesday"]);
  await slot(first).check();
  if (react) {
    assert.ok(await slot(overlap).isDisabled());
    await main.getByLabel("Keep all 2").check();
    await main.getByText(/Also kept for booking 00202/).waitFor();
  } else {
    await slot(overlap).check();
    const [refused] = await Promise.all([page.waitForResponse("**/choices"), check.click()]);
    assert.equal(refused.status(), 400);
    await page.locator("#weekError").filter({ hasText: /overlap/i }).waitFor();
    await slot(overlap).uncheck();
  }
  for (const { index } of before.slots) if (index !== overlap) await slot(index).check();
  const conflict = await checkSelection();
  assert.equal(conflict.totals.blocked, 2);
  assert.ok(react ? await confirm.isDisabled() : await confirm.isHidden());
  await page.getByLabel(/^Booking 00202/).selectOption("reassign");
  const paused = await generate(true);
  const kept = paused.slots[first];
  assert.equal(kept.results["00201"].lock, "Keep");
  assert.equal(kept.results["00201"].instructor, "00301");
  assert.equal(kept.results["00202"].instructor, "00302");
  assert.ok(!kept.results["00202"].lock);
  assert.equal(paused.slots[overlap].exported, false);
  assert.equal(paused.slots[retry].status, "ready");

  // Block only the output path of one pending slot. Every other worker can finish normally.
  assert.match(paused.id, /^job_[a-f0-9]{32}$/);
  const obstruction = path.join(profile, "jobs", paused.id, `slot_${retry}`, "filled.tmp");
  await fs.mkdir(obstruction);
  const partial = await generate();
  await fs.rmdir(obstruction);
  assert.equal(partial.slots[retry].status, "review");
  assert.equal(partial.slots[retry].exported, false);
  assert.equal(partial.slots.filter(s => s.exported).length, 4);
  assert.deepEqual(partial.slots[first], kept);
  if (react) {
    assert.ok(await slot(overlap).isDisabled());
    await button("Select 1 failed slot").click();
  } else {
    await slot(retry).check();
  }
  const done = await generate();
  assert.equal(done.slots[retry].assigned_groups, 1);
  for (const s of partial.slots.filter(s => s.exported)) assert.deepEqual(done.slots[s.index], s);
  assert.equal(done.slots[overlap].exported, false);
  assert.equal(slotOf(done, "00204").assigned_groups, 1);
  const claim = slotOf(done, "00205").results["00205"];
  assert.equal(claim.instructor, "00301");
  assert.equal(claim.origin, "continuity");
  assert.equal(slotOf(done, "02100").assigned_groups, 2);
  if (react) await button("Review results").press("Enter");
  return done;
}

module.exports = { match, separate, slotOf };
