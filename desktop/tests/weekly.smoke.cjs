// Run against a fresh synthetic backend via AQUA_SMOKE_URL.
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const { chromium } = require("playwright-core");

const csv = (...rows) => rows.join("\r\n") + "\r\n";
const bundle = {
  format: "aqua-essence-jackrabbit-export",
  format_version: 2,
  exported_at: "2026-09-01T12:00:00Z",
  exporter: { name: "Jackrabbit Exporter", version: "1.1.0" },
  files: {
    "jackrabbit_students.csv": csv(
      "Student ID,Student First Name,Student Last Name,Family,Status,DOB,Age,Current Classes,Skill Level,Notes,Special Needs,Notes Capture Status,Special Needs Capture Status",
      "00101,Sample,Swimmer,Example,Active,,8,,4,,,blank,blank",
    ),
    "jackrabbit_classes.csv": csv(
      "Class ID,Class,instructor_id,Instructors,Days,Start Time,End Time,Location,Status,Session,Start Date,End Date,Cat 1,Open,Size",
      "00201,Lesson,,,Mon,16:00,16:30,Pool,Active,Fall,9/1/2026,12/1/2026,RSS,1,2",
      "00202,Lesson,,,Tue,16:00,16:30,Pool,Active,Fall,9/1/2026,12/1/2026,RSS,1,2",
    ),
    "jackrabbit_staff.csv": csv("Staff ID,Name,Status,Position,Instructor"),
    "jackrabbit_pairings.csv": csv(
      "swimmer_id,class_id,instructor_id,class_name,session,status",
      "00101,00201,,Lesson,,active",
      "00101,00202,,Lesson,,active",
    ),
  },
};

