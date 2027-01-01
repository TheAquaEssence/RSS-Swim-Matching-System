// A proposal is server-owned. The only data sent back on confirmation is its token.
window.BookingReview = (() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const root = $("bookingReview"),
    dialog = $("reviewDialog"),
    slotField = $("reviewSlot");
  const filter = $("bookingFilter"),
    scope = $("reviewScope");
  const selected = new Set(),
    whole = new Set();
  let report,
    refresh,
    all,
    page = 0,
    pending,
    notes = null,
    names = {},
    busy = false;
  const perPage = 20;
  const el = (tag, text = "") => {
    const n = document.createElement(tag);
    n.textContent = text;
    return n;
  };
  function button(text, run, primary = false) {
    const b = el("button", text);
    b.type = "button";
    b.className = "button " + (primary ? "button-primary" : "button-secondary");
    b.onclick = run;
    return b;
  }
  function check(label, set, key) {
    const field = el("label", label),
      box = el("input");
    box.type = "checkbox";
    box.checked = set.has(key);
    box.onchange = () => {
      if (box.checked) set.add(key);
      else set.delete(key);
      counts();
    };
    field.prepend(box);
    return field;
  }
  const title = (s) => s.weekday + " " + s.start + ", " + s.term + (s.date ? ", " + s.date : "");
  const person = (sid) => names[sid] || "Swimmer " + sid;
  // Server messages identify swimmers by ID. Show the name wherever the ID stands for the swimmer.
  const named = (text, ids) =>
    ids.reduce(
      (out, sid) =>
        names[sid]
          ? out.split("Swimmer " + sid + " ").join(names[sid] + " ").replace(new RegExp("^" + sid + " · "), () => names[sid] + " · ")
          : out,
      String(text),
    );
  const score = (n) => (n == null ? "Not assessed" : n.toFixed(1) + "%");
  const key = (r) => JSON.stringify([r.slot.index, r.cid]);
  const ORIGINS = {
    compatibility: "Matched on fit",
    continuity: "Past instructor",
    "pre-assigned": "Kept from Jackrabbit",
    unassigned: "No instructor",
  };
  const concerns = (b) => b.issues.filter((i) => !i.acknowledged && i.level !== "info");
  const describe = (b) =>
    b.instructor ? b.name + " (" + (b.score == null ? b.fit : score(b.score) + ", " + b.fit) + ")" : "Unassigned";
  const members = (slot, cid) => slot.held_rosters?.[cid]?.ids || slot.membership[cid];
  const people = (slot, cid) => members(slot, cid).map(person).join(" and ") || "Swimmers not confirmed";
  const details = (slot, cid) =>
    members(slot, cid).join(" + ") || "membership unresolved";
  function matches(r, kind) {
    const { slot, cid, b } = r;
    if (kind === "all") return true;
    if (kind === "open") return !b.instructor || Boolean(slot.invalid[cid]);
    if (kind === "shortage") return slot.score_summary.shortage?.affected.includes(cid);
    if (kind === "recalculated")
      return Object.values(slot.review_changes || {}).some((rows) => rows.some(([id]) => id === cid));
    if (kind === "changed") return slot.stale || slot.membership[cid].some((id) => slot.corrections?.[id]);
    if (kind === "exceptions") return slot.stale || concerns(b).length;
    if (kind === "block" && slot.invalid[cid]) return true;
    return concerns(b).some((i) => i.level === kind);
  }
  function filtered() {
    return all.filter(
      (r) => (slotField.value === "" || r.slot.index === Number(slotField.value)) && matches(r, filter.value),
    );
  }
  const visible = () => filtered().slice(page * perPage, (page + 1) * perPage);
  function targets() {
    const current = report.slots[slotField.value];
    switch (scope.value) {
      case "selected":
        return all.filter((r) => selected.has(key(r)));
      case "visible":
        return visible();
      case "filtered":
        return filtered();
      case "slot":
        return all.filter((r) => r.slot === current);
      case "slots":
        return all.filter((r) => whole.has(r.slot.index));
      case "day":
        return all.filter((r) => current && r.slot.date === current.date && r.slot.term === current.term);
      case "stale":
        return all.filter((r) => r.slot.stale);
      default:
        return all;
    }
  }
  function counts() {
    const quantity = (n) => n + (n === 1 ? " booking" : " bookings");
    $("reviewCount").textContent =
      "Showing " + visible().length + " of " + quantity(filtered().length) +
      ". Actions apply to " + quantity(targets().length) + ".";
  }
  function show(kind, index = "") {
    slotField.value = String(index);
    filter.value = kind;
    page = 0;
    list();
    $("bookingHeading").focus();
  }
  function group(rows) {
    const result = {};
    for (const r of rows) (result[r.slot.index] ??= []).push(r.cid);
    return result;
  }
  function notify(message) {
    const notice = $("reviewNotice");
    notice.textContent = message;
    notice.scrollIntoView({ block: "nearest" });
  }
  async function request(path, body, done) {
    if (busy) return;
    busy = true;
    root.setAttribute("aria-busy", "true");
    notify("Checking the selected bookings…");
    const batch = report.id;
    try {
      const response = await fetch("/api/weekly/" + report.id + "/" + path, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || data.detail || "Review failed. Refresh the results.");
      if (report.id === batch) done(data);
    } catch (error) {
      if (report.id === batch) notify(error.message);
    } finally {
      busy = false;
      root.removeAttribute("aria-busy");
    }
  }
  function propose(action, rows = targets(), options = {}) {
    if (!rows.length && action !== "undo") return notify("Tick the bookings to change, or choose another option under Apply to.");
    request("review", { action, scope: group(rows), version: report.version, ...options }, preview);
  }
  function finish(apply, chooseReport = false) {
    dialog.close();
    const { token, action, slots } = pending;
    pending = null;
    request("confirm", { token, apply }, (data) => {
      refresh(data);
      if (apply && action === "export") {
        if (chooseReport) {
          notify("Selection confirmed. Choose a report and format.");
          window.useReportSelection(token, slots);
          return;
        }
        window.useReportSelection(token, slots);
        const link = el("a");
        link.href = "/api/weekly/" + report.id + "/scope-" + token + ".csv";
        link.download = "";
        link.click();
        notify("Requested the selected CSV.");
        return;
      }
      notify(apply ? "Changes applied. Review remaining concerns below." : "Preview cancelled. Results unchanged.");
    });
  }
  dialog.oncancel = (event) => {
    event.preventDefault();
    finish(false);
  };
  function summary(slot) {
    const s = slot.score_summary;
    if (slot.stale) return "Outdated · regenerate to update scores";
    const continuity = Object.values(slot.results).filter(
      (b) => b.origin === "continuity" || Object.values(b.history || {}).some((h) => h.instructor_id === b.instructor),
    ).length;
    return (
      s.assigned_swimmers +
      " assigned · " +
      s.assessed_swimmers +
      " of " +
      s.assigned_swimmers +
      " assessed · " +
      score(s.average_compatibility) +
      " measured compatibility · " +
      continuity +
      " continuity"
    );
  }
  function preview(plan) {
    pending = plan;
    $("proposalHeading").textContent =
      "Preview: " + plan.action + " (" + plan.eligible + " of " + plan.selected + " bookings eligible)";
    const content = $("reviewProposal");
    content.replaceChildren();
    const excluded = (reason) =>
      plan.excluded.filter((x) => x.reason === reason).reduce((n, x) => n + x.bookings.length, 0);
    if (plan.action === "export") content.append(el("strong", "Download selection saves a management assignment CSV with IDs. Choose report to change audience or format."));
    if (plan.action === "accept")
      content.append(
        el(
          "strong",
          plan.eligible +
            " will lock · " +
            excluded("Review first") +
            " still require review · " +
            excluded("Unassigned") +
            " unassigned",
        ),
      );
    if (plan.action === "finalize") content.append(el("strong", plan.slots.length + " whole slots eligible"));
    for (const f of plan.fields)
      content.append(
        el(
          "p",
          "Slot " +
            (f.slot + 1) +
            " · " +
            f.booking +
            " · " +
            (f.field === "blocked_instructors" ? "Blocked instructors, saved for later imports" : f.field) +
            " · " +
            (f.before || (f.field === "blocked_instructors" ? "None" : "Missing")) +
            " → " +
            (f.after || (f.field === "blocked_instructors" ? "None" : "Clear")) +
            (f.conflict ? " · Conflicting value" : ""),
        ),
      );
    for (const item of plan.excluded)
      content.append(
        el("p", "Excluded · Slot " + (item.slot + 1) + " · " + item.bookings.join(", ") + " · " + item.reason),
      );
    for (const { index, proposed, alternative, affected } of plan.slots) {
      const before = report.slots[index],
        after = alternative || proposed;
      content.append(el("h3", title(before)));
      if (!before.results) {
        content.append(el("p", "Unprocessed · Applies when selected for generation. No result to replace."));
        for (const cid of affected) if (proposed.invalid?.[cid]) content.append(el("p", proposed.invalid[cid]));
        continue;
      }
      content.append(el("p", "Current · " + summary(before)));
      if (alternative) {
        const gain = after.score_summary.assigned_swimmers - before.score_summary.assigned_swimmers;
        content.append(
          el(
            "strong",
            "Unlocking could cover " +
              gain +
              " more swimmers. Apply releases locks only. Regenerate to change assignments.",
          ),
        );
      }
      if (proposed.stale) content.append(el("strong", "Outdated until regenerated"));
      else content.append(el("p", "Proposed · " + summary(after)));
      for (const [cid, b] of Object.entries(after.results)) {
        const prior = before.results[cid];
        if (!affected.includes(cid) && JSON.stringify(prior) === JSON.stringify(b) && !proposed.invalid[cid]) continue;
        const line = el("section");
        line.append(
          el("strong", people(after, cid) + " · Booking " + cid),
          el("p", describe(prior) + " → " + describe(b) + " · " + (b.lock || "Unlocked")),
        );
        if (prior.instructor && !b.instructor) line.append(el("strong", "Newly unassigned"));
        if (proposed.invalid[cid]) line.append(el("strong", "Invalid · " + proposed.invalid[cid]));
        if (["manual", "regenerate", "unlock", "undo"].includes(plan.action)) line.append(el("p", named(b.reason, members(after, cid))));
        for (const issue of b.issues) {
          const old = prior.issues.find((i) => i.code === issue.code);
          const fresh = !old || JSON.stringify(old.facts) !== JSON.stringify(issue.facts);
          const outcome = fresh
            ? "New · "
            : issue.acknowledged && !old?.acknowledged
              ? "Will acknowledge · "
              : issue.acknowledged
                ? "Acknowledged · "
                : "";
          line.append(el("p", outcome + named(issue.text, members(after, cid))));
        }
        content.append(line);
      }
    }
    const actions = $("reviewConfirm");
    actions.replaceChildren(button(plan.action === "unlock" ? "Keep locked" : "Cancel", () => finish(false)));
    if (plan.excluded.length && ["accept", "finalize"].includes(plan.action)) {
      actions.append(
        button("Review outstanding issues", () => {
          finish(false);
          show("exceptions");
        }),
      );
    }
    if (plan.action === "manual") actions.append(button("Explore alternatives", () => finish(false)));
    if (plan.eligible && plan.action === "export")
      actions.append(button("Choose report", () => finish(true, true)));
    if (plan.eligible)
      actions.append(
        button(
          plan.action === "export"
            ? "Download selection"
            : plan.action === "finalize"
              ? "Finalize eligible slots"
              : "Apply changes",
          () => finish(true),
          true,
        ),
      );
    dialog.showModal();
    dialog.scrollTop = 0;
  }
  function editor(r, sid) {
    const box = el("details"),
      field = el("select"),
      input = el("input"),
      mode = el("select");
    box.append(el("summary", "Correct details for " + person(sid) + (r.slot.corrections?.[sid] ? " · Manually corrected" : "")));
    const fields = {
      dob: "Date of birth (YYYY-MM-DD)",
      age: "Age in years, if no date of birth",
      has_special_needs: "Adapted teaching (1 yes, 0 no)",
      swimmer_type_id: "Personality type ID",
      history: "Replace teaching history (instructor ID, term, lesson count)",
    };
    for (const [name, label] of Object.entries(fields)) field.add(new Option(label, name));
    field.setAttribute("aria-label", "Correction field");
    input.setAttribute("aria-label", "New value");
    input.placeholder = "New value";
    mode.setAttribute("aria-label", "Correction scope");
    for (const [id, text] of [
      ["here", "This booking"],
      ["missing", "Fill missing across import"],
      ["selected", "Checked occurrences"],
      ["all", "All generated occurrences"],
      ["import", "All supported occurrences in import"],
    ])
      mode.add(new Option(text, id));
    field.onchange = () => {
      mode.value = "all";
    };
    const controls = el("div");
    controls.className = "review-tools";
    const help = el("p");
    field.addEventListener("change", () => {
      input.value = "";
      help.textContent =
        field.value === "history"
          ? "Replaces all selected evidence for this swimmer in the chosen bookings. Leave blank to clear."
          : field.value === "age"
            ? "Replaces the date of birth and imported age for this review."
            : field.value === "swimmer_type_id"
              ? (report.types || []).map((t) => t.id + " · " + t.name).join(" / ")
              : "";
    });
    controls.append(
      field,
      input,
      mode,
      button("Preview correction", () => {
        const occurrences = report.slots
          .flatMap((slot) =>
            Object.entries(slot.membership || {})
              .filter(([, ids]) => ids.includes(sid))
              .map(([cid]) => ({ slot, cid })),
          )
          .filter((item) => ["missing", "import"].includes(mode.value) || item.slot.results);
        const rows =
          mode.value === "here"
            ? [r]
            : mode.value === "selected"
              ? occurrences.filter((item) => selected.has(key(item)))
              : occurrences;
        propose("correct", rows, {
          swimmer: sid,
          field: field.value,
          value: input.value,
          missing: mode.value === "missing",
        });
      }),
    );
    box.append(controls, help);
    return box;
  }
  // Notes are only shown. Nothing here or on the server reads their meaning.
  function requests(r, sid) {
    const { slot, b } = r,
      box = el("div");
    const note = notes?.notes[sid];
    if (note) {
      const text = el("p", note.unread ? "Notes could not be read in Jackrabbit. Check them there." : note.text);
      text.className = "review-note";
      box.append(el("strong", "Jackrabbit notes for " + person(sid)), text);
    }
    const name = (iid) => report.staff?.[iid] || iid;
    const blocked = slot.blocks?.[sid] || [];
    const editable = !slot.finalized && !report.readonly;
    const save = (ids) => propose("correct", [r], { swimmer: sid, field: "blocked_instructors", value: ids.join(" ") });
    for (const iid of blocked) {
      const line = el("p", person(sid) + " · Never matched with " + name(iid) + " ");
      if (editable) line.append(button("Remove block", () => save(blocked.filter((id) => id !== iid))));
      box.append(line);
    }
    const choices = report.pool.filter((iid) => !blocked.includes(iid));
    if (editable && choices.length) {
      const tools = el("div"),
        select = el("select");
      tools.className = "review-tools";
      select.setAttribute("aria-label", "Instructor to block for swimmer " + sid);
      for (const iid of choices) select.add(new Option(name(iid), iid));
      if (choices.includes(b.instructor)) select.value = b.instructor;
      tools.append(
        el("span", person(sid)),
        select,
        button("Don't match with this instructor", () => save([...blocked, select.value])),
      );
      box.append(tools);
    }
    return box;
  }
  async function loadNotes(id) {
    notes = null;
    names = {};
    let found = { available: false, notes: {} };
    try {
      const response = await fetch("/api/weekly/" + id + "/notes");
      if (response.ok) found = await response.json();
    } catch {
      // The notice below tells staff that no notes are shown.
    }
    if (report.id !== id) return;
    notes = found;
    names = found.names || {};
    $("reviewNotes").textContent = notes.available
      ? "Jackrabbit notes appear beside each swimmer. The app never acts on them."
      : "Jackrabbit notes are not available for these results. Import the file again to read them here.";
    list();
  }
  function card(r) {
    const { slot, cid, b } = r,
      article = el("article");
    const required = concerns(b).some((i) => i.level === "required");
    if (slot.invalid[cid] || concerns(b).some((i) => i.level === "block")) article.className = "review-block";
    else if (required) article.className = "review-required";
    for (const [kind, changes] of Object.entries(slot.review_changes || {})) {
      const count = changes.filter(([id]) => id === cid).length;
      if (count) article.append(el("p", count + " " + kind + " in last recalculation"));
    }
    const header = el("div"),
      pick = check("", selected, key(r)),
      heading = el("span");
    header.className = "review-card-header";
    heading.append(el("strong", people(slot, cid)), el("small", title(slot) + " · Booking " + cid + " · " + details(slot, cid)));
    pick.append(heading);
    header.append(pick);
    article.append(header);
    const teacher = el("h3", (slot.invalid[cid] ? "Invalid: " : slot.stale ? "Outdated: " : "") + (b.instructor ? b.name : "Unassigned"));
    if (b.instructor) teacher.append(" ", el("small", b.score == null ? b.fit : score(b.score) + " fit · " + b.fit));
    article.append(
      teacher,
      ...(b.original?.length ? [el("p", "Imported assignment · " + b.original.map(([iid, name]) => [name, iid].filter(Boolean).join(" ")).join(", ") +
        (b.original.some(([iid]) => iid === b.instructor) ? " · unchanged" : ""))] : []),
      el("p", slot.review_state + " · " + (ORIGINS[b.origin] || b.origin) + " · " + (b.lock ? "Locked · " + b.lock : "Unlocked")),
    );
    if (slot.invalid[cid]) article.append(el("strong", "Invalid · " + slot.invalid[cid]));
    if (b.instructor || !b.issues.some((i) => i.code === "unassigned")) article.append(el("p", window.AquaUi.shortReason(b.reason)));
    for (const m of b.members) {
      for (const flag of m.flags || []) article.append(el("p", person(m.swimmer_id) + " · " + flag.replaceAll("_", " ")));
    }
    const occupied = new Map(
      Object.entries(slot.results).filter(([, entry]) => entry.instructor).map(([id, entry]) => [entry.instructor, id]),
    );
    if (b.eligible != null && !slot.stale) {
      const competing = b.competing || [];
      article.append(el("p", b.eligible + " eligible " + (b.eligible === 1 ? "instructor" : "instructors") + ", " + (b.eligible - competing.length) + " free"));
      for (const id of competing) {
        const other = slot.results[id];
        const label = "Inspect booking " + id + " · " + other.name + (other.lock ? " · Locked" : "");
        article.append(button(label, () => {
          show("all", slot.index);
          const position = filtered().findIndex(item => item.cid === id);
          page = Math.floor(position / perPage);
          list();
          $("reviewList").children[position % perPage].querySelector("input").focus();
        }));
      }
    }
    const measures = { actual: "lessons taught", scheduled: "scheduled slots", reported: "reported lessons",
      estimated: "estimated lessons" };
    for (const [sid, fact] of Object.entries(b.history || {})) {
      article.append(
        el(
          "p",
          person(sid) +
            (fact.backup ? " · Past instructor, backup " : " · Most recent instructor ") +
            (report.staff?.[fact.instructor_id] || fact.instructor_id) +
            " · " +
            Object.entries(fact.counts)
              .map(([unit, count]) => count + " " + measures[unit])
              .join(", "),
        ),
      );
    }
    for (const i of b.issues) {
      const labels = {
        block: "Resolve first",
        required: "Acknowledgement required",
        suggested: "Review suggested",
        info: "Information",
      };
      const line = el("p"),
        words = el("span");
      line.className = "review-issue";
      words.append(el("strong", i.acknowledged ? "Acknowledged" : labels[i.level]), " · " + named(i.text, members(slot, cid)));
      line.append(words);
      if (
        !i.acknowledged &&
        ["required", "suggested"].includes(i.level) &&
        !slot.stale &&
        !slot.finalized &&
        !report.readonly
      )
        line.append(button("Acknowledge", () => propose("acknowledge", [r], { issue: i.code })));
      article.append(line);
    }
    article.append(...(slot.membership[cid] || []).map((id) => requests(r, id)));
    if (slot.finalized || report.readonly) return article;
    const tools = el("div");
    tools.className = "review-tools";
    if (!slot.stale) {
      if (b.lock) tools.append(button("Preview unlock", () => propose("unlock", [r])));
      else if (b.eligible !== 0 && !b.issues.some((i) => i.level === "block")) {
        const select = el("select");
        select.setAttribute("aria-label", "Alternative instructor for " + cid);
        for (const iid of report.pool) {
          const id = occupied.get(iid);
          if (iid === b.instructor || (id && slot.results[id].lock)) continue;
          // When no eligible staff are free, the diagnostic identifies every eligible alternative.
          if (b.competing?.length === b.eligible && !b.competing.includes(id)) continue;
          const label = (report.staff?.[iid] || iid) + (id ? " · Booking " + id : " · Free");
          select.add(new Option(label, iid));
        }
        if (b.swap)
          tools.append(
            button("Preview swap", () => propose("manual", [r], { instructor: b.swap.instructor_id })),
            el(
              "p",
              "Returning swimmer " +
                b.swap.swimmers.map(person).join(", ") +
                " in booking " +
                b.swap.class_id +
                " would change from " +
                (report.staff?.[b.swap.instructor_id] || b.swap.instructor_id) +
                " to " +
                (report.staff?.[b.swap.replacement_id] || b.swap.replacement_id) +
                ". Swimmers gained: " +
                b.swap.gain +
                ".",
            ),
          );
        if (select.length)
          tools.append(
            select,
            button("Preview alternative", () => propose("manual", [r], { instructor: select.value })),
          );
      }
      if (b.instructor && !b.lock) tools.append(button("Lock", () => propose("lock", [r])));
    }
    article.append(tools, ...slot.membership[cid].map((id) => editor(r, id)));
    return article;
  }
  function list() {
    const pages = Math.max(1, Math.ceil(filtered().length / perPage));
    page = Math.min(page, pages - 1);
    $("reviewList").replaceChildren(...visible().map(card));
    const nav = $("reviewPages");
    nav.replaceChildren(el("span", "Page " + (page + 1) + " of " + pages));
    if (page)
      nav.prepend(
        button("Previous", () => {
          page--;
          list();
        }),
      );
    if (page + 1 < pages)
      nav.append(
        button("Next", () => {
          page++;
          list();
        }),
      );
    counts();
  }
  slotField.onchange = filter.onchange = () => {
    page = 0;
    list();
  };
  scope.onchange = counts;
  function render(data, callback) {
    root.hidden = !data.shared || data.phase !== "finished" || !data.slots.some((s) => s.results);
    if (root.hidden) return;
    const opened = report?.id !== data.id;
    if (opened) {
      selected.clear();
      whole.clear();
      page = 0;
      filter.value = "all";
      scope.value = "selected";
      slotField.value = "";
    }
    report = data;
    refresh = callback;
    const slots = report.slots.filter((s) => s.results);
    all = slots.flatMap((slot) => Object.entries(slot.results).map(([cid, b]) => ({ slot, cid, b })));
    const value = slotField.value;
    slotField.replaceChildren(new Option("All slots", ""), ...slots.map((s) => new Option(title(s), s.index)));
    slotField.value = value;
    $("reviewSlots").replaceChildren(...slots.map((s) => check(title(s), whole, s.index)));
    const stale = slots.filter((s) => s.stale);
    const stats = $("reviewSummary");
    stats.replaceChildren();
    for (const [kind, label] of [
      ["block", "Resolve first"],
      ["required", "Require acknowledgement"],
      ["suggested", "Suggested review"],
      ["open", "Unassigned"],
      ["shortage", "Equal priority"],
    ]) {
      const total = all.filter((r) => matches(r, kind)).length,
        shortcut = button(label + " · " + total, () => show(kind));
      shortcut.disabled = !total;
      stats.append(shortcut);
    }
    $("reviewNotice").textContent = report.readonly
      ? "Recovered results · Read only"
      : "Review concerns before confirming assignments.";
    if (stale.length && !report.readonly) {
      stats.append(
        button(
          stale.reduce((n, s) => n + s.changes.length, 0) +
            " corrections in " +
            stale.length +
            " outdated slots · View changes",
          () => show("changed"),
        ),
        button("Regenerate affected slots", () =>
          propose(
            "regenerate",
            all.filter((r) => r.slot.stale),
          ),
        ),
      );
    }
    for (const s of slots) {
      if (s.review_changes)
        stats.append(
          button(
            title(s) +
              " · " +
              Object.entries(s.review_changes)
                .map(([k, v]) => v.length + " " + k)
                .join(" · "),
            () => show("recalculated", s.index),
          ),
        );
      for (const f of s.changes)
        stats.append(el("p", f.booking + " · " + f.field.replaceAll("_", " ") + " · " + (f.before || "Missing") + " → " + (f.after || "Clear")));
    }
    const actions = $("reviewActions");
    actions.replaceChildren();
    if (!report.readonly) {
      const kind = el("select");
      kind.setAttribute("aria-label", "Concerns to acknowledge");
      for (const [value, label] of [
        ["all", "All review concerns"],
        ["fit", "Individual fit"],
        ["unassigned", "Unassigned bookings"],
        ["shortage_draw", "Shortage draws without a common term"],
        ["continuity", "Continuity disputes"],
      ])
        kind.add(new Option(label, value));
      actions.append(kind);
      for (const [action, label] of Object.entries({
        accept: "Accept eligible",
        lock: "Lock",
        unlock: "Unlock",
        acknowledge: "Acknowledge concerns",
        regenerate: "Regenerate",
        finalize: "Finalize",
        export: "Export CSV",
      }))
        actions.append(
          button(label, () => propose(action, targets(), action === "acknowledge" ? { issue: kind.value } : {})),
        );
      if (report.can_undo) actions.append(button("Undo last change", () => propose("undo", [])));
    }
    if (slots.some((s) => s.finalized)) {
      const link = el("a", "Download finalized slots");
      link.href = "/api/weekly/" + data.id + "/finalized.csv";
      link.download = "";
      actions.append(link, el("span", "Management CSV · Includes IDs"));
    }
    list();
    if (opened) loadNotes(report.id);
  }
  return { render, focus: (index) => show("all", index) };
})();
