/* === XAI Dashboard v2 === */

// ==================== STATE ====================
const state = {
  view: 'overview',         // 'overview' | 'explorer'
  matches: [],               // all matches from API
  unassigned: [],             // unassigned swimmers
  summary: {},                // summary stats
  explorerMode: 'table',     // 'table' | 'cards'
  filters: { search: '', type: '', format: '', flaggedOnly: false },
  sortCol: 'idx',
  sortAsc: true,
};

const charts = {};  // Chart.js instances keyed by name
let _overviewRequest = null;
let _detailRequest = null;
let _currentMatchData = null;  // stored for audit modal
let _lastFocusedElement = null;
let _lastAuditFocusedElement = null;

const cache = {
  alternatives: {},      // keyed by match idx → cached alternatives response
};
const THEME_KEY = 'aqua_theme';

function applyDashboardTheme(theme) {
  const resolved = theme === 'light' ? 'light' : 'dark';
  document.documentElement.dataset.theme = resolved;
  const button = document.getElementById('xai-theme-toggle');
  if (button) {
    const nextTheme = resolved === 'dark' ? 'light' : 'dark';
    button.textContent = `${nextTheme[0].toUpperCase()}${nextTheme.slice(1)} mode`;
    button.setAttribute('aria-label', `Switch to ${nextTheme} mode`);
  }
  updateChartTheme(resolved);
}

function loadDashboardTheme() {
  const saved = localStorage.getItem(THEME_KEY);
  if (saved === 'light' || saved === 'dark') return saved;
  return window.matchMedia?.('(prefers-color-scheme: light)')?.matches ? 'light' : 'dark';
}

function updateChartTheme(theme) {
  const isLight = theme === 'light';
  if (Chart.defaults.font) Chart.defaults.font.family = 'Inter, system-ui, sans-serif';
  Chart.defaults.color = isLight ? '#556070' : '#a6b0c3';
  Chart.defaults.borderColor = isLight ? 'rgba(20, 24, 33, 0.12)' : 'rgba(255, 255, 255, 0.1)';
  Object.values(charts).forEach(chart => chart.update('none'));
}

applyDashboardTheme(loadDashboardTheme());

// ==================== CHART DEFAULTS ====================
const escapeHtml = window.AquaUi.escapeHtml;

const FLAG_TITLE_OVERRIDES = {
  non_response_swimmer_type: 'Default swimmer type used',
  default_instructor_profile: 'Default instructor profile used',
};

function resolveFlagTitle(code, fallbackTitle) {
  if (code && FLAG_TITLE_OVERRIDES[code]) return FLAG_TITLE_OVERRIDES[code];
  return fallbackTitle || code || 'Review flag';
}

// ==================== ERROR DISPLAY ====================
function showError(message) {
  let banner = document.getElementById('error-banner');
  if (!banner) {
    banner = document.createElement('div');
    banner.id = 'error-banner';
    banner.style.cssText = 'position:fixed;top:0;left:0;right:0;padding:12px 20px;background:#dc2626;color:#fff;z-index:9999;text-align:center;font-weight:500;cursor:pointer;';
    banner.title = 'Click to dismiss';
    banner.onclick = () => banner.remove();
    document.body.prepend(banner);
  }
  banner.textContent = message;
  setTimeout(() => { if (banner.parentNode) banner.remove(); }, 8000);
}

function showLoading(container) {
  if (!container) return;
  const overlay = document.createElement('div');
  overlay.className = 'loading-overlay';
  overlay.innerHTML = '<div class="loading-spinner"></div>';
  container.style.position = 'relative';
  container.appendChild(overlay);
}

function hideLoading(container) {
  if (!container) return;
  container.querySelectorAll('.loading-overlay').forEach(el => el.remove());
}

// ==================== API HELPERS ====================
async function api(path) {
  const resp = await fetch(path, { cache: 'no-store' });
  if (!resp.ok) {
    const body = await resp.json().catch(() => null);
    const error = new Error(body?.detail || `API ${path} returned ${resp.status}`);
    error.detail = body?.detail;
    throw error;
  }
  return resp.json();
}

async function apiPost(path, body) {
  const resp = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  if (!resp.ok) throw new Error(`API ${path} returned ${resp.status}`);
  return resp.json();
}

// ==================== CHART HELPERS ====================
function destroyChart(key) {
  if (charts[key]) { charts[key].destroy(); delete charts[key]; }
}

function weakestScore(match) {
  const scores = match?.member_review?.map(m => m.score).filter(Number.isFinite);
  return scores?.length ? Math.min(...scores) : match?.compatibility_score;
}

function compatibilityColor(conf) {
  if (conf == null) return '#cbd5e1';
  if (conf >= 70) return '#4ade80';
  if (conf >= 50) return '#fbbf24';
  return '#ef4444';
}

function personName(obj) {
  if (!obj) return null;
  if (obj.first_name || obj.last_name) return `${obj.first_name || ''} ${obj.last_name || ''}`.trim();
  return obj.name || null;
}

function getSwimmerLabel(match) {
  if (match.type === 'pair') {
    const s1 = match.swimmer_1_name || personName(match.swimmer_1) || match.swimmer_1_id;
    const s2 = match.swimmer_2_name || personName(match.swimmer_2) || match.swimmer_2_id;
    return `${s1} & ${s2}`;
  }
  return match.swimmer_name || personName(match.swimmer) || match.swimmer_id || '—';
}

function hasReviewFlags(match) {
  if (!match) return false;
  if (Array.isArray(match.flags) && match.flags.length > 0) return true;
  if (Array.isArray(match.flag_codes) && match.flag_codes.length > 0) return true;
  const severity = String(match.review_severity || '').toLowerCase();
  if (severity && severity !== 'none') return true;
  return (match.review_label && match.review_label !== 'Good match') || Boolean(match.continuity_dispute);
}

function getReviewFlags(match) {
  if (!match) return [];
  if (Array.isArray(match.flags) && match.flags.length > 0) {
    return match.flags.map(flag => ({
      code: flag.code || '',
      title: resolveFlagTitle(flag.code || '', flag.title || ''),
      description: flag.description || '',
      severity: String(flag.severity || match.review_severity || 'review').toLowerCase(),
      reviewAction: flag.review_action_label || flag.review_action || match.review_action || '',
    }));
  }
  if (Array.isArray(match.flag_codes) && match.flag_codes.length > 0) {
    return match.flag_codes.map(code => ({
      code,
      title: resolveFlagTitle(
        code,
        String(code || 'Review flag')
          .replace(/_/g, ' ')
          .replace(/\b\w/g, c => c.toUpperCase())
      ),
      description: match.flag_summary || '',
      severity: String(match.review_severity || 'review').toLowerCase(),
      reviewAction: match.review_action || '',
    }));
  }
  return [];
}

