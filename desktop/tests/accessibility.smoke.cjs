// Run with AQUA_SMOKE_URL pointing at start.py --no-browser --data-dir <fresh-directory>.
const { chromium } = require("playwright-core");
const assert = require("node:assert/strict");

// Resolve computed color-mix() and composite translucent backgrounds over the card.
function textContrast(element) {
  const context = document.createElement("canvas").getContext("2d");
  const paint = color => {
    context.fillStyle = color;
    context.fillRect(0, 0, 1, 1);
  };
  const luminance = () => {
    const [r, g, b, a] = context.getImageData(0, 0, 1, 1).data;
    if (a !== 255) throw new Error("No opaque background for " + element.outerHTML);
    const linear = x => x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4;
    return 0.2126 * linear(r / 255) + 0.7152 * linear(g / 255) + 0.0722 * linear(b / 255);
  };
  const layers = [];
  for (let node = element; node; node = node.parentElement) {
    const style = getComputedStyle(node);
    if (style.opacity !== "1" || style.filter !== "none" || style.backgroundImage !== "none") {
      throw new Error("Unsupported compositing on " + (node.id || node.className));
    }
    layers.push(style.backgroundColor);
  }
  layers.reverse().forEach(paint);
  const background = luminance();
  paint(getComputedStyle(element).color);
  const text = luminance();
  return (Math.max(text, background) + 0.05) / (Math.min(text, background) + 0.05);
}

