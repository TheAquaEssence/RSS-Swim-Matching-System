"use strict";

// Drives the real packaged Electron renderer through the critical operator
// workflow. Playwright Core contributes no browser binary; Electron's bundled
// Chromium is the browser under test.

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { createRequire } = require("node:module");
const { performance } = require("node:perf_hooks");
const { setTimeout: delay } = require("node:timers/promises");
const assignmentFixture = require("./assignment_fixture.json");

const repositoryRoot = path.resolve(__dirname, "../..");
const requireFromDesktop = createRequire(path.join(repositoryRoot, "desktop", "package.json"));

const REPORT_PREFIX = "AQUA_RENDERER_REPORT=";
const DEFAULT_TIMEOUT_MS = 120_000;
// The route rate-limits consecutive successful runs from their start time.
const GENERATE_INTERVAL_MS = 5_100;

function requireFile(filePath, label) {
  if (!path.isAbsolute(filePath) || !fs.statSync(filePath, { throwIfNoEntry: false })?.isFile()) {
    throw new Error(`${label} is missing`);
  }
}

async function waitForDownloadedFile(filePath) {
  const deadline = Date.now() + 30_000;
  while (Date.now() < deadline) {
    const stat = fs.statSync(filePath, { throwIfNoEntry: false });
    if (stat?.isFile() && stat.size > 0) return stat.size;
    await new Promise((resolve) => setTimeout(resolve, 100));
  }
  throw new Error(`export was not written: ${filePath}`);
}

async function captureRendererExport(page, buttonSelector, expectedPath) {
  await page.locator(buttonSelector).waitFor({ state: "visible" });
  return await page.evaluate(async ({ selector, expectedPath }) => {
    let captured = null;
    const originalClick = HTMLAnchorElement.prototype.click;
    HTMLAnchorElement.prototype.click = function captureClick() {
      captured = { url: this.href, suggestedName: this.download || "" };
    };
    try {
      document.querySelector(selector)?.click();
    } finally {
      HTMLAnchorElement.prototype.click = originalClick;
    }
    if (!captured?.url) throw new Error(`export button did not create a download: ${selector}`);
    const url = new URL(captured.url);
    if (url.origin !== location.origin || (expectedPath && url.pathname !== expectedPath)) {
      throw new Error(`export button did not point to the current local result: ${selector}`);
    }
    const response = await fetch(captured.url, { cache: "no-store" });
    if (!response.ok) throw new Error(`export fetch failed with HTTP ${response.status}`);
    const bytes = Array.from(new Uint8Array(await response.arrayBuffer()));
    return {
      ...captured,
      bytes,
      contentType: response.headers.get("content-type") || "",
    };
  }, { selector: buttonSelector, expectedPath });
}

function writeSmokeInputs(directory) {
  fs.mkdirSync(directory);
  return Object.fromEntries(Object.entries(assignmentFixture.files).map(([name, lines]) => {
    const filePath = path.join(directory, name);
    const bytes = Buffer.from(`${lines.join("\n")}\n`);
    fs.writeFileSync(filePath, bytes, { flag: "wx" });
    return [name, { filePath, bytes }];
  }));
}

function readClassCsv(bytes, label) {
  const text = bytes.toString("utf8").replace(/^\uFEFF/, "");
  const rows = [];
  let row = [];
  // A sticky match reads one CSV field and its delimiter, including escaped
  // quotes and delimiters inside quoted fields. IDs stay as strings.
  const field = /(?:"((?:[^"]|"")*)"|([^",\r\n]*))(,|\r\n|\n|\r|$)/y;
  while (field.lastIndex < text.length) {
    const cell = field.exec(text);
    assert(cell, `${label}: malformed CSV field`);
    row.push(cell[1] === undefined ? cell[2] : cell[1].replaceAll('""', '"'));
    if (cell[3] !== ",") {
      rows.push(row);
      row = [];
    }
  }
  if (row.length) rows.push([...row, ""]);
  const fields = rows.shift() || [];
  const required = ["class_id", "swimmer_1_id", "swimmer_2_id", "instructor_id"];
  assert(required.every((name) => fields.includes(name)) && new Set(fields).size === fields.length,
    `${label}: invalid class CSV header`);
  return indexClasses(rows.map((cells) => {
    assert.equal(cells.length, fields.length, `${label}: malformed class row`);
    return Object.fromEntries(fields.map((name, index) => [name, cells[index]]));
  }), label);
}