function getFlagReasonText(match) {
  const reasons = [];
  if (match?.review_label && match.review_label !== 'Good match') reasons.push(match.review_label);
  if (match?.continuity_dispute) reasons.push('Continuity dispute');
  getReviewFlags(match).forEach(flag => {
    if (flag.title && !reasons.includes(flag.title)) reasons.push(flag.title);
  });
  if (reasons.length === 0 && match?.flag_summary) reasons.push(match.flag_summary);
  return reasons.join(', ');
}

function collectFlaggedMatches(matches, fallbackFlagged = []) {
  const byIdx = new Map();

  fallbackFlagged.forEach(item => {
    if (item && Number.isInteger(item.idx)) byIdx.set(item.idx, item);
  });

  matches.forEach((match, idx) => {
    if (!hasReviewFlags(match)) return;

    byIdx.set(idx, {
      idx,
      swimmer_name: getSwimmerLabel(match),
      instructor_name: match.instructor_name || match.instructor_id || '—',
      review_label: match.review_label,
      flag_reason: getFlagReasonText(match) || 'Review flag',
      review_severity: String(match.review_severity || '').toLowerCase() || 'review',
    });
  });

  return [...byIdx.values()].sort((a, b) => a.idx - b.idx);
}

function renderDetailFlags(match) {
  const flagsSection = document.getElementById('detail-flags');
  const flagsList = document.getElementById('detail-flags-list');
  if (!flagsSection || !flagsList) return;

  const flags = getReviewFlags(match);
  for (const member of match?.member_review || []) {
    if (!member.action) continue;
    flags.push({title: member.swimmer_id + ' · ' + member.label, severity: 'review',
      description: member.score == null ? 'No measured compatibility' : member.score.toFixed(1) + '% compatibility',
      reviewAction: member.action});
  }
  flagsList.innerHTML = '';
  if (flags.length === 0) {
    flagsSection.classList.add('hidden');
    return;
  }

  flags.forEach(flag => {
    const severity = flag.severity || 'review';
    const card = document.createElement('div');
    card.className = `detail-flag-card flag-${severity}`;
    card.innerHTML = `
      <div class="detail-flag-header">
        <div class="detail-flag-title">${escapeHtml(flag.title || 'Review flag')}</div>
        <div class="detail-flag-severity">${escapeHtml(severity)}</div>
      </div>
      ${flag.description ? `<div class="detail-flag-description">${escapeHtml(flag.description)}</div>` : ''}
      ${flag.reviewAction ? `<div class="detail-flag-action">Action: ${escapeHtml(flag.reviewAction)}</div>` : ''}
      ${flag.code ? `<div class="detail-flag-code">${escapeHtml(flag.code)}</div>` : ''}
    `;
    flagsList.appendChild(card);
  });

  flagsSection.classList.remove('hidden');
}

// ==================== NAVIGATION ====================
function showView(viewId) {
  document.querySelectorAll('main > section').forEach(s => s.classList.add('hidden'));
  const target = document.getElementById('view-' + viewId);
  if (target) target.classList.remove('hidden');

  document.querySelectorAll('.tab').forEach(t => {
    t.tabIndex = -1;
    t.classList.remove('active');
    t.setAttribute('aria-selected', 'false');
  });
  const tab = document.querySelector(`.tab[data-view="${viewId}"]`);
  if (tab) {
    tab.tabIndex = 0;
    tab.classList.add('active');
    tab.setAttribute('aria-selected', 'true');
  }

  state.view = viewId;
  history.replaceState(null, '', `#${viewId}`);

  if (viewId === 'overview') void loadOverview();
  if (viewId === 'explorer') {
    if (state.matches.length === 0) void loadOverview();
    else renderExplorer();
  }
}

let reviewOrder = [];
let reviewPosition = -1;

function showDecision(position) {
  if (position < 0 || position >= reviewOrder.length) return;
  reviewPosition = position;
  const previous = document.getElementById('previous-decision');
  const next = document.getElementById('next-decision');
  const focused = document.activeElement;
  document.getElementById('decision-navigation').hidden = reviewOrder.length < 2;
  document.getElementById('decision-position').textContent = `${position + 1} of ${reviewOrder.length}`;
  previous.disabled = position === 0;
  next.disabled = position === reviewOrder.length - 1;
  if (focused === previous && previous.disabled) next.focus();
  if (focused === next && next.disabled) previous.focus();
  document.getElementById('detail-panel').scrollTop = 0;
  return loadMatchDetail(reviewOrder[position]);
}

function setReviewOpen(open) {
  document.querySelectorAll('.app-sidebar, .xai-header-shell, #main-content').forEach(node => {
    node.inert = open;
  });
  document.getElementById('detail-panel').inert = !open;
}

function openDetailPanel(idx, order = getFilteredMatches().map(match => match._idx)) {
  _lastFocusedElement = document.activeElement;
  reviewOrder = order.includes(idx) ? order : [idx];
  setReviewOpen(true);
  const detail = showDecision(reviewOrder.indexOf(idx));
  document.getElementById('detail-panel').classList.remove('hidden');
  document.getElementById('panel-backdrop').classList.remove('hidden');
  document.getElementById('btn-close-panel').focus();
  return detail;
}

function closeDetailPanel() {
  reviewOrder = [];
  setReviewOpen(false);
  _detailRequest = null;
  document.getElementById('detail-panel').classList.add('hidden');
  document.getElementById('panel-backdrop').classList.add('hidden');
  resetMatchDetail();
  if (_lastFocusedElement instanceof HTMLElement) _lastFocusedElement.focus();
  _lastFocusedElement = null;
}

// ==================== HEARTBEAT ====================
// Keep the FastAPI server alive while the XAI dashboard is open.
// Without this, the server's 120-second watchdog kills the process because
// heartbeats only came from app.js (which is not loaded on /xai/ pages).
async function sendXaiHeartbeat() {
  try {
    await fetch('/api/heartbeat', { method: 'POST', cache: 'no-store' });
  } catch {
    // ignore — server may not be up yet
  }
}

