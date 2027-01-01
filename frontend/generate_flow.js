// Generate flow — error/warning/diagnostics rendering, data-sources
// summary, results table, and the Generate button handler — extracted from
// app.js (D2). Classic script: shares the global scope; wireGenerateFlow()
// is called from initializeUserInterface() in app.js.

function renderImportDiagnosticsHtml(diagnostics) {
  if (!diagnostics || typeof diagnostics !== "object") return "";

  const issues = Array.isArray(diagnostics.issues) ? diagnostics.issues.filter(Boolean) : [];
  const partnerImports = diagnostics.partner_imports && typeof diagnostics.partner_imports === "object"
    ? Object.entries(diagnostics.partner_imports)
    : [];

  if (issues.length === 0 && partnerImports.length === 0) return "";

  const summaryItems = partnerImports.map(([key, entry]) => {
    const labelMap = {
      classes: "Classes",
      swimmers: "Swimmers",
      instructors: "Instructors",
    };
    const label = labelMap[key] || key;
    const sourceRows = entry?.source_rows ?? "?";
    const importedRows = entry?.imported_rows ?? "?";
    const skippedRows = entry?.skipped_rows ?? 0;
    if (key === "classes") {
      return `<li><strong>${esc(label)}:</strong> imported ${esc(String(importedRows))} internal class row(s) from ${esc(String(sourceRows))} source row(s)` +
        `${Number(skippedRows) > 0 ? `, skipped ${esc(String(skippedRows))}` : ""}</li>`;
    }
    return `<li><strong>${esc(label)}:</strong> imported ${esc(String(importedRows))} of ${esc(String(sourceRows))} row(s)` +
      `${Number(skippedRows) > 0 ? `, skipped ${esc(String(skippedRows))}` : ""}</li>`;
  }).join("");

  const issueItems = issues.map((message) => `<li>${esc(String(message))}</li>`).join("");
  return (
    '<div class="status-warning">' +
    '<span class="status-icon" aria-hidden="true">\u26A0</span>' +
    '<div class="status-warning-body">' +
    '<div class="status-warning-title">Import check</div>' +
    (summaryItems ? `<ul class="status-warning-list">${summaryItems}</ul>` : "") +
    (issueItems ? `<ul class="status-warning-list">${issueItems}</ul>` : "") +
    '</div>' +
    '</div>'
  );
}

function renderGenerateWarningsHtml(warnings) {
  const items = Array.isArray(warnings) ? warnings.filter(Boolean) : [];
  if (items.length === 0) return "";
  const listItems = items.map((w) => `<li>${esc(String(w))}</li>`).join("");
  return (
    '<div class="status-warning">' +
    '<span class="status-icon" aria-hidden="true">⚠</span>' +
    '<div class="status-warning-body">' +
    '<div class="status-warning-title">Warnings</div>' +
    `<ul class="status-warning-list">${listItems}</ul>` +
    '</div>' +
    '</div>'
  );
}

