"use strict";

// Design-system behavior in source Electron, with synthetic records only.
// Build first: npm --prefix renderer run build, then build:fixture.
// Usage: node desktop/tests/renderer-design.smoke.cjs [screenshot-folder]
// FastAPI serves the real preview document, headers and fonts. Only the script
// and stylesheet are swapped for the fixture bundle.
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const os = require("node:os");
const path = require("node:path");
const { _electron: electron } = require("playwright-core");

const FIXTURE = path.resolve(__dirname, "../../.dist/renderer-fixture/assets");
const shots = process.argv[2] && path.resolve(process.argv[2]);
const SIZES = [[1440, 900], [1366, 768], [980, 768]];

const box = (locator) => locator.evaluate((element) => {
  const { x, y, width, height } = element.getBoundingClientRect();
  return { x, y, width, height };
});

// Text that is cut off, controls outside the window or behind something else, and low contrast.
function inspectLayout() {
  const problems = [];
  const visible = (element) => element.checkVisibility({ visibilityProperty: true });
  if (document.documentElement.scrollWidth > innerWidth) problems.push("page overflows sideways");
  if (document.body.scrollHeight > innerHeight + 1) problems.push("page scrolls vertically");

  for (const element of document.querySelectorAll("main :is(button, select, input), header :is(button, a)")) {
    if (!visible(element) || element.closest("[hidden]")) continue;
    const { left, right, top, bottom, width, height } = element.getBoundingClientRect();
    const name = element.getAttribute("aria-label") || element.textContent;
    if (left < 0 || right > innerWidth) problems.push(`outside window: ${name}`);
    const [x, y] = [left + width / 2, top + height / 2];
    const scroller = element.closest('[class*="_scroll_"], [class*="_detailsBody_"], [class*="_rail_"]');
    const area = scroller?.getBoundingClientRect();
    if (area && (y < area.top || y > area.bottom)) continue;
    if (y > innerHeight || y < 0) {
      problems.push(`below window: ${name}`);
      continue;
    }
    const hit = document.elementFromPoint(x, y);
    const covered = !hit || !(element.contains(hit) || hit.contains(element) || hit.closest("label")?.contains(element));
    if (covered && !hit?.closest("thead, [class*=_group_]")) problems.push(`covered: ${name}`);
  }

  for (const element of document.querySelectorAll('[class*="_age_"], [class*="_tag_"], thead th, [class*="_views_"] button')) {
    if (!visible(element) || element.closest("[hidden]") || !element.textContent.trim()) continue;
    const cell = element.closest("td, th, [class*=_views_]").getBoundingClientRect();
    const range = document.createRange();
    range.selectNodeContents(element);
    const text = range.getBoundingClientRect();
    if (text.right > cell.right + 0.5 || text.left < cell.left - 0.5) problems.push(`cut off: ${element.textContent}`);
  }

  const context = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
  const luminance = () => {
    const linear = (value) => (value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4);
    const [r, g, b] = context.getImageData(0, 0, 1, 1).data;
    return 0.2126 * linear(r / 255) + 0.7152 * linear(g / 255) + 0.0722 * linear(b / 255);
  };
  const paint = (color) => {
    context.fillStyle = color;
    context.fillRect(0, 0, 1, 1);
  };
  let lowest = Infinity;
  for (const element of document.querySelectorAll("body *")) {
    const text = [...element.childNodes].some((node) => node.nodeType === 3 && node.data.trim());
    if (!text || !visible(element) || element.closest("[hidden], option")) continue;
    const layers = [];
    for (let node = element; node; node = node.parentElement) layers.push(getComputedStyle(node).backgroundColor);
    paint("#fff");
    layers.reverse().forEach(paint);
    const background = luminance();
    paint(getComputedStyle(element).color);
    const ink = luminance();
    const ratio = (Math.max(ink, background) + 0.05) / (Math.min(ink, background) + 0.05);
    lowest = Math.min(lowest, ratio);
    if (ratio < 4.5) problems.push(`contrast ${ratio.toFixed(2)}: ${element.textContent.trim().slice(0, 40)}`);
  }
  return { problems, lowest };
}

async function checkWidths(page, resize) {
  let lowest = Infinity;
  const search = page.getByRole("searchbox", { name: "Search bookings" });
  for (const theme of ["light", "dark"]) {
    const toggle = page.getByRole("button", { name: `Use ${theme} theme` });
    if (await toggle.count()) await toggle.click();
    await page.mouse.move(0, 0);
    assert.equal(await page.evaluate(() => getComputedStyle(document.body).backgroundColor),
      theme === "light" ? "rgb(238, 243, 244)" : "rgb(15, 29, 33)");
    for (const [width, height] of SIZES) {
      await resize(width, height);
      const measured = {};
      for (const state of ["closed", "open"]) {
        if (state === "open") await page.getByRole("button", { name: /Alexandrina/ }).click();
        const { problems, lowest: contrast } = await page.evaluate(inspectLayout);
        assert.deepEqual(problems, [], `${theme} ${width} ${state}`);
        lowest = Math.min(lowest, contrast);
        measured[state] = await box(search);
        if (shots) await page.screenshot({ path: path.join(shots, `review-${state}-${width}-${theme}.png`) });
      }
      assert.deepEqual(measured.open, measured.closed, `search moved at ${width}`);
      const wide = width > 1180;
      assert.equal(await page.getByRole("navigation", { name: "Slots" }).isVisible(), wide);
      assert.equal(await page.getByRole("combobox", { name: "Slot" }).isVisible(), !wide);
      await page.keyboard.press("Escape");
      await page.getByRole("complementary").waitFor({ state: "detached" });
    }
  }
  console.log("Widths, search position, labels and themes. Lowest text contrast", lowest.toFixed(2));
}