// ==================== INIT ====================
document.addEventListener('DOMContentLoaded', () => {
  applyDashboardTheme(loadDashboardTheme());
  document.getElementById('xai-theme-toggle').onclick = () => {
    const current = document.documentElement.dataset.theme || 'dark';
    const next = current === 'dark' ? 'light' : 'dark';
    localStorage.setItem(THEME_KEY, next);
    applyDashboardTheme(next);
  };

  // Heartbeat: fire immediately then every 10 s
  void sendXaiHeartbeat();
  setInterval(() => void sendXaiHeartbeat(), 10000);

  // Tab navigation
  const tabs = Array.from(document.querySelectorAll('.tab'));
  tabs.forEach((tab, index) => {
    tab.onkeydown = event => {
      const positions = {
        ArrowRight: (index + 1) % tabs.length,
        ArrowLeft: (index + tabs.length - 1) % tabs.length,
        Home: 0,
        End: tabs.length - 1,
      };
      const target = tabs[positions[event.key]];
      if (!target) return;
      event.preventDefault();
      target.focus();
      target.click();
    };
    tab.onclick = () => showView(tab.dataset.view);
  });

  document.getElementById('btn-review-all').onclick = () => {
    clearExplorerFilters();
    showView('explorer');
    document.getElementById('explorerTab').focus();
  };
  document.getElementById('btn-review-flagged').onclick = () => {
    clearExplorerFilters();
    state.filters.flaggedOnly = true;
    syncExplorerControls();
    showView('explorer');
    document.getElementById('explorerTab').focus();
  };

  // Close detail panel
  document.getElementById('previous-decision').onclick = () => showDecision(reviewPosition - 1);
  document.getElementById('next-decision').onclick = () => showDecision(reviewPosition + 1);
  document.getElementById('btn-close-panel').onclick = closeDetailPanel;
  document.getElementById('panel-backdrop').onclick = closeDetailPanel;

  // Close audit modal
  document.getElementById('btn-close-audit').onclick = closeAuditModal;
  document.getElementById('audit-backdrop').onclick = closeAuditModal;

  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') {
      const auditIsOpen = !document.getElementById('audit-modal').classList.contains('hidden');
      if (auditIsOpen) closeAuditModal();
      else closeDetailPanel();
    }
  });

  // Reload button
  document.getElementById('btn-reload').onclick = async () => {
    await apiPost('/xai/api/reload', {});
    await loadOverview();
  };

  // Filter inputs (wired in explorer section)
  wireExplorerFilters();

  // Load the requested review surface while keeping data fresh.
  showView(location.hash === '#explorer' ? 'explorer' : 'overview');
});

window.addEventListener('pageshow', event => {
  if (!event.persisted) return; // Initial load is handled by DOMContentLoaded.
  void loadOverview();
});

document.addEventListener('visibilitychange', () => {
  if (document.hidden) return;
  void loadOverview();
});

// ==================== OVERVIEW ====================
async function loadOverview() {
  const container = document.getElementById('view-overview');
  const request = Symbol();
  if (_overviewRequest === null) showLoading(container);
  _overviewRequest = request;
  try {
    const data = await api('/xai/api/overview');
    if (_overviewRequest !== request || !data.ok) return;
    const matchData = data.has_result ? await api('/xai/api/matches') : null;
    if (_overviewRequest !== request || (matchData && !matchData.ok)) return;

    // Match indices and their comparisons belong to the currently displayed list.
    closeDetailPanel();
    cache.alternatives = {};
    state.matches = matchData?.matches || [];
    state.unassigned = matchData?.unassigned || [];

    // A directly opened URL may have no completed run, even after restart.
    document.getElementById('analysis-status').textContent = data.has_result ? 'Analysis ready' : 'No matching result';
    document.getElementById('no-result').classList.toggle('hidden', data.has_result);
    document.querySelector('.tab-bar').classList.toggle('hidden', !data.has_result);
    document.querySelector('a[href="/#results-section"]').classList.toggle('hidden', !data.has_result);
    for (const view of ['overview', 'explorer']) {
      document.getElementById('view-' + view).classList.toggle('hidden', !data.has_result || view !== state.view);
    }
    if (!data.has_result) return;
    _renderOverview(data);
    buildFlaggedTable(collectFlaggedMatches(state.matches, data.flagged || []));
    if (state.view === 'explorer') renderExplorer();
  } catch (err) {
    if (_overviewRequest !== request) return;
    console.error('Failed to load overview:', err);
    showError('Failed to load overview data — is the server running?');
  } finally {
    if (_overviewRequest === request) {
      _overviewRequest = null;
      hideLoading(container);
    }
  }
}

function _renderOverview(data) {
  state.summary = data.summary || {};

  // Summary cards
  const s = data.summary || {};
  document.getElementById('stat-assigned').textContent = s.assigned_swimmers ?? '—';
  document.getElementById('stat-unassigned').textContent = s.unassigned_swimmers ?? '—';
  document.getElementById('stat-confidence').textContent =
    s.assessed_swimmers == null ? '—' : s.assessed_swimmers + ' / ' + s.assigned_swimmers;
  const scores = document.getElementById('stat-compatibility');
  scores.hidden = s.assessed_swimmers == null;
  scores.textContent = scores.hidden ? '' : [
    s.average_compatibility == null ? 'Insufficient information' : 'Average compatibility ' + s.average_compatibility.toFixed(1) + '%',
    s.assessed_swimmers + ' assessed', s.unassessed_swimmers + ' unassessed',
  ].join(' · ');
  const shortage = document.getElementById('stat-shortage');
  shortage.hidden = !s.shortage;
  shortage.textContent = s.shortage
    ? s.shortage.message + ' Selected ' + s.shortage.selected.join(', ') + '. Open ' + s.shortage.open.join(', ') + '.'
    : '';
  document.getElementById('stat-classes').textContent = s.classes ?? '—';



  // Type breakdown doughnut
  buildTypeChart(data.type_breakdown);
}

function buildTypeChart(breakdown) {
  if (!breakdown) return;
  const ctx = document.getElementById('chart-types');
  destroyChart('types');

  const VIEWS = {
    match_type: {
      labels: ['Pre-assigned', 'Continuity', 'Compatibility'],
      data: [breakdown['pre-assigned'] || 0, breakdown.continuity, breakdown.compatibility],
      colors: ['#f59e0b', '#3b82f6', '#a855f7'],
    },
    format: {
      labels: ['Individual', 'Pair'],
      data: [breakdown.individual, breakdown.pair],
      colors: ['#06b6d4', '#f97316'],
    },
  };

  const activeView = () => {
    const sel = document.getElementById('chart-types-dim');
    return VIEWS[sel ? sel.value : 'match_type'];
  };

  const initial = activeView();
  charts.types = new Chart(ctx, {
    type: 'doughnut',
    data: {
      labels: initial.labels,
      datasets: [{ data: initial.data, backgroundColor: initial.colors }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { position: 'bottom' } },
    },
  });

  // Wire dropdown — swap data in-place, no chart rebuild
  const chart = charts.types;
  const sel = document.getElementById('chart-types-dim');
  if (sel) {
    sel.onchange = () => {
      const v = activeView();
      chart.data.labels = v.labels;
      chart.data.datasets[0].data = v.data;
      chart.data.datasets[0].backgroundColor = v.colors;
      chart.update();
    };
  }
}