async function checkTheme(browser, theme) {
  const page = await browser.newPage({ colorScheme: theme, reducedMotion: "reduce" });
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  await page.route("**/api/sessions", route => route.fulfill({ json: { ok: true, sessions: [
    { id: 7, label: "Demo 2026", pairing_count: 1, sources: ["history_csv"] },
  ] } }));
  await page.goto(process.env.AQUA_SMOKE_URL);
  await page.waitForFunction(() => !!window.AquaHistory);
  await page.evaluate(() => document.fonts.ready);
  assert.ok(await page.evaluate(() => [...document.fonts].some(face =>
    face.family === "Inter" && face.status === "loaded")));
  assert.match(await page.locator("#matchingView h1").evaluate(el => getComputedStyle(el).fontFamily), /^Inter,/);
  assert.equal(await page.locator("html").getAttribute("data-theme"), theme);

  const minima = {};
  async function measure(control, state) {
    const ratio = await control.evaluate(textContrast);
    assert.ok(ratio >= 4.5, theme + " " + state + " " + control + " contrast " + ratio);
    minima[state] = Math.min(minima[state] ?? Infinity, ratio);
  }

  // Exercise a real import error without reading a file or writing to the backend.
  await page.locator("#jackrabbitImportFileInput").setInputFiles({
    name: "invalid.json", mimeType: "application/json", buffer: Buffer.from("{}"),
  });
  await measure(page.locator("#jackrabbitImportStatus.missing"), "error");
  await measure(page.locator("#sourceValidationStatus"), "warning");
  await measure(page.locator("#runReadinessStatus"), "warning");
  const select = page.getByRole("button", { name: "Select file classes.csv", exact: true });
  await select.waitFor();
  await page.evaluate(() => window.AquaSettingsFiles.refreshUiFromHost({
    last_selected_files: { classes: "demo.csv", instructors: "pool.csv" },
  }));
  await page.getByRole("button", { name: "Change file classes.csv", exact: true }).waitFor();

  const names = new Set();
  async function checkActions() {
    for (const button of await page.locator(".file-row button:visible, .session-selector-panel button:visible").all()) {
      const label = await button.evaluate(el => {
        if (el.id === "historyClearButton" || el.id === "manageInstructorsButton") return el.textContent.trim();
        const caption = el.closest(".file-row")?.querySelector(".file-label");
        return el.textContent.trim() + " " + (caption?.textContent || "Saved history terms");
      });
      assert.equal(await button.and(page.getByRole("button", { name: label, exact: true })).count(), 1, label);
      assert.ok(!names.has(label), "Ambiguous button " + label);
      names.add(label);
      await page.mouse.move(0, 0);
      await measure(button, "normal");
      await button.hover();
      await measure(button, "hover");
      await page.mouse.move(0, 0);
      await button.focus();
      await page.keyboard.press("Shift+Tab");
      await page.keyboard.press("Tab");
      assert.ok(await button.evaluate(el => el.matches(":focus-visible") && getComputedStyle(el).outlineStyle !== "none"), label);
      await measure(button, "focus");
    }
  }
  await checkActions();
  await page.locator(".history-shortcut a").press("Enter");
  await page.locator("#settings-history h2:focus").waitFor();
  await page.locator("#returnToMatching").press("Enter");
  await page.locator("#matchingView h1:focus").waitFor();
  await page.locator("#dataSettingsNavLink").press("Enter");
  await page.locator("#dataSettingsView h1:focus").waitFor();
  await page.locator("#historicalSessionsToggle").press("Space");
  await page.locator("#historicalSessionSearch:focus").waitFor();
  const year = page.locator(".session-year-header");
  await year.press("Enter");
  assert.equal(await year.getAttribute("aria-expanded"), "false");
  await year.press("Space");
  assert.equal(await year.getAttribute("aria-expanded"), "true");
  await checkActions();
  await page.locator("#manageInstructorsButton").press("Enter");
  await page.locator("#instructor-editor-modal[open]").waitFor();
  const incomplete = page.locator("#instructor-editor-incomplete-toggle");
  await incomplete.press("Space");
  assert.equal(await incomplete.getAttribute("aria-pressed"), "true");
  const staffing = page.locator("#instructor-editor-stats-toggle");
  await staffing.press("Space");
  assert.equal(await staffing.getAttribute("aria-expanded"), "true");
  await page.keyboard.press("Escape");
  await page.locator("#manageInstructorsButton:focus").waitFor();

  await page.evaluate(() => {
    renderResults({ summary: { assigned_swimmers: 1 }, matches: [{
      swimmer_id: "01", swimmer_name: "Demo", instructor_id: "02", instructor_name: "Sample",
      review_label: "Priority review", compatibility_score: 34, flags: [{ title: "Check profile", severity: "urgent" }],
    }] });
    showWorkspaceView("results");
  });
  await page.locator("#results-section h1:focus").waitFor();
  const row = page.locator("#results-body .needs-review");
  for (const motion of ["no-preference", "reduce"]) {
    await page.emulateMedia({ reducedMotion: motion });
    const badge = row.locator(".confidence-badge");
    assert.equal(await badge.evaluate(el => getComputedStyle(el).animationName), "none");
    await measure(badge, "confidence");
    await measure(row.locator(".review-text-urgent"), "urgent");
    const review = row.getByRole("button", { name: /Urgent.*Demo/ });
    await review.press("Enter");
    await page.locator("#drawer-close:focus").waitFor();
    assert.ok(await page.locator(".app-shell").evaluate(el => el.inert));
    await page.keyboard.press("Escape");
    assert.ok(await review.evaluate(el => el === document.activeElement));
    assert.ok(await page.locator("#profile-drawer").evaluate(el => el.inert));
  }
  assert.deepEqual(errors, []);
  console.log(theme, names.size, "actions, minimum ratios", minima);
  await page.close();
}

(async () => {
  assert.ok(process.env.AQUA_SMOKE_URL, "Set AQUA_SMOKE_URL to an isolated synthetic backend");
  const browser = await chromium.launch({ channel: process.platform === "win32" ? "msedge" : undefined, headless: true });
  try {
    console.log(process.platform === "win32" ? "Edge" : "Chromium", browser.version());
    for (const theme of ["dark", "light"]) await checkTheme(browser, theme);
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
