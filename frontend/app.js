const THEME_KEY = "aqua_theme"; // "dark" | "light"
// Operator name — lightweight change attribution (no auth; app runs on a trusted LAN).
// Stored per-browser and sent with mutating requests so the DB records who changed what.
const OPERATOR_NAME_KEY = "aqua_operator_name";

function getOperatorName() {
  try {
    return (localStorage.getItem(OPERATOR_NAME_KEY) || "").trim();
  } catch {
    return "";
  }
}
const esc = window.AquaUi.escapeHtml;
const formatConfidence = window.AquaUi.formatConfidence;

function setExplainabilityAvailable(isAvailable) {
  const link = document.getElementById("explainabilityNavLink");
  if (!link) return;
  link.setAttribute("aria-disabled", String(!Boolean(isAvailable)));
}

function setResultsAvailable(isAvailable) {
  const link = document.getElementById("resultsNavLink");
  if (!link) return;
  link.setAttribute("aria-disabled", String(!Boolean(isAvailable)));
}

const WORKSPACE_VIEW_CONFIG = Object.freeze({
  matching: { hash: "#matchingView", eyebrow: "Operator workspace", title: "Swimmer matching", documentTitle: "Matching | Aqua Essence", navId: "matchingNavLink" },
  results: { hash: "#results-section", eyebrow: "Latest matching run", title: "Matching results", documentTitle: "Results | Aqua Essence", navId: "resultsNavLink" },
  data: { hash: "#advancedSection", eyebrow: "Operator workspace", title: "Data & settings", documentTitle: "Data & settings | Aqua Essence", navId: "dataSettingsNavLink" },
});

function preferredScrollBehavior() {
  return window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches ? "auto" : "smooth";
}

function showWorkspaceView(viewName, { updateHash = true, focusHeading = true } = {}) {
  const config = WORKSPACE_VIEW_CONFIG[viewName];
  if (!config) return false;

  const resultsLink = document.getElementById("resultsNavLink");
  if (viewName === "results" && resultsLink?.getAttribute("aria-disabled") === "true") return false;

  const feedback = document.getElementById("generationFeedback");
  const feedbackSlot = document.getElementById(`${viewName}GenerationFeedback`);
  if (feedback && feedbackSlot && feedback.parentElement !== feedbackSlot) feedbackSlot.append(feedback);

  document.querySelectorAll("[data-workspace-view]").forEach((view) => {
    view.hidden = view.dataset.workspaceView !== viewName;
  });

  Object.values(WORKSPACE_VIEW_CONFIG).forEach((entry) => {
    const link = document.getElementById(entry.navId);
    if (!link) return;
    const isCurrent = entry.navId === config.navId;
    link.classList.toggle("active", isCurrent);
    if (isCurrent) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });

  const contextEyebrow = document.getElementById("workspaceContextEyebrow");
  const contextTitle = document.getElementById("workspaceContextTitle");
  if (contextEyebrow) contextEyebrow.textContent = config.eyebrow;
  if (contextTitle) contextTitle.textContent = config.title;
  document.title = config.documentTitle;

  if (viewName === "data") {
    const advancedSection = document.getElementById("advancedSection");
    if (advancedSection) advancedSection.open = true;
  }

  if (updateHash) window.history.replaceState(null, "", config.hash);
  window.scrollTo({ top: 0, behavior: preferredScrollBehavior() });
  if (focusHeading) {
    const activeView = document.querySelector(`[data-workspace-view="${viewName}"]`);
    const heading = activeView?.querySelector("h1");
    if (heading) {
      heading.tabIndex = -1;
      window.setTimeout(() => heading.focus({ preventScroll: true }), 0);
    }
  }
  return true;
}

function focusSettingsPanel(hash) {
  const panel = document.getElementById(hash.slice(1));
  if (!panel?.classList.contains("settings-panel")) return;
  const heading = panel.querySelector("h2");
  heading.tabIndex = -1;
  heading.focus({ preventScroll: true });
  panel.scrollIntoView({ behavior: preferredScrollBehavior(), block: "start" });
}

function syncWorkspaceViewFromHash() {
  const hash = window.location.hash;
  if (hash === "#advancedSection" || hash.startsWith("#settings-")) {
    showWorkspaceView("data", { updateHash: false, focusHeading: false });
    if (hash.startsWith("#settings-")) {
      window.setTimeout(() => focusSettingsPanel(hash), 0);
    }
    return;
  }
  if (hash === "#results-section" && showWorkspaceView("results", { updateHash: false, focusHeading: false })) return;
  showWorkspaceView("matching", { updateHash: false, focusHeading: false });
}