function indexClasses(rows, label) {
  const index = new Map();
  for (const row of rows) {
    assert(typeof row.class_id === "string" && row.class_id && !index.has(row.class_id),
      `${label}: missing or duplicate class_id`);
    index.set(row.class_id, row);
  }
  return index;
}

function compareAssignmentResult(bookings, expectedInstructors, result, csvBytes) {
  assert(result.ok === true && Array.isArray(result.matches), "generation result is missing matches");
  assert.deepEqual(result.unassigned, [], "generation did not assign the full synthetic roster");
  const matches = indexClasses(result.matches, "matches");
  const filled = readClassCsv(csvBytes, "CSV export");
  const classIds = [...bookings.keys()].sort();
  assert.deepEqual(Object.keys(expectedInstructors).sort(), classIds, "fixture class IDs differ from source");
  assert.deepEqual([...matches.keys()].sort(), classIds, "match class IDs differ from source");
  assert.deepEqual([...filled.keys()].sort(), classIds, "CSV export class IDs differ from source");
  const assigned = [];
  for (const [classId, source] of bookings) {
    const match = matches.get(classId);
    const row = filled.get(classId);
    const pair = Boolean(source.swimmer_2_id);
    const members = pair ? [source.swimmer_1_id, source.swimmer_2_id] : [source.swimmer_1_id];
    assert.equal(match.type, pair ? "pair" : "individual", `wrong match type for class ${classId}`);
    assert.deepEqual(pair ? [match.swimmer_1_id, match.swimmer_2_id] : [match.swimmer_id], members,
      `match: wrong booked members for class ${classId}`);
    assert.deepEqual([row.swimmer_1_id, row.swimmer_2_id], [source.swimmer_1_id, source.swimmer_2_id],
      `CSV export: wrong booked members for class ${classId}`);
    const instructor = expectedInstructors[classId];
    assert.equal(match.instructor_id, instructor, `unexpected match instructor for class ${classId}`);
    assert.equal(row.instructor_id, instructor, `unexpected CSV instructor for class ${classId}`);
    assigned.push({ instructor, members: members.sort() });
  }
  return assigned;
}

async function selectInputs(page, inputs, roster, selectPath) {
  // Setting the class CSV clears history, so choose it before the history CSV.
  for (const [purpose, name] of [["classes", roster], ["swimmers", "swimmers.csv"],
    ["instructors", "instructors.csv"], ["historical_pairings", "historical_pairings.csv"]]) {
    const selection = await page.evaluate(async ({ purpose, selectedPath }) => {
      const response = await fetch("/api/pick_file", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ purpose, selected_path: selectedPath }),
        cache: "no-store",
      });
      return { status: response.status, body: await response.json().catch(() => ({})) };
    }, { purpose, selectedPath: selectPath(inputs[name].filePath) });
    assert(selection.status === 200 && selection.body?.ok === true,
      `selecting synthetic ${purpose} CSV failed (HTTP ${selection.status})`);
  }
  await page.reload({ waitUntil: "domcontentloaded" });
  await page.locator("#matchingNavLink").click();
  await page.waitForFunction((filename) => !document.getElementById("generateButton")?.disabled
    && document.getElementById("classesFileMeta")?.textContent?.includes(filename), roster);
}

