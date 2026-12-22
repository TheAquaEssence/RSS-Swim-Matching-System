(() => {
  "use strict";
  const byId = id => document.getElementById(id);
  const form = byId("weekForm");
  const fields = form.elements;
  const review = byId("weekReview");
  const run = byId("weekRun");
  const edit = byId("weekEdit");
  const filter = byId("weekFilter");
  const progress = byId("weekProgress");
  const error = byId("weekError");
  let report;
  let timer;
  let busy = false;

  function node(tag, text) {
    const element = document.createElement(tag);
    element.textContent = text;
    return element;
  }

  function dayLabel(date) {
    return new Date(date + "T12:00:00").toLocaleDateString("en-CA", {
      weekday: "short", month: "short", day: "numeric",
    });
  }

  function sourceChanged() {
    const shared = fields.mode.value === "shared";
    for (const field of [fields.monday, fields.availability]) {
      field.disabled = shared;
      field.closest("label").hidden = shared;
    }
    fields.availability.closest(".card").querySelector("details").hidden = shared;
    const saved = !shared && fields.profileSource.value === "saved";
    byId("poolLabel").textContent = fields.profileSource.value === "saved"
      ? "Instructor pool CSV (instructor_id)" : "Instructor pool with profiles CSV";
    byId("weekProfiles").hidden = saved;
    fields.profiles.disabled = saved;
    fields.profiles.required = !saved;
  }
  fields.mode.onchange = sourceChanged;
  fields.profileSource.onchange = sourceChanged;
  sourceChanged();
  fields.monday.oninput = () => {
    const day = fields.monday.valueAsDate;
    fields.monday.setCustomValidity(day && day.getUTCDay() !== 1 ? "Select a Monday." : "");
  };

  const panel = byId("slotChoices");
  const confirm = byId("confirmPool");
  let draft = {};

  function post(path, body) {
    return request("/" + report.id + path, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
  }

  function invalidate() {
    confirm.checked = false;
    delete report.revision;
    byId("poolApproval").hidden = true;
    run.hidden = true;
    byId("weekStatus").textContent = "Preview the updated selection before generating.";
  }

  function picker(label, options, value, update) {
    const field = node("label", label);
    const select = document.createElement("select");
    for (const [key, title] of options) select.add(new Option(title, key));
    select.value = value;
    select.onchange = () => { update(select.value); invalidate(); };
    field.append(select);
    return field;
  }

  function renderSelection(fresh, running) {
    panel.hidden = !report.shared || running || report.readonly;
    if (panel.hidden) return;
    if (fresh || report.phase === "finished") draft = {};
    const choices = [["keep", "Keep"], ["reassign", "Reassign"]];
    const controls = byId("slotControls");
    controls.replaceChildren();
    for (const slot of report.slots) {
      if (!slot.levels || slot.results) continue;
      const index = slot.index;
      const settings = draft[index] ??= {
        selected: slot.status === "ready" || (report.phase === "preview" && slot.status === "unprocessed" && !slot.overlaps.length),
        options: slot.options || { default: report.choice, bookings: {}, levels: {} },
      };
      const options = settings.options;
      const card = document.createElement("section");
      const check = document.createElement("input");
      check.type = "checkbox";
      check.checked = settings.selected;
      check.onchange = () => { settings.selected = check.checked; invalidate(); };
      const label = node("label", "Slot " + (index + 1) + " · " + slot.weekday + " " + slot.start + "–" +
        slot.end + " · " + slot.term + " · " + slot.date + " through " + slot.through + " · " + slot.bookings + " bookings");
      label.prepend(check);
      card.append(label);
      if (slot.overlaps.length) card.append(node("p", "Overlaps slot " + slot.overlaps.map(i => i+1).join(", ")));
      const details = document.createElement("details");
      details.append(node("summary", "Review levels and assignments (" + slot.existing.length + " existing)"));
      for (const [booking, members] of Object.entries(slot.membership)) {
        details.append(node("p", "Booking " + booking + (members.length === 2 ? " · fixed pair" : "")));
        for (const sid of members) {
          const level = slot.levels[sid];
          if (level === undefined) {
            details.append(node("p", "Swimmer " + sid + " · profile missing"));
            continue;
          }
          const edits = slot.corrections?.[sid];
          if (edits) details.append(node("p", "Manually corrected · " + Object.keys(edits).join(", ")));
          if (edits?.skill_level) {
            details.append(node("p", "Swimmer " + sid + " · Corrected RSS " + edits.skill_level));
            continue;
          }
          const record = options.levels[sid]?.[0];
          const current = record?.status === "current" ? record.level : record?.status;
          const levels = [["", "Hold for confirmation"], ["completed", "Completed only"],
            ["non-RSS", "Non-RSS"], ["failed", "Incomplete capture"],
            ...Array.from({length: 12}, (_, n) => [String(n+1), "Confirmed RSS " + (n+1)])];
          details.append(picker("Swimmer " + sid + " · exported level " + (level || "unknown"), levels,
            current || "", value => {
              options.levels[sid] = value ? [{status: Number(value) ? "current" : value, level: Number(value) || 0}] : [];
            }));
          if (slot.level_issues?.[sid]) details.append(node("p", slot.level_issues[sid]));
        }
      }
      if (slot.existing.length) details.append(picker("Slot default", choices, options.default, v => { options.default = v; }));
      for (const {class_id: id, instructors} of slot.existing) {
        const title = "Booking " + id + " · " + instructors.map(([iid, name]) => name + " " + iid).join(", ");
        details.append(picker(title, [["", "Use slot default"], ...choices], options.bookings[id] || "", value => {
          if (value) options.bookings[id] = value;
          else delete options.bookings[id];
        }));
        if (slot.conflicts?.[id]) {
          details.append(node("p", slot.conflicts[id]));
          if (slot.choices[id] === "keep") details.open = true;
        }
      }
      card.append(details);
      controls.append(card);
    }
    panel.hidden = !controls.childElementCount;
    confirm.checked = false;
    const totals = report.totals;
    const approved = report.revision && !totals.blocked;
    byId("poolApproval").hidden = !approved;
    run.hidden = !approved;
    run.disabled = true;
    run.textContent = "Generate selected slots";
    if (report.revision) {
      const pool = report.pool.length === 1 ? "the listed instructor is" : "all " + report.pool.length + " instructors are";
      byId("poolText").textContent = "I confirm " + pool + " available for all " +
        totals.selected + " selected slots.";
      byId("weekStatus").textContent = totals.selected + " slots · " + totals.existing + " existing · " +
        totals.eligible + " eligible · " + totals.locked + " locked · " + totals.blocked + " blocked Keeps";
    } else if (report.phase === "preview") {
      byId("weekStatus").textContent = "Choose slots and review current RSS levels.";
    }
  }

  confirm.onchange = () => { run.disabled = !confirm.checked; };
  byId("previewChoices").onclick = () => {
    const slots = {};
    for (const [index, item] of Object.entries(draft)) if (item.selected) slots[index] = item.options;
    invalidate();
    post("/choices", { slots });
  };

  function renderRows() {
    const body = byId("weekRows");
    const rows = [];
    report.slots.forEach((slot, index) => {
      const concerns = slot.stale || Object.values(slot.results || {}).some(b =>
        b.issues.some(i => !i.acknowledged && i.level !== "info"));
      if (filter.value === "review" && !concerns && !["review", "blocked", "unsupported"].includes(slot.status) && !slot.messages.length) return;
      const key = [report.id, report.version, index, slot.status, report.active === index].join("-");
      const existing = body.children[rows.length];
      if (existing?.dataset.key === key) {
        rows.push(existing);
        return;
      }
      const row = document.createElement("tr");
      row.dataset.key = key;
      const active = report.active === index;
      const status = active ? "Matching" : { ready: "Ready", review: "Needs review", complete: "Complete", unprocessed: "Unprocessed", blocked: "Blocked", unsupported: "Unsupported" }[slot.status];
      const when = report.shared ? (index+1) + " · " + slot.weekday + " " + slot.start + " · " + slot.term : dayLabel(slot.date) + " · " + slot.start;
      const cell = node("td", slot.results ? slot.review_state : status);
      if (slot.results && report.phase === "finished") {
        const inspect = node("button", "Review bookings");
        inspect.className = "button button-secondary";
        inspect.onclick = () => window.BookingReview.focus(index);
        cell.append(inspect);
      }
      cell.className = active ? "working" : slot.status;
      const stats = slot.score_summary;
      if (slot.stale) cell.append(node("p", "Regenerate before relying on assignments or compatibility."));
      if (!slot.stale && slot.exported && stats?.assessed_swimmers != null) {
        const score = stats.average_compatibility == null
          ? "Insufficient information" : stats.average_compatibility.toFixed(1) + "% compatibility";
        cell.append(node("p", stats.assigned_swimmers + " assigned · " + stats.assessed_swimmers + " of " +
          stats.assigned_swimmers + " assessed · " + score + " · " + stats.usable_instructors + " usable instructors"));
        if (stats.shortage) cell.append(node("p", stats.shortage.message + " Selected " +
          stats.shortage.selected.join(", ") + ". Open " + stats.shortage.open.join(", ") + "."));
        for (const reason of slot.decisions || []) cell.append(node("p", reason));
      }
      if (slot.messages.length) {
        const details = document.createElement("details");
        details.append(node("summary", "Details"), ...slot.messages.map(message => node("p", message)));
        cell.append(details);
      }
      const download = document.createElement("td");
      if (report.shared && !["running", "stopping"].includes(report.phase)) {
        const choose = node("button", "Reports");
        choose.type = "button";
        choose.className = "button button-secondary";
        choose.setAttribute("aria-label", "Choose reports for " + when);
        choose.onclick = () => {
          const field = byId("reportScope");
          field.value = "slots";
          field.dispatchEvent(new Event("change", { bubbles: true }));
          byId("reportChoices").querySelector('input[value="' + index + '"]').click();
          byId("reportKind").focus();
        };
        download.append(choose);
      } else if (slot.exported && !report.shared) {
        const link = node("a", "CSV");
        link.href = "/api/weekly/" + report.id + "/" + index + ".csv";
        link.download = "";
        link.setAttribute("aria-label", "Download classes for " + when);
        download.append(link);
      }
      row.append(node("td", when), node("td", slot.bookings), node("td", slot.enrolled),
        node("td", slot.available), node("td", slot.exported ? slot.assigned_groups : "—"), cell, download);
      rows.push(row);
    });
    if (!rows.length) {
      const row = document.createElement("tr");
      const cell = node("td", "No slots need review.");
      cell.colSpan = 7;
      row.append(cell);
      rows.push(row);
    }
    rows.forEach((row, i) => {
      if (!body.children[i]) body.append(row);
      else if (body.children[i] !== row) body.children[i].replaceWith(row);
    });
    while (body.children.length > rows.length) body.lastElementChild.remove();
  }
  filter.onchange = renderRows;

  function render(next) {
    if (!next.id) return;
    const fresh = report?.id !== next.id;
    report = next;
    const { phase, slots, warnings, monday } = report;
    const running = phase === "running" || phase === "stopping";
    form.hidden = true;
    review.hidden = false;
    if (fresh) {
      filter.value = "all";
      byId("poolList").textContent = report.shared ? "Instructor pool (" + report.pool.length + ") · " + report.pool.join(", ") : "";
      byId("weekTitle").textContent = report.shared ? "Detected slots" : "Week of " + dayLabel(monday) + ", " + monday.slice(0, 4);
      byId("weekOptions").textContent = [
        report.choice === "keep" ? "Keep assignments" : "Reassign instructors",
        report.saved ? "Saved profiles" : "Profile CSV", report.history_source === "database"
          ? "Database sessions " + report.selected_session_ids.join(", ")
          : report.history ? "History CSV" : "No history · continuity unavailable",
      ].join(" · ");
      const notes = byId("weekWarnings");
      notes.hidden = !warnings.length;
      notes.open = warnings.some(message => message.startsWith("Exporter retry"));
      notes.querySelector("summary").textContent = "Import warnings (" + warnings.length + ")";
      notes.querySelector("ul").replaceChildren(...warnings.map(message => node("li", message)));
      byId("weekAssignments").href = "/api/weekly/" + report.id + "/assignments.csv";
      byId("weekDownload").href = "/api/weekly/" + report.id + "/summary.csv";
    }
    const covered = slots.filter(slot => !["blocked", "unsupported", "unprocessed"].includes(slot.status)).length;
    const options = byId("weekOptions");
    if (fresh) options.dataset.source = options.textContent;
    options.textContent = options.dataset.source + " · " + covered + " slots";
    const total = key => slots.reduce((sum, slot) => sum + (slot[key] || 0), 0);
    const ready = slots.filter(slot => slot.status === "ready").length;
    const flagged = slots.filter(slot => ["review", "unsupported", "blocked"].includes(slot.status)).length;
    const stats = [[slots.length, "Slots"], [total("bookings"), "Bookings"], [total("enrolled"), "Swimmer visits"],
      [total("assigned_groups"), "Assigned groups"], [flagged, "Need review"]];
    if (report.shared) {
      for (const status of ["blocked", "unsupported", "unprocessed"]) {
        stats.push([slots.filter(slot => slot.status === status).length, status[0].toUpperCase() + status.slice(1)]);
      }
      stats.push([total("held"), "Held bookings"], [total("shortage"), "Staffing shortage"], [total("other_unassigned"), "Other unassigned"]);
    }
    byId("weekStats").replaceChildren(...stats.map(([count, label]) => {
      const box = node("div", label);
      box.prepend(node("strong", count));
      return box;
    }));
    byId("weekDownload").hidden = report.shared;
    byId("weekAssignments").hidden = report.shared || !slots.some(slot => slot.exported);
    progress.hidden = phase === "preview" || report.shared;
    progress.max = slots.length;
    progress.value = slots.length - ready;
    const messages = {
      preview: ready ? ready + " slots ready. Check warnings before generating." : "No slots ready. Check the details below.",
      running: (slots.length - ready) + " of " + slots.length + " slots processed. You can pause after this slot.",
      stopping: "Finishing the current slot…",
      paused: ready + " slots remaining. Completed slots are preserved.",
      finished: flagged ? "Week finished. Review flagged slots below." : "Week finished. Download each slot’s assignments below.",
    };
    byId("weekStatus").textContent = report.error || messages[phase];
    if (report.shared && !report.error && running) {
      byId("weekStatus").textContent = phase === "stopping" ? "Finishing the current slot…" : ready + " selected slots remaining.";
    }
    if (report.shared && !report.error && phase === "finished") {
      byId("weekStatus").textContent = "Review generated results below. Unprocessed slots are excluded from the assignments CSV.";
    }
    edit.hidden = running;
    edit.textContent = report.source_job ? "Return to slot import" : "Change inputs";
    run.hidden = !ready || phase === "finished";
    run.textContent = running ? "Pause after slot" : phase === "paused" ? "Resume week" : "Generate week";
    run.disabled = phase === "stopping";
    renderSelection(fresh, running);
    renderRows();
    window.renderReports(report);
    window.BookingReview.render(report, render);
    if (running) timer = setTimeout(() => request(""), 1200);
  }

  async function request(path, options) {
    if (busy) return;
    busy = true;
    panel.inert = true;
    clearTimeout(timer);
    error.hidden = true;
    try {
      const response = await fetch("/api/weekly" + path, { cache: "no-store", ...options });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Unable to process this week.");
      render(data);
      if (path === "/preview") byId("weekTitle").focus();
    } catch (err) {
      error.textContent = err.message;
      error.hidden = false;
      if (["running", "stopping"].includes(report?.phase)) timer = setTimeout(() => request(""), 3000);
    } finally {
      busy = false;
      panel.inert = false;
    }
  }
  form.onsubmit = async event => {
    event.preventDefault();
    const data = new FormData(form);
    if (byId("weekStoredHistory").checked) {
      const history = window.AquaHistory?.canGenerate() && window.AquaHistory.request();
      if (history?.history_source !== "database" || !history.selected_session_ids.length || data.get("history")?.name) {
        error.textContent = "Select database sessions in History settings and clear the history CSV.";
        error.hidden = false;
        return;
      }
      data.set("history_source", "database");
      data.set("selected_session_ids", JSON.stringify(history.selected_session_ids));
    }
    form.querySelector("fieldset").disabled = true;
    byId("weekPreview").disabled = true;
    byId("weekPreview").textContent = "Checking files…";
    await request("/preview", { method: "POST", body: data });
    form.querySelector("fieldset").disabled = false;
    byId("weekPreview").disabled = false;
    byId("weekPreview").textContent = "Preview slots";
  };
  run.onclick = () => report.shared && report.phase !== "running"
    ? post("/run", { revision: report.revision, confirmed: confirm.checked })
    : request("/" + report.id + (report.phase === "running" ? "/pause" : "/run"), { method: "POST" });
  byId("weekBack").onclick = () => {
    error.hidden = true;
    render(report);
    byId("weekTitle").focus();
  };
  edit.onclick = async () => {
    if (report?.source_job) {
      report = null;
      await request("");
      if (report) return;
      review.hidden = true;
      form.hidden = false;
      byId("weekBack").hidden = true;
      return;
    }
    byId("weekBack").hidden = false;
    error.hidden = true;
    review.hidden = true;
    form.hidden = false;
    fields.mode.focus();
  };
  window.openRunReview = async job => {
    showWorkspaceView("weekly");
    await request("/from-run/" + job, {method:"POST"});
    if (report?.source_job === job) window.BookingReview.focus(0);
  };
  request("");
})();