async function checkKeyboard(page, resize) {
  await resize(1366, 768);
  const focused = () => page.evaluate(() => document.activeElement.getAttribute("aria-label")
    || document.activeElement.textContent.trim());
  const list = page.locator('[class*="_scroll_"]:visible');

  await page.getByRole("button", { name: /Nia Bergeron/ }).focus();
  await page.keyboard.press("ArrowDown");
  assert.match(await focused(), /^Callum Reid/);
  await page.keyboard.press("Shift+Tab");
  assert.equal(await focused(), "Select Callum Reid and Imogen Reid");
  await page.keyboard.press("Space");
  assert.equal(await page.getByRole("complementary").count(), 0, "selection opened details");
  await page.getByRole("button", { name: "Act on 1 selected" }).waitFor();

  // Move past the progressive limit, then open and close a row far down the list.
  await page.getByRole("button", { name: "Show 16 more" }).click();
  await page.waitForFunction(() => document.activeElement.textContent.startsWith("Eli Birch"));
  for (let step = 0; step < 5; step += 1) await page.keyboard.press("ArrowDown");
  const row = await focused();
  const before = await list.evaluate((element) => element.scrollTop);
  assert.ok(before > 0);
  await page.keyboard.press("Enter");
  assert.equal(await focused(), "June Birch");
  assert.equal(await page.getByRole("button", { name: /^June Birch/ }).getAttribute("aria-expanded"), "true");
  await page.keyboard.press("Escape");
  assert.equal(await focused(), row);
  assert.equal(await list.evaluate((element) => element.scrollTop), before);

  // Leaving and returning keeps the list, its place and the filters.
  await page.getByRole("button", { name: "Import, done" }).click();
  assert.equal(await focused(), "Import files");
  assert.equal(new URL(page.url()).hash, "");
  await page.goBack();
  assert.equal(await focused(), "Review");
  assert.equal(await list.evaluate((element) => element.scrollTop), before);
  console.log("Row focus, selection, Escape, scroll and return focus");
}

async function checkFilters(page) {
  await page.getByRole("button", { name: /^Unassigned/ }).click();
  await page.getByRole("status").filter({ hasText: "Unassigned: 2 bookings" }).waitFor({ state: "attached" });
  await page.getByRole("button", { name: "Filter", exact: true }).click();
  await page.getByLabel("Type").selectOption("semi-private");
  await page.getByRole("button", { name: "Filter bookings" }).click();
  await page.getByRole("searchbox").fill("Sage");
  assert.equal(new URL(page.url()).hash, "#review?show=unassigned&type=semi-private");
  assert.deepEqual(await page.getByRole("group", { name: "Show" }).getByRole("button").allTextContents(),
    ["All bookings 1", "Needs attention 1", "Unassigned 1"]);

  await page.reload();
  await page.getByText("unsaved changes were lost").waitFor();
  assert.equal(new URL(page.url()).hash, "#review?show=unassigned&type=semi-private");
  assert.equal(await page.getByRole("searchbox").inputValue(), "");
  await page.evaluate(() => { location.hash = "#review?show=Sage%20Cole&id=0209"; });
  await page.waitForFunction(() => location.hash === "#review");
  console.log("Live counts, address filters and reload message");
}

