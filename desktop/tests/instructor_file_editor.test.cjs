"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function element() {
  return {
    children: [],
    listeners: {},
    classList: { toggle() {}, remove() {} },
    append(...nodes) { this.children.push(...nodes); },
    appendChild(node) { this.append(node); },
    setAttribute() {},
    addEventListener(type, listener) { this.listeners[type] = listener; },
    showModal() { this.open = true; },
    focus() {},
  };
}

test("Selected-file editor renders qualifications and preserves padded trait IDs on save", async () => {
  const elements = new Map();
  const getElementById = (id) => {
    if (!elements.has(id)) elements.set(id, element());
    return elements.get(id);
  };
  const context = vm.createContext({
    window: {},
    document: { getElementById, createElement: element },
  });
  const source = path.join(__dirname, "..", "..", "frontend", "instructor_file_editor.js");
  vm.runInContext(fs.readFileSync(source, "utf8"), context, { filename: source });

  const payload = {
    source_file_name: "instructors.csv",
    source_version: "original",
    colors: [{ id: "001", name: "Padded" }, { id: "1", name: "Plain" }],
    styles: [{ id: "002", name: "Padded style", retired: true }, { id: "2", name: "Plain style" }],
    instructors: [{
      name: "Sample Instructor",
      source_row_number: 2,
      missing_fields: [],
      can_teach_babies: true,
      can_teach_adults: false,
      can_teach_adapted: null,
      primary_color_id: "001",
      secondary_color_id: "1",
      primary_style_id: "002",
      secondary_style_id: "2",
    }],
  };
  const saves = [];
  context.window.AquaInstructorFileEditor.wireInstructorFileEditor({
    postJson: async (url, body) => {
      if (url.endsWith("/save")) saves.push(JSON.parse(JSON.stringify(body)));
      return payload;
    },
    missingProfileFields: () => [],
    describeMissingFields: () => "",
    esc: String,
  });

  await getElementById("instructorsStylesColorsEditButton").listeners.click();
  const body = getElementById("instructor-style-color-editor-body");
  const selects = body.children[0].children.slice(2).map((cell) => cell.children[0]);
  assert.deepEqual(selects.map((select) => [
    select.value,
    select.children.find((option) => option.value === select.value).textContent,
  ]), [
    ["1", "Yes"], ["0", "No"], ["", "Not set"],
    ["001", "Padded (001)"], ["1", "Plain (1)"],
    ["002", "Padded style (002) (retired)"], ["2", "Plain style (2)"],
  ]);

  for (const select of selects.slice(5)) {
    assert.equal(select.children.find((option) => option.value === "002").disabled, true);
    assert.equal(select.children.find((option) => option.value === "2").disabled, false);
  }

  selects[2].value = "0";
  selects[2].listeners.change();
  selects[4].value = "001";
  selects[4].listeners.change();
  await getElementById("instructor-style-color-editor-save").listeners.click();
  assert.deepEqual(saves, [{
    source_version: "original",
    updates: [{ source_row_number: 2, can_teach_adapted: false, secondary_color_id: "001" }],
  }]);
});
