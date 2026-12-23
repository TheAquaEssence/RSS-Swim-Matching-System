// Saved history is the default for each run. Narrower terms, a CSV or no history apply once.
function initSessionSelector(settings) {
  const byId = id => document.getElementById(id);
  const toggleBtn = byId("historicalSessionsToggle");
  const panel = byId("historicalSessionsPanel");
  const meta = byId("historicalDbMeta");
  const search = byId("historicalSessionSearch");
  const list = byId("historicalSessionsList");
  const selected = new Set();
  let sessions = [];
  let source = "database";
  let standard = "database";
  let custom = false;
  let edits = [];
  let roster;
  let requestNumber = 0;
  let ready = false;
  let fileName = "";

  function summary() {
    if (source === "csv") return "History CSV · " + fileName;
    if (source === "none") return "No history";
    if (!custom) return "Saved history · all terms";
    return selected.size ? "Saved history · " + selected.size + " terms chosen" : "Saved history · choose terms in Data & settings";
  }

  function update() {
    byId("historyMode").textContent = "This run · " + summary();
    if (ready) meta.textContent = !sessions.length ? "Saved history is empty. Matching runs without continuity."
      : (custom ? selected.size : "All") + " of " + sessions.length + " terms used";
    byId("historyUpdateFromRun").hidden = source !== "csv";
    byId("historySavedButton").hidden = source === "database" && !custom;
    byId("historyClearButton").hidden = source === "none";
    if (dataSourcesSummarySettings) setGenerateEnabled(dataSourcesSummarySettings);
    document.dispatchEvent(new Event("aqua:history"));
  }

  function closePanel() {
    panel.classList.add("hidden");
    toggleBtn.setAttribute("aria-expanded", "false");
    toggleBtn.textContent = "Choose terms";
  }

  function reset() {
    source = standard;
    custom = false;
    edits = [];
    byId("historyRelationships").open = false;
    byId("historyRelationshipRows").replaceChildren();
    requestNumber++;
    ready = false;
    sessions = [];
    selected.clear();
    search.value = "";
    list.replaceChildren();
    meta.textContent = "Every saved term is used unless you choose.";
    closePanel();
    update();
  }

  function sync(state) {
    const files = state.last_selected_files;
    // The bundled demo has its own history file and never reads saved history.
    standard = state.source_readiness?.sources?.classes?.synthetic ? "none" : "database";
    if (files.classes !== roster || files.historical_pairings) {
      reset();
      roster = files.classes;
    }
    if (files.historical_pairings) {
      source = "csv";
      fileName = window.AquaSettingsFiles.getFileNameFromPath(files.historical_pairings);
    } else if (source === "csv") source = standard;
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
    cb.checked = !custom || selected.has(session.id);
    cb.addEventListener("change", () => {
      narrow();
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

  // The first change starts from every term, then keeps an explicit list.
  function narrow() {
    if (custom) return;
    custom = true;
    for (const session of sessions) selected.add(session.id);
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
      if (!custom) selected.clear();
      const known = new Set(sessions.map(s => s.id));
      if ([...selected].some(id => !known.has(id))) {
        for (const id of selected) if (!known.has(id)) selected.delete(id);
        window.alert("A chosen term is no longer available. Check the terms.");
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
      narrow();
      for (const row of filtered()) {
        if (on) selected.add(row.id);
        else selected.delete(row.id);
      }
      render();
      update();
    });
  }
  function change(edit) {
    const same = e => ["swimmer_id", "instructor_id", "session"].every(key => e[key] === edit[key]);
    edits = [...edits.filter(e => !same(e)), ...(edit.action === "reset" ? [] : [edit])];
    showRelationships();
  }

  async function showRelationships() {
    const rows = byId("historyRelationshipRows");
    try {
      const data = await window.HistoryTools.send("/api/history/relationships", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(window.AquaHistory.request()),
      });
      edits = data.edits;
      rows.replaceChildren(window.HistoryTools.node("p", data.summary.covered + " of " + data.summary.swimmers +
        " swimmers have counted history. " + data.summary.message), window.HistoryTools.relationships(data.rows, change));
      update();
    } catch (err) {
      edits = edits.slice(0, -1);
      rows.prepend(window.HistoryTools.node("p", err.message));
    }
  }
  byId("historyRelationships").addEventListener("toggle", event => { if (event.target.open) showRelationships(); });

  // A saved-history button also returns from a CSV or from no history.
  byId("historySavedButton").addEventListener("click", async () => {
    if (source === "csv") {
      await window.AquaSettingsFiles.postJson("/api/clear_file", {purpose: "historical_pairings"});
      await window.AquaSettingsFiles.refreshUiFromHost();
    }
    reset();
    source = "database";
    update();
  });
  window._reloadSessions = loadSessions;
  window.AquaHistory = {
    sync, reset, summary,
    // null means every saved term.
    terms: () => custom ? [...selected] : null,
    none() {
      reset();
      source = "none";
      update();
    },
    canGenerate: () => source !== "database" || !custom || (ready && selected.size > 0),
    request() {
      if (!this.canGenerate()) throw new Error("History unavailable");
      return {history_source: source, history_edits: edits,
        ...(source !== "database" ? {selected_session_ids: []} : custom ? {selected_session_ids: [...selected]} : {})};
    },
    // Every choice covers one run. The next one starts from saved history.
    finish() {
      const file = source === "csv";
      reset();
      if (file) window.AquaSettingsFiles.refreshUiFromHost().catch(() => {});
    },
  };
  sync(settings);
}

function initJackrabbitPairingsUpload() {
  const input = getElementByIdOrThrow("jackrabbitPairingsFileInput");
  const status = getElementByIdOrThrow("jackrabbitImportMeta");
  const preview = getElementByIdOrThrow("historyUpdatePreview");
  // Refresh the terms so newly saved ones appear without a reload.
  const saved = () => window._reloadSessions?.();
  getElementByIdOrThrow("jackrabbitPairingsImportButton").addEventListener("click", () => input.click());
  input.addEventListener("change", () => {
    const file = input.files[0];
    input.value = "";  // allow re-selecting the same file
    if (file) window.HistoryTools.reviewUpdate(preview, status, file, saved);
  });
  getElementByIdOrThrow("historyUpdateFromRun").addEventListener("click",
    () => window.HistoryTools.reviewUpdate(preview, status, null, saved));
}