function wireProductNavigation() {
  const explainabilityLink = document.getElementById("explainabilityNavLink");
  if (explainabilityLink) {
    explainabilityLink.addEventListener("click", (event) => {
      if (explainabilityLink.getAttribute("aria-disabled") === "true") event.preventDefault();
    });
  }

  const matchingLink = document.getElementById("matchingNavLink");
  matchingLink?.addEventListener("click", (event) => {
    event.preventDefault();
    showWorkspaceView("matching");
  });

  const resultsLink = document.getElementById("resultsNavLink");
  resultsLink?.addEventListener("click", (event) => {
    event.preventDefault();
    showWorkspaceView("results");
  });

  const dataSettingsLink = document.getElementById("dataSettingsNavLink");
  dataSettingsLink?.addEventListener("click", (event) => {
    event.preventDefault();
    showWorkspaceView("data");
  });

  document.querySelectorAll('a[href^="#settings-"]').forEach(link => {
    link.addEventListener("click", event => {
      event.preventDefault();
      showWorkspaceView("data", { updateHash: false, focusHeading: false });
      window.history.replaceState(null, "", link.hash);
      focusSettingsPanel(link.hash);
    });
  });
  document.getElementById("returnToMatching")?.addEventListener("click", event => {
    event.preventDefault();
    showWorkspaceView("matching");
  });
  syncWorkspaceViewFromHash();
}

function setReopenPdfButton(pdfUrl) {
  const btn = document.getElementById("reopenPdfButton");
  if (!btn) return;

  if (pdfUrl) {
    btn.classList.remove("hidden");
    btn.onclick = () => downloadFile(pdfUrl, "matching_report.pdf");
  } else {
    btn.classList.add("hidden");
    btn.onclick = null;
  }
}

function downloadFile(url, filename) {
  if (!url) return;
  const anchor = document.createElement("a");
  anchor.href = url;
  let suggestedName = filename || "";
  if (!suggestedName) {
    try {
      suggestedName = decodeURIComponent(new URL(url, window.location.href).pathname.split("/").pop() || "");
    } catch {
      suggestedName = "";
    }
  }
  if (/^[^/\\]+\.(csv|pdf)$/i.test(suggestedName)) anchor.download = suggestedName;
  anchor.rel = "noopener";
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
}

function applyTheme(theme) {
  const t = theme === "light" ? "light" : "dark";
  document.documentElement.setAttribute("data-theme", t);

  const text = document.getElementById("themeText");
  if (text) text.textContent = t === "light" ? "Dark mode" : "Light mode";

  const toggle = document.getElementById("themeToggle");
  if (toggle) toggle.setAttribute("aria-label", t === "light" ? "Switch to dark mode" : "Switch to light mode");
}

function loadInitialTheme() {
  const saved = localStorage.getItem(THEME_KEY);
  if (saved === "light" || saved === "dark") return saved;

  // default to OS preference
  const prefersLight = window.matchMedia?.("(prefers-color-scheme: light)")?.matches;
  return prefersLight ? "light" : "dark";
}

function toggleTheme() {
  const current = document.documentElement.getAttribute("data-theme") || "dark";
  const next = current === "light" ? "dark" : "light";
  localStorage.setItem(THEME_KEY, next);
  applyTheme(next);
}

async function updateHostStatusIndicator() {
  const statusDot = getElementByIdOrThrow("hostStatusDot");
  const statusText = getElementByIdOrThrow("hostStatusText");

  try {
    const response = await fetch("/api/health", { cache: "no-store" });
    if (response.ok) {
      statusDot.style.background = "";
      statusDot.classList.add("online");
      statusText.textContent = "Host: online";
      return;
    }
    statusDot.classList.remove("online");
    statusDot.style.background = "var(--danger)";
    statusText.textContent = "Host: error";
  } catch {
    statusDot.classList.remove("online");
    statusDot.style.background = "var(--danger)";
    statusText.textContent = "Host: offline";
  }
}

function getElementByIdOrThrow(element_id) {
  const element = document.getElementById(element_id);
  if (!element) throw new Error(`Missing element with id="${element_id}"`);
  return element;
}

