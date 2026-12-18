"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const frontend = path.join(__dirname, "..", "..", "frontend");

test("Match details show the recorded score and label a differing recalculation", async () => {
  const elements = new Map();
  function element(id) {
    if (!elements.has(id)) {
      elements.set(id, { style: {}, classList: { add() {} }, appendChild() {}, addEventListener() {}, setAttribute() {} });
    }
    return elements.get(id);
  }

  const match = { match_type: "compatibility", compatibility_score: 50 };
  const breakdown = { score: 65, color_score: 30, style_score: 100 };
  const context = vm.createContext({
    console: { error: (message, error) => { throw error; } },
    window: { addEventListener() {} },
    document: {
      documentElement: { dataset: {} },
      getElementById: element,
      querySelector: element,
      createElement: () => ({}),
      addEventListener() {},
    },
    localStorage: { getItem: () => null },
    Chart: class {
      static defaults = {};
      destroy() {}
    },
    fetch: async (url) => ({
      ok: true,
      json: async () => url.endsWith("/alternatives")
        ? { ok: true, current: breakdown, alternatives: [] }
        : { ok: true, match, breakdown },
    }),
  });
  for (const file of ["shared/ui_utils.js", "xai_dashboard/static/dashboard.js"]) {
    vm.runInContext(fs.readFileSync(path.join(frontend, file), "utf8"), context, { filename: file });
  }

  vm.runInContext("state.selectedMatchIdx = 0;", context);
  await vm.runInContext("loadMatchDetail(0)", context);
  const recorded = element("detail-match-score");
  const recalculated = element("detail-recalculation");
  assert.equal(recorded.hidden, false);
  assert.equal(recorded.textContent, "Recorded match score 50.00 / 100");
  assert.equal(recalculated.hidden, false);
  assert.equal(recalculated.textContent, "Recalculated with current scoring rules (65.00 / 100)");

  match.compatibility_score = 65;
  await vm.runInContext("loadMatchDetail(0)", context);
  assert.equal(recorded.textContent, "Recorded match score 65.00 / 100");
  assert.equal(recalculated.hidden, true);

  match.match_type = "continuity";
  match.compatibility_score = 0;
  await vm.runInContext("loadMatchDetail(0)", context);
  assert.equal(recorded.hidden, true);
  assert.equal(recalculated.hidden, false);
});