async function main() {
  assert.ok(process.env.AQUA_SMOKE_URL, "Set AQUA_SMOKE_URL to an isolated synthetic backend");
  const browser = await chromium.launch(process.platform === "win32" ? { channel: "msedge" } : {});
  try {
    const page = await browser.newPage({ viewport: { width: 980, height: 800 }, colorScheme: "dark" });
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.goto(process.env.AQUA_SMOKE_URL);
    await page.locator("#weeklyNavLink").press("Enter");
    await page.waitForSelector("#weeklyView h1:focus");
    const field = name => page.locator(`#weekForm [name="${name}"]`);
    const upload = (key, name, content) => field(key).setInputFiles({
      name, mimeType: name.endsWith(".csv") ? "text/csv" : "application/json", buffer: Buffer.from(content),
    });
    if (await page.locator("#weekEdit").isVisible()) await page.click("#weekEdit");
    await field("mode").selectOption("weekly");
    await field("monday").fill("2026-09-07");
    await field("profileSource").selectOption("file");
    await field("choice").selectOption("reassign");
    await upload("bundle", "aqua_essence_jackrabbit_export.json", JSON.stringify(bundle));
    await upload("availability", "availability.csv", csv(
      "instructor_id,date,start_time,end_time", "00301,2026-09-07,16:00,16:30",
    ));
    await upload("profiles", "profiles.csv", csv(
      "instructor_id,first_name,last_name,primary_color_id,secondary_color_id,primary_style_id,secondary_style_id,is_team_captain,can_teach_NL,can_teach_babies,can_teach_adults,can_teach_adapted",
      "00301,Synthetic,Coach,1,2,1,2,0,0,0,0,1",
    ));
    await page.click("#weekPreview");
    await page.waitForSelector("#weekTitle:focus");
    assert.equal(await page.locator("#weekRows tr").count(), 2);
    await page.click("#weekRun");
    await page.waitForSelector("#weekAssignments:visible");
    await page.selectOption("#weekFilter", "review");
    // The matched slot also needs a look, because its age and support evidence is incomplete.
    assert.equal(await page.locator("#weekRows tr").count(), 2);
    await page.locator("#weekRows summary").last().click();
    assert.match(await page.innerText("#weekRows"), /No confirmed availability/);
    const pending = page.waitForEvent("download");
    await page.click("#weekAssignments");
    const download = await pending;
    assert.match(await fs.readFile(await download.path(), "utf8"), /2026-09-07,00201,.*00301/);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await page.click("#weekEdit");
    await field("mode").selectOption("shared");
    const history = await page.request.post(new URL("/api/history/import", process.env.AQUA_SMOKE_URL).href, {
      multipart: { file: { name: "history.csv", mimeType: "text/csv",
        buffer: Buffer.from(csv("swimmer_id,instructor_id,session,num_sessions", "00101,00301,Prior,4")) } },
    });
    assert.ok(history.ok());
    await page.click('#weekForm a[href="#settings-history"]');
    await page.click("#historicalSessionsToggle");
    await page.waitForSelector(".session-selector-checkbox", { state: "attached" });
    await page.click("#historicalSelectAll");
    await page.waitForFunction(() => window.AquaHistory.request().selected_session_ids.length === 1);
    await page.click("#weeklyNavLink");
    assert.match(await page.innerText("#weekHistoryNote"), /1 chosen terms/);
    bundle.files["jackrabbit_classes.csv"] += "00203,Lesson,,,Wed,16:00,16:30,Pool,Active,Fall,9/1/2026,12/1/2026,RSS,1,2\r\n";
    bundle.files["jackrabbit_pairings.csv"] += "00101,00203,,Lesson,,active\r\n";
    await upload("bundle", "slots.json", JSON.stringify(bundle));
    await page.click("#weekPreview");
    await page.waitForSelector("#slotControls section");
    const pastPanel = page.locator("#slotControls section", { hasText: "Teaching history" });
    assert.match(await pastPanel.innerText(), /Saved history · terms Prior · 3 slots · 1 of 1 swimmers/);
    await pastPanel.getByText("Review, correct or exclude relationships").click();
    await pastPanel.getByLabel("Lessons for swimmer 00101, instructor 00301, Prior").fill("6");
    await pastPanel.getByRole("button", { name: "Use this lesson count for swimmer 00101, instructor 00301, Prior" }).click();
    await pastPanel.getByText("6 lessons, staff-reported").waitFor();
    const slots = page.locator("#slotControls section", { hasText: "Review assignments" });
    assert.equal(await slots.count(), 3);
    await slots.nth(1).locator("input").uncheck();
    await page.click("#previewChoices");
    await page.check("#confirmPool");
    assert.match(await page.innerText("#weekOptions"), /Saved history .*2 slots/);
    // The same backend just ran the dated pilot and enforces a five-second generation limit.
    await page.waitForTimeout(5100);
    assert.match(await page.innerText("#poolText"), /listed instructor.*2 selected/);
    await page.click("#weekRun");
    await page.waitForSelector("#weekRows tr.complete, #weekRows td.complete");
    await page.waitForFunction(() => document.querySelectorAll("#weekRows td.complete").length === 2);
    assert.match(await page.innerText("#weekRows"), /Unprocessed/);
    await page.waitForSelector("#bookingReview:visible");
    const review = page.locator("#bookingReview");
    const dialog = page.locator("#reviewDialog");
    const action = name => review.getByRole("button", {name, exact:true}).first().click();
    const confirm = async name => {
      await dialog.getByRole("button", {name, exact:true}).click();
      await page.waitForSelector('#bookingReview:not([aria-busy])');
    };
    assert.equal(await review.locator("article").count(), 2);
    assert.doesNotMatch(await review.innerText(), /confidence/i);
    await page.selectOption("#reviewScope", "all");
    await action("Lock");
    await confirm("Cancel");
    assert.equal(await review.getByText("Locked · Staff lock", {exact:false}).count(), 0);
    await action("Lock");
    await confirm("Apply changes");
    assert.equal(await review.getByText("Locked · Staff lock", {exact:false}).count(), 2);
    await action("Undo last change");
    await confirm("Apply changes");
    const editor = review.locator("article details").first();
    await editor.locator("summary").click();
    await editor.getByLabel("Correction field").selectOption("age");
    await editor.getByLabel("New value").fill("5");
    await editor.getByLabel("Correction scope").selectOption("all");
    await action("Preview correction");
    await dialog.getByRole("heading", { name: "Preview correct · 2 of 2 bookings eligible" }).waitFor();
    await confirm("Apply changes");
    await review.getByText(/2 corrections in 2 outdated slots/).waitFor();
    await page.waitForTimeout(5100);
    await action("Regenerate affected slots");
    await confirm("Apply changes");
    await action("Finalize");
    await confirm("Finalize eligible slots");
    await review.getByText("Download finalized slots").waitFor();
    // Finalizing offers the corrected count. It is saved only after an explicit choice.
    const offer = page.locator("#historySave");
    await offer.getByText("4 reported lessons").waitFor();
    const stored = async () => (await page.request.get(new URL("/api/historical_pairings", process.env.AQUA_SMOKE_URL).href)).text();
    assert.match(await stored(), /00101,00301,Prior,4/);
    await offer.getByRole("checkbox").check();
    await offer.getByRole("button", { name: /Use the correction value/ }).click();
    await offer.getByRole("button", { name: "Save the selected corrections" }).click();
    await offer.getByText("Selected corrections saved.").waitFor();
    assert.match(await stored(), /00101,00301,Prior,6/);
    await page.check("#reportFinal");
    await page.selectOption("#reportScope", "days");
    await page.locator("#reportChoices input").first().check();
    assert.match(await page.innerText("#reportCount"), /1 slot selected · 1 booking/);
    const pdf = page.waitForEvent("download");
    await page.click('#reviewReports [data-format="pdf"]');
    assert.equal((await pdf).suggestedFilename(), "management-assignment.pdf");
    assert.deepEqual(errors, []);
    console.log("Weekly preview, mixed results, review filter and combined download passed");
  } finally {
    await browser.close();
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