async function observeGenerate(page, button, choice, fingerprint) {
  const [response] = await Promise.all([
    page.waitForResponse((response) => isGenerateRequest(response.request())),
    button.click(),
  ]);
  const body = response.request().postDataJSON();
  assert(body.history_source === "csv" && Array.isArray(body.selected_session_ids)
    && body.selected_session_ids.length === 0 && body.assignment_choice === choice
    && body.assignment_fingerprint === fingerprint, "renderer sent an unexpected generation request");
  return response;
}

function isGenerateRequest(request) {
  return new URL(request.url()).pathname === "/api/generate" && request.method() === "POST";
}

async function exerciseAssignmentWorkflow(page, { inputs, appDataPath, artifactsPath, record, selectPath = (file) => file }) {
  const generate = page.locator("#generateButton");
  const dialog = page.getByRole("dialog", { name: "Existing instructor assignments", exact: true });
  const existing = "classes-existing.csv";
  const existingBookings = readClassCsv(inputs[existing].bytes, "source");
  const expectedReview = [...existingBookings].filter(([, row]) => row.instructor_id).map(([classId, row]) => ({
    class_id: classId,
    instructors: [[row.instructor_id, row.instructor_name]],
  }));
  assert(expectedReview.length > 0, "the existing-assignment fixture has no assignments");

  const checkSourceBytes = () => {
    for (const [name, { filePath, bytes }] of Object.entries(inputs)) {
      assert(fs.readFileSync(filePath).equals(bytes), `generation changed the source ${name}`);
    }
  };
  const requestReview = async () => {
    const response = await observeGenerate(page, generate);
    assert.equal(response.status(), 409, "expected assignment review to return HTTP 409");
    const review = await response.json();
    assert(review.ok === false && review.error_kind === "assignment_choice_required",
      "HTTP 409 did not request existing-assignment review");
    assert.deepEqual(review.existing_assignments, expectedReview, "review assignments differ from the source");
    assert(typeof review.assignment_fingerprint === "string" && review.assignment_fingerprint.trim(),
      "review fingerprint is missing");
    await dialog.waitFor({ state: "visible" });
    for (const { class_id: classId, instructors: [[instructor, name]] } of expectedReview) {
      await dialog.getByText(`Class ${classId}: ${name} (${instructor})`, { exact: true }).waitFor({ state: "visible" });
    }
    return review.assignment_fingerprint;
  };

  let requestCount = 0;
  let lastGenerateRequest = 0;
  const countRequest = (request) => {
    if (!isGenerateRequest(request)) return;
    requestCount += 1;
    lastGenerateRequest = performance.now();
  };
  page.on("request", countRequest);
  try {
    await selectInputs(page, inputs, existing, selectPath);
    await requestReview();
    await dialog.getByRole("button", { name: "Cancel", exact: true }).click();
    await dialog.waitFor({ state: "hidden" });
    await page.locator("#output").getByText(/^Matching cancelled\./).waitFor({ state: "visible" });
    const latest = await page.evaluate(async () => {
      const response = await fetch("/api/latest_generation_result", { cache: "no-store" });
      return { status: response.status, body: await response.json() };
    });
    assert(latest.status === 200 && latest.body.ok === true && latest.body.has_result === false,
      "Cancel left a completed result available");
    assert.equal(requestCount, 1, "Cancel sent a second generation request");
    const jobs = path.join(appDataPath, "jobs");
    for (const job of fs.readdirSync(jobs)) {
      assert(!["result.json", "classes_filled.csv"].some((name) => fs.existsSync(path.join(jobs, job, name))),
        "Cancel left completed job files");
    }
    checkSourceBytes();
    record("Cancel left the source bytes unchanged and created no completed result");

    let report;
    for (const [choice, label] of [["keep", "Keep existing instructors"], ["reassign", "Reassign instructors"],
      ["blank", null]]) {
      const roster = label ? existing : "classes-blank.csv";
      if (choice === "reassign") await page.locator("#matchingNavLink").click();
      if (!label) await selectInputs(page, inputs, roster, selectPath);
      if (choice !== "keep") {
        await delay(Math.max(0, GENERATE_INTERVAL_MS - (performance.now() - lastGenerateRequest)));
      }
      const before = requestCount;
      const fingerprint = label ? await requestReview() : undefined;
      const button = label ? dialog.getByRole("button", { name: label, exact: true }) : generate;
      const generated = await observeGenerate(page, button, label ? choice : undefined, fingerprint);
      assert.equal(generated.status(), 200, `${choice} generation did not return HTTP 200`);
      await dialog.waitFor({ state: "hidden" });
      assert.equal(requestCount - before, label ? 2 : 1, `${choice} sent an unexpected number of requests`);

      const result = await generated.json();
      const exportPath = result.result_files?.filled_classes_export;
      assert(typeof exportPath === "string" && /^\/jobs\/job_[0-9a-f]{32}\/classes_filled\.csv$/.test(exportPath),
        "generation is missing a local filled-classes CSV export URL");
      await page.locator("#results-section").waitFor({ state: "visible" });
      const csv = await captureRendererExport(page, "#downloadFilledClassesButton", exportPath);
      const csvBytes = Buffer.from(csv.bytes);
      const bookings = label ? existingBookings : readClassCsv(inputs[roster].bytes, "source");
      if (!label) assert([...bookings.values()].every((row) => !row.instructor_id && !row.instructor_name),
        "the blank-assignment fixture has existing assignments");
      const assigned = compareAssignmentResult(bookings, assignmentFixture.expected_instructors[choice], result, csvBytes);
      const rendered = await page.locator("#results-body tr").evaluateAll((rows) => rows.map((row) => ({
        instructor: row.querySelector('[data-type="instructor"][data-id]')?.dataset.id,
        members: [...row.querySelectorAll('[data-type="swimmer"][data-id]')].map((link) => link.dataset.id).sort(),
      })));
      const instructorOrder = (left, right) => (left.instructor || "").localeCompare(right.instructor || "");
      assert.deepEqual(rendered.sort(instructorOrder), assigned.sort(instructorOrder),
        `${choice} results table differs from the assigned instructors and members`);
      checkSourceBytes();
      if (!label) fs.writeFileSync(path.join(artifactsPath, "classes_filled.csv"), csvBytes);
      report = {
        matchCount: rendered.length,
        assignedCount: assigned.reduce((sum, row) => sum + row.members.length, 0),
        csvBytes: csvBytes.length,
      };
      record(`${label || "Blank assignments generated without review"}. Verified roster, response, renderer rows and CSV export`);
    }
    return report;
  } finally {
    page.off("request", countRequest);
  }
}

