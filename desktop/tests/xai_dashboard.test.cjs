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
        toggle: (name, force) => force ? classes.add(name) : classes.delete(name),
      };
    }
    set innerHTML(html) {
      this.html = html;
      this.children = [];
    }
    get innerHTML() { return this.html; }
    appendChild(child) { this.children.push(child); }
    querySelectorAll() { return []; }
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

const swimmerA = { swimmer_name: "Swimmer A", instructor_name: "Coach A", compatibility_score: 71 };
const swimmerB = { swimmer_name: "Swimmer B", instructor_name: "Coach B", compatibility_score: 82 };
const overview = [200, { ok: true, has_result: true }];
const breakdown = { score: 80, color_score: 70, style_score: 90 };

function matchDetail(match) {
  return [200, { ok: true, match, breakdown }];
}

function matchList(match) {
  return [200, { ok: true, matches: [match] }];
}

function alternatives(instructorName) {
  return [200, {
    ok: true,
    current: breakdown,
    alternatives: [{ eligible: true, instructor_name: instructorName, score: 75 }],
  }];
}

test("Replacing the match list closes open details and clears the calculation audit", async () => {
  const refreshedMatches = Promise.withResolvers();
  const { element, run } = dashboard((url) => {
    if (url.endsWith("/overview")) return overview;
    if (url.endsWith("/matches")) return refreshedMatches.promise;
    if (url.endsWith("/alternatives")) return alternatives("Backup A");
    return matchDetail(swimmerA);
  }, [swimmerA]);
  await run("openDetailPanel(0)");
  run("openAuditModal()");
  assert.equal(element("detail-panel").classList.contains("hidden"), false);
  assert.match(element("audit-tables").innerHTML, /Backup A/);

  const refresh = run("loadOverview()");
  refreshedMatches.resolve(matchList(swimmerB));
  await refresh;

  assert.equal(run("state.matches[0].swimmer_name"), "Swimmer B");
  assert.equal(element("detail-panel").classList.contains("hidden"), true);
  assert.equal(element("audit-modal").classList.contains("hidden"), true);
  assert.equal(element("detail-swimmer-name").textContent, "");
  assert.equal(element("audit-tables").innerHTML, "");
});

test("A detail error from the previous list cannot restore its recorded assignment", async () => {
  const oldDetail = Promise.withResolvers();
  const refreshedMatches = Promise.withResolvers();
  const { element, run } = dashboard((url) => {
    if (url.endsWith("/overview")) return overview;
    if (url.endsWith("/matches")) return refreshedMatches.promise;
    if (url.endsWith("/alternatives")) return alternatives("Backup A");
    return oldDetail.promise;
  }, [swimmerA]);
  const detail = run("openDetailPanel(0)");
  const refresh = run("loadOverview()");
  refreshedMatches.resolve(matchList(swimmerB));
  await refresh;
  oldDetail.resolve([400, { detail: "Please generate a new run." }]);
  await detail;

  assert.equal(run("state.matches[0].swimmer_name"), "Swimmer B");
  assert.equal(element("detail-error").textContent, "");
  assert.equal(element("detail-swimmer-name").textContent, "");
});

test("An overview refresh clears alternatives cached at a reused match index", async () => {
  const refreshedMatches = Promise.withResolvers();
  const newAlternatives = Promise.withResolvers();
  let current = swimmerA;
  const { element, run } = dashboard((url) => {
    if (url.endsWith("/overview")) return overview;
    if (url.endsWith("/matches")) return refreshedMatches.promise;
    if (url.endsWith("/alternatives")) {
      return current === swimmerA ? alternatives("Backup A") : newAlternatives.promise;
    }
    return matchDetail(current);
  }, [swimmerA]);
  await run("openDetailPanel(0)");
  assert.match(element("alternatives-list").children[0].innerHTML, /Backup A/);
  run("closeDetailPanel()");

  const refresh = run("loadOverview()");
  current = swimmerB;
  refreshedMatches.resolve(matchList(swimmerB));
  await refresh;
  const detail = run("openDetailPanel(0)");
  newAlternatives.resolve(alternatives("Backup B"));
  await detail;
  run("openAuditModal()");

  assert.equal(element("detail-swimmer-name").textContent, "Swimmer B");
  assert.match(element("alternatives-list").children[0].innerHTML, /Backup B/);
  assert.match(element("audit-tables").innerHTML, /Backup B/);
});

test("An older overview refresh cannot overwrite a newer result", async () => {
  const oldMatches = Promise.withResolvers();
  const oldMatchesRequested = Promise.withResolvers();
  const newMatches = Promise.withResolvers();
  let first = true;
  const { element, run } = dashboard((url) => {
    if (url.endsWith("/overview")) {
      return [200, { ok: true, has_result: true, summary: { classes: first ? 1 : 2 } }];
    }
    if (first) {
      first = false;
      oldMatchesRequested.resolve();
      return oldMatches.promise;
    }
    return newMatches.promise;
  }, []);

  const older = run("loadOverview()");
  await oldMatchesRequested.promise;
  const newer = run("loadOverview()");
  newMatches.resolve(matchList(swimmerB));
  await newer;
  oldMatches.resolve(matchList(swimmerA));
  await older;

  assert.equal(run("state.matches[0].swimmer_name"), "Swimmer B");
  assert.equal(element("stat-classes").textContent, 2);
});