function buildFlaggedTable(flagged) {
  const tbody = document.querySelector('#flagged-table tbody');
  const emptyMsg = document.getElementById('flagged-empty');
  const badge = document.getElementById('flagged-count');
  const reviewButton = document.getElementById('btn-review-flagged');

  tbody.innerHTML = '';
  badge.textContent = flagged.length;
  reviewButton.disabled = flagged.length === 0;
  reviewButton.setAttribute('aria-disabled', flagged.length === 0 ? 'true' : 'false');

  if (flagged.length === 0) {
    emptyMsg.style.display = '';
    document.getElementById('flagged-table').style.display = 'none';
    return;
  }
  emptyMsg.style.display = 'none';
  document.getElementById('flagged-table').style.display = '';

  const order = flagged.map(item => item.idx);
  flagged.forEach(f => {
    const tr = document.createElement('tr');
    tr.className = 'clickable-row';
    tr.onclick = () => openDetailPanel(f.idx, order);
    tr.tabIndex = 0;
    tr.setAttribute('role', 'button');
    tr.setAttribute('aria-label', `Review ${f.swimmer_name} matched with ${f.instructor_name}`);
    tr.onkeydown = event => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        openDetailPanel(f.idx, order);
      }
    };

    tr.innerHTML = `
      <td>${escapeHtml(f.swimmer_name)}</td>
      <td>${escapeHtml(f.instructor_name)}</td>
      <td>${escapeHtml(f.review_label || '—')}</td>
      <td>${escapeHtml(f.flag_reason)}</td>
    `;
    tbody.appendChild(tr);
  });
}

// ==================== MATCH EXPLORER ====================
function syncExplorerControls() {
  document.getElementById('filter-search').value = state.filters.search;
  document.getElementById('filter-type').value = state.filters.type;
  document.getElementById('filter-format').value = state.filters.format;
  document.getElementById('filter-flagged').checked = state.filters.flaggedOnly;
}

function clearExplorerFilters() {
  state.filters = { search: '', type: '', format: '', flaggedOnly: false };
  syncExplorerControls();
}

function wireExplorerFilters() {
  const search = document.getElementById('filter-search');
  const type = document.getElementById('filter-type');
  const format = document.getElementById('filter-format');
  const flagged = document.getElementById('filter-flagged');

  const update = () => {
    state.filters.search = search.value.trim().toLowerCase();
    state.filters.type = type.value;
    state.filters.format = format.value;
    state.filters.flaggedOnly = flagged.checked;
    renderExplorer();
  };

  search.oninput = update;
  type.onchange = update;
  format.onchange = update;
  flagged.onchange = update;
  document.getElementById('btn-clear-filters').onclick = () => {
    clearExplorerFilters();
    renderExplorer();
    search.focus();
  };

  // View toggle
  document.querySelectorAll('.toggle-btn').forEach(btn => {
    btn.onclick = () => {
      document.querySelectorAll('.toggle-btn').forEach(b => {
        b.classList.remove('active');
        b.setAttribute('aria-pressed', 'false');
      });
      btn.classList.add('active');
      btn.setAttribute('aria-pressed', 'true');
      state.explorerMode = btn.dataset.mode;
      renderExplorer();
    };
  });

  // Sortable columns
  document.querySelectorAll('.sortable').forEach(th => {
    th.tabIndex = 0;
    const changeSort = () => {
      const col = th.dataset.sort;
      if (state.sortCol === col) {
        state.sortAsc = !state.sortAsc;
      } else {
        state.sortCol = col;
        state.sortAsc = true;
      }
      renderExplorer();
    };
    th.onclick = changeSort;
    th.onkeydown = event => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        changeSort();
      }
    };
  });
}

function getFilteredMatches() {
  let matches = state.matches.map((m, i) => ({ ...m, _idx: i }));
  const f = state.filters;

  if (f.search) {
    matches = matches.filter(m => [
      getSwimmerLabel(m), m.instructor_name, m.class_id, m.instructor_id,
      m.swimmer_id, m.swimmer_1_id, m.swimmer_2_id,
    ].some(value => String(value ?? '').toLowerCase().includes(f.search)));
  }

  if (f.type) {
    matches = matches.filter(m => (m.match_type || 'compatibility') === f.type);
  }

  if (f.format) {
    matches = matches.filter(m => (m.type || 'individual') === f.format);
  }

  if (f.flaggedOnly) {
    matches = matches.filter(m => hasReviewFlags(m));
  }

  // Sort
  matches.sort((a, b) => {
    let va, vb;
    switch (state.sortCol) {
      case 'idx': va = a._idx; vb = b._idx; break;
      case 'swimmer': va = getSwimmerLabel(a); vb = getSwimmerLabel(b); break;
      case 'instructor': va = a.instructor_name || ''; vb = b.instructor_name || ''; break;
      case 'type': va = a.match_type || ''; vb = b.match_type || ''; break;

      default: va = a._idx; vb = b._idx;
    }
    if (typeof va === 'string') { va = va.toLowerCase(); vb = vb.toLowerCase(); }
    if (va < vb) return state.sortAsc ? -1 : 1;
    if (va > vb) return state.sortAsc ? 1 : -1;
    return 0;
  });

  return matches;
}

function renderExplorer() {
  const matches = getFilteredMatches();
  const tableView = document.getElementById('explorer-table-view');
  const cardView = document.getElementById('explorer-card-view');
  const emptyMsg = document.getElementById('explorer-empty');
  const count = document.getElementById('explorer-result-count');
  count.textContent = matches.length === state.matches.length
    ? `${matches.length} decision${matches.length === 1 ? '' : 's'}`
    : `${matches.length} of ${state.matches.length} decisions`;

  if (matches.length === 0) {
    tableView.classList.add('hidden');
    cardView.classList.add('hidden');
    emptyMsg.classList.remove('hidden');
    return;
  }
  emptyMsg.classList.add('hidden');

  if (state.explorerMode === 'table') {
    tableView.classList.remove('hidden');
    cardView.classList.add('hidden');
    renderExplorerTable(matches);
  } else {
    tableView.classList.add('hidden');
    cardView.classList.remove('hidden');
    renderExplorerCards(matches);
  }

  // Update sort indicators
  document.querySelectorAll('.sortable').forEach(th => {
    th.classList.remove('sort-asc', 'sort-desc');
    th.setAttribute('aria-sort', 'none');
    if (th.dataset.sort === state.sortCol) {
      th.classList.add(state.sortAsc ? 'sort-asc' : 'sort-desc');
      th.setAttribute('aria-sort', state.sortAsc ? 'ascending' : 'descending');
    }
  });
}