function renderGenerateErrorHtml(result) {
  const errorKind = result?.error_kind;
  const errorText = typeof result?.error === "string" ? result.error : "";
  const message = (text) => `<div class="status-error"><strong>${esc(text)}</strong></div>`;
  if (errorKind === "invalid_input") {
    return message(errorText || "Check the selected files before matching.") +
      renderImportDiagnosticsHtml(result.import_diagnostics);
  }
  const knownErrors = ["Generate is rate-limited. Please wait and try again.", "classes.csv is required", "Solver is unavailable"];
  if (!errorKind && knownErrors.includes(errorText)) return message(errorText);
  const importError = !errorKind && result?.import_diagnostics;
  if (!importError && !["missing_input_file", "empty_input_file", "solver_timeout", "solver_failed"].includes(errorKind)) {
    return message("Matching could not finish. Recheck sources and try again.");
  }
  if (errorKind === "solver_timeout") {
    return (
      `<div class="status-error">` +
      `<span class="status-icon" aria-hidden="true">\u2717</span>` +
      `<div class="status-warning-body">` +
      `<div><strong>The matching run took too long and was stopped.</strong></div>` +
      `<ul class="status-warning-list">` +
      `<li>Runs are limited to 5 minutes. Very large swimmer or class files, or a lot of selected history, can push past that.</li>` +
      `<li>Check that the files cover just one slot, then generate again.</li>` +
      `<li>If it keeps timing out with your normal files, re-run once more \u2014 solve times vary between runs.</li>` +
      `</ul>` +
      `</div>` +
      `</div>`
    );
  }

  if (errorKind === "missing_input_file" || errorKind === "empty_input_file") {
    const tip = errorKind === "missing_input_file"
      ? `<li>The file may have been moved, renamed, or deleted since it was selected. Re-select it in Files for this run.</li>`
      : `<li>The file exists but has no data rows (header only). Re-export it from Jackrabbit, or select a different file in Files for this run.</li>`;
    return (
      `<div class="status-error">` +
      `<span class="status-icon" aria-hidden="true">\u2717</span>` +
      `<div class="status-warning-body">` +
      `<div><strong>${esc(errorText)}</strong></div>` +
      `<ul class="status-warning-list">` +
      tip +
      `</ul>` +
      `</div>` +
      `</div>`
    );
  }

  if (errorKind === "solver_failed") {
    return (
      `<div class="status-error">` +
      `<span class="status-icon" aria-hidden="true">\u2717</span>` +
      `<div class="status-warning-body">` +
      `<div><strong>The matching engine stopped before producing a result.</strong></div>` +
      `<ul class="status-warning-list">` +
      `<li>This is usually a mismatch between the selected files \u2014 make sure classes, swimmers, and instructors come from the same export batch.</li>` +
      `<li>If you just changed file selections, double-check each row in Files for this run.</li>` +
      `</ul>` +
      `</div>` +
      `</div>`
    );
  }

  return (
    `<div class="status-error">` +
    `<span class="status-icon" aria-hidden="true">\u2717</span>` +
    `<div class="status-warning-body">` +
    `<div><strong>Check the imported files before matching.</strong></div>` +
    renderImportDiagnosticsHtml(result.import_diagnostics) +
    `</div>` +
    `</div>`
  );
}

let dataSourcesSummarySettings = null;
let generationInProgress = false;

const MATCHING_WORKFLOW = {
  sources: { step: "sources", status: "" },
  generating: { step: "generate", status: "Matching request in progress…" },
  "assignment-choice": { step: "sources", status: "Waiting for your assignment choice." },
  cancelled: { step: "sources", status: "Assignment choice cancelled." },
  failed: { step: "sources", status: "Matching attempt failed." },
  "timed-out": { step: "sources", status: "Matching worker timed out." },
  unconfirmed: { step: "sources", status: "Matching result could not be confirmed." },
  succeeded: { step: "review", status: "Matching result ready." },
  recovered: { step: "review", status: "Previous matching result restored." },
};

let generationStartedAt = null;
let generationElapsedMs = 0;
let generationTimer = null;

function renderGenerationFeedback(state, previousState) {
  const feedback = document.getElementById("generationFeedback");
  if (!feedback) return;
  const status = document.getElementById("generationStatus");
  const elapsed = document.getElementById("generationElapsed");
  const updateElapsed = () => {
    const currentMs = generationStartedAt === null ? 0 : performance.now() - generationStartedAt;
    const seconds = Math.floor((generationElapsedMs + currentMs) / 1000);
    const clock = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
    elapsed.textContent = `Elapsed ${clock}`;
  };

  if (state === "generating") {
    if (previousState !== "assignment-choice") generationElapsedMs = 0;
    generationStartedAt = performance.now();
    generationTimer = setInterval(updateElapsed, 1000);
  } else if (generationStartedAt !== null) {
    generationElapsedMs += performance.now() - generationStartedAt;
    generationStartedAt = null;
    clearInterval(generationTimer);
    generationTimer = null;
  }

  const message = MATCHING_WORKFLOW[state].status;
  feedback.dataset.state = state;
  feedback.hidden = !message;
  status.textContent = message;
  elapsed.hidden = state === "sources" || state === "recovered";
  if (!elapsed.hidden) updateElapsed();
}