test("A late detail response cannot overwrite a newer selection in the same run", async () => {
  const oldDetail = Promise.withResolvers();
  const newDetail = Promise.withResolvers();
  const { element, run } = dashboard((url) => {
    const isFirst = url.includes("/match/0");
    if (url.endsWith("/alternatives")) return alternatives(isFirst ? "Backup A" : "Backup B");
    return isFirst ? oldDetail.promise : newDetail.promise;
  }, [swimmerA, swimmerB]);

  const older = run("openDetailPanel(0)");
  const newer = run("openDetailPanel(1)");
  newDetail.resolve(matchDetail(swimmerB));
  await newer;
  oldDetail.resolve(matchDetail(swimmerA));
  await older;
  run("openAuditModal()");

  assert.equal(element("detail-swimmer-name").textContent, "Swimmer B");
  assert.match(element("alternatives-list").children[0].innerHTML, /Backup B/);
  assert.match(element("audit-subtitle").textContent, /Swimmer B/);
});

test("Closing the detail panel ignores a pending detail response", async () => {
  const pendingDetail = Promise.withResolvers();
  const { element, run } = dashboard((url) => url.endsWith("/alternatives")
    ? alternatives("Backup A")
    : pendingDetail.promise, [swimmerA]);

  const detail = run("openDetailPanel(0)");
  run("closeDetailPanel()");
  pendingDetail.resolve(matchDetail(swimmerA));
  await detail;
  run("openAuditModal()");

  assert.equal(element("detail-panel").classList.contains("hidden"), true);
  assert.equal(element("detail-swimmer-name").textContent, "");
  assert.equal(element("alternatives-list").children.length, 0);
  assert.equal(element("audit-modal").classList.contains("hidden"), true);
});

test("Decision navigation follows filtered IDs and the flagged list order", async () => {
  const matches = [
    { type: "pair", swimmer_2_id: "00123", swimmer_2_name: "Lee" },
    { instructor_id: "123" },
    { class_id: "00123" },
  ];
  const { run, element } = dashboard(() => [500, { detail: "Unavailable" }], matches);
  run("state.filters.search = '00123'; state.sortCol = 'idx'; state.sortAsc = true");
  assert.equal(run("getFilteredMatches().map(m => m._idx).join()"), "0,2");
  await run("openDetailPanel(0)");
  assert.equal(element("previous-decision").disabled, true);
  await run("showDecision(1)");
  assert.equal(run("reviewOrder[reviewPosition]"), 2);
  assert.equal(element("decision-position").textContent, "2 of 2");
  assert.equal(element("next-decision").disabled, true);
  run("closeDetailPanel()");
  assert.equal(element("detail-panel").inert, true);
  await run("openDetailPanel(2, [2, 0])");
  assert.equal(element("decision-position").textContent, "1 of 2");
  await run("showDecision(1)");
  assert.equal(run("reviewOrder[reviewPosition]"), 0);
});

test("Unassessed bookings show no numeric score or alternative gap", async () => {
  const match = { match_type: "compatibility", compatibility_score: null, assessed_count: 0 };
  const breakdown = { score: null, assessed_count: 0 };
  const { element, run } = dashboard((url) => [200, url.endsWith("/alternatives")
    ? { ok: true, current: breakdown, alternatives: [{ score: null, instructor_name: "Coach" }] }
    : { ok: true, match, breakdown }], [match]);
  await run("openDetailPanel(0)");
  assert.equal(element("detail-match-score").hidden, true);
  assert.match(element("#breakdown-table tbody").innerHTML, /Insufficient information/);
  const alternative = element("alternatives-list").children[0].innerHTML;
  assert.match(alternative, /Insufficient information/);
  assert.doesNotMatch(alternative, /0\.0|NaN/);
});

test("Member fit keeps both warnings and never shows a numerical confidence", () => {
  for (const [score,label] of [[45,"Priority review"],[50,"Review suggested"],[70,"Good match"]]) {
    const match = {
      confidence: 98.7, compatibility_score: 61.1, type:"pair", review_label: label,
      member_review:[
        {swimmer_id:"001",score,label,action:score < 70 ? "Check preferences" : ""},
        {swimmer_id:"002",score:null,label:"Insufficient information",action:"Check the assessment"},
      ],
    };
    const {run,element} = dashboard(() => [500,{}], [match]);
    run("renderMatchSummary(matches[0])");
    assert.equal(element("detail-confidence").textContent, label);
    assert.equal(run("weakestScore(matches[0])"), score);
    const warnings = element("detail-flags-list").children.map(c => c.innerHTML).join("");
    assert.match(warnings, /002 · Insufficient information/);
    if (score < 70) assert.match(warnings, new RegExp("001 · " + label));
    assert.doesNotMatch(warnings,/98\.7/);
  }
});