function renderExplorerTable(matches) {
  const tbody = document.querySelector('#explorer-table tbody');
  tbody.innerHTML = '';

  matches.forEach(m => {
    const tr = document.createElement('tr');
    tr.className = 'clickable-row';
    tr.onclick = () => openDetailPanel(m._idx);
    tr.tabIndex = 0;
    tr.setAttribute('role', 'button');
    tr.setAttribute('aria-label', `Inspect ${getSwimmerLabel(m)} matched with ${m.instructor_name || m.instructor_id || 'instructor'}`);
    tr.onkeydown = event => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        openDetailPanel(m._idx);
      }
    };

    const matchType = m.match_type || 'compatibility';
    const typeBadgeClass = matchType === 'continuity'
      ? 'badge-continuity'
      : (matchType === 'pre-assigned' ? 'badge-pre-assigned' : 'badge-compatibility');

    tr.innerHTML = `
      <td>${m._idx}</td>
      <td>${escapeHtml(getSwimmerLabel(m))}</td>
      <td>${escapeHtml(m.instructor_name || m.instructor_id || '—')}</td>
      <td><span class="type-badge ${escapeHtml(typeBadgeClass)}">${escapeHtml(matchType)}</span></td>
      <td>${escapeHtml(m.review_label || '—')}</td>
      <td class="reason-cell">${escapeHtml(m.reason_summary || m.reason || '—')}</td>
    `;
    tbody.appendChild(tr);
  });
}

function renderExplorerCards(matches) {
  const container = document.getElementById('explorer-card-view');
  container.innerHTML = '';

  matches.forEach(m => {
    const conf = weakestScore(m);
    const matchType = m.match_type || 'compatibility';
    const borderColor = compatibilityColor(conf);

    const card = document.createElement('div');
    card.className = 'match-card';
    card.style.borderLeftColor = borderColor;
    card.onclick = () => openDetailPanel(m._idx);
    card.tabIndex = 0;
    card.setAttribute('role', 'button');
    card.setAttribute('aria-label', `Inspect ${getSwimmerLabel(m)} matched with ${m.instructor_name || 'instructor'}`);
    card.onkeydown = event => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        openDetailPanel(m._idx);
      }
    };

    card.innerHTML = `
      <div class="card-header">
        <span class="conf-pill" style="background:${borderColor}">${escapeHtml(m.review_label || '—')}</span>
        <span class="type-badge badge-${escapeHtml(matchType)}">${escapeHtml(matchType)}</span>
      </div>
      <div class="card-body">
        <div class="card-swimmer">${escapeHtml(getSwimmerLabel(m))}</div>
        <div class="card-arrow">↓</div>
        <div class="card-instructor">${escapeHtml(m.instructor_name || '—')}</div>
      </div>
      <div class="card-footer">${escapeHtml(m.reason_summary || m.reason || '')}</div>
    `;
    container.appendChild(card);
  });
}

// ==================== MATCH DETAIL ====================
function resetMatchDetail(match) {
  _currentMatchData = null;
  closeAuditModal();
  document.getElementById('audit-subtitle').textContent = '';
  document.getElementById('audit-tables').innerHTML = '';
  document.getElementById('detail-error').textContent = '';
  document.getElementById('detail-calculations').hidden = true;
  document.querySelector('#breakdown-table tbody').innerHTML = '';
  document.getElementById('alternatives-list').innerHTML = '';
  const recalculation = document.getElementById('detail-recalculation');
  recalculation.hidden = true;
  recalculation.textContent = '';
  destroyChart('breakdown');
  destroyChart('alternatives');
  renderMatchSummary(match);
}

function renderMatchSummary(match) {
  document.getElementById('detail-summary').hidden = !match;
  const conf = weakestScore(match);
  const matchType = match?.match_type || 'compatibility';

  const badge = document.getElementById('detail-confidence');
  badge.textContent = match?.review_label || '—';
  badge.style.background = compatibilityColor(conf);

  const typeBadge = document.getElementById('detail-type-badge');
  typeBadge.textContent = match ? matchType : '';
  typeBadge.className = 'match-type-badge badge-' + matchType;

  document.getElementById('detail-swimmer-name').textContent = match ? getSwimmerLabel(match) : '';
  document.getElementById('detail-instructor-name').textContent =
    match?.instructor_name || match?.instructor_id || '—';
  document.getElementById('detail-reason').textContent = match?.reason_summary || match?.reason || '—';

  const explanation = match?.explanation || '';
  document.getElementById('detail-explanation-text').textContent = explanation;
  document.getElementById('detail-explanation').style.display = explanation ? '' : 'none';
  renderDetailFlags(match);

  const recordedScore = (matchType === 'compatibility' || match?.assessed_count > 0)
    && Number.isFinite(match?.compatibility_score)
    ? match.compatibility_score.toFixed(2)
    : null;
  const matchScore = document.getElementById('detail-match-score');
  matchScore.hidden = recordedScore === null;
  matchScore.textContent = recordedScore === null ? '' : `Recorded match score ${recordedScore} / 100`;
  return recordedScore;
}

