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
