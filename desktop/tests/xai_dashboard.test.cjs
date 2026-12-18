"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const frontend = path.join(__dirname, "..", "..", "frontend");

function dashboard(fetchResponse, matches) {
  const elements = new Map();
  class Element {
    constructor() {
      this.style = {};
      this.children = [];
      const classes = new Set(["hidden"]);
      this.classList = {
        add: (name) => classes.add(name),
        remove: (name) => classes.delete(name),
        contains: (name) => classes.has(name),
      };
    }
    set innerHTML(html) {
      this.html = html;
      this.children = [];
    }
    get innerHTML() { return this.html; }
    appendChild(child) { this.children.push(child); }
    addEventListener() {}
    setAttribute() {}
    focus() {}
  }
  function element(id) {
    if (!elements.has(id)) elements.set(id, new Element());
    return elements.get(id);
  }

  const context = vm.createContext({
    console: { error: (message, error) => { throw error; } },
    window: { addEventListener() {} },
    HTMLElement: Element,
    matches,
    document: {
      documentElement: { dataset: {} },
      getElementById: element,
      querySelector: element,
      querySelectorAll: () => [],
      createElement: () => new Element(),
      addEventListener() {},
    },
    localStorage: { getItem: () => null },
    Chart: class {
      static defaults = {};
      destroy() {}
    },
    fetch: async (url) => {
      const [status, body] = await fetchResponse(url);
      return { ok: status === 200, status, json: async () => body };
    },
  });
  for (const file of ["shared/ui_utils.js", "xai_dashboard/static/dashboard.js"]) {
    vm.runInContext(fs.readFileSync(path.join(frontend, file), "utf8"), context, { filename: file });
  }

  const run = (script) => vm.runInContext(script, context);
  run("state.matches = matches");
  return { element, run };
}

test("Match details show the recorded score and label a differing recalculation", async () => {
  const match = { match_type: "compatibility", compatibility_score: 50 };
  const breakdown = { score: 65, color_score: 30, style_score: 100 };
  let legacyScoring = true;
  const { element, run } = dashboard((url) => [200, url.endsWith("/alternatives")
    ? { ok: true, current: breakdown, alternatives: [] }
    : { ok: true, match, breakdown, legacy_scoring: legacyScoring }], [match]);

  await run("openDetailPanel(0)");
  const recorded = element("detail-match-score");
  const recalculated = element("detail-recalculation");
  assert.equal(recorded.hidden, false);
  assert.equal(recorded.textContent, "Recorded match score 50.00 / 100");
  assert.equal(recalculated.hidden, false);
  assert.equal(recalculated.textContent, "Recalculated with current scoring rules (65.00 / 100)");

  legacyScoring = false;
  match.compatibility_score = 65;
  await run("openDetailPanel(0)");
  assert.equal(recorded.textContent, "Recorded match score 65.00 / 100");
  assert.equal(recalculated.hidden, true);

  match.match_type = "continuity";
  match.compatibility_score = 0;
  await run("openDetailPanel(0)");
  assert.equal(recorded.hidden, true);
  assert.equal(recalculated.hidden, false);
  assert.equal(recalculated.textContent, "Calculated compatibility score (65.00 / 100)");
});

test("A capped legacy total still labels its recalculated breakdown", async () => {
  const match = { match_type: "compatibility", compatibility_score: 100 };
  const breakdown = { score: 100, base_score: 96.16, color_score: 100, style_score: 92.3077 };
  const { element, run } = dashboard((url) => [200, url.endsWith("/alternatives")
    ? { ok: true, current: breakdown, alternatives: [] }
    : { ok: true, match, breakdown, legacy_scoring: true }], [match]);

  await run("openDetailPanel(0)");
  assert.equal(element("detail-match-score").textContent, "Recorded match score 100.00 / 100");
  assert.equal(element("detail-recalculation").hidden, false);
  assert.equal(element("detail-recalculation").textContent, "Recalculated with current scoring rules (100.00 / 100)");
});

test("A failed legacy calculation keeps only the selected assignment's recorded details", async () => {
  const previous = {
    swimmer_name: "Previous Swimmer", instructor_name: "Coach One",
    compatibility_score: 87, explanation: "Previous assignment explanation",
  };
  const selected = {
    swimmer_name: "Selected Swimmer", instructor_name: "Coach Two",
    compatibility_score: 74, explanation: "Selected assignment explanation",
  };
  const breakdown = { score: 87, color_score: 74, style_score: 100 };
  const recovery = "This saved profile has an ambiguous colour ID 1. Please generate a new run.";
  const { element, run } = dashboard((url) => {
    if (url.includes("/match/1")) return [400, { detail: recovery }];
    return [200, url.endsWith("/alternatives")
      ? { ok: true, current: breakdown, alternatives: [] }
      : { ok: true, match: previous, breakdown }];
  }, [previous, selected]);

  await run("openDetailPanel(0)");
  run("openAuditModal()");
  assert.match(element("audit-subtitle").textContent, /Previous Swimmer/);
  assert.match(element("audit-tables").innerHTML, /Coach One/);
  run("closeAuditModal(); closeDetailPanel()");
  assert.equal(run("_currentMatchData"), null);

  const detail = run("openDetailPanel(1)");
  assert.equal(element("detail-swimmer-name").textContent, "Selected Swimmer");
  assert.equal(element("detail-calculations").hidden, true);
  await detail;

  assert.equal(element("detail-error").textContent, recovery);
  assert.equal(element("detail-instructor-name").textContent, "Coach Two");
  assert.equal(element("detail-match-score").textContent, "Recorded match score 74.00 / 100");
  assert.equal(element("detail-explanation-text").textContent, "Selected assignment explanation");
  assert.equal(element("audit-subtitle").textContent, "");
  assert.equal(element("audit-tables").innerHTML, "");
  assert.equal(element("#breakdown-table tbody").children.length, 0);
  assert.equal(element("alternatives-list").innerHTML, "");
  assert.equal(run("_currentMatchData"), null);
  run("openAuditModal()");
  assert.equal(element("audit-modal").classList.contains("hidden"), true);
});