async function loadMatchDetail(idx) {
  const request = Symbol();
  _detailRequest = request;
  const recordedMatch = state.matches[idx];
  resetMatchDetail(recordedMatch);

  try {
    // Fetch match detail + alternatives in parallel (alternatives are cached by idx)
    const detailPromise = api(`/xai/api/match/${idx}`);
    const alternatives = cache.alternatives;
    const altPromise = alternatives[idx] ?? api(`/xai/api/match/${idx}/alternatives`)
      .catch(error => ({ ok: false, alternatives: [], detail: error.detail }));
    const [detailData, altData] = await Promise.all([detailPromise, altPromise]);

    if (_detailRequest !== request) return;
    if (!detailData.ok) throw new Error(detailData.detail || detailData.error);
    if (altData.ok) alternatives[idx] = altData;

    const match = detailData.match;
    const breakdown = detailData.breakdown;
    const labels = match.type === 'pair'
      ? [match.swimmer_1_name || match.swimmer_1_id, match.swimmer_2_name || match.swimmer_2_id]
      : [getSwimmerLabel(match)];
    const recordedScore = renderMatchSummary(match);
    document.getElementById('detail-calculations').hidden = false;

    // Layer 2: Scoring breakdown
    const breakdownCanvas = document.getElementById('chart-breakdown');
    const recalculation = document.getElementById('detail-recalculation');
    if (breakdown && !breakdown.profile_missing && breakdown.score == null) {
      destroyChart('breakdown');
      breakdownCanvas.style.display = 'none';
      recalculation.hidden = true;
      document.querySelector('#breakdown-table tbody').innerHTML =
        '<tr><td>Insufficient information</td></tr>';
    } else if (breakdown && !breakdown.profile_missing) {
      const calculatedScore = breakdown.score.toFixed(2);
      recalculation.hidden = !detailData.legacy_scoring && recordedScore !== null;
      const label = detailData.legacy_scoring
        ? 'Recalculated with current scoring rules'
        : 'Calculated compatibility score';
      recalculation.textContent = `${label} (${calculatedScore} / 100)`;
      breakdownCanvas.style.display = '';
      buildBreakdownChart(breakdown);
      buildBreakdownTable(breakdown, labels);
    } else {
      destroyChart('breakdown');
      breakdownCanvas.style.display = 'none';
      document.querySelector('#breakdown-table tbody').innerHTML =
        '<tr><td class="detail-unavailable">Score components are unavailable because the saved profile data for this run is incomplete.</td></tr>';
    }

    // Store data for audit modal
    _currentMatchData = {
      breakdown: {
        ...breakdown,
        instructor_name: match.instructor_name || match.instructor_id || '—'
      },
      alternatives: altData.ok ? (altData.alternatives || []) : [],
      labels,
      swimmer_label: getSwimmerLabel(match),
    };

    // Layer 3: Alternatives
    const alternativesCanvas = document.getElementById('chart-alternatives');
    if (altData.ok && !altData.current.profile_missing) {
      alternativesCanvas.style.display = altData.current.score == null ? 'none' : '';
      if (altData.current.score == null) destroyChart('alternatives');
      else buildAlternativesChart(altData.current, altData.alternatives || []);
      buildAlternativesList(altData.current, altData.alternatives || []);
    } else {
      destroyChart('alternatives');
      alternativesCanvas.style.display = 'none';
      const message = altData.detail ||
        'Alternative instructors are unavailable because the saved profile data for this run is incomplete.';
      document.getElementById('alternatives-list').innerHTML = `<p class="empty-msg">${escapeHtml(message)}</p>`;
    }

  } catch (err) {
    if (_detailRequest !== request) return;
    resetMatchDetail(recordedMatch);
    document.getElementById('detail-error').textContent = err.message || 'Failed to load match details.';
  }
}

function buildBreakdownChart(breakdown) {
  const ctx = document.getElementById('chart-breakdown');
  destroyChart('breakdown');

  const members = breakdown.member_scores || [breakdown];
  charts.breakdown = new Chart(ctx, {
    type: 'bar',
    data: {
      labels: members.length === 2 ? ['Swimmer 1', 'Swimmer 2'] : ['Swimmer'],
      datasets: [{
        label: 'Colour',
        data: members.map(m => m.color_score),
        backgroundColor: '#3b82f6',
        borderRadius: 4,
      }, {
        label: 'Style',
        data: members.map(m => m.style_score),
        backgroundColor: '#a855f7',
        borderRadius: 4,
      }]
    },
    options: {
      indexAxis: 'y',
      responsive: true,
      scales: {
        x: { beginAtZero: true, max: 100, title: { display: true, text: 'Calculated component score (0–100)' } }
      }
    }
  });
}

function qualitativeLabel(score) {
  if (score < 34) return { text: 'Low', cls: 'q-low' };
  if (score < 67) return { text: 'Medium', cls: 'q-med' };
  return { text: 'High', cls: 'q-high' };
}

function buildBreakdownTable(breakdown, labels) {
  const tbody = document.querySelector('#breakdown-table tbody');
  tbody.innerHTML = '';

  const rows = [];
  if (breakdown.member_scores) {
    breakdown.member_scores.forEach((member, i) => {
      rows.push([escapeHtml(labels[i]), member.score == null ? 'Insufficient information' : member.score.toFixed(1)]);
    });
    rows.push([breakdown.assessed_count === 1 ? 'One assessed member' : 'Pair harmonic mean', breakdown.base_score.toFixed(1)]);
  } else {
    for (const [label, score] of [['Colour', breakdown.color_score], ['Style', breakdown.style_score]]) {
      const quality = qualitativeLabel(score);
      rows.push([label, `<span class="q-badge ${quality.cls}">${quality.text}</span> <span class="q-val">${score.toFixed(1)}</span>`]);
    }
    rows.push(['DIA Instructor', breakdown.is_dia ? 'Yes' : 'No']);
  }
  if (breakdown.request_bonus) rows.push(['Request bonus', '+' + breakdown.request_bonus.toFixed(1)]);

  rows.forEach(([label, value]) => {
    const tr = document.createElement('tr');
    tr.innerHTML = `<td>${label}</td><td>${value}</td>`;
    tbody.appendChild(tr);
  });

  // Add "Show Calculation" button
  const btnRow = document.createElement('tr');
  btnRow.innerHTML = `<td colspan="2" style="text-align:center; padding-top: 12px;">
    <button class="btn btn-outline btn-sm" id="btn-show-calc">Show Calculation</button>
  </td>`;
  tbody.appendChild(btnRow);

  document.getElementById('btn-show-calc').addEventListener('click', () => {
    openAuditModal();
  });
}

function openAuditModal() {
  if (!_currentMatchData) return;
  _lastAuditFocusedElement = document.activeElement;
  const modal = document.getElementById('audit-modal');
  const backdrop = document.getElementById('audit-backdrop');
  // Set subtitle
  const subtitle = document.getElementById('audit-subtitle');
  if (subtitle) {
    const instr = _currentMatchData.breakdown.instructor_name || '—';
    const swimmer = _currentMatchData.swimmer_label || '';
    subtitle.textContent = swimmer ? `${swimmer} → ${instr}` : instr;
  }
  buildAuditTables(_currentMatchData.breakdown, _currentMatchData.alternatives, _currentMatchData.labels);
  document.getElementById('detail-panel').inert = true;
  modal.classList.remove('hidden');
  backdrop.classList.remove('hidden');
  document.getElementById('btn-close-audit').focus();
}

function closeAuditModal() {
  document.getElementById('detail-panel').inert = reviewOrder.length === 0;
  document.getElementById('audit-modal').classList.add('hidden');
  document.getElementById('audit-backdrop').classList.add('hidden');
  if (_lastAuditFocusedElement instanceof HTMLElement) _lastAuditFocusedElement.focus();
  _lastAuditFocusedElement = null;
}

