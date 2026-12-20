window.renderReports = (() => {
  "use strict";
  const panel = document.getElementById("reviewReports");
  const get = id => document.getElementById("report" + id);
  const scope = get("Scope"), choices = get("Choices"), layout = get("Layout");
  const kind = get("Kind"), audience = get("Audience"), person = get("Instructor");
  const finalOnly = get("Final"), count = get("Count");
  let report, selection;
  const confirmed = scope.querySelector('[value="selection"]');
  window.useReportSelection = (token, slots) => {
    selection = { token, bookings: new Map(slots.map(s => [s.index, new Set(s.affected)])) };
    confirmed.disabled = false;
    scope.value = "selection";
    showChoices();
    update();
    kind.focus();
  };

  // A weekday can recur in different registration periods.
  const dayKey = slot => JSON.stringify([slot.date, slot.weekday, slot.term, slot.through]);
  function showChoices() {
    choices.hidden = !["days", "slots"].includes(scope.value);
    choices.replaceChildren();
    if (choices.hidden) return;
    const days = scope.value === "days";
    const seen = new Set();
    for (const slot of report.slots) {
      const value = days ? dayKey(slot) : String(slot.index);
      if (seen.has(value)) continue;
      seen.add(value);
      const label = document.createElement("label");
      const check = document.createElement("input");
      check.type = "checkbox";
      check.value = value;
      const period = slot.through ? slot.date + " to " + slot.through : slot.date;
      label.append(check, [slot.weekday, days ? "" : slot.start, period, slot.term].filter(Boolean).join(" · "));
      choices.append(label);
    }
  }

  function update() {
    const assignment = kind.value === "assignment";
    const individual = assignment && audience.value === "individual";
    layout.parentElement.hidden = audience.parentElement.hidden = !assignment;
    person.parentElement.hidden = !individual;
    const selected = new Set([...choices.querySelectorAll(":checked")].map(c => c.value));
    const limited = scope.value === "selection";
    const slots = report.slots.filter(s =>
      (!finalOnly.checked || (s.finalized && !s.stale)) &&
      (limited ? selection?.bookings.has(s.index) :
        scope.value === "all" || selected.has(scope.value === "days" ? dayKey(s) : String(s.index))));
    const iid = report.pool[person.value];
    const bookings = slots.reduce((sum, s) => {
      if (individual || limited) return sum + Object.entries(s.results || {}).filter(([cid, b]) => {
        if (limited && !selection.bookings.get(s.index).has(cid)) return false;
        const assigned = !s.invalid[cid] && b.instructor;
        if (individual) return assigned === iid;
        return kind.value !== "unassigned" || !assigned;
      }).length;
      return sum + s.bookings - (kind.value === "unassigned" ? s.assigned_groups : 0);
    }, 0);
    const quantity = (n, label) => n + " " + label + (n === 1 ? "" : "s");
    count.textContent = quantity(slots.length, "slot") + " selected · " + quantity(bookings, "booking") + " · " +
      (individual ? "Individual schedule" : "Management only");
    if (limited && !selection) count.textContent = "The review changed. Confirm the booking selection again.";
    const query = new URLSearchParams({
      version: report.version, layout: assignment ? layout.value : "time",
      audience: individual ? "individual" : "management", finalized: finalOnly.checked,
      slots: limited || scope.value === "all" ? "all" : slots.map(s => s.index).join(","),
    });
    if (limited && selection) query.set("selection", selection.token);
    if (individual) query.set("instructor", person.value);
    for (const link of panel.querySelectorAll("a")) {
      link.hidden = !slots.length || (individual && !bookings);
      if (link.hidden) {
        link.removeAttribute("href");
        continue;
      }
      link.href = "/api/weekly/" + report.id + "/reports/" + kind.value + "." + link.dataset.format + "?" + query;
    }
  }
  panel.onchange = event => {
    if (event.target === scope) showChoices();
    update();
  };
  return data => {
    panel.hidden = !data.shared || !data.version || ["running", "stopping"].includes(data.phase);
    if (panel.hidden) return;
    if (report?.version !== data.version) {
      selection = null;
      confirmed.disabled = true;
    }
    if (report?.id !== data.id) {
      scope.value = "all";
      layout.value = "time";
      audience.value = "management";
      kind.value = "assignment";
      finalOnly.checked = false;
      person.replaceChildren(...data.pool.map((id, index) => new Option(data.staff[id], index)));
      report = data;
      showChoices();
    }
    report = data;
    update();
  };
})();