function setMatchingWorkflowState(state) {
  const workflow = document.getElementById("matchingWorkflow");
  if (!workflow) return;
  const previousState = workflow.dataset.state;
  workflow.dataset.state = state;
  for (const step of workflow.querySelectorAll("[data-step]")) {
    if (step.dataset.step === MATCHING_WORKFLOW[state].step) step.setAttribute("aria-current", "step");
    else step.removeAttribute("aria-current");
  }
  renderGenerationFeedback(state, previousState);
}

function renderDataSourcesSummary() {
  const el = document.getElementById("dataSourcesSummary");
  if (!el) return;
  const settings = dataSourcesSummarySettings;
  el.classList.toggle("hidden", !settings);
  if (!settings) return;
  const history = settings.last_selected_files?.historical_pairings;
  el.textContent = window.AquaHistory?.summary() ??
    (history ? "History file: " + window.AquaSettingsFiles.getFileNameFromPath(history) : "No history");
}

function renderSourceReview(report) {
  const details = document.getElementById("sourceReviewDetails");
  if (!details) return;
  const items = (report?.incomplete_groups || []).map(group => {
    const ids = group.ids.length ? ` (swimmers ${group.ids.join(", ")})` : "";
    const reason = group.reason.replaceAll("registered_swimmers", "registered swimmers")
      .replaceAll("swimmer_record", "swimmer profile")
      .replaceAll("has_special_needs", "adapted teaching status")
      .replaceAll("first_name", "first name").replaceAll("last_name", "last name");
    return `Class ${group.class_id}${ids} — ${reason}`;
  });
  if (report?.unregistered_swimmer_ids?.length) {
    items.push(`No registered class for swimmers ${report.unregistered_swimmer_ids.join(", ")}.`);
  }
  if (report?.existing_assignment_count) {
    items.push("You’ll be asked whether to keep or reassign existing instructors.");
  }
  details.hidden = !items.length;
  details.innerHTML = items.length
    ? `<strong>Booking review</strong><ul class="status-warning-list">${items.map(item => `<li>${esc(item)}</li>`).join("")}</ul>`
    : "";
}

function setGenerateEnabled(settings) {
  const report = settings?.source_readiness;
  const checked = report?.can_generate === true && Boolean(report.pool) && ["ready", "partial"].includes(report.status);
  const complete = checked && report.status === "ready";
  const historyPending = window.AquaHistory?.canGenerate() === false;
  const files = settings?.last_selected_files;
  const selected = ["classes", "swimmers", "instructors"].filter(key => files?.[key]).length;
  getElementByIdOrThrow("generateButton").disabled = generationInProgress || !checked || historyPending;
  const badge = document.getElementById("sourceValidationStatus");
  if (badge) {
    badge.textContent = settings ? `${selected} of 3 selected` : "Checking files…";
    badge.classList.toggle("status-badge-ready", complete);
  }
  const status = document.getElementById("runReadinessStatus");
  if (status) {
    const pool = report?.pool;
    if (!settings) {
      status.textContent = "Checking files…";
    } else if (checked && historyPending) {
      status.textContent = "Choose at least one history term in Data & settings before generating.";
    } else if (checked) {
      const count = (number, label) => `${number} ${label}${number === 1 ? "" : "s"}`;
      const summary = `${count(report.group_count, "booking")} and ${count(pool.usable, "usable instructor")}.`;
      status.textContent = (complete ? "Ready to generate. " :
        "Review the booking and instructor details. You can generate, but some bookings may stay unassigned. ") + summary;
    } else if (!files?.classes && report?.error_kind === "invalid_input") {
      status.textContent = "Import a Jackrabbit bundle or select classes.csv to start.";
    } else {
      status.textContent = report?.error || "The files have not been checked. Recheck sources before matching.";
    }
    status.classList.toggle("run-status-ready", complete && !historyPending);
  }
  dataSourcesSummarySettings = settings;
  renderSourceReview(report);
  renderDataSourcesSummary();
}