function buildAuditTables(current, alternatives, labels) {
  const container = document.getElementById('audit-tables');
  const top3 = (alternatives || []).slice(0, 3);
  const allScores = [current, ...top3];
  const headers = [
    current.instructor_name || 'Current',
    ...top3.map(a => (a.instructor_name || '?') + (a.eligible ? '' : ' (blocked)'))
  ];

  let html = '<p>Scores in this comparison use the current scoring rules.</p>';

  if (current.member_scores) {
    if (current.assessed_count === 1) html += '<p>Only one member has an assessment.</p>';
    else html += '<p>Pair compatibility uses the harmonic mean of both swimmers’ scores before any request bonus.</p>';
  } else {
    html += buildSwimmerPrefsCard(current);
  }
  labels.forEach((label, i) => {
    const scores = allScores.map(s => s.member_scores ? s.member_scores[i] : s);
    if (scores[0].score == null) {
      html += `<p>${escapeHtml(label)} · Insufficient information</p>`;
      return;
    }
    if (current.member_scores) {
      html += `<h3>${escapeHtml(label)} · ${scores[0].score.toFixed(1)} / 100 with the matched instructor</h3>`;
    }
    html += '<div class="audit-section-title">Colour Compatibility</div>';
    html += buildAuditTable(scores, headers, 'color');
    html += '<div class="audit-section-title">Teaching Style Compatibility</div>';
    html += buildAuditTable(scores, headers, 'style');
  });

  // Divider
  html += '<hr style="border-color:#2d2d4e; margin: 12px 0;">';

  // Combined score pills
  html += '<div class="audit-section-title">Combined comparison scores</div>';
  html += buildCombinedPills(allScores);

  // Legend cards (collapsible, at bottom)
  html += buildLegendCards();

  container.innerHTML = html;

  // Wire up all collapsible cards
  wireCollapsibles();
}

function buildAuditTable(allScores, headers, type) {
  const priKey  = type === 'color' ? 'primary_color'    : 'primary_style';
  const secKey  = type === 'color' ? 'secondary_color'  : 'secondary_style';
  const rawKey  = type === 'color' ? 'color_raw_total'  : 'style_raw_total';
  const normKey = type === 'color' ? 'color_score'      : 'style_score';
  const priLabel = type === 'color' ? 'Primary Colour'  : 'Primary Style';
  const secLabel = type === 'color' ? 'Secondary Colour': 'Secondary Style';

  let html = '<table class="audit-table"><thead><tr>';
  html += '<th class="component-col">Component</th>';
  allScores.forEach((s, i) => {
    const isCurrent = i === 0;
    const badge = isCurrent ? '<br><span class="current-badge">✓ Matched</span>' : '';
    html += `<th${isCurrent ? ' class="col-current"' : ''}>${escapeHtml(headers[i])}${badge}</th>`;
  });
  html += '</tr></thead><tbody>';

  // Row builder helper
  function makeRow(label, isDouble, cellFn) {
    const weightDots = isDouble
      ? '<span class="weight-dot">●●</span> <span class="weight-label">counts double</span>'
      : '<span class="weight-dot dim">●</span> <span class="weight-label">standard weight</span>';
    html += `<tr><td><div class="row-label"><span class="row-label-main">${label}</span><span class="row-label-weight">${weightDots}</span></div></td>`;
    allScores.forEach(cellFn);
    html += '</tr>';
  }

  // Primary row
  makeRow(priLabel, true, s => {
    const d = s.detail && s.detail[priKey];
    if (!d) { html += '<td>—</td>'; return; }
    const rankLine = (d.rank != null) ? `Rank ${d.rank} of ${d.of}` : 'Universal';
    const pts = (d.weighted != null) ? `${Math.round(d.weighted)} pts` : '—';
    html += `<td><div class="cell-data"><span class="cell-label">${escapeHtml(d.label)}</span><span class="cell-meta">${rankLine}</span><span class="cell-pts">${pts}</span></div></td>`;
  });

  // Secondary row
  makeRow(secLabel, false, s => {
    const d = s.detail && s.detail[secKey];
    if (!d) { html += '<td>—</td>'; return; }
    const rankLine = (d.rank != null) ? `Rank ${d.rank} of ${d.of}` : 'Universal';
    const pts = (d.weighted != null) ? `${Math.round(d.weighted)} pts` : '—';
    html += `<td><div class="cell-data"><span class="cell-label">${escapeHtml(d.label)}</span><span class="cell-meta">${rankLine}</span><span class="cell-pts">${pts}</span></div></td>`;
  });

  // Raw Total row
  html += '<tr class="row-total-bg"><td><div class="row-label"><span class="row-label-main">Raw Total</span></div></td>';
  allScores.forEach(s => {
    const raw = s.detail ? s.detail[rawKey] : null;
    html += `<td><strong>${raw != null ? Math.round(raw) + ' pts' : '—'}</strong></td>`;
  });
  html += '</tr>';

  // Normalised Score row
  const normValues = allScores.map(s => s[normKey] || 0);
  const bestNorm   = Math.max(...normValues);
  html += '<tr class="row-total-bg"><td><div class="row-label"><span class="row-label-main">Normalised Score</span><span class="row-label-weight dim">scaled 0–100</span></div></td>';
  allScores.forEach((s, i) => {
    const val = normValues[i];
    const isTop = val === bestNorm;
    const cls = val >= 70 ? 'sb-green' : val >= 40 ? 'sb-amber' : 'sb-red';
    const barCls = isTop ? 'sb-green' : cls;
    html += `<td><div class="score-bar-cell">` +
      `<span class="score-bar-val ${barCls}">${val.toFixed(1)}</span>` +
      `<div class="score-bar-track"><div class="score-bar-fill ${barCls}" style="width:${val.toFixed(1)}%"></div></div>` +
      `</div></td>`;
  });
  html += '</tr>';

  html += '</tbody></table>';
  return html;
}