async function runRendererSmoke({ executablePath, userDataPath, artifactsPath }) {
  requireFile(executablePath, "packaged Electron executable");
  const { _electron: electron } = requireFromDesktop("playwright-core");
  const installationPath = path.dirname(executablePath);
  for (const directory of [userDataPath, artifactsPath]) {
    const relative = path.relative(installationPath, directory);
    assert(path.isAbsolute(relative) || relative === ".." || relative.startsWith(`..${path.sep}`),
      "smoke data and artifacts must be outside the installation directory");
    fs.mkdirSync(directory, { recursive: true });
  }
  const scratch = fs.mkdtempSync(path.join(userDataPath, "run-"));
  const appDataPath = path.join(scratch, "app-data");
  const pdfPath = path.join(artifactsPath, "matching_report.pdf");
  const report = {
    steps: [],
    matchCount: 0,
    assignedCount: 0,
    themes: {},
    exportBytes: {},
  };
  const record = (step) => {
    report.steps.push(step);
    process.stdout.write(`renderer-smoke: ok — ${step}\n`);
  };
  const pageErrors = [];
  let electronApplication = null;
  let page = null;
  let failed = false;

  try {
    fs.mkdirSync(appDataPath);
    const inputs = writeSmokeInputs(path.join(scratch, "inputs"));
    electronApplication = await electron.launch({
      executablePath,
      cwd: path.dirname(executablePath),
      env: { ...process.env, AQUA_USER_DATA: appDataPath },
      timeout: DEFAULT_TIMEOUT_MS,
    });
    const mainWindow = await electronApplication.firstWindow({ timeout: DEFAULT_TIMEOUT_MS });
    const activeUserData = await electronApplication.evaluate(({ app }) => app.getPath("userData"));
    assert(path.relative(activeUserData, appDataPath) === "", "Electron did not use the disposable profile");
    page = mainWindow;
    page.setDefaultTimeout(DEFAULT_TIMEOUT_MS);
    page.on("pageerror", (error) => pageErrors.push(String(error?.stack || error)));

    await page.locator("#hostStatusText").waitFor({ state: "visible" });
    await page.waitForFunction(
      () => document.getElementById("hostStatusText")?.textContent?.includes("online"),
    );
    report.themes.matching = await page.locator("html").getAttribute("data-theme") || "dark";
    record("packaged renderer reached Host: online");

    const desktopBridgeProbe = await page.evaluate(async () => {
      const openInputFile = window.AquaDesktop?.dialogs?.openInputFile;
      if (typeof openInputFile !== "function") {
        return { available: false, handlerResponded: false };
      }
      try {
        await openInputFile("__renderer_smoke_probe__");
        return { available: true, handlerResponded: false };
      } catch (error) {
        return {
          available: true,
          handlerResponded: String(error).includes("Unsupported input-file purpose"),
        };
      }
    });
    if (!desktopBridgeProbe.available || !desktopBridgeProbe.handlerResponded) {
      throw new Error("native input-file dialog bridge or IPC handler is unavailable");
    }
    record("native input-file dialog bridge and IPC handler responded");

    const assignment = await exerciseAssignmentWorkflow(page, { inputs, appDataPath, artifactsPath, record });
    report.matchCount = assignment.matchCount;
    report.assignedCount = assignment.assignedCount;
    report.exportBytes.csv = assignment.csvBytes;
    await page.screenshot({ path: path.join(artifactsPath, "matching-results.png"), fullPage: true });

    await page.locator("#results-body").getByRole("button", { name: /open review details/i }).first().click();
    await page.locator("#profile-drawer.open").waitFor({ state: "visible" });
    const drawerText = (await page.locator("#drawer-content").innerText()).trim();
    if (!drawerText) throw new Error("match review drawer opened without content");
    await page.locator("#drawer-close").click();
    record("opened a rendered match review and profile detail");

    await page.locator("#explainabilityNavLink").click();
    await page.waitForURL(/\/xai\/$/);
    await page.waitForFunction(
      (expected) => Number(document.getElementById("stat-assigned")?.textContent) === expected,
      report.assignedCount,
    );
    report.themes.explainability = await page.locator("html").getAttribute("data-theme") || "dark";
    if (report.themes.explainability !== report.themes.matching) {
      throw new Error(
        `theme changed between Matching and Explainability: ${JSON.stringify(report.themes)}`,
      );
    }
    await page.locator('.tab[data-view="explorer"]').click();
    await page.locator("#explorer-table tbody tr").first().waitFor({ state: "visible" });
    await page.screenshot({ path: path.join(artifactsPath, "xai-explorer.png"), fullPage: true });
    record(`loaded XAI overview and Match Explorer in shared ${report.themes.matching} theme`);

    await page.getByRole("link", { name: "Matching", exact: true }).click();
    await page.waitForURL((url) => url.pathname === "/");
    await page.locator("#resultsNavLink").click();
    await page.locator("#results-section").waitFor({ state: "visible" });

    await page.locator("#dataSettingsNavLink").click();
    await page.locator("#dataSettingsView").waitFor({ state: "visible" });
    await page.locator("#manageInstructorsButton").click();
    await page.locator("#instructor-editor-modal").waitFor({ state: "visible" });
    const [previewResponse] = await Promise.all([
      page.waitForResponse((response) => new URL(response.url()).pathname === "/api/instructors/import/preview"
        && response.request().method() === "POST"),
      page.locator("#instructor-import-file-input").setInputFiles(inputs["instructors.csv"].filePath),
    ]);
    if (!previewResponse.ok()) {
      throw new Error(`renderer import preview failed with HTTP ${previewResponse.status()}`);
    }
    const preview = await previewResponse.json();
    if (preview?.ok !== true) throw new Error("renderer import preview returned a failed payload");
    const importReview = page.locator("#instructor-import-review-modal[open]");
    await importReview.waitFor({ state: "visible" });
    await page.screenshot({ path: path.join(artifactsPath, "instructor-import.png"), fullPage: true });
    await page.locator("#instructor-import-review-cancel").click();
    await importReview.waitFor({ state: "hidden" });
    await page.locator("#instructor-editor-close").click();
    record("submitted and cancelled an instructor CSV import preview from the renderer");

    await page.locator("#resultsNavLink").click();
    await page.locator("#results-section").waitFor({ state: "visible" });
    const pdfExport = await captureRendererExport(page, "#reopenPdfButton");
    fs.writeFileSync(pdfPath, Buffer.from(pdfExport.bytes));
    report.exportBytes.pdf = await waitForDownloadedFile(pdfPath);
    if (!fs.readFileSync(pdfPath).subarray(0, 5).equals(Buffer.from("%PDF-"))) {
      throw new Error("renderer PDF export does not have a PDF signature");
    }
    record("resolved and fetched the authenticated PDF export from the renderer control");

    if (pageErrors.length) {
      throw new Error(`renderer page error(s): ${pageErrors.join("\n")}`);
    }
    return report;
  } catch (error) {
    if (page) {
      await page.screenshot({
        path: path.join(artifactsPath, "failure.png"),
        fullPage: true,
        timeout: 5_000,
      }).catch(() => {});
    }
    failed = true;
    throw error;
  } finally {
    try {
      // Report a failed close, but never in place of the original failure.
      if (electronApplication) await electronApplication.close().catch((error) => { if (!failed) throw error; });
    } finally {
      fs.rmSync(scratch, { recursive: true, force: true, maxRetries: 3 });
    }
  }
}

