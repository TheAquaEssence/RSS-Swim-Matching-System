"use strict";

const assert = require("node:assert/strict");
const { slotOf } = require("./matching.cjs");
const { name } = require("./fixtures.cjs");

const formats = [[1440, 900], [1366, 768], [980, 768], [1093, 614], [911, 512], [781, 439], [683, 384]];
async function layouts({ page, react }, stage) {
  await page.evaluate(() => document.fonts.ready);
  assert.ok(await page.evaluate(() => [...document.fonts].some(face => face.family === "Inter" && face.status === "loaded")));
  const toggle = react ? page.getByRole("button", { name: /^Use (light|dark) theme$/ }) : page.locator("#themeToggle");
  // Toggle twice from the system default so each theme is explicitly applied.
  const darkFirst = (await toggle.getAttribute("aria-label")).includes("dark");
  for (const theme of darkFirst ? ["dark", "light"] : ["light", "dark"]) {
    await toggle.press("Enter");
    await page.locator(`html[data-theme="${theme}"]`).waitFor();
    for (const [width, height] of formats) {
      await page.setViewportSize({ width, height });
      const measured = await page.evaluate(() => document.documentElement.scrollWidth);
      // The original workspace sets an explicit 980px minimum. Record the limitation below that width.
      assert.ok(measured <= (react ? width : Math.max(980, width)), `${stage} ${width} ${theme}: page overflows`);
      if (measured > width) console.log(stage, theme, width, "requires horizontal scrolling to", measured);
    }
    await page.setViewportSize({ width: 1366, height: 768 });
  }
}

async function inspectReview(ctx) {
  const { page, main, react, button } = ctx;
  const rows = page.locator(react ? "main tbody button[aria-expanded]:visible" : "#reviewList article");
  await rows.nth(19).waitFor();
  assert.equal(await rows.count(), 20);
  await layouts(ctx, "review");
  // Read Chromium's accessibility tree. This checks semantics, not assistive technology speech.
  const session = await page.context().newCDPSession(page);
  try {
    const { nodes } = await session.send("Accessibility.getFullAXTree");
    const has = (role, label) => nodes.some(node =>
      !node.ignored && node.role?.value === role && (!label || label.test(node.name?.value ?? "")));
    assert.ok(has("heading", /^Review/), "Missing review heading");
    assert.ok(has("button", /^Unassigned/), "Missing named shortage filter");
    assert.ok(has("checkbox", /.+/), "Missing named selection control");
    assert.ok(has("status"), "Missing live status");
  } finally {
    await session.detach();
  }
  const open = react ? button(/^Unassigned/) : page.locator("#reviewSummary").getByRole("button", { name: /^Unassigned/ });
  const all = react ? button(/^All bookings/) : page.locator("#bookingFilter");
  assert.match(await open.innerText(), /98/);
  const measure = async (key, expected) => {
    const start = performance.now();
    await page.keyboard.press(key);
    await expected.waitFor();
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))));
    return Math.round(performance.now() - start);
  };
  const timings = [];
  for (let i = 0; i < 3; i++) {
    await open.focus();
    timings.push(await measure("Enter", react ? button(/^Show 78 more/) : page.locator("#reviewCount").filter({ hasText: "98 filtered" })));
    if (react) await all.press("Enter");
    else await all.selectOption("all");
    await (react ? button(/^Show 85 more/) : page.locator("#reviewCount").filter({ hasText: "105 filtered" })).waitFor();
  }
  console.log("Unassigned filter, ms", timings);
  if (react) {
    await rows.first().press("ArrowDown");
    assert.ok(await rows.nth(1).evaluate(el => el === document.activeElement));
    await page.keyboard.press("Enter");
    await main.getByRole("complementary", { name: "Booking details" }).locator("h2:focus").waitFor();
    await page.keyboard.press("Escape");
    await rows.nth(1).and(page.locator(":focus")).waitFor();
    await button(/^Show 85 more/).press("Enter");
    await rows.nth(104).waitFor();
  } else {
    await page.locator("#reviewPages").getByRole("button", { name: "Next" }).press("Enter");
    await page.getByText("Page 2 of 6").waitFor();
    await page.locator("#reviewPages").getByRole("button", { name: "Previous" }).press("Enter");
    await page.getByText("Page 1 of 6").waitFor();
  }
}

async function correctAndFinalize(ctx, original) {
  const { page, main, button, react, report } = ctx;
  const dialog = page.getByRole("dialog");
  const legacy = label => page.locator("#bookingReview").getByRole("button", { name: label, exact: true });
  const apply = async label => {
    await dialog.getByRole("button", { name: label, exact: true }).click();
    if (react) await dialog.waitFor({ state: "detached" });
    else await page.locator("#bookingReview:not([aria-busy])").waitFor();
  };
  const birth = "2017-01-01";
  if (react) {
    await main.getByRole("button", { name: new RegExp(`^${name("00101")} Example`) }).and(main.locator("[aria-expanded]")).press("Enter");
    await button(`Correct details for ${name("00102")} Example`).click();
    await dialog.getByLabel("Birth date", { exact: true }).fill(birth);
    await dialog.getByRole("button", { name: "Preview correction" }).click();
    await apply("Apply correction");
  } else {
    const editor = page.locator("#reviewList details").filter({ hasText: "Correct swimmer 00102" });
    await editor.locator("summary").press("Enter");
    await editor.getByLabel("Correction field").selectOption("dob");
    await editor.getByLabel("New value").fill(birth);
    await editor.getByRole("button", { name: "Preview correction" }).click();
    await apply("Apply changes");
  }
  const stale = await report();
  assert.deepEqual(stale.slots.filter(s => s.stale).map(s => s.index), [slotOf(original, "00201").index]);
  assert.equal(slotOf(stale, "00201").corrections["00102"].dob, birth);
  await page.waitForTimeout(5200);
  if (react) {
    await button(/^Match slot \d again…$/).click();
    await dialog.getByRole("button", { name: "Preview new results" }).click();
    await apply(/^Replace slot/);
    await button("Finalize & export").click();
    await button(/^Finalize slots .*…$/).click();
  } else {
    await legacy("Regenerate affected slots").click();
    await apply("Apply changes");
    await page.selectOption("#reviewScope", "all");
    await legacy("Finalize").click();
  }
  await dialog.waitFor();
  const regenerated = await report();
  assert.ok(regenerated.slots.every(s => !s.stale && !s.finalized));
  const kept = slotOf(regenerated, "00201").results["00201"];
  assert.deepEqual([kept.lock, kept.instructor], ["Keep", "00301"]);
  await apply(react ? /^Finalize slots / : "Finalize eligible slots");
  const final = await report();
  assert.equal(final.slots.filter(s => s.finalized).length, 4);
  assert.ok(!slotOf(final, "02100").finalized);
  assert.ok(!slotOf(final, "00203").finalized);
  for (const slot of final.slots) assert.deepEqual(slot.results, regenerated.slots[slot.index].results);
  if (react) await button("Reports").click();
  return final;
}

module.exports = { layouts, inspectReview, correctAndFinalize };