async function checkOverlays(page) {
  const tooltip = page.locator('[data-radix-popper-content-wrapper]');
  async function adjacent(trigger) {
    const [from, to] = [await box(trigger), await box(tooltip)];
    const gap = Math.min(Math.abs(to.y - from.y - from.height), Math.abs(from.y - to.y - to.height));
    assert.ok(gap <= 8 && to.x < from.x + from.width && to.x + to.width > from.x, "overlay is not beside its control");
    assert.ok(await tooltip.evaluate((element) => {
      const { x, y, width, height } = element.getBoundingClientRect();
      return element.contains(document.elementFromPoint(x + width / 2, y + height / 2))
        && x >= 0 && y >= 0 && x + width <= innerWidth && y + height <= innerHeight;
    }), "overlay is covered or outside the window");
  }

  const tools = page.getByRole("button", { name: "Tools" });
  await tools.focus();
  await page.keyboard.press("Enter");
  await adjacent(tools);
  await page.keyboard.press("Escape");
  assert.equal(await tools.evaluate((element) => element === document.activeElement), true);

  await page.getByRole("button", { name: /^Callum Reid/ }).click();
  const help = page.getByRole("button", { name: "Help with compatibility" });
  await page.getByRole("button", { name: "Close booking details" }).focus();
  await page.keyboard.press("Tab");
  assert.equal(await help.evaluate((element) => element === document.activeElement), true);
  await adjacent(help);
  assert.match(await help.evaluate((element) => document.getElementById(element.getAttribute("aria-describedby")).textContent),
    /Unknown personality/);
  await page.keyboard.press("Escape");
  await tooltip.waitFor({ state: "detached" });
  assert.equal(await page.getByRole("complementary").count(), 1, "Escape closed two things");

  const choose = page.getByRole("button", { name: "Choose instructor…" });
  await choose.focus();
  await page.keyboard.press("Enter");
  const inDialog = page.getByRole("button", { name: "Help with qualified and free" });
  await inDialog.focus();
  await adjacent(inDialog);
  assert.equal(await page.locator("dialog [data-radix-popper-content-wrapper]").count(), 1);
  if (shots) await page.screenshot({ path: path.join(shots, "dialog-help-1366.png") });
  await page.keyboard.press("Escape");
  await tooltip.waitFor({ state: "detached" });
  await page.getByRole("button", { name: "Compare change" }).click();
  assert.equal(await page.locator("dialog").count(), 1);
  await page.getByRole("dialog", { name: "Compare change" }).waitFor();
  await page.keyboard.press("Escape");
  await page.getByRole("dialog").waitFor({ state: "detached" });
  assert.equal(await choose.evaluate((element) => element === document.activeElement), true);
  assert.equal(await page.getByRole("complementary").count(), 1);
  assert.equal(await page.locator("style").count(), 0, "a style element was injected");
  console.log("Menu, help and dialogs under the served policy");
}

async function checkOtherStates(page, resize) {
  await resize(980, 768);
  const blocked = page.getByRole("button", { name: "Finalize & export" }).first();
  await blocked.click({ force: true }); // aria-disabled still accepts a click to show its reason
  await page.getByRole("tooltip").filter({ hasText: "Resolve 2 unassigned bookings first." }).waitFor({ state: "attached" });
  assert.equal(new URL(page.url()).hash.startsWith("#review"), true);
  await page.keyboard.press("Escape");
  await page.getByRole("combobox", { name: "Slot" }).selectOption("slot-d");
  await page.getByRole("heading", { name: "Slot D is blocked" }).waitFor();
  assert.deepEqual((await page.evaluate(inspectLayout)).problems, []);
  await page.getByRole("button", { name: "Tools" }).click();
  await page.getByRole("menuitem", { name: "Prior results" }).click();
  await page.getByText("Loading bookings").first().waitFor({ state: "attached" });
  assert.deepEqual((await page.evaluate(inspectLayout)).problems, []);
  if (shots) await page.screenshot({ path: path.join(shots, "loading-980.png") });
  await page.goBack();

  // 1366 pixels at 200% scaling. Controls wrap and the page scrolls down, not sideways.
  await resize(683, 384);
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  console.log("Blocked, loading and 200% scaling layouts");
}

async function main() {
  const profile = await fs.mkdtemp(path.join(os.tmpdir(), "aqua-renderer-design-"));
  if (shots) await fs.mkdir(shots, { recursive: true });
  const application = await electron.launch({
    executablePath: require("electron"),
    args: [path.resolve(__dirname, ".."), "--react-renderer"],
    chromiumSandbox: true,
    env: { ...process.env, AQUA_USER_DATA: profile },
  });
  try {
    const page = await application.firstWindow({ timeout: 45000 });
    page.setDefaultTimeout(5000);
    await page.locator('footer[data-connection="ready"]').waitFor({ timeout: 20000 });
    const errors = [];
    page.on("console", (message) => message.type() === "error" && errors.push(message.text()));
    page.on("pageerror", (error) => errors.push(error.message));
    for (const name of ["renderer.js", "renderer.css"]) {
      await page.route(`**/assets/${name}`, (route) => route.fulfill({ path: path.join(FIXTURE, name) }));
    }
    const response = await page.reload();
    assert.match(response.headers()["content-security-policy"], /script-src 'self'; style-src 'self' 'unsafe-inline';/);
    await page.evaluate(() => document.fonts.ready);
    assert.equal(await page.evaluate(() => document.fonts.check('14px "Inter"')), true);
    const resize = (width, height) => page.setViewportSize({ width, height });

    await resize(1366, 768);
    await page.getByRole("heading", { name: "Import files" }).waitFor();
    await page.getByRole("button", { name: "Review", exact: true }).click();
    await checkWidths(page, resize);
    await checkKeyboard(page, resize);
    await checkFilters(page);
    await checkOverlays(page);
    await checkOtherStates(page, resize);
    assert.deepEqual(errors, []);
  } finally {
    await application.close();
    await fs.rm(profile, { recursive: true, force: true, maxRetries: 5 });
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
