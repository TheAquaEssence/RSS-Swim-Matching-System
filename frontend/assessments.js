(() => {
  "use strict";
  const byId = id => document.getElementById(id);
  const status = byId("assessmentStatus");
  const preview = byId("assessmentPreview");
  const list = byId("assessmentList");
  const input = byId("assessmentFile");
  const LABELS = {
    new: "New", newer: "Newer", dated: "Date added", duplicate: "Already saved", older: "Older, saved one kept",
    conflict: "Needs a choice", removed: "Removed earlier", suggested: "Confirm swimmer", unmatched: "Not linked",
    invalid: "Check row", empty: "No result", use_file: "File chosen", kept: "Saved kept",
  };
  let decisions = {};
  let types = [];
  let generation = 0;

  function node(tag, text = "") {
    const element = document.createElement(tag);
    element.textContent = text;
    return element;
  }

  function button(text, label, run) {
    const element = node("button", text);
    element.type = "button";
    element.className = "button button-secondary";
    element.setAttribute("aria-label", label);
    element.onclick = run;
    return element;
  }

  async function send(path, options) {
    const response = await fetch("/api/assessments" + path, { cache: "no-store", ...options });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || data.detail || "Could not update assessments.");
    return data;
  }

  function json(method, body) {
    return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  }

  async function attempt(work) {
    try {
      await work();
    } catch (err) {
      status.textContent = err.message;
    }
  }

  function changed(data, message) {
    renderList(data);
    status.textContent = message;
    window.Assessments.onSaved();
  }

  const described = (type, date) => (type || "Unknown") + " · " + (date || "date unknown");

  async function reviewFile(apply) {
    const file = input.files[0];
    if (!file) return;
    const body = new FormData();
    body.set("file", file);
    body.set("decisions", JSON.stringify(decisions));
    if (apply) body.set("apply", "1");
    const data = await send("/import", { method: "POST", body });
    if (apply) {
      preview.replaceChildren();
      const waiting = data.outcomes.filter(row => ["conflict", "removed", "suggested", "unmatched", "invalid"].includes(row.status)).length;
      decisions = {};
      input.value = "";
      changed(await send(""), data.saving + " assessments saved." + (waiting ? " " + waiting + " rows left unchanged for review." : ""));
      return;
    }
    renderPreview(data);
  }

  function decide(line, change) {
    decisions[line] = { ...decisions[line], ...change };
    attempt(() => reviewFile(false));
  }

  function renderPreview(data) {
    const counts = {};
    for (const row of data.outcomes) counts[row.status] = (counts[row.status] || 0) + 1;
    const summary = node("p", Object.entries(counts).map(([key, count]) => count + " " + LABELS[key].toLowerCase()).join(" · ") || "No rows found.");
    const rows = node("ul");
    // Changes and problems first. Unchanged rows are only counted.
    for (const row of data.outcomes.filter(item => !["duplicate", "older", "empty"].includes(item.status))) {
      const item = node("li", "Line " + row.line + (row.swimmer_id ? " · swimmer " + row.swimmer_id : "") + " · " + LABELS[row.status] + " · " + row.message);
      if (row.saved) item.append(node("p", "Saved " + described(row.saved, row.saved_date) + " · File " + described(row.incoming, row.incoming_date)));
      else if (row.incoming) item.append(node("p", "File " + described(row.incoming, row.incoming_date)));
      for (const sid of row.candidates || []) {
        item.append(button("Link to swimmer " + sid, "Link line " + row.line + " to swimmer " + sid, () => decide(row.line, { link: sid })));
      }
      if (row.linked) item.append(button("Undo link", "Undo the link for line " + row.line, () => decide(row.line, { link: "" })));
      if (["conflict", "removed", "kept", "use_file"].includes(row.status)) {
        item.append(button("Use file", "Use the file assessment for line " + row.line, () => decide(row.line, { use: "file" })),
          button("Keep saved", "Keep the saved assessment for line " + row.line, () => decide(row.line, { use: "saved" })));
      }
      rows.append(item);
    }
    const open = data.outcomes.filter(row => row.status === "conflict" || row.status === "removed");
    const actions = node("div");
    actions.className = "review-tools";
    const bulk = use => { for (const row of open) decisions[row.line] = { ...decisions[row.line], use }; attempt(() => reviewFile(false)); };
    if (open.length > 1) actions.append(button("Use file for all " + open.length, "Use every undecided file assessment", () => bulk("file")),
      button("Keep all " + open.length + " saved", "Keep every undecided saved assessment", () => bulk("saved")));
    if (data.saving) actions.append(button("Save " + data.saving + " assessments", "Save the reviewed assessments", () => attempt(() => reviewFile(true))));
    preview.replaceChildren(summary, rows, actions);
  }

  function editor(entry) {
    const form = node("form");
    form.className = "review-tools";
    const type = document.createElement("select");
    for (const option of types) type.add(new Option(option.name, option.id));
    type.value = entry?.swimmer_type_id || types[0]?.id || "";
    const date = node("input");
    date.type = "date";
    date.value = entry?.assessment_date || "";
    const sid = node("input");
    sid.required = true;
    sid.inputMode = "numeric";
    for (const [label, field] of [...(entry ? [] : [["Student ID", sid]]), ["Assessment", type], ["Assessment date, blank if unknown", date]]) {
      const wrapper = node("label", label);
      wrapper.append(field);
      form.append(wrapper);
    }
    const save = node("button", "Save assessment");
    save.className = "button button-secondary";
    form.append(save);
    form.onsubmit = event => {
      event.preventDefault();
      const id = entry?.swimmer_id || sid.value.trim();
      attempt(async () => changed(await send("/" + encodeURIComponent(id), json("POST",
        { swimmer_type_id: type.value, assessment_date: date.value })), "Assessment saved for swimmer " + id + "."));
    };
    return form;
  }

  function versionsOf(entry) {
    const box = node("details");
    box.append(node("summary", "Edit, versions and removal"));
    let loaded = false;
    box.ontoggle = () => {
      if (!box.open || loaded) return;
      loaded = true;
      attempt(async () => {
        const id = entry.swimmer_id;
        const path = "/" + encodeURIComponent(id);
        const { versions } = await send(path);
        const items = node("ul");
        for (const version of versions) {
          const item = node("li", described(version.type_name, version.assessment_date) + " · updated " +
            new Date(version.updated_at).toLocaleDateString("en-CA") + " · " + version.origin + (version.active ? " · in use" : ""));
          if (!version.active) item.append(button("Restore", "Restore this version for swimmer " + id, () => attempt(async () =>
            changed(await send(path + "/restore", json("POST", { assessment_id: version.assessment_id })), "Version restored for swimmer " + id + "."))));
          items.append(item);
        }
        box.append(editor(entry), items);
        if (entry.active) box.append(button("Remove from matching", "Remove the assessment for swimmer " + id, () => attempt(async () =>
          changed(await send(path + "/deactivate", { method: "POST" }), "Swimmer " + id + " now matches as Unknown. Versions are kept."))));
        box.append(button("Delete permanently", "Permanently delete all versions for swimmer " + id, () => {
          const typed = window.prompt("This deletes the assessment and its whole history from this computer. Type " + id + " to confirm.");
          if (typed === null) return;
          attempt(async () => changed(await send(path, json("DELETE", { confirm: typed.trim() })), "Assessment history deleted for swimmer " + id + "."));
        }));
      });
    };
    return box;
  }

  function renderList(data) {
    types = data.types;
    const saved = data.assessments;
    status.textContent = data.swimmers ? data.assessed + " of " + data.swimmers + " current swimmers have a saved assessment."
      : "Preview a Jackrabbit import to check assessments against its swimmers.";
    const manual = node("details");
    manual.append(node("summary", "Add one assessment"), editor(null));
    const rows = node("ul");
    for (const entry of saved) {
      const item = node("li", [entry.name, entry.swimmer_id].filter(Boolean).join(" ") + " · " +
        (entry.active ? described(entry.type_name, entry.assessment_date) : "removed, matches as Unknown") + (entry.current ? "" : " · not in this import"));
      item.append(versionsOf(entry));
      rows.append(item);
    }
    const all = node("details");
    all.append(node("summary", "Saved assessments (" + saved.length + ")"), rows);
    list.replaceChildren(manual, all);
  }

  byId("assessmentForm").onsubmit = event => {
    event.preventDefault();
    decisions = {};
    attempt(() => reviewFile(false));
  };
  input.onchange = () => { decisions = {}; preview.replaceChildren(); };

  window.Assessments = {
    onSaved() {},
    refresh() {
      const request = ++generation;
      attempt(async () => {
        const data = await send("");
        if (request === generation) renderList(data);
      });
    },
  };
  window.Assessments.refresh();
})();
