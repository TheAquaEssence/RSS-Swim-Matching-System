"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function element() {
  return {
    children: [], listeners: {}, dataset: {},
    classList: { add() {}, remove() {}, toggle() {} },
    append(...nodes) { this.children.push(...nodes); },
    replaceChildren() { this.children = []; },
    setAttribute() {},
    addEventListener(type, listener) { this.listeners[type] = listener; },
    showModal() { this.open = true; },
    close() { this.open = false; },
    querySelector() { return null; },
    click() { return this.listeners.click({ preventDefault() {} }); },
  };
}

function editor(load) {
  const elements = new Map();
  const get = (id) => {
    if (!elements.has(id)) elements.set(id, element());
    return elements.get(id);
  };
  const context = vm.createContext({
    window: {}, document: { getElementById: get, createElement: element },
  });
  const source = path.join(__dirname, "..", "..", "frontend", "reference_editors.js");
  vm.runInContext(fs.readFileSync(source, "utf8"), context, { filename: source });
  const saves = [];
  context.window.AquaReferenceEditors.wireReferenceEditors({
    postJson: async (url, body) => {
      if (url.endsWith("/save")) saves.push(JSON.parse(JSON.stringify(body)));
      return load;
    },
    getFileNameFromPath: String,
    refreshUi: async () => {},
  });
  return { get, saves };
}

test("Retire and undo keep both saved color IDs intact", async () => {
  const { get, saves } = editor({
    purpose: "personality_colors", title_field: "color_name", field_columns: ["color_name"],
    items: [
      { id: "001", client_key: "a", fields: { color_name: "Blue" } },
      { id: "1", client_key: "b", fields: { color_name: "Red" }, retired: true },
    ],
  });
  await get("personalityColorsManageButton").click();
  const list = get("reference-editor-list");
  const action = () => list.children[0].children[1].children.at(-1);
  assert.equal(list.children[1].children[1].children.length, 0);
  assert.equal(action().textContent, "Retire");
  action().click();
  assert.equal(action().textContent, "Undo retirement");
  action().click();
  assert.equal(action().textContent, "Retire");
  action().click();
  await get("reference-editor-save").click();
  assert.deepEqual(saves[0].items.map(({ id, retired }) => [id, retired]), [["001", true], ["1", true]]);
});

test("Reordering and adding styles preserve the retired rank", async () => {
  const { get, saves } = editor({
    purpose: "swimmer_type_style_rankings", kind: "style",
    swimmer_types: [{ id: "7", items: ["a", "b", "c"].map((id) => ({
      id, client_key: id, name: id, retired: id === "b",
    })) }],
  });
  await get("swimmerTypeStyleRankingsEditButton").click();
  const list = get("rankings-editor-list");
  assert.equal(list.children[1].draggable, false);
  assert.equal(list.children[1].children[1].textContent, "b (retired)");
  list.children[0].children.at(-1).children[1].click();
  get("rankings-editor-new-item-name").value = "New";
  await get("rankings-editor-add-button").click();
  await get("rankings-editor-save").click();
  assert.deepEqual(saves[0].swimmer_types[0].item_keys.slice(1), ["b", "c", "a"]);
});