async function loadLatestGeneratedResult() {
  try {
    const response = await fetch("/api/latest_generation_result", { cache: "no-store" });
    if (!response.ok) return;

    const result = await response.json().catch(() => null);
    if (!result?.ok || !result?.has_result || !result.summary) return;

    const output = document.getElementById("output");
    const s = result.summary ?? {};
    const diagnosticsHtml = renderImportDiagnosticsHtml(result.import_diagnostics);
    const warningsHtml = renderGenerateWarningsHtml(result.warnings);
    if (output) {
      if (diagnosticsHtml || warningsHtml) {
        const assigned = s.assigned_swimmers ?? "?";
        const classes = s.classes ?? "?";
        output.classList.remove("hidden");
        output.innerHTML =
          `<div class="status-success"><span class="status-icon" aria-hidden="true">\u2713</span><span>${esc(String(assigned))} swimmers matched across ${esc(String(classes))} classes</span></div>` +
          diagnosticsHtml +
          warningsHtml;
      } else {
        output.innerHTML = "";
        output.classList.add("hidden");
      }
    }

    renderResults(result);
    // A request started before startup recovery finished owns the indicator.
    if (!generationInProgress) setMatchingWorkflowState("recovered");
  } catch {
    // Leave the page in its normal empty state if no previous result is available.
  }
}

function setDownloadFilledClassesButton(fileUrl) {
  const btn = document.getElementById("downloadFilledClassesButton");
  if (!btn) return;

  if (fileUrl) {
    btn.classList.remove("hidden");
    btn.onclick = () => downloadFile(fileUrl);
  } else {
    btn.classList.add("hidden");
    btn.onclick = null;
  }
}

async function initializeUserInterface() {
  const settingsFiles = window.AquaSettingsFiles;

  wireProductNavigation();
  window.AquaProfileDrawer.wireProfileDrawer();
  settingsFiles.wireSettingsFiles({ setGenerateEnabled });

  // Profiles in the selected instructor file (see instructor_file_editor.js).
  window.AquaInstructorFileEditor.wireInstructorFileEditor({
    postJson: settingsFiles.postJson,
    describeMissingFields: settingsFiles.describeMissingFields,
    missingProfileFields: settingsFiles.missingProfileFields,
    esc,
  });

  const settings = await settingsFiles.getSettingsFromHost();
  await Promise.all([
    settingsFiles.refreshUiFromHost(settings),
    loadLatestGeneratedResult(),
  ]);
  document.querySelectorAll('a[href^="#settings-"]').forEach(link => {
    link.addEventListener("click", event => {
      event.preventDefault();
      showWorkspaceView("data", { updateHash: false, focusHeading: false });
      window.history.replaceState(null, "", link.hash);
      focusSettingsPanel(link.hash);
    });
  });
  document.getElementById("returnToMatching")?.addEventListener("click", event => {
    event.preventDefault();
    showWorkspaceView("matching");
  });
  syncWorkspaceViewFromHash();

  // Historical pairings — session selector (see session_selector.js)
  initSessionSelector(settings);

  // Operator name (change attribution) — persisted per-browser
  (() => {
    const input = document.getElementById("operatorNameInput");
    if (!input) return;
    input.value = getOperatorName();
    input.addEventListener("input", () => {
      try {
        localStorage.setItem(OPERATOR_NAME_KEY, input.value.trim());
      } catch { /* private mode — attribution just won't persist */ }
    });
  })();

  // Jackrabbit pairings CSV upload (see session_selector.js)
  initJackrabbitPairingsUpload();

  window.AquaReferenceEditors.wireReferenceEditors({
    postJson: settingsFiles.postJson,
    getFileNameFromPath: settingsFiles.getFileNameFromPath,
    refreshUi: settingsFiles.refreshUiFromHost,
  });
  // Manage Instructors editor + import review wiring (see instructor_editor.js)
  wireInstructorEditor();

  // Generate button (see generate_flow.js)
  wireGenerateFlow();


}

async function sendUserInterfaceHeartbeat() {
  try {
    await fetch("/api/heartbeat", { method: "POST", cache: "no-store" });
  } catch {
    // ignore
  }
}


document.addEventListener("DOMContentLoaded", () => {
  // set theme ASAP
  applyTheme(loadInitialTheme());

  const themeToggle = document.getElementById("themeToggle");
  if (themeToggle) themeToggle.addEventListener("click", toggleTheme);

  // Do NOT call POST /api/shutdown from pagehide: that event fires on any
  // same-tab navigation (including to /xai/), which kills the server.
  // The heartbeat watchdog handles server lifecycle instead.
  void sendUserInterfaceHeartbeat();
  void updateHostStatusIndicator();
  setInterval(() => void sendUserInterfaceHeartbeat(), 10000);
  setInterval(() => void updateHostStatusIndicator(), 5000);

  void initializeUserInterface().catch((e) => {
    getElementByIdOrThrow("output").textContent = String(e);
  });
});
