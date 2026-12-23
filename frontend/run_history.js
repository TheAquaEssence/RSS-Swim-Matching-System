// Shared teaching-history views. Choices stay in this run until staff press a save button.
window.HistoryTools = (() => {
  "use strict";
  const STATUS = {
    new: "New", added: "New evidence", duplicate: "Already saved", conflict: "Needs a choice",
    use_incoming: "File value chosen", kept: "Saved value kept",
  };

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

  function table(headings, rows) {
    const scroll = node("div");
    scroll.className = "week-table";
    const element = node("table");
    const head = node("tr");
    for (const text of headings) {
      const cell = node("th", text);
      cell.scope = "col";
      head.append(cell);
    }
    element.append(head, ...rows);
    scroll.append(element);
    return scroll;
  }

  const describe = row => "swimmer " + row.swimmer_id + ", instructor " + row.instructor_id + ", " + row.session;

  // onEdit receives one change. The caller decides whether it applies now or in the next run.
  function relationships(rows, onEdit) {
    const box = node("div");
    const edit = (row, action, count) => onEdit({
      swimmer_id: row.swimmer_id, instructor_id: row.instructor_id, session: row.session, action, ...(count ? { count } : {}),
    });
    const lines = rows.map(row => {
      const line = node("tr");
      const used = row.action === "exclude" ? "Excluded" : row.action === "count" ? row.count + " lessons, staff-reported"
        : row.state === "counted" ? "Yes" : "Not counted";
      const field = node("input");
      field.type = "number";
      field.min = "1";
      field.step = "1";
      field.value = row.count;
      field.setAttribute("aria-label", "Lessons for " + describe(row));
      const tools = node("td");
      tools.append(field, button("Use count", "Use this lesson count for " + describe(row), () => {
        if (field.checkValidity() && field.value) edit(row, "count", field.value);
        else field.reportValidity();
      }));
      if (row.action !== "exclude") tools.append(button("Exclude", "Exclude " + describe(row), () => edit(row, "exclude")));
      if (row.action) tools.append(button("Undo", "Undo the change for " + describe(row), () => edit(row, "reset")));
      line.append(node("td", row.swimmer_id), node("td", row.instructor_id), node("td", row.session),
        node("td", row.evidence + (row.linked && row.state === "counted" ? ", archive link" : "")), node("td", used), tools);
      return line;
    });
    box.append(rows.length ? table(["Swimmer", "Instructor", "Term", "Evidence", "Used", "Change for this run"], lines)
      : node("p", "No previous relationships for these swimmers."));
    const form = node("form");
    form.className = "review-tools";
    const inputs = [["Swimmer ID", "swimmer_id"], ["Instructor ID", "instructor_id"], ["Term", "session"], ["Lessons", "count"]].map(([text, key]) => {
      const label = node("label", text);
      const input = node("input");
      input.required = true;
      input.name = key;
      if (key === "count") { input.type = "number"; input.min = "1"; }
      else if (key !== "session") { input.inputMode = "numeric"; input.pattern = "[0-9]+"; }
      label.append(input);
      return label;
    });
    const add = node("button", "Add for this run");
    add.className = "button button-secondary";
    form.append(...inputs, add);
    form.onsubmit = event => {
      event.preventDefault();
      onEdit({ ...Object.fromEntries(new FormData(form)), action: "count" });
    };
    const manual = node("details");
    manual.append(node("summary", "Add a past relationship"),
      node("p", "Enter lessons already taught. Never enter a proposed assignment."), form);
    box.append(manual);
    return box;
  }

  function outcomes(rows, choose, { selected, incoming = "File" } = {}) {
    const box = node("div");
    const counts = {};
    for (const row of rows) counts[row.status] = (counts[row.status] || 0) + 1;
    box.append(node("p", Object.entries(counts).map(([key, count]) => count + " " + STATUS[key].toLowerCase()).join(" · ")));
    const shown = selected ? rows : rows.filter(row => row.id);
    const word = incoming.toLowerCase();
    const lines = shown.map(row => {
      const line = node("tr");
      if (selected) {
        const cell = node("td");
        const check = node("input");
        check.type = "checkbox";
        check.disabled = row.status === "duplicate";
        check.checked = !check.disabled && selected.has(JSON.stringify([row.swimmer_id, row.instructor_id, row.session]));
        check.setAttribute("aria-label", "Save " + describe(row));
        check.onchange = () => {
          const key = JSON.stringify([row.swimmer_id, row.instructor_id, row.session]);
          if (check.checked) selected.add(key);
          else selected.delete(key);
        };
        cell.append(check);
        line.append(cell);
      }
      const origin = row.verified ? "verified by staff " + row.verified.slice(0, 10)
        : ({ history_csv: "history CSV", jackrabbit_import: "Jackrabbit", staff: "staff", solver: "proposal" })[row.origin] || row.origin;
      const tools = node("td", STATUS[row.status]);
      if (row.id) {
        if (row.status !== "kept") tools.append(button("Keep saved", "Keep the saved value for " + describe(row), () => choose([row.id], "stored")));
        if (row.status !== "use_incoming") tools.append(button("Use " + word, "Use the " + word + " value for " + describe(row), () => {
          if (row.verified && !window.confirm("Replace the staff-verified value for " + describe(row) + " with " + row.incoming + "?")) return;
          choose([row.id], row.verified ? "confirm_verified" : "incoming");
        }));
      }
      line.append(node("td", row.swimmer_id), node("td", row.instructor_id), node("td", row.session),
        node("td", row.stored ? row.stored + (origin ? " · " + origin : "") : "—"), node("td", row.incoming), tools);
      return line;
    });
    if (shown.length) box.append(table([...(selected ? ["Save"] : []), "Swimmer", "Instructor", "Term", "Saved", incoming, "Result"], lines));
    const open = rows.filter(row => row.status === "conflict");
    const verified = open.filter(row => row.verified);
    const bulk = open.filter(row => !row.verified);
    if (open.length > 1) {
      box.append(button("Keep all " + open.length + " saved values", "Keep every undecided saved value", () => choose(open.map(row => row.id), "stored")));
      if (bulk.length) box.append(button("Use " + bulk.length + " " + word + " values", "Use every undecided " + word + " value that is not verified by staff",
        () => choose(bulk.map(row => row.id), "incoming")));
      if (verified.length) box.append(node("p", verified.length + " staff-verified values must be decided one at a time."));
    }
    return box;
  }

  async function send(url, options) {
    const response = await fetch(url, { cache: "no-store", ...options });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Could not update history.");
    return data;
  }

  // Preview an update to saved history. Without a file the server reads the CSV selected for this run.
  async function reviewUpdate(container, status, file, onSaved) {
    const decisions = {};
    let current = file;
    const body = () => {
      const form = new FormData();
      if (current) form.set("file", current);
      form.set("decisions", JSON.stringify(decisions));
      const operator = getOperatorName();
      if (operator) form.set("operator", operator);
      return form;
    };
    async function show() {
      const data = await send("/api/history/preview", { method: "POST", body: body() });
      current ??= new File([data.csv], "history.csv", { type: "text/csv" });
      const saving = data.outcomes.filter(row => ["new", "added", "use_incoming"].includes(row.status)).length;
      const open = data.outcomes.filter(row => row.status === "conflict").length;
      const actions = node("div");
      actions.className = "review-tools";
      if (saving) actions.append(button("Save " + saving + " to saved history", "Save the reviewed history", () => guard(save)));
      actions.append(button("Close without saving", "Close the history update without saving", () => container.replaceChildren()));
      container.replaceChildren(node("p", "Nothing is saved yet." + (open ? " Undecided values keep the saved count." : "")),
        ...(data.notices || []).map(text => node("p", text)),
        outcomes(data.outcomes, (ids, choice) => { for (const id of ids) decisions[id] = choice; guard(show); }), actions);
    }
    async function save() {
      const data = await send("/api/history/import", { method: "POST", body: body() });
      container.replaceChildren();
      status.textContent = data.imported + " relationships saved." + (data.unresolved ? " " + data.unresolved + " undecided values kept." : "");
      onSaved?.();
    }
    async function guard(work) {
      try { await work(); } catch (err) { status.textContent = err.message; }
    }
    status.textContent = "";
    await guard(show);
  }

  return { relationships, outcomes, reviewUpdate, send, button, node };
})();
