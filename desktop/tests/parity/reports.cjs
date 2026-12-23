"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");
const { setTimeout: delay } = require("node:timers/promises");
const { parseCsv, parsePdf } = require("../report_files.cjs");
const { lessons, marker, name } = require("./fixtures.cjs");
const { slotOf } = require("./matching.cjs");

async function save({ app, profile, react, page, main, button }, kind, format) {
  const file = path.join(profile, `${kind}.${format}`);
  // Substitute the destination only. Keep the real preload, download checks and disk write.
  await app.evaluate(({ dialog }, filePath) => {
    dialog.showSaveDialog = async () => ({ canceled: false, filePath });
  }, file);
  if (react) {
    await main.getByLabel("Format", { exact: true }).selectOption(format);
    await main.locator('[aria-label="Report preview"][aria-busy="false"] table').waitFor();
    await button(new RegExp(`^Download ${format.toUpperCase()} for `)).press("Enter");
  } else {
    await page.locator(`#reviewReports [data-format="${format}"]`).press("Enter");
  }
  for (let i = 0; i < 200; i++) {
    const data = await fs.readFile(file).catch(() => null);
    if (data && (format === "csv" ? data.toString().endsWith("\r\n") : /%%EOF\s*$/.test(data.toString("latin1")))) return data;
    await delay(50);
  }
  throw new Error(`No completed ${kind} ${format} download`);
}

async function files(ctx, now, recovered = false) {
  const { page, main, react, report } = ctx;
  const finalOnly = react ? main.getByLabel("Finalized slots only") : page.locator("#reportFinal");
  await finalOnly.check();
  const results = {};
  for (const kind of recovered ? ["final"] : ["final", "assignment", "analysis", "unassigned", "individual"]) {
    if (kind === "assignment") await finalOnly.uncheck();
    if (kind === "individual" && react) await main.getByLabel("For", { exact: true }).selectOption("0");
    else if (kind !== "final") {
      const picker = react ? main.getByLabel("Report", { exact: true }) : page.locator("#reportKind");
      await picker.selectOption(kind === "individual" ? "assignment" : kind);
      if (kind === "individual") {
        await page.selectOption("#reportAudience", "individual");
        await page.selectOption("#reportInstructor", "0");
      }
    }
    // Never let a previous launch's saved file satisfy the restart check.
    const target = recovered ? "recovered-final" : kind;
    const csv = (await save(ctx, target, "csv")).toString("utf8");
    const rows = parseCsv(csv);
    const pdf = await save(ctx, target, "pdf");
    const pages = parsePdf(pdf);
    const printed = pages.flat().join(" ");
    for (const text of [csv, printed]) {
      assert.ok(!text.includes(marker));
      assert.doesNotMatch(text, /accommodation|medical|special.needs/i);
    }
    assert.ok(!pdf.includes(marker));
    const expected = lessons.filter(([id]) => {
      const slot = slotOf(now, id);
      const assigned = slot.results?.[id]?.instructor;
      if (kind === "individual") return assigned === "00301";
      if (kind === "unassigned") return !assigned;
      return kind !== "final" || slot.finalized;
    });
    assert.equal(rows.length, expected.length);
    const count = react ? main.locator('[aria-label="Report preview"] header') : page.locator("#reportCount");
    assert.match(await count.innerText(), new RegExp(`\\b${rows.length} bookings\\b`));
    assert.match(printed, new RegExp(`\\b${rows.length} bookings\\b`));
    assert.equal((printed.match(/ · Age /g) ?? []).length, expected.reduce((n, lesson) => n + lesson[5].length, 0));
    for (const [index, lines] of pages.entries()) {
      assert.ok(lines.includes(`Page ${index + 1}`));
      assert.ok(lines.some(line => line.endsWith(kind === "final" ? " · Finalized" : " · Draft")));
    }
    if (kind === "individual") {
      assert.ok(!Object.keys(rows[0]).some(field => /_id|lock|score|reason|class/.test(field)));
      for (const text of [csv, printed]) assert.doesNotMatch(text, /Synthetic Two|Unassigned|Incomplete|Pending|\b0\d{4}\b/);
      assert.match(printed, /Assignment schedule for Synthetic One/);
      assert.ok(rows.every(row => row.instructor_name === "Synthetic One" && row.status === "Assigned"));
      assert.deepEqual(rows.map(row => row.swimmer_1_name).sort(),
        expected.map(lesson => name(lesson[5][0]) + " Example").sort());
    } else {
      assert.deepEqual(rows.map(row => row.class_id).sort(), expected.map(([id]) => id).sort());
    }
    let offset = 0;
    for (const row of rows) {
      const [id, , , , , members] = expected.find(([cid, , , , , ids]) =>
        kind === "individual" ? row.swimmer_1_name === name(ids[0]) + " Example" : row.class_id === cid);
      const assigned = slotOf(now, id).results?.[id]?.instructor || "";
      if (kind !== "individual") {
        assert.equal(row.instructor_id, assigned);
        assert.equal(row.swimmer_1_id, members[0]);
        assert.equal(row.swimmer_2_id, members[1] ?? "");
        assert.ok(printed.includes(id));
        if (assigned) assert.ok(printed.includes(`${row.instructor_name} (${assigned}) · ${id}`));
        for (const sid of members) assert.ok(printed.includes(`(${sid})`));
      }
      for (const [i, sid] of members.entries()) {
        assert.equal(row[`swimmer_${i + 1}_name`], name(sid) + " Example");
        const key = sid === "00107" ? "Zoë" : name(sid) + " Example";
        const at = printed.indexOf(key, offset);
        assert.ok(at >= 0, "PDF member missing or out of order");
        offset = at + key.length;
      }
    }
    if (kind === "final") {
      assert.equal(rows.length, 5);
      assert.ok(rows.every(row => row.review_state === "Finalized"));
      assert.equal(rows.find(row => row.class_id === "00201").swimmer_2_age, "9");
      assert.equal(rows.find(row => row.class_id === "00204").weekday, "Monday, Wednesday");
      console.log("Unicode probe", { csvIntact: csv.includes("Zoë 李"), pdfTextIntact: printed.includes("Zoë 李"),
        dingbatsFallback: pdf.includes("/ZapfDingbats") });
    }
    if (kind === "assignment") {
      assert.equal(rows.filter(row => row.status === "Assigned").length, 7);
      assert.equal(rows.filter(row => row.status === "Unassigned").length, 98);
      assert.equal(rows.filter(row => row.status === "Pending").length, 1);
    }
    if (kind === "analysis") assert.ok(rows.some(row => row.continuity));
    if (kind === "unassigned") assert.ok(rows.every(row => row.reason && row.next_step));
    results[kind] = { rows, pages };
  }
  assert.deepEqual(await report(), now);
  return results;
}

module.exports = { files };