async function main() {
  const rawArguments = process.argv.slice(2);
  if (rawArguments.length !== 3 || rawArguments.some((value) => !value)) {
    throw new Error(
      "usage: node electron_renderer_smoke.cjs <Aqua Essence.exe> <user-data-dir> <artifacts-dir>",
    );
  }
  const [executablePath, userDataPath, artifactsPath] = rawArguments.map((value) =>
    path.resolve(value));
  const report = await runRendererSmoke({ executablePath, userDataPath, artifactsPath });
  process.stdout.write(`${REPORT_PREFIX}${JSON.stringify(report)}\n`);
}

if (require.main === module) {
  main().catch((error) => {
    let message = String(error?.message || error);
    const [executable, ...directories] = process.argv.slice(2).filter(Boolean).map((value) => path.resolve(value));
    const privatePaths = executable ? [repositoryRoot, path.dirname(executable), ...directories] : [repositoryRoot];
    for (const privatePath of privatePaths.sort((a, b) => b.length - a.length)) {
      message = message.replaceAll(privatePath, "<path>").replaceAll(privatePath.replaceAll("\\", "/"), "<path>");
    }
    process.stderr.write(`renderer-smoke: FAILED — ${message}\n`);
    process.exitCode = 1;
  });
}

module.exports = {
  REPORT_PREFIX,
  captureRendererExport,
  exerciseAssignmentWorkflow,
  runRendererSmoke,
  waitForDownloadedFile,
  writeSmokeInputs,
};
