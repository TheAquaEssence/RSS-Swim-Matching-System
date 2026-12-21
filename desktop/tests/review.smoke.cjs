// Run only with a disposable synthetic backend. Exercise the original results
// screen as well as the reviewed CSV, keeping both views independent.
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");
const os = require("node:os");
const { chromium } = require("playwright-core");

async function main() {
  const url = process.env.AQUA_SMOKE_URL;
  assert.ok(url && ["127.0.0.1", "localhost"].includes(new URL(url).hostname));
  const folder = await fs.mkdtemp(path.join(os.tmpdir(), "aqua-review-"));
  const browser = await chromium.launch(process.platform === "win32" ? { channel: "msedge" } : {});
  try {
    const page = await browser.newPage({ viewport: { width: 1024, height: 800 } });
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    const post = async (endpoint, data) => {
      const res = await page.request.post(new URL("/api/" + endpoint, url).href, { data });
      assert.ok(res.ok(), endpoint + " returned " + res.status());
      return res.json();
    };
    const files = {
      classes: [
        "class_id,day_of_week,start_time,end_time,instructor_id,swimmer_1_id,swimmer_2_id,session",
        "001,Mon,09:00,09:30,,01,,",
        "002,Mon,09:00,09:30,,02,,",
        "003,Mon,09:00,09:30,,03,,",
      ],
      swimmers: [
        "swimmer_id,first_name,last_name,age,skill_level,has_special_needs,notes,swimmer_type_id",
        "01,Test,One,8,4,0,,1",
        "02,Test,Two,8,4,0,,8",
        "03,Test,Three,8,4,0,,3",
      ],
      instructors: [
        "instructor_id,first_name,last_name,primary_color_id,secondary_color_id,primary_style_id,secondary_style_id,can_teach_babies,can_teach_adults,can_teach_adapted",
        "031,Sample,Coach,1,2,1,2,0,0,0",
        "032,Other,Coach,2,1,2,1,0,0,0",
      ],
    };
    for (const [purpose, lines] of Object.entries(files)) {
      const selected_path = path.join(folder, purpose + ".csv");
      await fs.writeFile(selected_path, lines.join("\n") + "\n");
      await post("pick_file", { purpose, selected_path });
    }
    const generated = await post("generate", { history_source: "none" });
    assert.ok(generated.ok);
    await page.goto(url);
    await page.waitForSelector('#resultsNavLink[aria-disabled="false"]');
    await page.click("#resultsNavLink");
    const results = page.locator("#results-section");
    assert.doesNotMatch(await results.innerText(), /confidence/i);
    await results.getByRole("button", { name: "Review bookings and preview alternatives" }).click();
    const review = page.locator("#bookingReview");
    await review.waitFor();
    assert.match(await page.innerText("#weekRows"), /reproducible draw using stable booking IDs/);
    const action = (name) => review.getByRole("button", { name, exact: true }).first().click();
    const confirm = async (name) => {
      await page.locator("#reviewDialog").getByRole("button", { name, exact: true }).click();
      await page.waitForSelector("#bookingReview:not([aria-busy])");
    };
    await action("Equal priority · 3");
    assert.equal(await review.locator("article").count(), 3);
    assert.equal(await review.getByText(/Acknowledgement required · Missing or conflicting registration term/).count(), 3);
    await review.getByLabel("Concerns to acknowledge").selectOption("shortage_draw");
    await page.selectOption("#reviewScope", "filtered");
    await action("Acknowledge concerns");
    await confirm("Apply changes");
    assert.equal(await review.getByText(/Acknowledged · Missing or conflicting registration term/).count(), 3);
    await page.selectOption("#bookingFilter", "open");
    const open = review.locator("article");
    assert.equal(await open.count(), 1);
    assert.match(await open.innerText(), /Preview a swap/);
    await page.waitForTimeout(5100);
    await action("Preview alternative");
    await page.getByText("Newly unassigned", { exact: true }).waitFor();
    await confirm("Cancel");
    assert.equal(await open.count(), 1);
    await page.waitForTimeout(5100);
    await action("Preview alternative");
    await confirm("Apply changes");
    await page.selectOption("#bookingFilter", "all");
    assert.equal(await review.getByText(/Locked · Manual choice/).count(), 1);
    await action("Undo last change");
    await confirm("Apply changes");
    assert.equal(await review.getByText(/Locked · Manual choice/).count(), 0);
    await page.selectOption("#bookingFilter", "open");
    await page.selectOption("#reviewScope", "filtered");
    await action("Export CSV");
    const download = page.waitForEvent("download");
    await confirm("Download selection");
    const csv = await fs.readFile(await (await download).path(), "utf8");
    assert.equal(csv.trim().split(/\r?\n/).length, 2);
    assert.match(csv, /Draft · Incomplete/);
    const reports = page.locator("#reviewReports");
    await action("Export CSV");
    await confirm("Choose report");
    assert.equal(await reports.locator("#reportScope").inputValue(), "selection");
    assert.match(await reports.innerText(), /1 booking/);
    await page.selectOption("#reportKind", "analysis");
    const filteredPdf = page.waitForEvent("download");
    await reports.locator('[data-format="pdf"]').click();
    assert.equal((await filteredPdf).suggestedFilename(), "management-analysis.pdf");
    await page.selectOption("#reportKind", "assignment");
    assert.equal(await reports.locator("#reportLayout").inputValue(), "time");
    await page.selectOption("#reportLayout", "instructor");
    await page.selectOption("#reportAudience", "individual");
    await page.getByRole("button", { name: /Choose reports for/ }).click();
    assert.equal(await reports.locator("#reportChoices input").isChecked(), true);
    for (const kind of ["assignment", "analysis", "unassigned"]) {
      await page.selectOption("#reportKind", kind);
      for (const format of ["csv", "pdf"]) {
        const pendingReport = page.waitForEvent("download");
        await reports.locator('[data-format="' + format + '"]').click();
        const file = await pendingReport;
        const prefix = kind === "assignment" ? "individual" : "management";
        assert.equal(file.suggestedFilename(), prefix + "-" + kind + "." + format);
        const data = await fs.readFile(await file.path());
        if (format === "pdf") assert.equal(data.subarray(0, 5).toString(), "%PDF-");
        else {
          assert.equal(data.toString().trim().split(/\r?\n/).length, kind === "analysis" ? 4 : 2);
          if (kind === "assignment") assert.doesNotMatch(data.toString(), /_id|Other Coach|Unassigned/);
        }
      }
    }
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    assert.deepEqual(errors, []);
    console.log("Standalone shortage, cancel, swap, undo and filtered export passed");
  } finally {
    await browser.close();
    await fs.rm(folder, { recursive: true, force: true });
  }
}
main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