function renderBookingCells(item) {
  const classId = String(item.class_id ?? "") || "Unknown";
  const slot = item.day_of_week && item.start_time && item.end_time
    ? `${esc(item.day_of_week)} <span class="results-slot-time">${esc(item.start_time)}–${esc(item.end_time)}</span>`
    : "Unknown";
  return `<td class="results-class-id">${esc(classId)}</td><td class="results-slot">${slot}</td>`;
}

function renderResultSwimmer(id, name) {
  const swimmerId = String(id ?? "");
  const label = name || swimmerId || "Unknown";
  const identity = swimmerId && swimmerId !== label ? ` <span class="results-swimmer-id">(${esc(swimmerId)})</span>` : "";
  return `<button type="button" class="profile-link swimmer-link" data-type="swimmer" data-id="${esc(swimmerId)}">${esc(label)}${identity}</button>`;
}

function renderResults(result) {
  const section = document.getElementById("results-section");
  const summary = document.getElementById("results-summary");
  const tbody = document.getElementById("results-body");
  if (!section || !summary || !tbody) return;

  // Clear missing artifacts as well as binding the current job's downloads.
  setReopenPdfButton(result.result_files?.pdf);
  setDownloadFilledClassesButton(result.result_files?.filled_classes_export);

  const history = document.getElementById("resultHistory");
  if (history) {
    history.hidden = !result.history;
    const selection = result.history;
    if (selection) {
      const legacy = selection.sessions.some(row => row.sources.includes("solver"));
      history.textContent = selection.source === "database"
        ? "Saved history: " + (selection.session_ids.join(", ") || "none")
          + (legacy ? " (includes older solver proposals)" : "")
        : selection.source === "csv" ? "Teaching history from a CSV file" : "No teaching history used";
    }
  }
  setExplainabilityAvailable(true);
  setResultsAvailable(true);
  window.AquaProfileDrawer.setLatestMatchResult(result);
  const s = result.summary ?? {};
  const compatibility = s.average_compatibility == null
    ? "Insufficient information" : s.average_compatibility.toFixed(1) + "%";

  summary.innerHTML =
    `<div class="results-stat"><span class="stat-label">Assigned swimmers</span><span class="stat-value">${esc(s.assigned_swimmers ?? "?")}</span></div>` +
    `<div class="results-stat"><span class="stat-label">Unassigned swimmers</span><span class="stat-value">${esc(s.unassigned_swimmers ?? "?")}</span></div>` +
    `<div class="results-stat"><span class="stat-label">Classes</span><span class="stat-value">${esc(s.classes ?? "?")}</span></div>` +
    `<div class="results-stat"><span class="stat-label">Empty classes</span><span class="stat-value">${esc(s.empty_classes ?? "?")}</span></div>` +
    (s.assessed_swimmers == null
      ? ""
      : `<div class="results-stat"><span class="stat-label">Average compatibility</span><span class="stat-value">${esc(compatibility)}</span>` +
        `<span class="stat-note">${esc(s.assessed_swimmers)} of ${esc(s.assessed_swimmers + s.unassessed_swimmers)} swimmers assessed</span></div>`);
  document.getElementById("resultsReviewAction")?.replaceChildren();
  const sourceJob = result.result_files?.classes_filled?.match(/^\/jobs\/(job_[a-f0-9]{32})\//)?.[1];
  if (sourceJob && s.assigned_bookings != null) {
    // Reviewed schedules supersede the original worker artifacts.
    setReopenPdfButton(null);
    setDownloadFilledClassesButton(null);
    const inspect = document.createElement("button");
    inspect.className = "button button-primary";
    inspect.textContent = "Review bookings and preview alternatives";
    inspect.onclick = () => window.openRunReview(sourceJob);
    document.getElementById("resultsReviewAction").append(inspect);
  }
  if (s.capacity_shortage) {
    const notice = document.createElement("p");
    notice.className = "status-warning";
    notice.textContent = `${s.capacity_shortage} bookings need staff. ${s.usable_instructors} instructors are usable. ` +
      (s.shortage ? `${s.shortage.message} Selected ${s.shortage.selected.join(", ")}. Open ${s.shortage.open.join(", ")}.` : "");
    summary.append(notice);
  }

  tbody.innerHTML = "";
  const matches = result.matches ?? [];
  matches.forEach((m, index) => {
    const row = document.createElement("tr");
    row.classList.add("review-clickable");
    row.dataset.reviewKind = "match";
    row.dataset.instructorId = String(m.instructor_id ?? "");
    row.dataset.reviewIndex = String(index);
    const flags = window.AquaProfileDrawer.normalizeFlags(m);
    const severity = window.AquaProfileDrawer.getHighestFlagSeverity(flags, m.review_severity);
    row.dataset.reviewSeverity = severity;
    let swimmers;
    if (m.type === "pair") {
      swimmers =
        `<span class="paired-swimmer-line">${renderResultSwimmer(m.swimmer_1_id, m.swimmer_1_name)}</span>` +
        `<span class="paired-swimmer-line">${renderResultSwimmer(m.swimmer_2_id, m.swimmer_2_name)}</span>`;
    } else {
      swimmers = renderResultSwimmer(m.swimmer_id, m.swimmer_name);
    }
    const fit = m.review_label || "Check assessment";
    const tone = { "Priority review": "low", "Review suggested": "moderate", "Good match": "high" }[fit] || "unknown";

    row.innerHTML =
      renderBookingCells(m) +
      `<td class="name-cell instructor-cell"><button type="button" class="profile-link instructor-link" data-type="instructor" data-id="${esc(m.instructor_id ?? "")}">${esc(m.instructor_name ?? m.instructor_id ?? "?")}</button></td>` +
      `<td class="name-cell swimmer-cell">${swimmers}</td>` +
      `<td class="results-number"><span class="confidence-badge confidence-${tone}">${esc(fit)}</span></td>` +
      `<td class="review-text-cell">${window.AquaProfileDrawer.renderReviewText(m)}</td>` +
      `<td class="reason-cell">${esc(window.AquaUi.shortReason(m.reason))}</td>`;

    if (severity !== "none") {
      row.classList.add(`review-row-${severity}`);
    }

    if (m.continuity_dispute) {
      row.classList.add("dispute-flagged");
      const reasonCell = row.querySelector(".reason-cell");
      if (reasonCell) {
        reasonCell.innerHTML = `<span class="dispute-icon" title="Continuity dispute: tiebreaker decision was made">\u26A0</span> ${reasonCell.innerHTML}`;
      }
    }

    if (fit === "Priority review") {
      row.classList.add("needs-review");
    }

    tbody.appendChild(row);
  });

  // Render unassigned swimmers
  const unassignedSection = document.getElementById("unassigned-section");
  const unassignedBody = document.getElementById("unassigned-body");
  const unassigned = result.unassigned ?? [];

  if (unassignedSection && unassignedBody) {
    unassignedBody.innerHTML = "";
    if (unassigned.length > 0) {
      unassigned.forEach((u, index) => {
        const row = document.createElement("tr");
        row.classList.add("review-clickable");
        row.dataset.reviewKind = "unassigned";
        row.dataset.reviewIndex = String(index);
        if (u.reason_code) row.dataset.reasonCode = u.reason_code;
        const flags = window.AquaProfileDrawer.normalizeFlags(u);
        const severity = window.AquaProfileDrawer.getHighestFlagSeverity(flags, u.review_severity);
        row.dataset.reviewSeverity = severity;
        const bestMatch = u.best_available_instructor_name
          ? `${u.best_available_instructor_name} (${typeof u.best_available_score === "number" ? u.best_available_score.toFixed(1) : u.best_available_score}%)`
          : "";
        if (severity !== "none") {
          row.classList.add(`review-row-${severity}`);
        }
        row.innerHTML =
          renderBookingCells(u) +
          `<td class="name-cell swimmer-cell">${renderResultSwimmer(u.swimmer_id, u.swimmer_name)}</td>` +
          `<td class="results-number">${esc(window.AquaProfileDrawer.formatAge(u.age))}</td>` +
          `<td>${u.has_special_needs == null ? "Unknown" : u.has_special_needs ? "Yes" : "No"}</td>` +
          `<td class="reason-cell">${esc(u.reason ?? "")}</td>` +
          `<td class="review-text-cell">${window.AquaProfileDrawer.renderReviewText(u)}</td>` +
          `<td>${esc(bestMatch)}</td>`;
        unassignedBody.appendChild(row);
      });
      unassignedSection.classList.remove("hidden");
    } else {
      unassignedSection.classList.add("hidden");
    }
  }

  section.classList.remove("hidden");
  resetResultsFilters();
}

function applyResultsFilters() {
  const searchInput = document.getElementById("resultsSearchInput");
  const reviewFilter = document.getElementById("resultsReviewFilter");
  const summary = document.getElementById("resultsFilterSummary");
  const emptyState = document.getElementById("resultsEmptyState");
  const assignmentsTableWrap = document.getElementById("resultsAssignmentsTableWrap");
  const query = String(searchInput?.value || "").trim().toLowerCase();
  const filter = String(reviewFilter?.value || "all");
  const matchRows = Array.from(document.querySelectorAll("#results-body tr"));
  const unassignedRows = Array.from(document.querySelectorAll("#unassigned-body tr"));

  const clear = document.getElementById("resultsClearFilters");
  if (clear) clear.disabled = !query && filter === "all";
  let visibleCount = 0;
  let visibleMatches = 0;
  const rowMatchesSearch = row => !query || (row.dataset.instructorId || "").toLowerCase().includes(query)
    || Array.from(row.cells).some(cell => cell.textContent.toLowerCase().includes(query));

  matchRows.forEach((row) => {
    const severity = row.dataset.reviewSeverity || "none";
    const matchesFilter = filter === "all"
      || (filter === "review" && severity !== "none")
      || (filter === "clear" && severity === "none");
    const isVisible = filter !== "unassigned" && matchesFilter && rowMatchesSearch(row);
    row.hidden = !isVisible;
    if (isVisible) {
      visibleCount += 1;
      visibleMatches += 1;
    }
  });

  let visibleUnassigned = 0;
  unassignedRows.forEach((row) => {
    const matchesFilter = filter === "all"
      || filter === "unassigned"
      || filter === "review";
    const isVisible = filter !== "clear" && matchesFilter && rowMatchesSearch(row);
    row.hidden = !isVisible;
    if (isVisible) {
      visibleCount += 1;
      visibleUnassigned += 1;
    }
  });

  const unassignedSection = document.getElementById("unassigned-section");
  if (unassignedSection) {
    unassignedSection.classList.toggle("hidden", unassignedRows.length === 0 || visibleUnassigned === 0);
  }
  if (assignmentsTableWrap) assignmentsTableWrap.hidden = visibleMatches === 0;

  const totalCount = matchRows.length + unassignedRows.length;
  if (summary) summary.textContent = `${visibleCount} of ${totalCount} result${totalCount === 1 ? "" : "s"}`;
  if (emptyState) {
    emptyState.hidden = visibleCount !== 0;
    emptyState.textContent = totalCount ? "No results match. Clear filters to see the full run." : "This run has no results.";
  }
}

function resetResultsFilters() {
  const search = document.getElementById("resultsSearchInput");
  const filter = document.getElementById("resultsReviewFilter");
  if (search) search.value = "";
  if (filter) filter.value = "all";
  applyResultsFilters();
}

function wireResultsFilters() {
  const searchInput = document.getElementById("resultsSearchInput");
  const reviewFilter = document.getElementById("resultsReviewFilter");
  document.getElementById("resultsClearFilters")?.addEventListener("click", () => {
    resetResultsFilters();
    searchInput.focus();
  });
  searchInput?.addEventListener("input", applyResultsFilters);
  reviewFilter?.addEventListener("change", applyResultsFilters);
}

// Generate button handler. Called once from initializeUserInterface().
function wireGenerateFlow() {
  const output = getElementByIdOrThrow("output");
  const generateButton = getElementByIdOrThrow("generateButton");
  wireResultsFilters();

  generateButton.addEventListener("click", async () => {
    if (generationInProgress) return;
    generationInProgress = true;
    setMatchingWorkflowState("generating");
    generateButton.disabled = true;
    generateButton.setAttribute("aria-busy", "true");
    output.classList.add("hidden");
    output.textContent = "";

    try {
      const history = window.AquaHistory?.request() ?? {};
      // Not postJson: error responses carry a JSON body (error, error_kind,
      // import_diagnostics) that the curated error rendering needs.
      const sendGeneration = (choice, fingerprint) => fetch("/api/generate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...history, assignment_choice: choice, assignment_fingerprint: fingerprint }),
        cache: "no-store",
      });
      let resp = await sendGeneration();
      let result = await resp.json();
      if (result?.error_kind === "assignment_choice_required") {
        setMatchingWorkflowState("assignment-choice");
        const choice = await chooseExistingAssignments(result.existing_assignments || []);
        if (!choice) {
          setMatchingWorkflowState("cancelled");
          output.classList.remove("hidden");
          output.textContent = "Matching cancelled. Existing assignments were not changed.";
          return;
        }
        setMatchingWorkflowState("generating");
        resp = await sendGeneration(choice, result.assignment_fingerprint);
        result = await resp.json();
      }
      if (!resp.ok || !result?.ok || !(result.matches || result.summary)) {
        setMatchingWorkflowState(result?.error_kind === "solver_timeout" ? "timed-out" : "failed");
        output.classList.remove("hidden");
        output.innerHTML = renderGenerateErrorHtml(result);
        if (["invalid_input", "missing_input_file", "empty_input_file"].includes(result?.error_kind)) {
          await window.AquaSettingsFiles.refreshUiFromHost().catch(() => {});
        }
        return;
      }

      window.AquaHistory?.finish();
      const s = result.summary ?? {};
      const assigned = s.assigned_swimmers ?? "?";
      const classes = s.classes ?? "?";
      const diagnosticsHtml = renderImportDiagnosticsHtml(result.import_diagnostics);
      const warningsHtml = renderGenerateWarningsHtml(result.warnings);
      output.innerHTML =
        `<div class="status-success"><span class="status-icon" aria-hidden="true">\u2713</span><span>${esc(String(assigned))} swimmers matched across ${esc(String(classes))} classes</span></div>` +
        diagnosticsHtml +
        warningsHtml;

      output.classList.toggle("hidden", !diagnosticsHtml && !warningsHtml);
      renderResults(result);
      setMatchingWorkflowState("succeeded");
      showWorkspaceView("results");
    } catch {
      setMatchingWorkflowState("unconfirmed");
      output.classList.remove("hidden");
      output.textContent = "The worker may still be running. Reopen the app to recover the latest completed result.";
    } finally {
      generationInProgress = false;
      generateButton.removeAttribute("aria-busy");
      generateButton.textContent = "Generate matching";
      setGenerateEnabled(dataSourcesSummarySettings);
    }
  });
}
