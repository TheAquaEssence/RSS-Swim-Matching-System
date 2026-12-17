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
    classList: { add() {}, remove() {} },
    append(...nodes) { this.children.push(...nodes); },
    replaceChildren(...nodes) { this.children = nodes; },
    addEventListener(type, listener) { this.listeners[type] = listener; },
    setAttribute() {},
    focus() {},
  };
}

function descendants(node) {
  return [node, ...(node.children || []).flatMap(descendants)];
}

test("Instructor profile shows blank teaching capabilities as unknown", async () => {
  const elements = new Map();
  const getElementById = (id) => {
    if (!elements.has(id)) elements.set(id, fakeElement("div"));
    return elements.get(id);
  };
  const shell = fakeElement("div");
  const requests = [];
  const context = vm.createContext({
    window: {},
    HTMLElement: class {},
    document: {
      getElementById,
      querySelector: () => shell,
      createElement: fakeElement,
      createDocumentFragment: () => fakeElement("fragment"),
      addEventListener() {},
    },
    fetch: async (url) => {
      requests.push(url);
      return {
        json: async () => ({
          ok: true,
          profile: {
            name: "Sample Instructor",
            can_teach_adapted: null,
            can_teach_adults: true,
            can_teach_babies: false,
          },
        }),
      };
    },
  });
  for (const file of ["shared/ui_utils.js", "profile_drawer.js"]) {
    vm.runInContext(fs.readFileSync(path.join(FRONTEND, file), "utf8"), context, { filename: file });
  }
  context.window.AquaProfileDrawer.wireProfileDrawer();

  const link = { dataset: { type: "instructor", id: "001" } };
  getElementById("results-table").listeners.click({ target: { closest: () => link } });
  await new Promise(setImmediate);

  const badges = descendants(getElementById("drawer-content"))
    .filter((node) => String(node.className).startsWith("profile-cert"))
    .map((node) => [node.textContent, node.className]);
  assert.deepEqual(requests, ["/api/profile/instructor/001"]);
  assert.deepEqual(badges.slice(0, 3), [
    ["Adapted: Unknown", "profile-cert"],
    ["\u2705 Adults", "profile-cert yes"],
    ["\u274C Babies", "profile-cert no"],
  ]);
});
