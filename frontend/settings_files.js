(() => {
  "use strict";

  let isFilePickerBusy = false;
  let updateGenerateEnabled = null;
  let poolRequest = 0;
  let sourceRequest = 0;

  function getRequiredElement(elementId) {
    const element = document.getElementById(elementId);
    if (!element) throw new Error(`Missing element with id="${elementId}"`);
    return element;
  }

  function getFileNameFromPath(pathOrEmpty) {
    if (!pathOrEmpty) return "no file selected";
    const normalized = String(pathOrEmpty).replaceAll("\\", "/");
    const parts = normalized.split("/");
    return parts[parts.length - 1] || normalized;
  }

  async function getSettingsFromHost() {
    const response = await fetch("/api/settings", { cache: "no-store" });
    if (!response.ok) throw new Error("Failed to load /api/settings");
    return await response.json();
  }

  async function postJson(url, body) {
    const response = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      cache: "no-store",
    });
    if (!response.ok) {
      const responseBody = await response.json().catch(() => ({}));
      throw new Error(responseBody?.error || `Request failed: ${url}`);
    }
    return await response.json().catch(() => ({}));
  }

  async function safePickFile(purposeKey) {
    if (isFilePickerBusy) return { ok: false, busy: true };
    isFilePickerBusy = true;
    try {
      const require_evidence = ["classes", "swimmers", "instructors", "historical_pairings"].includes(purposeKey)
        && Boolean(document.getElementById("requireJackrabbitEvidence")?.checked);
      const nativeOpenInputFile = window.AquaDesktop?.dialogs?.openInputFile;
      if (typeof nativeOpenInputFile === "function") {
        const selected = await nativeOpenInputFile(purposeKey);
        if (selected?.cancelled) return { ok: false, cancelled: true };
        if (typeof selected?.path !== "string") return { ok: false, error: "Invalid native dialog response" };
        return await postJson("/api/pick_file", { purpose: purposeKey, selected_path: selected.path, require_evidence }) ?? {};
      }
      return await postJson("/api/pick_file", { purpose: purposeKey, require_evidence }) ?? {};
    } catch (error) {
      return { ok: false, error: String(error) };
    } finally {
      isFilePickerBusy = false;
    }
  }

  function showSourceSelection(key, selected, clearId) {
    document.getElementById(key + "Row")?.classList.toggle("has-file", selected);
    const clear = document.getElementById(clearId);
    if (clear) {
      if (!selected && document.activeElement === clear) getRequiredElement(key + "BrowseButton").focus();
      clear.hidden = !selected;
    }
  }

  function renderOneFile(settings, key, metaElementId, browseButtonId) {
    const selectedPath = settings?.last_selected_files?.[key] ?? "";
    const fileName = getFileNameFromPath(selectedPath);
    const meta = getRequiredElement(metaElementId);
    const browseButton = getRequiredElement(browseButtonId);
    if (key === "classes") showSourceSelection(key, Boolean(selectedPath), "classesClearButton");
    if (key === "swimmers") {
      showSourceSelection(key, Boolean(selectedPath), "swimmersResetButton");
      const edit = document.getElementById("swimmersEditButton");
      if (edit) edit.hidden = !selectedPath;
    }
    const isHistoricalPairings = key === "historical_pairings";

    meta.classList.remove("missing", "valid");
    if (!selectedPath) {
      if (key === "classes" || key === "swimmers") {
        meta.textContent = key === "classes" ? "Select the class roster first" : "Select the swimmer profiles";
      } else {
        if (!isHistoricalPairings) meta.classList.add("missing");
        meta.textContent = "No file selected";
      }
    } else {
      const source = settings.source_readiness?.sources?.[key];
      meta.textContent = `${source?.synthetic ? "Synthetic demo" : "Selected file"}: ${fileName}`;
    }
    browseButton.textContent = selectedPath ? "Change file" : "Select file";
  }

  const TRAIT_FIELDS = {
    primary_color_id: "primary color",
    secondary_color_id: "secondary color",
    primary_style_id: "primary style",
    secondary_style_id: "secondary style",
  };
  const QUALIFICATION_FIELDS = {
    can_teach_babies: "baby qualification",
    can_teach_adults: "adult qualification",
    can_teach_adapted: "adapted qualification",
  };

  /** List a profile's unset or unrecognized colors, styles and qualifications. */
  function missingProfileFields(profile, colors, styles) {
    return [
      ...Object.keys(TRAIT_FIELDS).filter((field) => {
        const options = field.includes("color") ? colors : styles;
        return !options.some((option) => String(option.id) === String(profile[field] ?? ""));
      }),
      ...Object.keys(QUALIFICATION_FIELDS).filter((field) => (profile[field] ?? null) === null),
    ];
  }

  /** Describe missing fields in words, grouping colors with styles and all three qualifications. */
  function describeMissingFields(fields) {
    const parts = [];
    if (fields.includes("first_name")) parts.push("first name");
    if (fields.includes("last_name")) parts.push("last name");
    for (const [labels, group] of [
      [TRAIT_FIELDS, "colors and styles"],
      [QUALIFICATION_FIELDS, "teaching qualifications"],
    ]) {
      const missing = Object.keys(labels).filter((field) => fields.includes(field));
      if (missing.length === Object.keys(labels).length) parts.push(`all ${group}`);
      else parts.push(...missing.map((field) => labels[field]));
    }
    // The marker alone means that the file still holds unconfirmed default values.
    return parts.join(", ") || "confirmed values";
  }

  function renderIncompleteInstructors(data) {
    const details = document.getElementById("instructorsIncomplete");
    if (!details) return;
    const ids = data?.status === "needs_completion" ? data.incomplete_ids : [];
    details.classList.toggle("hidden", !ids.length);
    if (!ids.length) return;
    details.open = ids.length <= 5;
    getRequiredElement("instructorsIncompleteSummary").textContent =
      `${ids.length} instructor${ids.length === 1 ? " has" : "s have"} details that are not set`;
    getRequiredElement("instructorsIncompleteList").replaceChildren(...ids.map((id) => {
      const item = document.createElement("li");
      item.textContent = `Instructor ${id}: ${describeMissingFields(data.missing_fields?.[id] ?? [])}`;
      return item;
    }));
  }

  function poolMessage(data) {
    const saved = data.mode === "database";
    const selection = saved
      ? "Select the available pool for this slot with one instructor_id per instructor."
      : "Select a full-profile CSV for this slot or turn on saved profiles for an ID list.";
    switch (data.status) {
      case "no_pool": return selection;
      case "demo_pool": return `Demo file only. ${selection}`;
      case "invalid_pool": return `Cannot read a valid pool. Check the header, rows and blank IDs. ${selection}`;
      case "duplicate_ids": return `Remove duplicate instructor IDs (${data.duplicate_ids.join(", ")}) and recheck the pool.`;
      case "database_unavailable": return "Saved profiles unavailable. Restore database access and recheck the pool before matching.";
      case "references_unavailable": return "Check personality colors and instructor styles in Data & settings, then recheck the pool.";
      case "empty_database": return `Database empty. Import the missing IDs (${data.missing_ids.join(", ")}) in Manage Instructors and complete their profiles.`;
      case "csv_needs_profiles": return "CSV mode requires names, colors, styles and qualifications. Turn on saved profiles for this ID list or select a full-profile CSV.";
      case "complete":
      case "needs_completion": {
        const group = (ids, label) => `${ids.length} ${label}${ids.length ? ` (${ids.join(", ")})` : ""}`;
        const summary = [
          ...(saved ? [] : ["CSV profiles"]),
          `${data.selected_ids.length} selected`,
          group(data.complete_ids, "complete"),
          ...(saved ? [group(data.missing_ids, "missing")] : []),
          group(data.incomplete_ids, "incomplete"),
        ].join(" · ");
        if (data.status === "complete") return summary;
        return `${summary}. ${saved
          ? "In Manage Instructors, import missing IDs and complete names, colors, styles and qualifications."
          : "If you have the missing details, choose Edit instructor profiles to add them."} Until then they can teach only bookings whose needed permissions are confirmed, without a compatibility score if colors or styles are missing.`;
      }
      default: throw new Error("Unknown pool status");
    }
  }

  function showPoolError(message) {
    const meta = getRequiredElement("instructorsFileMeta");
    meta.classList.remove("valid");
    meta.classList.add("missing");
    meta.textContent = message;
    renderIncompleteInstructors(null);
  }

  async function refreshPoolReadiness(settings) {
    const request = ++poolRequest;
    const selected = settings.last_selected_files?.instructors;
    showSourceSelection("instructors", Boolean(selected), "instructorsResetButton");
    const usingDb = Boolean(settings.use_db_instructors);
    const meta = getRequiredElement("instructorsFileMeta");
    const toggle = getRequiredElement("useDbInstructorsToggle");
    toggle.checked = usingDb;
    const label = settings.source_readiness?.sources?.instructors?.synthetic ? "Synthetic demo · " : "";
    const prefix = selected ? `${label}${getFileNameFromPath(selected)} · ` : "";
    meta.classList.remove("missing", "valid");
    meta.textContent = `${prefix}Checking instructor pool…`;
    renderIncompleteInstructors(null);
    getRequiredElement("instructorsBrowseButton").textContent = selected ? "Change file" : "Select file";
    document.getElementById("instructorsStylesColorsEditButton")?.classList.toggle("hidden", usingDb || !selected);
    document.getElementById("instructorsDbEditorHint")?.classList.toggle("hidden", !usingDb);
    try {
      const response = await fetch("/api/instructors/pool-readiness", { cache: "no-store" });
      const data = await response.json();
      if (request !== poolRequest) return;
      if (!response.ok || !data.ok || data.mode !== (usingDb ? "database" : "csv")) {
        throw new Error("Could not verify pool");
      }
      const demoPool = data.status === "demo_pool" && settings.source_readiness?.sources?.instructors?.synthetic;
      meta.textContent = demoPool
        ? prefix + "Use this file only with demo bookings."
        : prefix + poolMessage(data);
      if (!demoPool && data.status !== "no_pool") {
        meta.classList.add(data.status === "complete" ? "valid" : "missing");
      }
      renderIncompleteInstructors(data);
    } catch {
      if (request !== poolRequest) return;
      showPoolError(`${prefix}Could not check instructor profiles. Recheck the pool before matching.`);
    }
  }

  async function loadReferenceTableOptions(purpose, labelField) {
    const result = await postJson("/api/reference_table/load", { purpose });
    const items = Array.isArray(result?.items) ? result.items : [];
    return items
      .map((item) => ({
        id: String(item?.id ?? ""),
        name: String(item?.fields?.[labelField] || item?.id || "") + (item.retired ? " (retired)" : ""),
        retired: Boolean(item.retired),
      }))
      .filter((item) => item.id !== "");
  }

  async function refreshUiFromHost(existingSettings = null) {
    const request = ++sourceRequest;
    updateGenerateEnabled(null);
    const settings = existingSettings ?? await getSettingsFromHost();
    if (request !== sourceRequest) return settings;
    renderOneFile(settings, "classes", "classesFileMeta", "classesBrowseButton");
    renderOneFile(settings, "swimmers", "swimmersFileMeta", "swimmersBrowseButton");
    renderOneFile(settings, 'historical_pairings', 'historyFileMeta', 'historyBrowseButton');
    window.AquaHistory?.sync(settings);
    const poolCheck = refreshPoolReadiness(settings);
    renderOneFile(settings, "swimmer_type_color_rankings", "swimmerTypeColorRankingsFileMeta", "swimmerTypeColorRankingsBrowseButton");
    renderOneFile(settings, "swimmer_type_style_rankings", "swimmerTypeStyleRankingsFileMeta", "swimmerTypeStyleRankingsBrowseButton");
    renderOneFile(settings, "personality_colors", "personalityColorsFileMeta", "personalityColorsBrowseButton");
    renderOneFile(settings, "instructor_styles", "instructorStylesFileMeta", "instructorStylesBrowseButton");
    renderOneFile(settings, "swimmer_types", "swimmerTypesFileMeta", "swimmerTypesBrowseButton");
    await poolCheck;
    if (request === sourceRequest) updateGenerateEnabled(settings);
    return settings;
  }

  function wireBrowse(purposeKey, buttonId) {
    getRequiredElement(buttonId).addEventListener("click", async () => {
      const output = document.getElementById("output");
      const result = await safePickFile(purposeKey);
      if (result?.busy || result?.cancelled) return;
      if (result?.ok) window.showJackrabbitEvidence?.(result);
      if (result?.review_only) return;
      if (!result?.ok && output) {
        output.textContent = `Pick failed for "${purposeKey}".\n\n${JSON.stringify(result, null, 2)}`;
      }
      if (result?.ok && ["classes", "historical_pairings"].includes(purposeKey)) window.AquaHistory?.reset();
      await refreshUiFromHost();
    });
  }

  function wireAction(url, purposeKey, buttonId) {
    getRequiredElement(buttonId).addEventListener("click", async () => {
      const output = document.getElementById("output");
      const result = await postJson(url, { purpose: purposeKey });
      if (!result?.ok && output) {
        output.textContent = `Action failed: ${url}\n\n${JSON.stringify(result, null, 2)}`;
      }
      if (result?.ok && ["classes", "historical_pairings"].includes(purposeKey)) window.AquaHistory?.reset();
      await refreshUiFromHost();
      if (result?.ok && purposeKey === "historical_pairings") window.AquaHistory?.none();
    });
  }

  function wireFileControls() {
    document.getElementById("sourcesRecheckButton")?.addEventListener("click", () => refreshUiFromHost());
    wireBrowse("classes", "classesBrowseButton");
    wireBrowse('historical_pairings', 'historyBrowseButton');
    wireAction('/api/clear_file', 'historical_pairings', 'historyClearButton');
    wireAction("/api/clear_file", "classes", "classesClearButton");
    wireBrowse("swimmers", "swimmersBrowseButton");
    wireAction("/api/clear_file", "swimmers", "swimmersResetButton");
    wireBrowse("instructors", "instructorsBrowseButton");
    wireAction("/api/clear_file", "instructors", "instructorsResetButton");
    document.getElementById("instructorsRecheckButton")?.addEventListener("click", () => refreshUiFromHost());
    document.getElementById("instructor-editor-modal")?.addEventListener("close", () => refreshUiFromHost());
    document.getElementById("instructor-style-color-editor-modal")?.addEventListener("close", () => refreshUiFromHost());

    for (const [purpose, browseId, resetId] of [
      ["swimmer_type_color_rankings", "swimmerTypeColorRankingsBrowseButton", "swimmerTypeColorRankingsResetButton"],
      ["swimmer_type_style_rankings", "swimmerTypeStyleRankingsBrowseButton", "swimmerTypeStyleRankingsResetButton"],
      ["personality_colors", "personalityColorsBrowseButton", "personalityColorsResetButton"],
      ["instructor_styles", "instructorStylesBrowseButton", "instructorStylesResetButton"],
      ["swimmer_types", "swimmerTypesBrowseButton", "swimmerTypesResetButton"],
    ]) {
      wireBrowse(purpose, browseId);
      wireAction("/api/reset_file", purpose, resetId);
    }
  }

  function wireInstructorsSourceToggle() {
    const toggle = document.getElementById("useDbInstructorsToggle");
    if (!toggle) return;
    toggle.addEventListener("change", async () => {
      const enabled = toggle.checked;
      toggle.disabled = true;
      ++poolRequest;
      let saved = false;
      try {
        const response = await fetch("/api/settings/use_db_instructors", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ enabled }),
          cache: "no-store",
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok || !data?.ok) {
          toggle.checked = !enabled;
          showPoolError(enabled && response.status === 400
            ? "Database empty. CSV mode is still on. Import profiles in Manage Instructors and try again."
            : "Could not switch instructor sources. Check database access and try again.");
          document.getElementById("instructorsDbEditorHint")?.classList.remove("hidden");
          return;
        }
        saved = true;
        await refreshUiFromHost();
      } catch {
        toggle.checked = saved ? enabled : !enabled;
        showPoolError("Cannot confirm the current instructor source. Reload before matching.");
      } finally {
        toggle.disabled = false;
      }
    });
  }

  function wireSettingsFiles({ setGenerateEnabled }) {
    updateGenerateEnabled = setGenerateEnabled;
    wireFileControls();
    wireInstructorsSourceToggle();
  }

  window.AquaSettingsFiles = Object.freeze({
    wireSettingsFiles,
    getFileNameFromPath,
    getSettingsFromHost,
    postJson,
    loadReferenceTableOptions,
    missingProfileFields,
    describeMissingFields,
    refreshUiFromHost,
  });
})();
