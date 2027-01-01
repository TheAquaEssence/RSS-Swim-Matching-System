"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const FRONTEND = path.join(__dirname, "..", "..", "frontend");

function fakeElement(tag) {
  return {
    tag,
    children: [],
    listeners: {},
    classList: { add() {}, remove() {}, toggle() {} },
    append(...nodes) { this.children.push(...nodes); },
    appendChild(node) { this.append(node); return node; },
    addEventListener(type, listener) { this.listeners[type] = listener; },
    setAttribute() {},
    removeAttribute() {},
    showModal() { this.open = true; },
    close() { this.open = false; },
    remove() { this.removed = true; },
  };
}

test("Generate asks about existing assignments and resends with the Keep choice", async () => {
  const output = fakeElement("div");
  const generateButton = fakeElement("button");
  const body = fakeElement("body");
  const requests = [];
  const views = [];
  const replies = [
    {
      ok: false,
      error_kind: "assignment_choice_required",
      assignment_fingerprint: "synthetic-fingerprint",
      existing_assignments: [{ class_id: "007", instructors: [["001", "Sample Instructor"]] }],
    },
    { ok: true, summary: { assigned_swimmers: 2, classes: 1 } },
  ];
  const context = vm.createContext({
    window: {},
    document: {
      body,
      createElement: fakeElement,
      getElementById: () => null,
    },
    getElementByIdOrThrow: (id) => ({ output, generateButton })[id],
    showWorkspaceView: (view) => views.push(view),
    fetch: async (url, options) => {
      requests.push({ url, body: JSON.parse(options.body) });
      const reply = replies.shift();
      return { ok: reply.ok, json: async () => reply };
    },
  });
  for (const file of ["shared/ui_utils.js", "assignment_choice.js", "generate_flow.js"]) {
    vm.runInContext(fs.readFileSync(path.join(FRONTEND, file), "utf8"), context, { filename: file });
  }
  vm.runInContext("const esc = window.AquaUi.escapeHtml; wireGenerateFlow();", context);

  const finished = generateButton.listeners.click();
  await new Promise(setImmediate);

  const [dialog] = body.children;
  assert.equal(dialog?.open, true, "the Keep/Reassign dialog should be open");
  assert.equal(requests.length, 1, "nothing is resent until the user chooses");
  dialog.children.find((node) => node.textContent === "Keep existing instructors").listeners.click();
  await finished;

  assert.deepEqual(requests.map((request) => request.url), ["/api/generate", "/api/generate"]);
  assert.equal(requests[1].body.assignment_choice, "keep");
  assert.equal(requests[1].body.assignment_fingerprint, "synthetic-fingerprint");
  assert.equal(dialog.removed, true);
  assert.match(output.innerHTML, /2 swimmers matched across 1 classes/);
  assert.deepEqual(views, ["results"]);
  assert.equal(generateButton.textContent, "Generate matching");
});

test("Result rows retain supplied booking and swimmer IDs and mark missing context unknown", () => {
  const elements = Object.fromEntries(
    ["results-section", "results-summary", "results-body", "unassigned-section", "unassigned-body"]
      .map((id) => [id, fakeElement("div")]),
  );
  const context = vm.createContext({
    window: {
      AquaProfileDrawer: {
        setLatestMatchResult() {},
        normalizeFlags: () => [],
        getHighestFlagSeverity: () => "none",
        renderReviewText: () => "",
        formatAge: () => "7 yrs",
      },
    },
    document: {
      createElement: (tag) => ({ ...fakeElement(tag), dataset: {} }),
      getElementById: (id) => elements[id],
      querySelectorAll: () => [],
    },
    setExplainabilityAvailable() {},
    setResultsAvailable() {},
    setReopenPdfButton() {},
    setDownloadFilledClassesButton() {},
  });
  for (const file of ["shared/ui_utils.js", "generate_flow.js"]) {
    vm.runInContext(fs.readFileSync(path.join(FRONTEND, file), "utf8"), context, { filename: file });
  }
  vm.runInContext(`
    const { escapeHtml: esc, formatConfidence } = window.AquaUi;
    renderResults({
      matches: [{
        type: "pair",
        class_id: "007",
        day_of_week: "Monday",
        start_time: "09:00",
        end_time: "09:30",
        swimmer_1_id: "0001",
        swimmer_1_name: "First & Second",
        swimmer_2_id: "0002",
        swimmer_2_name: "Another swimmer",
        reason: "Compatibility match (70.0%). Swimmer 0001 · Good match 70.0%.",
      }],
      unassigned: [
        { class_id: "008", day_of_week: "Monday", start_time: "09:00", end_time: "09:30", swimmer_id: "0003" },
        { swimmer_id: '0004"<', swimmer_name: "Legacy swimmer", reason: "Class 009 on Monday" },
      ],
    });
  `, context);

  const [assigned] = elements["results-body"].children;
  const [unassigned, legacy] = elements["unassigned-body"].children;
  assert.match(assigned.innerHTML, /class="results-class-id">007</);
  assert.match(assigned.innerHTML, /Monday <span class="results-slot-time">09:00–09:30</);
  assert.match(assigned.innerHTML, /data-id="0001">First &amp; Second <span class="results-swimmer-id">\(0001\)/);
  assert.match(assigned.innerHTML, /data-id="0002">Another swimmer/);
  assert.match(assigned.innerHTML, /<td class="reason-cell">Compatibility match \(70\.0%\)\.<\/td>/);
  assert.match(unassigned.innerHTML, /class="results-class-id">008</);
  assert.match(unassigned.innerHTML, /Monday <span class="results-slot-time">09:00–09:30</);
  assert.match(unassigned.innerHTML, /data-id="0003">0003</);
  assert.match(legacy.innerHTML, /class="results-class-id">Unknown<\/td><td class="results-slot">Unknown</);
  assert.match(legacy.innerHTML, /data-id="0004&quot;&lt;">Legacy swimmer/);
});