function buildSwimmerPrefsCard(current) {
  const d = current.detail || {};

  function swimmerCol(avatarLabel, name, priColour, secColour, priStyle, secStyle) {
    if (!name) return '';
    return `<div class="swimmer-pref-col">
      <div class="swimmer-pref-name"><span class="swimmer-avatar">${escapeHtml(avatarLabel)}</span>${escapeHtml(name)}</div>
      <table class="pref-table">
        <thead><tr><th class="pt-rank">#</th><th>Colour</th><th class="pt-pts">Pts</th><td class="pt-div"></td><th>Style</th><th class="pt-pts">Pts</th></tr></thead>
        <tbody>
          <tr><td class="pt-rank">1</td><td class="pt-val">${escapeHtml(priColour.label||'—')}</td><td class="pt-pts">${priColour.weighted!=null?Math.round(priColour.weighted):'—'}</td><td class="pt-div"></td><td class="pt-val">${escapeHtml(priStyle.label||'—')}</td><td class="pt-pts">${priStyle.weighted!=null?Math.round(priStyle.weighted):'—'}</td></tr>
          <tr><td class="pt-rank">2</td><td class="pt-val">${escapeHtml(secColour.label||'—')}</td><td class="pt-pts">${secColour.weighted!=null?Math.round(secColour.weighted):'—'}</td><td class="pt-div"></td><td class="pt-val">${escapeHtml(secStyle.label||'—')}</td><td class="pt-pts">${secStyle.weighted!=null?Math.round(secStyle.weighted):'—'}</td></tr>
        </tbody>
      </table>
    </div>`;
  }

  const col1 = swimmerCol(
    (current.swimmer_name||'S1').slice(0,2).toUpperCase(),
    current.swimmer_name || current.swimmer_id || 'Swimmer',
    d.primary_color   || {}, d.secondary_color || {},
    d.primary_style   || {}, d.secondary_style || {}
  );

  return `<div class="pref-card">
    <div class="pref-card-header" data-toggle="pref-body">
      <span class="pref-card-title">🏊 Swimmer Preferences Used in This Match</span>
      <span class="pref-toggle">▼</span>
    </div>
    <div class="pref-card-body" id="pref-body">
      ${col1}
    </div>
  </div>`;
}

function buildCombinedPills(allScores) {
  let html = '<div class="combined-pills">';
  allScores.forEach((s, i) => {
    const val = s.score == null ? 'Insufficient information' : s.score.toFixed(1);
    const isCurrent = i === 0;
    const cls  = s.score >= 70 ? 'ps-green' : s.score >= 40 ? 'ps-amber' : 'ps-red';
    const badge = isCurrent
      ? '<span class="pill-badge pb-matched">Matched</span>'
      : `<span class="alt-reason">${escapeHtml(s.why_not || 'Eligibility unknown')}</span>`;
    html += `<div class="score-pill${isCurrent ? ' current' : ''}">
      <span class="pill-instructor">${escapeHtml(s.instructor_name || '?')}</span>
      <span class="pill-score ${cls}">${val}</span>
      <span class="pill-label">out of 100</span>
      ${s.request_bonus ? `<span class="alt-reason">Includes +${s.request_bonus.toFixed(1)} request bonus</span>` : ''}
      ${badge}
    </div>`;
  });
  html += '</div>';
  return html;
}

function buildLegendCards() {
  return `
  <div class="legend-card lc-blue" style="margin-top:20px">
    <div class="legend-card-header" data-toggle="legend-scores-body">
      <span class="legend-card-title">💡 How Scores Work</span>
      <span class="legend-card-toggle">▼</span>
    </div>
    <div class="legend-card-body" id="legend-scores-body">
      Each preference is ranked across all candidate instructors — <strong>Rank 1 = best fit</strong> and earns the most points.
      Primary preferences <strong>count twice as much</strong> as secondary ones.
      <div class="legend-pills">
        <span class="legend-pill">Rank 1 = top match, most points</span>
        <span class="legend-pill">Primary pref × 2 weight (counts double)</span>
        <span class="legend-pill">Secondary pref × 1 weight</span>
      </div>
    </div>
  </div>
  <div class="legend-card lc-purple">
    <div class="legend-card-header" data-toggle="legend-norm-body">
      <span class="legend-card-title">📐 How the Score is Normalised (0–100)</span>
      <span class="legend-card-toggle">▼</span>
    </div>
    <div class="legend-card-body" id="legend-norm-body">
      The colour and style lists can have different numbers of options.
      Each is normalised separately to a 0–100 scale so the scores can be compared and averaged.
      The green bar and value show the highest-scoring instructor for each section.
    </div>
  </div>`;
}

function wireCollapsibles() {
  document.querySelectorAll('[data-toggle]').forEach(btn => {
    const bodyId = btn.getAttribute('data-toggle');
    const body   = document.getElementById(bodyId);
    const icon   = btn.querySelector('.pref-toggle, .legend-card-toggle');
    if (!body) return;
    btn.addEventListener('click', () => {
      const open = body.classList.toggle('open');
      btn.classList.toggle('open', open);
      if (icon) icon.classList.toggle('open', open);
    });
  });
}

function buildAlternativesChart(current, alternatives) {
  const ctx = document.getElementById('chart-alternatives');
  destroyChart('alternatives');

  const all = [
    { name: current.instructor_name + ' (current)', score: current.score, isCurrent: true },
    ...alternatives.map(a => ({ name: a.eligible ? a.instructor_name : a.instructor_name + ' (blocked)', score: a.score, isCurrent: false }))
  ];

  charts.alternatives = new Chart(ctx, {
    type: 'bar',
    data: {
      labels: all.map(a => a.name),
      datasets: [{
        data: all.map(a => a.score),
        backgroundColor: all.map(a => a.isCurrent ? '#4ade80' : '#64748b'),
        borderRadius: 4,
      }]
    },
    options: {
      indexAxis: 'y',
      responsive: true,
      plugins: { legend: { display: false } },
      scales: {
        x: { beginAtZero: true, max: 100, title: { display: true, text: 'Compatibility Score' } }
      }
    }
  });
}

function buildAlternativesList(current, alternatives) {
  const container = document.getElementById('alternatives-list');
  container.innerHTML = '';

  if (alternatives.length === 0) {
    container.innerHTML = '<p class="empty-msg">No alternative instructors available.</p>';
    return;
  }

  alternatives.forEach(alt => {
    const delta = alt.score == null || current.score == null ? null : alt.score - current.score;
    const deltaClass = delta >= 0 ? 'delta-positive' : 'delta-negative';
    const deltaStr = delta == null ? '' : delta >= 0 ? `+${delta.toFixed(1)}` : delta.toFixed(1);

    const div = document.createElement('div');
    div.className = 'alt-card';
    div.innerHTML = `
      <div class="alt-header">
        <strong>${escapeHtml(alt.instructor_name)}</strong>
        <span class="conf-pill" style="background:${alt.score == null ? 'transparent' : compatibilityColor(alt.score)}">${alt.score == null ? 'Insufficient information' : alt.score.toFixed(1)}</span>
        <span class="${deltaClass}">${deltaStr}</span>
      </div>
      <div class="alt-reason">${escapeHtml(alt.why_not || '')}</div>
      ${alt.aggregation === 'one_assessed_member' ? '<div class="alt-reason">One assessed member.</div>' : ''}
      ${alt.aggregation === 'harmonic_mean' ? '<div class="alt-reason">Pair compatibility: harmonic mean of both swimmers.</div>' : ''}
    `;
    container.appendChild(div);
  });
}
