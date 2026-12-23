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
  function historyChanged() {
    const source = fields.history_source.value;
    byId("weekHistoryFile").hidden = source !== "csv";
    fields.history.disabled = source !== "csv";
    fields.history.required = source === "csv";
    const terms = window.AquaHistory?.terms();
    byId("weekHistoryNote").textContent = {
      database: terms ? terms.length + " chosen terms from saved history." : "Every saved term is used.",
      csv: "Only this file is used, even for swimmers it leaves out. It is not saved, and the next run returns to saved history.",
      none: "Continuity matching is unavailable. Valid Keep choices still apply.",
    }[source];
  }
  fields.history_source.onchange = historyChanged;
  document.addEventListener("aqua:history", historyChanged);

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

  // Local confirmations. The source file and Jackrabbit stay unchanged.
  const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

  function adjust(changes) {
    const lost = report.slots.some(slot => slot.results);
    if (lost && !window.confirm("Results are kept for slots whose inputs stay the same. Affected results are removed and need generating again. Continue?")) return;
    post("/adjust", { version: report.version, ...changes });
  }

  function action(text, label, run) {
    const button = node("button", text);
    button.type = "button";
    button.className = "button button-secondary";
    button.setAttribute("aria-label", label);
    button.onclick = run;
    return button;
  }

  function choicesFor(title, values, chosen, format = value => value) {
    const group = document.createElement("fieldset");
    group.append(node("legend", title));
    for (const value of values) {
      const label = node("label", format(value));
      const box = document.createElement("input");
      box.type = "checkbox";
      box.value = value;
      box.checked = chosen.includes(value);
      label.prepend(box);
      group.append(label);
    }
    group.read = () => [...group.querySelectorAll("input:checked")].map(box => box.value);
    return group;
  }

  function timeEditor(id, entry) {
    const box = document.createElement("details");
    box.open = Boolean(entry.problem);
    box.append(node("summary", (entry.problem ? "Confirm time" : "Review or correct time") + " · booking " + id));
    const { source, applied } = entry;
    box.append(node("p", "Source · " + [source.days, source.start + "–" + source.end].filter(Boolean).join(" ")));
    if (entry.problem || entry.reason) box.append(node("p", entry.problem || entry.reason));
    const days = choicesFor("Weekdays", WEEKDAYS, applied.days);
    const field = node("label", "Start (30-minute lesson)");
    const start = document.createElement("input");
    start.type = "time";
    start.value = applied.start;
    field.append(start);
    box.append(days, field, action("Use this time", "Use this time for booking " + id, () => {
      if (!start.value || !days.read().length) {
        error.textContent = "Choose at least one weekday and a start time.";
        error.hidden = false;
        return;
      }
      adjust({ times: { [id]: { days: days.read(), start: start.value } } });
    }));
    if (entry.reason || entry.confirmed_uniform) box.append(action("Return to source time", "Return booking " + id + " to its source time",
      () => adjust({ times: { [id]: null } })));
    return box;
  }

  function sourceControls(slot) {
    const items = [];
    if (slot.category) {
      items.push(node("p", "Unknown category “" + slot.category + "”. Confirm only if it names Ready Set Swim. This saves the category for future imports."),
        action("Confirm as RSS", "Confirm " + slot.category + " as RSS", () => adjust({ categories: [slot.category] })));
    }
    for (const [id, entry] of Object.entries(slot.schedules || {})) {
      if (slot.category || (!entry.problem && !entry.reason && !entry.confirmed_uniform)) continue;
      if (entry.reason) {
        const range = value => [].concat(value.days).join(", ") + " " + value.start + "–" + value.end;
        const notice = node("p", "Time adjusted · booking " + id + " · " + range(entry.source) + " → " + range(entry.applied) +
          ". " + entry.reason + " Jackrabbit is unchanged.");
        notice.className = "review-notice";
        items.push(notice);
      }
      items.push(timeEditor(id, entry));
    }
    for (const [id, held] of Object.entries(slot.held_rosters || {})) {
      items.push(node("p", "Booking " + id + (slot.names?.[id] ? " · " + slot.names[id] : "") + " held · " + held.reason +
        (held.ids.length ? " · linked " + held.ids.join(", ") : "") + ". Other bookings can continue."));
      const options = [...new Set([...held.ids, ...(slot.suggestions?.[id] || [])])];
      if (!slot.suggestions?.[id] || held.ids.length > 2) continue;
      const members = choicesFor("Swimmers whose Current Classes lists this booking", options, held.ids);
      items.push(members, action("Confirm existing placement", "Confirm placement for booking " + id,
        () => adjust({ placements: { [id]: members.read() } })));
    }
    for (const id of slot.placed || []) {
      items.push(node("p", "Booking " + id + " · placement confirmed by staff"),
        action("Undo placement", "Undo placement for booking " + id, () => adjust({ placements: { [id]: [] } })));
    }
    return items;
  }

  const PROFILE_WORDS = {
    first_name: "First name", last_name: "Last name", primary_color_id: "Primary colour",
    secondary_color_id: "Secondary colour", primary_style_id: "Primary style", secondary_style_id: "Secondary style",
    can_teach_babies: "Teaches babies", can_teach_adults: "Teaches adults", can_teach_adapted: "Teaches adapted",
  };

  // Saved profiles change only through the save button. Choices apply to this import.
  function staffReview() {
    const review = report.staff_review || [];
    if (!review.length) return [];
    const box = document.createElement("section");
    box.append(node("h3", "Instructor profiles to review"));
    const conflicts = review.flatMap(item => item.conflicts.map(entry => ({ ...entry, id: item.instructor_id, name: item.name })));
    const open = conflicts.filter(entry => !entry.choice);
    const value = (entry, index) => entry.field.startsWith("can_teach")
      ? (entry[index ? "incoming" : "stored"] === "1" ? "Yes" : "No") : entry.labels[index];
    const choose = (entries, choice) => {
      const profiles = {};
      for (const entry of entries) (profiles[entry.id] ??= {})[entry.field] = choice;
      adjust({ profiles });
    };
    if (conflicts.length) {
      box.append(node("p", "The pool file and saved profiles disagree. Until you choose, a disputed teaching permission counts as No and other fields keep the saved value."));
      const table = document.createElement("table");
      const head = document.createElement("tr");
      head.append(...["Instructor", "Field", "Saved", "File", "Used now", "Choose"].map(text => {
        const cell = node("th", text);
        cell.scope = "col";
        return cell;
      }));
      table.append(head);
      for (const entry of conflicts) {
        const row = document.createElement("tr");
        const label = (entry.name || "Instructor") + " " + entry.id;
        const what = PROFILE_WORDS[entry.field];
        const used = entry.field.startsWith("can_teach") ? (entry.applied === "1" ? "Yes" : "No")
          : value(entry, entry.applied === entry.incoming ? 1 : 0);
        const buttons = document.createElement("td");
        if (entry.choice !== "stored") buttons.append(action("Keep saved", "Keep saved " + what + " for " + label, () => choose([entry], "stored")));
        if (entry.choice !== "incoming") buttons.append(action("Use file", "Use file " + what + " for " + label, () => choose([entry], "incoming")));
        row.append(node("td", label), node("td", what), node("td", value(entry, 0)), node("td", value(entry, 1)),
          node("td", used + (entry.choice ? "" : " (undecided)")), buttons);
        table.append(row);
      }
      const scroll = document.createElement("div");
      scroll.className = "week-table";
      scroll.append(table);
      box.append(scroll);
      if (open.length > 1) box.append(
        action("Keep all " + open.length + " saved values", "Keep every undecided saved value", () => choose(open, "stored")),
        action("Use all " + open.length + " file values", "Use every undecided file value", () => choose(open, "incoming")));
    }
    const filled = review.filter(item => Object.keys(item.filled).length);
    const chosen = conflicts.filter(entry => entry.choice === "incoming");
    for (const item of filled) box.append(node("p", (item.name || "Instructor") + " " + item.instructor_id + " · filled from the file · " +
      Object.keys(item.filled).map(field => PROFILE_WORDS[field]).join(", ")));
    if (filled.length || chosen.length) box.append(action("Save these file values to instructor profiles",
      "Save filled and chosen file values to instructor profiles", () => {
        const count = filled.reduce((sum, item) => sum + Object.keys(item.filled).length, chosen.length);
        if (window.confirm("Save " + count + " file values to the saved profiles? You can undo this in Manage Instructors.")) adjust({ save_profiles: true });
      }));
    const missing = review.filter(item => item.missing.length);
    if (missing.length) {
      const details = document.createElement("details");
      details.append(node("summary", missing.length + " incomplete profiles. They stay available where every needed permission is confirmed"));
      for (const item of missing) details.append(node("p", (item.name || "Instructor") + " " + item.instructor_id + " · unknown · " +
        item.missing.map(field => PROFILE_WORDS[field]).join(", ")));
      box.append(details);
    }
    return [box];
  }

  // What this run can use from the past. Changes stay local until staff save them after finalizing.
  let historyFile = null;
  let historyOpen = false;
  function historySection() {
    const summary = report.history_summary;
    if (!summary) return [];
    const box = document.createElement("section");
    const source = { database: "Saved history", csv: "History CSV for this run only", none: "No history" }[summary.source];
    box.append(node("h3", "Teaching history"), node("p", [source, summary.terms.length ? "terms " + summary.terms.join(", ") : "",
      summary.slots + " slots", summary.covered + " of " + summary.swimmers + " swimmers with counted lessons"].filter(Boolean).join(" · ")));
    if (summary.message) box.append(node("p", summary.message));
    if (summary.links) box.append(node("p", summary.links + " archive links have no lesson count. They give no continuity until staff enter one."));
    if (summary.source === "csv" && historyFile) {
      const target = document.createElement("div");
      const status = node("p", "");
      status.setAttribute("role", "status");
      box.append(action("Update database from this CSV", "Preview saving this history CSV to the database",
        () => window.HistoryTools.reviewUpdate(target, status, historyFile)), status, target);
    }
    const details = document.createElement("details");
    details.append(node("summary", "Review, correct or exclude relationships" + (report.history_edits?.length ? " (" + report.history_edits.length + " changed)" : "")));
    details.ontoggle = async () => {
      historyOpen = details.open;
      if (!details.open || details.childElementCount > 1) return;
      try {
        const data = await window.HistoryTools.send("/api/weekly/" + report.id + "/history");
        details.append(window.HistoryTools.relationships(data.rows, change => adjust({ history: [change] })));
      } catch (err) {
        details.append(node("p", err.message));
      }
    };
    details.open = historyOpen;
    box.append(details);
    return [box];
  }

  // One place for what the import recovered, left out, assumed or still needs.
  let decisionsFor = "";
  async function renderDecisions() {
    const details = byId("importDecisions");
    details.hidden = !report.shared || ["running", "stopping"].includes(report.phase);
    const key = report.id + report.version + (report.revision || "");
    if (details.hidden || !details.open || decisionsFor === key) return;
    decisionsFor = key;
    const target = byId("importDecisionRows");
    try {
      const { groups } = await window.HistoryTools.send("/api/weekly/" + report.id + "/import-summary");
      if (decisionsFor !== key) return;
      target.replaceChildren(...groups.map(group => {
        const section = document.createElement("section");
        section.append(node("h3", group.title));
        const list = document.createElement("ul");
        for (const item of group.items) {
          const line = node("li", item.count + " · " + item.title);
          const facts = [item.source && "Source: " + item.source + ".", item.assumption, item.action].filter(Boolean).join(" ");
          if (facts) line.append(node("p", facts));
          if (item.bookings.length) {
            const links = document.createElement("details");
            links.append(node("summary", item.bookings.length + (item.bookings.length === 1 ? " booking" : " bookings")));
            for (const [index, id] of item.bookings) links.append(action("Slot " + (index + 1) + " · " + id,
              "Go to booking " + id + " in slot " + (index + 1), () => goTo(index)));
            line.append(links);
          }
          list.append(line);
        }
        section.append(list);
        return section;
      }), ...(groups.length ? [] : [node("p", "Nothing to report for this import.")]));
    } catch (err) {
      target.replaceChildren(node("p", err.message));
    }
  }
  byId("importDecisions").ontoggle = renderDecisions;

  function goTo(index) {
    if (report.slots[index].results && report.phase === "finished") return window.BookingReview.focus(index);
    const card = byId("slotControls").querySelector('[data-slot="' + index + '"]') || byId("weekRows").children[index];
    if (!card) return;
    for (const part of card.querySelectorAll("details")) part.open = true;
    card.scrollIntoView({ block: "start" });
    card.querySelector("input, select, button, summary")?.focus();
  }

  // Offer corrections once slots are finalized. Finalizing alone saves nothing.
  let correctionsFor = "";
  async function renderCorrections() {
    const section = byId("historySave");
    const finalized = report.shared && report.phase === "finished" && report.slots.some(slot => slot.finalized);
    if (!finalized) {
      section.hidden = true;
      correctionsFor = "";
      return;
    }
    const key = report.id + report.version;
    if (correctionsFor === key) return;
    correctionsFor = key;
    const { id, version } = report;
    const status = byId("historySaveStatus");
    const decisions = {};
    const selected = new Set();
    const draw = rows => {
      if (correctionsFor !== key) return;
      section.hidden = !rows.length;
      const view = rows.map(row => decisions[row.id] ? { ...row, status: decisions[row.id] === "stored" ? "kept" : "use_incoming" } : row);
      byId("historySaveRows").replaceChildren(window.HistoryTools.outcomes(view, (ids, choice) => {
        for (const conflict of ids) decisions[conflict] = choice;
        draw(rows);
      }, { selected, incoming: "Correction" }), action("Save selected corrections", "Save the selected corrections to saved history", async () => {
        if (!selected.size) { status.textContent = "Select at least one correction."; return; }
        try {
          const operator = getOperatorName();
          const data = await window.HistoryTools.send("/api/weekly/" + id + "/history-corrections", {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ version, selected: [...selected].map(value => JSON.parse(value)), decisions, ...(operator ? { operator } : {}) }),
          });
          selected.clear();
          const waiting = data.outcomes.filter(row => row.status === "conflict").length;
          status.textContent = "Selected corrections saved." + (waiting ? " " + waiting + " still differ from saved history, which was kept." : "");
          draw(data.outcomes);
        } catch (err) {
          status.textContent = err.message;
        }
      }));
    };
    status.textContent = "";
    try {
      draw((await window.HistoryTools.send("/api/weekly/" + id + "/history-corrections")).outcomes);
    } catch (err) {
      section.hidden = false;
      status.textContent = err.message;
    }
  }

  function renderSelection(fresh, running) {
    panel.hidden = !report.shared || running || report.readonly;
    if (panel.hidden) return;
    if (fresh || report.phase === "finished") draft = {};
    const choices = [["keep", "Keep"], ["reassign", "Reassign"]];
    const controls = byId("slotControls");
    controls.replaceChildren(...historySection(), ...staffReview());
    const recurring = report.slots.filter(slot => !slot.category && !slot.finalized)
      .flatMap(slot => Object.entries(slot.schedules || {})).filter(([, entry]) => entry.confirm_uniform);
    if (recurring.length) {
      const details = document.createElement("details");
      details.append(node("summary", "Confirm recurring starts (" + recurring.length + ")"),
        node("p", "Check each booking whose listed start applies on every listed weekday. Duration is checked separately."));
      const labels = new Map(recurring.map(([id, { applied }]) =>
        [id, "Booking " + id + " · " + applied.days.join(", ") + " · " + applied.start]));
      const selected = choicesFor("Shared start across weekdays", [...labels.keys()], [], id => labels.get(id));
      const submit = action("Confirm selected starts", "Confirm selected recurring starts",
        () => adjust({ uniform: selected.read() }));
      submit.disabled = true;
      selected.onchange = () => { submit.disabled = !selected.read().length; };
      details.append(selected, submit);
      controls.append(details);
    }
    for (const slot of report.slots) {
      const source = slot.finalized ? [] : sourceControls(slot);
      if (!slot.levels || slot.results) {
        if (!source.length) continue;
        const card = document.createElement("section");
        card.dataset.slot = slot.index;
        card.append(node("h3", "Slot " + (slot.index + 1) + " · " + slot.weekday + " " + slot.start + " · " + slot.term), ...source);
        controls.append(card);
        continue;
      }
      const index = slot.index;
      const settings = draft[index] ??= {
        selected: slot.status === "ready" || (report.phase === "preview" && slot.status === "unprocessed" && !slot.overlaps.length),
        options: slot.options || { default: report.choice, bookings: {}, levels: {} },
      };
      const options = settings.options;
      const card = document.createElement("section");
      card.dataset.slot = index;
      const check = document.createElement("input");
      check.type = "checkbox";
      check.checked = settings.selected;
      check.onchange = () => { settings.selected = check.checked; invalidate(); };
      const label = node("label", "Slot " + (index + 1) + " · " + slot.weekday + " " + slot.start + "–" +
        slot.end + " · " + slot.term + " · " + slot.date + " through " + slot.through + " · " + slot.bookings + " bookings");
      label.prepend(check);
      card.append(label);
      card.append(...source);
      if (slot.overlaps.length) card.append(node("p", "Overlaps slot " + slot.overlaps.map(i => i+1).join(", ")));
      const details = document.createElement("details");
      details.append(node("summary", "Review levels and assignments (" + slot.existing.length + " existing)"));
      for (const [booking, members] of Object.entries(slot.membership)) {
        if (!members.length) continue;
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
          const evidence = slot.rss?.[sid];
          const levels = [["", evidence?.level ? "Use RSS " + evidence.level + " from evidence" : "Hold for confirmation"], ["completed", "Completed only"],
            ["non-RSS", "Non-RSS"], ["failed", "Incomplete capture"],
            ...Array.from({length: 12}, (_, n) => [String(n+1), "Confirmed RSS " + (n+1)])];
          details.append(picker("Swimmer " + sid + (evidence?.source === "unverified" || !evidence
            ? " · exported level " + (level || "unknown") : " · current RSS"), levels,
            current || "", value => {
              options.levels[sid] = value ? [{status: Number(value) ? "current" : value, level: Number(value) || 0}] : [];
            }));
          const possible = evidence?.options.split(",").filter(Boolean) || [];
          if (evidence?.text) details.append(node("p", evidence.text +
            (!evidence.level && possible.length ? ". Possible levels: RSS " + possible.join(", ") : "")));
          else if (slot.level_issues?.[sid]) details.append(node("p", slot.level_issues[sid]));
        }
      }
      if (slot.existing.length) details.append(picker("Slot default", choices, options.default, v => { options.default = v; }));
      for (const {class_id: id, instructors} of slot.existing) {
        const title = "Booking " + id + " · " + instructors.map(([iid, name]) => name + " " + iid).join(", ");
        details.append(picker(title, [["", "Use slot default"], ...choices], options.bookings[id] || "", value => {
          if (value) options.bookings[id] = value;
          else delete options.bookings[id];
        }));
        const linked = slot.linked_instructors?.[id];
        if (linked) {
          details.append(node("p", "Sources disagree · an active enrollment link names " + linked.join(", ") + ". The Classes assignment is used."));
          details.open = true;
        }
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
        report.saved ? "Saved profiles" : "Profile CSV", { database: "Saved history", csv: "History CSV", none: "No history · continuity unavailable" }[report.history_source],
      ].join(" · ");
      const notes = byId("weekWarnings");
      const summary = (report.import_summary || []).map(item => item.count + " " + item.text);
      notes.hidden = !warnings.length && !summary.length;
      notes.open = warnings.some(message => message.startsWith("Exporter retry"));
      notes.querySelector("summary").textContent = summary.length
        ? "Import summary and warnings (" + (summary.length + warnings.length) + ")" : "Import warnings (" + warnings.length + ")";
      notes.querySelector("ul").replaceChildren(...[...summary, ...warnings].map(message => node("li", message)));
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
    if (fresh) window.Assessments.refresh();
    window.BookingReview.render(report, render);
    renderCorrections();
    renderDecisions();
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
    const terms = fields.history_source.value === "database" ? window.AquaHistory?.terms() : null;
    if (terms) {
      if (!terms.length) {
        error.textContent = "Choose at least one term in History settings, or use no history.";
        error.hidden = false;
        return;
      }
      data.set("selected_session_ids", JSON.stringify(terms));
    }
    historyFile = fields.history_source.value === "csv" ? fields.history.files[0] : null;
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
    if (report?.slots.some(slot => slot.exported)) {
      // A CSV or no history covers one run only.
      fields.history_source.value = "database";
      fields.history.value = "";
    }
    historyChanged();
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
  window.Assessments.onSaved = () => {
    // Stage the same files again so this import uses the saved assessments.
    if (report?.shared && !report.source_job && !report.readonly && ["preview", "paused", "finished"].includes(report.phase)) adjust({});
  };
  historyChanged();
  request("");
})();
