// Editor for the matching profiles in the selected instructor file.
// IIFE-owned: only window.AquaInstructorFileEditor is exposed. app.js injects
// its helpers through wireInstructorFileEditor().
(() => {
  "use strict";

  const QUALIFICATION_OPTIONS = [{ id: 1, name: "Yes" }, { id: 0, name: "No" }];

  let postJson = null;
  let describeMissingFields = null;
  let missingProfileFields = null;
  let esc = null;
  let editorState = null;

  const byId = (id) => document.getElementById(id);

  function setError(message) {
    const error = byId("instructor-style-color-editor-error");
    error.textContent = message;
    error.classList.toggle("hidden", !message);
  }

  function columns() {
    const { colors, styles } = editorState;
    return [
      ["Can teach babies", "can_teach_babies", QUALIFICATION_OPTIONS],
      ["Can teach adults", "can_teach_adults", QUALIFICATION_OPTIONS],
      ["Can teach adapted", "can_teach_adapted", QUALIFICATION_OPTIONS],
      ["Primary colour", "primary_color_id", colors],
      ["Secondary colour", "secondary_color_id", colors],
      ["Primary style", "primary_style_id", styles],
      ["Secondary style", "secondary_style_id", styles],
    ];
  }

  // Names cannot be edited here, so a missing one stays listed from the file.
  function missingFields(row) {
    return [
      ...row.missing_fields.filter((field) => field.endsWith("_name")),
      ...missingProfileFields({ ...row, ...row.edits }, editorState.colors, editorState.styles),
    ];
  }

  function buildSelect(label, options, value, onChange) {
    const select = document.createElement("select");
    select.className = "instructor-style-color-editor-select";
    select.setAttribute("aria-label", label);
    const isQualification = options === QUALIFICATION_OPTIONS;
    const current = value == null ? "" : String(isQualification ? Number(value) : value);
    const choices = [["", "Not set"], ...options.map((option) => [
      String(option.id), isQualification ? option.name : `${option.name} (${option.id})`, option.retired,
    ])];
    if (!choices.some(([id]) => id === current)) choices.push([current, `Unknown (${current})`]);
    choices.forEach(([id, text, retired]) => {
      const element = document.createElement("option");
      element.value = id;
      element.textContent = retired ? `${text} (retired)` : text;
      element.disabled = Boolean(retired);
      select.appendChild(element);
    });
    select.value = current;
    const markUnset = () => select.classList.toggle("is-unset", select.value === "");
    markUnset();
    select.addEventListener("change", () => {
      markUnset();
      if (select.value === "") onChange(null);
      else onChange(isQualification ? select.value === "1" : select.value);
    });
    return select;
  }

  function renderSummary() {
    const incomplete = editorState.rows.filter((row) => missingFields(row).length).length;
    const edited = editorState.rows.some((row) => Object.keys(row.edits).length);
    const summary = byId("instructor-style-color-editor-summary");
    const message = incomplete
      ? `${incomplete} of ${editorState.rows.length} instructors have details that are not set. ` +
        "They cannot be matched until every value is filled in. If you have their details, update them here."
      : "Every listed instructor has the details needed for matching.";
    const text = `${message} ${edited ? "Unsaved changes." : editorState.note}`.trim();
    // Replacing identical text would make a screen reader repeat it.
    if (summary.textContent !== text) summary.textContent = text;
    summary.classList.toggle("is-incomplete", incomplete > 0);
  }

  function renderBadge(badge, row) {
    const missing = missingFields(row);
    badge.textContent = missing.length ? `Not set: ${describeMissingFields(missing)}` : "";
  }

  function buildRow(row) {
    const tr = document.createElement("tr");
    const nameCell = document.createElement("td");
    const name = document.createElement("div");
    name.className = "instructor-style-color-editor-name";
    name.textContent = (row.name || "Unnamed instructor") + (row.instructor_id ? ` (${row.instructor_id})` : "");
    const badge = document.createElement("div");
    badge.className = "instructor-style-color-editor-badge";
    renderBadge(badge, row);
    nameCell.append(name, badge);

    const positionCell = document.createElement("td");
    positionCell.textContent = row.position || "Instructor";
    tr.append(nameCell, positionCell);

    for (const [label, field, options] of columns()) {
      const cell = document.createElement("td");
      const value = field in row.edits ? row.edits[field] : row[field];
      cell.appendChild(buildSelect(`${label} for ${name.textContent}`, options, value, (next) => {
        if (next === row[field]) delete row.edits[field];
        else row.edits[field] = next;
        renderBadge(badge, row);
        renderSummary();
      }));
      tr.appendChild(cell);
    }
    return tr;
  }

  function renderEditor() {
    const body = byId("instructor-style-color-editor-body");
    const query = editorState.query.trim().toLowerCase();
    const rows = editorState.rows.filter((row) =>
      `${row.name} ${row.position} ${row.instructor_id}`.toLowerCase().includes(query));

    body.textContent = "";
    if (rows.length) {
      body.append(...rows.map(buildRow));
    } else {
      const cell = document.createElement("td");
      cell.colSpan = 9;
      cell.className = "instructor-style-color-editor-empty";
      cell.textContent = "No instructors match this filter.";
      const tr = document.createElement("tr");
      tr.appendChild(cell);
      body.appendChild(tr);
    }
    byId("instructor-style-color-editor-meta").textContent =
      `${rows.length} of ${editorState.rows.length} instructor row(s) shown from ${editorState.fileName}`;
    renderSummary();
  }

  function useResult(result, query, note = "") {
    editorState = {
      rows: result.instructors.map((row) => ({ ...row, edits: {} })),
      colors: result.colors,
      styles: result.styles,
      fileName: result.source_file_name,
      version: result.source_version,
      query,
      note,
    };
    setError("");
    renderEditor();
  }

  async function openEditor() {
    const result = await postJson("/api/instructor_style_color_editor/load", {});
    byId("instructor-style-color-editor-search").value = "";
    useResult(result, "");
    byId("instructor-style-color-editor-modal").showModal();
  }

  function closeEditor() {
    const modal = byId("instructor-style-color-editor-modal");
    if (!modal.open) return;
    modal.close();
    // The button was disabled while the file loaded, so the dialog cannot restore focus.
    byId("instructorsStylesColorsEditButton").focus();
  }

  async function saveEditor() {
    // Send only what staff changed, so other rows keep their state.
    const updates = editorState.rows
      .filter((row) => Object.keys(row.edits).length)
      .map((row) => ({ source_row_number: row.source_row_number, ...row.edits }));
    if (!updates.length) {
      editorState.note = "No changes to save.";
      renderSummary();
      return;
    }
    const result = await postJson("/api/instructor_style_color_editor/save", {
      source_version: editorState.version, updates,
    });
    useResult(result, editorState.query, "Changes saved.");
  }

  async function runWithButton(button, action, showError) {
    button.disabled = true;
    try {
      await action();
    } catch (e) {
      showError(String(e?.message || e));
    } finally {
      button.disabled = false;
    }
  }

  function wireInstructorFileEditor(helpers) {
    ({ postJson, describeMissingFields, missingProfileFields, esc } = helpers);

    const open = byId("instructorsStylesColorsEditButton");
    open.addEventListener("click", () => runWithButton(open, openEditor, (message) => {
      const output = byId("output");
      output.classList.remove("hidden");
      output.innerHTML = `<div class="status-error"><span class="status-icon" aria-hidden="true">✗</span><span>${esc(message)}</span></div>`;
    }));
    byId("instructor-style-color-editor-modal").addEventListener("cancel", (e) => {
      e.preventDefault();
      closeEditor();
    });
    byId("instructor-style-color-editor-close").addEventListener("click", closeEditor);
    byId("instructor-style-color-editor-cancel").addEventListener("click", closeEditor);
    byId("instructor-style-color-editor-search").addEventListener("input", (e) => {
      if (!editorState) return;
      editorState.query = e.target.value;
      renderEditor();
    });
    const save = byId("instructor-style-color-editor-save");
    save.addEventListener("click", async () => {
      await runWithButton(save, saveEditor, setError);
      save.focus();
    });
  }

  window.AquaInstructorFileEditor = Object.freeze({ wireInstructorFileEditor });
})();
