// Session selection belongs to this run. Never infer an all-selected database.
function initSessionSelector(settings) {
  const byId = id => document.getElementById(id);
  const toggleBtn = byId("historicalSessionsToggle");
  const panel = byId("historicalSessionsPanel");
  const meta = byId("historicalDbMeta");
  const search = byId("historicalSessionSearch");
  const list = byId("historicalSessionsList");
  const selected = new Set();
  let sessions = [];
  let source = "none";
  let roster;
  let requestNumber = 0;
  let ready = false;
  let fileName = "";

  function summary() {
    if (source === "csv") return "History CSV · " + fileName;
    if (source === "database") return ready
      ? "Database history · " + selected.size + " sessions selected"
      : "Database history · Check sessions in Data & settings";
    return "No history";
  }

  function update() {
    byId("historyMode").textContent = "This run · " + summary();
    if (ready) meta.textContent = selected.size + " of " + sessions.length + " sessions selected";
    if (dataSourcesSummarySettings) setGenerateEnabled(dataSourcesSummarySettings);
  }

  function closePanel() {
    panel.classList.add("hidden");
    toggleBtn.setAttribute("aria-expanded", "false");
    toggleBtn.textContent = source === "database" ? "Choose sessions" : "Use database";
  }

  function reset() {
    source = "none";
    requestNumber++;
    ready = false;
    sessions = [];
    selected.clear();
    search.value = "";
    list.replaceChildren();
    meta.textContent = "Choose sessions to use stored history.";
    closePanel();
    update();
  }

  function sync(state) {
    const files = state.last_selected_files;
    if (files.classes !== roster || files.historical_pairings) {
      reset();
      roster = files.classes;
    }
    if (files.historical_pairings) {
      source = "csv";
      fileName = window.AquaSettingsFiles.getFileNameFromPath(files.historical_pairings);
    } else if (source === "csv") source = "none";
    update();
  }

  function action(label, text, handler) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "session-row-action";
    button.textContent = text;
    button.setAttribute("aria-label", label);
    button.addEventListener("click", handler);
    return button;
  }

  async function edit(session, remove) {
    const url = "/api/sessions/" + session.id;
    const options = {method: remove ? "DELETE" : "PATCH", cache: "no-store"};
    if (remove) {
      if (!window.confirm(`Delete session "${session.label}" and its ${session.pairing_count} pairing(s)? This cannot be undone.`)) return;
    } else {
      const label = window.prompt("Rename session", session.label)?.trim();
      if (!label || label === session.label) return;
      options.headers = {"Content-Type": "application/json"};
      options.body = JSON.stringify({label});
    }
    try {
      const response = await fetch(url, options);
      const data = await response.json();
      if (!response.ok || !data.ok) return window.alert(data.error || "Could not update session.");
      if (remove) selected.delete(session.id);
      await loadSessions();
    } catch {
      window.alert("Could not update session. Refresh and check the list.");
    }
  }

  function sessionRow(session) {
    const row = document.createElement("div");
    row.className = "session-selector-row";
    const label = document.createElement("label");
    label.className = "session-selector-name";
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.className = "session-selector-checkbox";
    cb.value = String(session.id);
    cb.checked = selected.has(session.id);
    cb.addEventListener("change", () => {
      if (cb.checked) selected.add(session.id);
      else selected.delete(session.id);
      update();
    });
    const sources = (session.sources || []).map(value => ({
      solver: "solver proposal", history_csv: "history CSV", jackrabbit_import: "Jackrabbit"
    })[value] || "other source").join(", ");
    label.append(cb, " " + session.label + " · #" + session.id + " · " + sources + " · " + session.pairing_count + " pairings");
    const menu = document.createElement("details");
    const more = document.createElement("summary");
    more.textContent = "Manage";
    more.setAttribute("aria-label", "Manage " + session.label);
    menu.append(more, action("Rename " + session.label, "Rename", () => edit(session, false)),
      action("Delete " + session.label, "Delete", () => edit(session, true)));
    row.append(label, menu);
    return row;
  }

  function filtered() {
    const q = search.value.trim().toLowerCase();
    return sessions.filter(s => s.label.toLowerCase().includes(q) || String(s.id) === q);
  }

  function render() {
    list.replaceChildren();
    const groups = new Map();
    for (const session of filtered()) {
      const year = session.label.match(/\b20\d{2}\b/)?.[0] || "Other sessions";
      if (!groups.has(year)) groups.set(year, []);
      groups.get(year).push(session);
    }
    if (!groups.size) list.textContent = "No matching sessions.";
    const years = [...groups.keys()].sort((a, b) => {
      if (a === "Other sessions") return 1;
      if (b === "Other sessions") return -1;
      return b.localeCompare(a);
    });
    for (const year of years) {
      const rows = groups.get(year);
      const group = document.createElement("div");
      group.className = "session-year-group";
      const header = document.createElement("div");
      header.className = "session-year-header";
      header.setAttribute("role", "button");
      header.tabIndex = 0;
      header.textContent = year + " · " + rows.length + " sessions";
      const isLatest = year === years[0];
      header.setAttribute("aria-expanded", isLatest ? "true" : "false");
      const body = document.createElement("div");
      body.id = "history-group-" + groups.size + "-" + list.childElementCount;
      header.setAttribute("aria-controls", body.id);
      body.hidden = !isLatest;
      function appendPage() {
        const offset = body.childElementCount;
        for (const s of rows.slice(offset, offset + 50)) body.append(sessionRow(s));
        if (body.childElementCount < rows.length) {
          const next = action("Show more sessions for " + year, "Show more", () => {
            next.remove();
            appendPage();
          });
          next.className = "button button-ghost";
          body.append(next);
        }
      }
      if (isLatest) appendPage();
      function expand() {
        body.hidden = !body.hidden;
        header.setAttribute("aria-expanded", String(!body.hidden));
        if (!body.hidden && !body.childElementCount) appendPage();
      }
      header.addEventListener("click", expand);
      header.addEventListener("keydown", e => {
        if (e.key !== "Enter" && e.key !== " ") return;
        e.preventDefault();
        expand();
      });
      group.append(header, body);
      list.append(group);
    }
  }

  async function loadSessions() {
    if (source !== "database") return;
    const number = ++requestNumber;
    ready = false;
    update();
    list.replaceChildren();
    meta.textContent = "Loading sessions…";
    try {
      const response = await fetch("/api/sessions", {cache: "no-store"});
      const data = await response.json();
      if (number !== requestNumber) return;
      if (!response.ok || !data.ok) throw new Error();
      sessions = data.sessions;
      const known = new Set(sessions.map(s => s.id));
      if ([...selected].some(id => !known.has(id))) {
        selected.clear();
        window.alert("A session is no longer available. Choose sessions again.");
      }
      ready = true;
      render();
      update();
    } catch {
      if (number === requestNumber) meta.textContent = "Cannot read history. Reopen the selector to retry.";
    }
  }

  toggleBtn.addEventListener("click", async () => {
    const open = !panel.classList.contains("hidden");
    if (open) return closePanel();
    toggleBtn.disabled = true;
    try {
      if (source === "csv") {
        await window.AquaSettingsFiles.postJson("/api/clear_file", {purpose: "historical_pairings"});
        await window.AquaSettingsFiles.refreshUiFromHost();
      }
      source = "database";
      panel.classList.remove("hidden");
      toggleBtn.setAttribute("aria-expanded", open ? "false" : "true");
      toggleBtn.textContent = "Hide sessions";
      search.focus();
      update();
      await loadSessions();
    } catch {
      meta.textContent = "Could not switch history. Check the selected file and retry.";
    } finally {
      toggleBtn.disabled = false;
    }
  });
  search.addEventListener("input", render);
  for (const [id, on] of [["historicalSelectAll", true], ["historicalSelectNone", false]]) {
    byId(id).addEventListener("click", () => {
      for (const row of filtered()) {
        if (on) selected.add(row.id);
        else selected.delete(row.id);
      }
      render();
      update();
    });
  }
  window._reloadSessions = loadSessions;
  window.AquaHistory = {
    sync, reset, summary,
    canGenerate: () => source !== "database" || ready,
    request() {
      if (source === "database" && !ready) throw new Error("History unavailable");
      return {history_source: source, selected_session_ids: [...selected]};
    },
    finish() { if (source === "database") reset(); },
  };
  sync(settings);
}

