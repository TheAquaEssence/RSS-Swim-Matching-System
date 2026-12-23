(() => {
  "use strict";
  const dialog = document.createElement("dialog");
  dialog.className = "swimmer-editor";
  dialog.setAttribute("aria-labelledby", "swimmer-editor-title");
  const heading = document.createElement("h2");
  heading.id = "swimmer-editor-title";
  heading.textContent = "Swimmer information for this run";
  const help = document.createElement("p");
  help.textContent = "Set “Requires adapted teaching” separately from the details. General notes are not used in matching. Groups stay fixed. Run matching again to use edits. A new import starts fresh.";
  const status = document.createElement("p");
  status.setAttribute("role", "status");
  const form = document.createElement("form");
  const select = document.createElement("select");
  select.setAttribute("aria-label", "Choose swimmer");
  const fields = document.createElement("div");
  fields.className = "swimmer-editor-fields";
  const save = document.createElement("button");
  save.type = "submit";
  save.className = "button button-primary";
  save.textContent = "Save swimmer";
  const close = document.createElement("button");
  close.type = "button";
  close.className = "button button-secondary";
  close.textContent = "Close";
  form.append(select, fields, save, close);
  dialog.append(heading, help, status, form);
  document.body.append(dialog);
  let data;
  let dirty = false;
  let busy = false;
  let selectedId;
  const controls = new Map();
  const initialValues = new Map();
  const fieldLabels = {
    first_name: "First name",
    last_name: "Last name",
    dob: "Date of birth (blank if unknown)",
    age: "Age in years (blank if unknown)",
    skill_level: "Current RSS level (blank if unknown)",
    swimmer_type_id: "Swimmer type from survey",
    has_special_needs: "Requires adapted teaching",
    special_needs_details: "Adapted teaching details (optional)",
  };

  async function request(options) {
    const response = await fetch("/api/swimmers/current", {cache: "no-store", ...options});
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "Could not load swimmer information");
    return payload;
  }
  function renderFields() {
    fields.replaceChildren();
    controls.clear();
    initialValues.clear();
    selectedId = select.value;
    const row = data.swimmers.find(s => s.swimmer_id === selectedId);
    save.disabled = !row;
    if (!row) return;
    for (const [key, title] of Object.entries(fieldLabels)) {
      const label = document.createElement("label");
      label.textContent = title;
      let control;
      if (key === "swimmer_type_id" || key === "has_special_needs") {
        control = document.createElement("select");
        const options = key === "swimmer_type_id" ? data.types.map(t => [t.id, t.name]) : [["", "Unknown"], ["1", "Yes"], ["0", "No"]];
        options.forEach(([value, text]) => control.add(new Option(text, value)));
      } else {
        const freeText = key === "special_needs_details";
        control = document.createElement(freeText ? "textarea" : "input");
        if (freeText) control.maxLength = 10000;
        if (key === "dob") control.type = "date";
        if (key === "age" || key === "skill_level") {
          control.type = "number";
          control.min = key === "age" ? "0" : "1";
          control.max = key === "age" ? "100" : "12";
          control.step = key === "age" ? "any" : "1";
        }
      }
      control.value = row[key] ?? "";
      if (key === "swimmer_type_id" && !control.value) control.value = "8";
      control.addEventListener("input", () => { dirty = true; });
      initialValues.set(key, control.value);
      controls.set(key, control);
      label.append(control);
      fields.append(label);
    }
    dirty = false;
  }
  function renderList(preferred) {
    select.replaceChildren();
    data.swimmers.forEach(s => select.add(new Option(`${s.first_name} ${s.last_name} — ${s.swimmer_id}`, s.swimmer_id)));
    if (preferred) select.value = preferred;
    renderFields();
  }
  function canLeave() {
    return !busy && (!dirty || window.confirm("Discard unsaved swimmer changes?"));
  }
  close.addEventListener("click", () => { if (canLeave()) dialog.close(); });
  dialog.addEventListener("cancel", e => { if (!canLeave()) e.preventDefault(); });
  select.addEventListener("change", () => {
    if (!canLeave()) { select.value = selectedId; return; }
    renderFields();
    status.textContent = "";
  });
  form.addEventListener("submit", async e => {
    e.preventDefault();
    if (busy) return;
    // Leave untouched CSV text intact even when a textarea normalizes line endings.
    const changes = {};
    controls.forEach((control, key) => {
      if (control.value !== initialValues.get(key)) changes[key] = control.value;
    });
    if (!Object.keys(changes).length) {
      status.textContent = "No changes to save.";
      dirty = false;
      return;
    }
    busy = true;
    close.disabled = true;
    save.disabled = true;
    select.disabled = true;
    controls.forEach(c => { c.disabled = true; });
    try {
      data = await request({
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({version: data.version, swimmer_id: selectedId, changes}),
      });
      dialog.scrollTop = 0;
      status.textContent = "Checking updated sources…";
      try {
        await window.AquaSettingsFiles.refreshUiFromHost();
        status.textContent = "Saved for this run. Run matching again to use these details.";
      } catch {
        status.textContent = "Saved for this run. Recheck sources before matching.";
      }
      renderList(selectedId);
    } catch (error) { status.textContent = error.message; }
    finally {
      busy = false;
      close.disabled = false;
      save.disabled = false;
      select.disabled = false;
      controls.forEach(c => { c.disabled = false; });
    }
  });
  document.getElementById("swimmersEditButton").addEventListener("click", async () => {
    if (dialog.open) return;
    form.hidden = true;
    status.textContent = "Loading swimmers…";
    dialog.showModal();
    try {
      data = await request();
      renderList();
      form.hidden = false;
      if (dialog.open) (data.swimmers.length ? select : close).focus();
      status.textContent = data.swimmers.length ? "" : "No swimmers in the selected file.";
    } catch (error) {
      status.textContent = error.message;
      // Keep Close available even when a source cannot be loaded.
      form.hidden = false;
      fields.replaceChildren();
      select.replaceChildren();
      save.disabled = true;
      dirty = false;
      if (dialog.open) close.focus();
    }
  });
})();