test("File progress stays distinct from readiness, history checks and partial results", () => {
  const elements = {
    generateButton: fakeElement("button"),
    sourceValidationStatus: fakeElement("span"),
    runReadinessStatus: fakeElement("div"),
  };
  let historyReady = true;
  const context = vm.createContext({
    window: { AquaHistory: { canGenerate: () => historyReady } },
    document: { getElementById: id => elements[id] },
    getElementByIdOrThrow: id => elements[id],
  });
  vm.runInContext(fs.readFileSync(path.join(FRONTEND, "generate_flow.js"), "utf8"), context);
  const files = { swimmers: "swimmers.csv", instructors: "pool.csv" };
  const report = { status: "blocked", error_kind: "invalid_input", error: "Select a roster." };
  const refresh = () => context.setGenerateEnabled({ last_selected_files: files, source_readiness: report });
  refresh();
  assert.equal(elements.sourceValidationStatus.textContent, "2 of 3 selected");
  assert.match(elements.runReadinessStatus.textContent, /classes.csv/);
  files.classes = "classes.csv";
  report.error = "Invalid booking";
  refresh();
  assert.equal(elements.sourceValidationStatus.textContent, "3 of 3 selected");
  assert.equal(elements.runReadinessStatus.textContent, "Invalid booking");
  assert.ok(elements.generateButton.disabled);
  Object.assign(report, { status: "ready", can_generate: true, pool: { mode: "csv", usable: 3, incomplete: 0, disputed: 0 }, group_count: 2 });
  historyReady = false;
  refresh();
  assert.ok(elements.generateButton.disabled);
  assert.match(elements.runReadinessStatus.textContent, /history term/);
  historyReady = true;
  refresh();
  assert.equal(elements.generateButton.disabled, false);
  assert.equal(elements.runReadinessStatus.textContent, "Ready to generate. 2 bookings and 3 usable instructors.");
  report.status = "partial";
  refresh();
  assert.equal(elements.generateButton.disabled, false);
  assert.match(elements.runReadinessStatus.textContent, /unassigned/);
});

test("Results filter by padded instructor ID and clear back to all bookings", () => {
  const controls = Object.fromEntries(["resultsSearchInput", "resultsReviewFilter", "resultsClearFilters", "resultsFilterSummary"]
    .map(id => [id, fakeElement("div")]));
  const match = { dataset: { instructorId: "0012" }, cells: [{ textContent: "Sam" }] };
  const unassigned = { dataset: {}, cells: [{ textContent: "Lee" }] };
  const context = vm.createContext({ document: {
    getElementById: id => controls[id],
    querySelectorAll: selector => selector === "#results-body tr" ? [match] : [unassigned],
  } });
  vm.runInContext(fs.readFileSync(path.join(FRONTEND, "generate_flow.js"), "utf8"), context);
  const { resultsSearchInput: search, resultsClearFilters: clear } = controls;
  search.focus = () => { search.focused = true; };
  search.value = "0012";
  controls.resultsReviewFilter.value = "clear";
  context.wireResultsFilters();
  search.listeners.input();
  assert.equal(match.hidden, false);
  assert.equal(unassigned.hidden, true);
  clear.listeners.click();
  assert.equal(unassigned.hidden, false);
  assert.equal(controls.resultsFilterSummary.textContent, "2 of 2 results");
  assert.equal(clear.disabled, true);
  assert.equal(search.focused, true);
});

test("History bulk replacement skips verified counts and individual replacement needs confirmation", () => {
  const window = { confirm: () => false };
  vm.runInNewContext(fs.readFileSync(path.join(FRONTEND, "run_history.js"), "utf8"), {
    window, document: { createElement: fakeElement },
  });
  const choices = [];
  const row = { status: "conflict", swimmer_id: "01", instructor_id: "02", stored: "3", incoming: "4" };
  const view = window.HistoryTools.outcomes([
    { ...row, id: "verified", session: "First", verified: "2026-09-07" },
    { ...row, id: "ordinary", session: "Second" },
  ], (ids, choice) => choices.push([[...ids], choice]));
  const buttons = [];
  function collect(element) {
    if (element.tag === "button") buttons.push(element);
    element.children.forEach(collect);
  }
  collect(view);
  buttons.find(button => button.textContent === "Use 1 file values").onclick();
  const replace = buttons.find(button => button.textContent === "Use file");
  replace.onclick();
  assert.deepEqual(choices, [[["ordinary"], "incoming"]]);
  window.confirm = () => true;
  replace.onclick();
  assert.deepEqual(choices[1], [["verified"], "confirm_verified"]);
});