function initJackrabbitPairingsUpload() {
    const btn      = getElementByIdOrThrow("jackrabbitPairingsImportButton");
    const input    = getElementByIdOrThrow("jackrabbitPairingsFileInput");
    const metaEl   = getElementByIdOrThrow("jackrabbitImportMeta");

    btn.addEventListener("click", () => input.click());

    input.addEventListener("change", async () => {
      const file = input.files[0];
      if (!file) return;
      input.value = "";  // allow re-selecting the same file

      btn.disabled  = true;
      btn.textContent = "Importing…";
      metaEl.textContent = `Importing ${file.name}…`;

      try {
        const form = new FormData();
        form.append("file", file);
        const operator = getOperatorName();
        if (operator) form.append("operator", operator);
        const res  = await fetch("/api/history/import", { method: "POST", body: form });
        const data = await res.json();

        if (data.ok) {
          const sessions = (data.sessions || []).join(", ") || "none";
          metaEl.textContent =
            `Imported ${data.imported} pairing(s), ${data.skipped} skipped. ` +
            `Sessions: ${sessions}`;
          // Refresh the session selector so new sessions appear without a reload
          window._reloadSessions?.();
        } else {
          metaEl.textContent = `Error: ${data.error || "Unknown error"}`;
        }
      } catch (err) {
        metaEl.textContent = `Import failed: ${err.message}`;
      } finally {
        btn.disabled    = false;
        btn.textContent = "Import CSV";
      }
    });
}
