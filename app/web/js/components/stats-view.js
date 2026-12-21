/**
 * Aggregated per-account statistics view matching the account detail layout.
 */

import {
  $,
  TIMEZONE_OFFSET,
  escapeHtml,
  formatCompact,
  formatNumber,
  formatTimeAgo,
  getDisplayName,
  runViewTransition,
  moveSlideIndicator,
} from '../utils.js';
import { appState } from '../state.js';
import { apiGet } from '../api.js';
import { renderActiveChip } from '../quota.js';
import { formatModelName, renderEffortChip, renderUsageChartInto, buildColumnsMenuHtml, positionColumnsMenu, renderKpiPanel } from './account-detail.js';

const TIME_RANGES = [
  ['today', 'Hôm nay'],
  ['7d', '7 ngày'],
  ['30d', '30 ngày'],
  ['all', 'Tất cả'],
];

const STATS_COLUMN_GROUPS = ['Thông tin', 'Token & Cache', 'Hiệu năng', 'Context'];

function formatHitRate(row) {
  const denominator = (row.input || 0) + (row.cache_read || 0) + (row.cache_write || 0);
  return denominator ? ((row.cache_read / denominator) * 100).toFixed(1) + '%' : '—';
}

function formatMsSec(ms) {
  if (!ms || ms <= 0) return '—';
  return (ms / 1000).toFixed(2) + 's';
}

function formatSpeed(tps) {
  if (tps == null) return '—';
  return tps.toFixed(1) + ' tok/s';
}

function getTotalTokens(row) {
  return (row.input || 0) + (row.output || 0) + (row.cache_read || 0) + (row.cache_write || 0);
}

const STATS_ACCOUNT_COLUMNS = [
  {
    key: 'account',
    group: 'Thông tin',
    label: 'Tài khoản',
    fixed: true,
    defaultOn: true,
    render: (row) => {
      const matched = appState.accounts.find((acc) => acc.email === row.email);
      const activeChip = matched ? renderActiveChip(matched) : '';
      const displayName = getDisplayName(row);
      return `<div class="st-acc"><span class="st-name">${escapeHtml(displayName)} ${activeChip}</span><span class="st-mail">${escapeHtml(row.email)}</span></div>`;
    },
    renderFoot: (totals, ctx) => `Tổng cộng (${ctx.rowCount} tài khoản)`,
  },
  {
    key: 'requests',
    group: 'Thông tin',
    label: 'Lượt gọi',
    align: 'r',
    defaultOn: true,
    render: (row) => formatNumber(row.requests),
    renderFoot: (totals) => formatNumber(totals.requests),
  },
  {
    key: 'last',
    group: 'Thông tin',
    label: 'Gần nhất',
    align: 'r',
    defaultOn: true,
    render: (row) => formatTimeAgo(row.last),
    renderFoot: (totals) => (totals.last ? formatTimeAgo(totals.last) : '—'),
  },
  {
    key: 'input',
    group: 'Token & Cache',
    label: 'Input mới',
    align: 'r',
    defaultOn: true,
    title: (row) => formatNumber(row.input),
    render: (row) => formatCompact(row.input),
    renderFoot: (totals) => formatCompact(totals.input),
  },
  {
    key: 'output',
    group: 'Token & Cache',
    label: 'Output',
    align: 'r',
    defaultOn: true,
    title: (row) => formatNumber(row.output),
    render: (row) => formatCompact(row.output),
    renderFoot: (totals) => formatCompact(totals.output),
  },
  {
    key: 'think',
    group: 'Token & Cache',
    label: 'Thinking',
    align: 'r',
    defaultOn: false,
    title: (row) => formatNumber(row.think),
    render: (row) => (row.think ? formatCompact(row.think) : '—'),
    renderFoot: (totals) => (totals.think ? formatCompact(totals.think) : '—'),
  },
  {
    key: 'cache_read',
    group: 'Token & Cache',
    label: 'Cache hit',
    align: 'r',
    defaultOn: true,
    title: (row) => formatNumber(row.cache_read),
    render: (row) => formatCompact(row.cache_read),
    renderFoot: (totals) => formatCompact(totals.cache_read),
  },
  {
    key: 'cache_write',
    group: 'Token & Cache',
    label: 'Cache write',
    align: 'r',
    defaultOn: false,
    title: (row) => formatNumber(row.cache_write),
    render: (row) => formatCompact(row.cache_write),
    renderFoot: (totals) => formatCompact(totals.cache_write),
  },
  {
    key: 'total',
    group: 'Token & Cache',
    label: 'Tổng token',
    align: 'r',
    defaultOn: true,
    title: (row) => formatNumber(row.total_tokens),
    render: (row) => `<b>${formatCompact(row.total_tokens)}</b>`,
    renderFoot: (totals) => formatCompact(totals.total_tokens),
  },
  {
    key: 'share',
    group: 'Token & Cache',
    label: 'Tỉ lệ',
    align: 'r',
    cls: 'st-share',
    defaultOn: true,
    render: (row, ctx) => {
      const sharePct = ctx.grandTotal ? (row.total_tokens / ctx.grandTotal) * 100 : 0;
      return `<div class="bar"><div style="--p:${sharePct.toFixed(1)}%;background:var(--accent)"></div></div><span>${sharePct.toFixed(1)}%</span>`;
    },
    renderFoot: () => '100%',
  },
  {
    key: 'hit_rate',
    group: 'Token & Cache',
    label: 'Hit rate',
    align: 'r',
    defaultOn: true,
    render: (row) => formatHitRate(row),
    renderFoot: (totals) => formatHitRate(totals),
  },
  {
    key: 'speed',
    group: 'Hiệu năng',
    label: 'Tốc độ',
    align: 'r',
    defaultOn: true,
    render: (row) => formatSpeed(row.speed_tps),
    renderFoot: (totals) => formatSpeed(totals.speed_tps),
  },
  {
    key: 'ttft_avg',
    group: 'Hiệu năng',
    label: 'TB TTFT',
    align: 'r',
    defaultOn: false,
    render: (row) => formatMsSec(row.ttft_avg_ms),
    renderFoot: (totals) => formatMsSec(totals.ttft_avg_ms),
  },
];

const STATS_MODEL_COLUMNS = [
  { key: 'model', group: 'Thông tin', label: 'Model', fixed: true, defaultOn: true, cls: 'mono', render: (row) => escapeHtml(formatModelName(row.model)) },
  { key: 'effort', group: 'Thông tin', label: 'Effort', defaultOn: true, render: (row) => renderEffortChip(row.effort) },
  { key: 'requests', group: 'Thông tin', label: 'Lượt gọi', align: 'r', defaultOn: true, render: (row) => formatNumber(row.requests) },
  { key: 'last', group: 'Thông tin', label: 'Gần nhất', align: 'r', defaultOn: true, render: (row) => formatTimeAgo(row.last) },
  { key: 'input', group: 'Token & Cache', label: 'Input mới', align: 'r', defaultOn: true, render: (row) => formatCompact(row.input) },
  { key: 'output', group: 'Token & Cache', label: 'Output', align: 'r', defaultOn: true, render: (row) => formatCompact(row.output) },
  { key: 'think', group: 'Token & Cache', label: 'Thinking', align: 'r', defaultOn: false, render: (row) => (row.think ? formatCompact(row.think) : '—') },
  { key: 'cache_read', group: 'Token & Cache', label: 'Cache hit', align: 'r', defaultOn: true, render: (row) => formatCompact(row.cache_read) },
  { key: 'cache_write', group: 'Token & Cache', label: 'Cache write', align: 'r', defaultOn: false, render: (row) => formatCompact(row.cache_write) },
  { key: 'total', group: 'Token & Cache', label: 'Tổng token', align: 'r', defaultOn: false, render: (row) => formatCompact(getTotalTokens(row)) },
  { key: 'hit_rate', group: 'Token & Cache', label: 'Hit rate', align: 'r', defaultOn: true, render: (row) => formatHitRate(row) },
  { key: 'speed', group: 'Hiệu năng', label: 'Tốc độ', align: 'r', defaultOn: true, render: (row) => formatSpeed(row.speed_tps) },
  { key: 'ttft_avg', group: 'Hiệu năng', label: 'TB TTFT', align: 'r', defaultOn: false, render: (row) => formatMsSec(row.ttft_avg_ms) },
  { key: 'ctx_avg', group: 'Context', label: 'TB Context', align: 'r', defaultOn: true, render: (row) => (row.ctx_avg ? formatCompact(row.ctx_avg) : '—') },
  { key: 'ctx_max', group: 'Context', label: 'Max Context', align: 'r', defaultOn: false, render: (row) => (row.ctx_max ? formatCompact(row.ctx_max) : '—') },
];

let statsRange = 'today';
let statsTab = 'accounts';
let statsMetric = 'tokens';
let statsYear = null;
let statsOpen = false;
let statsData = null;

function getStatsColumns(tab) {
  return tab === 'models' ? STATS_MODEL_COLUMNS : STATS_ACCOUNT_COLUMNS;
}

function getStatsColStorageKey(tab) {
  return tab === 'models' ? 'stats_model_cols' : 'stats_acct_cols';
}

function getVisibleStatsCols(tab) {
  const columns = getStatsColumns(tab);
  const validKeys = new Set(columns.map((col) => col.key));
  const defaultKeys = new Set(columns.filter((col) => col.fixed || col.defaultOn).map((col) => col.key));
  try {
    const saved = JSON.parse(localStorage.getItem(getStatsColStorageKey(tab)) || 'null');
    if (Array.isArray(saved)) {
      const next = new Set(saved.filter((key) => validKeys.has(key)));
      columns.filter((col) => col.fixed).forEach((col) => next.add(col.key));
      return next;
    }
  } catch {
    // Ignore malformed localStorage value and fall back to defaults
  }
  return defaultKeys;
}

function saveVisibleStatsCols(tab, keys) {
  localStorage.setItem(getStatsColStorageKey(tab), JSON.stringify([...keys]));
}

function updateStatsColsCount(tab, visibleKeys) {
  const cntEl = $('#statsColsCnt');
  if (!cntEl) return;
  const columns = getStatsColumns(tab);
  const shown = columns.filter((col) => col.fixed || visibleKeys.has(col.key)).length;
  cntEl.textContent = `${shown}/${columns.length}`;
}

function renderStatsColsMenu() {
  const menu = $('#statsColsMenu');
  if (!menu) return;
  const columns = getStatsColumns(statsTab);
  const visibleKeys = getVisibleStatsCols(statsTab);
  updateStatsColsCount(statsTab, visibleKeys);
  menu.innerHTML = buildColumnsMenuHtml(columns, visibleKeys, STATS_COLUMN_GROUPS);
}

export function toggleStatsColumnsMenu(open) {
  const menu = $('#statsColsMenu');
  const btn = $('#statsColsBtn');
  if (!menu || !btn) return;
  if (open) {
    renderStatsColsMenu();
    positionColumnsMenu(btn, menu);
  }
  menu.hidden = !open;
  btn.setAttribute('aria-expanded', open);
  if (open) {
    const first = menu.querySelector('button:not([disabled])');
    if (first) first.focus();
  }
}

function renderStatsSkeleton() {
  const kpiSkeleton = (widthPct, heightPx) =>
    `<div><div class="sk" style="width:${widthPct}%"></div><div class="sk" style="height:${heightPx}px;width:55%;margin-top:10px"></div></div>`;
  $('#sk1').innerHTML = kpiSkeleton(45, 24).repeat(4);
  $('#sk2').innerHTML = kpiSkeleton(35, 14).repeat(4);
  $('#statsChartLbl').innerHTML = '<div class="sk" style="width:90px"></div>';
  const barHeights = [30, 55, 20, 75, 45, 90, 35, 60, 25, 70];
  $('#statsChart').innerHTML =
    '<div style="display:flex;align-items:flex-end;gap:10px;height:150px">' +
    barHeights.map((h) => `<div class="sk" style="flex:1;height:${h}%"></div>`).join('') +
    '</div>';
  $('#statsTbl').innerHTML = `<div style="padding:12px 16px">${'<div class="sk" style="height:14px;margin:12px 0"></div>'.repeat(5)}</div>`;
}

function renderStatsTable(animate) {
  const rows = statsData.rows || [];
  const models = statsData.models || [];
  const totals = statsData.totals;
  const fadeAttr = animate ? ' class="fade"' : '';

  if (!$('#statsTabs button[data-stab]')) {
    $('#statsTabs').insertAdjacentHTML(
      'beforeend',
      '<button type="button" data-stab="accounts">Theo tài khoản<span class="n" id="nStatsAccts"></span></button>' +
        '<button type="button" data-stab="models">Models<span class="n" id="nStatsModels"></span></button>' +
        '<div class="dd cols-dd" id="statsColsDD">' +
        '<button type="button" class="btn sm dd-btn cols-btn" id="statsColsBtn" aria-haspopup="menu" aria-expanded="false">' +
        '<span>Cột</span><span class="cols-cnt" id="statsColsCnt"></span><svg class="chev"><use href="#i-chev"/></svg></button>' +
        '<div class="menu cols-menu" id="statsColsMenu" role="menu" hidden></div>' +
        '</div>'
    );
    $('#statsColsBtn').onclick = () => toggleStatsColumnsMenu($('#statsColsMenu').hidden);
    $('#statsColsMenu').onkeydown = (event) => {
      if (event.key === 'Escape') {
        toggleStatsColumnsMenu(false);
        $('#statsColsBtn').focus();
      }
    };
    $('#statsColsMenu').onclick = (event) => {
      const allBtn = event.target.closest('[data-col-all]');
      if (allBtn && !allBtn.disabled) {
        saveVisibleStatsCols(statsTab, getStatsColumns(statsTab).map((col) => col.key));
        renderStatsColsMenu();
        renderStatsTable(false);
        return;
      }
      const resetBtn = event.target.closest('[data-col-reset]');
      if (resetBtn) {
        localStorage.removeItem(getStatsColStorageKey(statsTab));
        renderStatsColsMenu();
        renderStatsTable(false);
        return;
      }
      const colBtn = event.target.closest('[data-col]');
      if (!colBtn || colBtn.disabled) return;
      const key = colBtn.dataset.col;
      const visibleKeys = getVisibleStatsCols(statsTab);
      if (visibleKeys.has(key)) visibleKeys.delete(key);
      else visibleKeys.add(key);
      saveVisibleStatsCols(statsTab, visibleKeys);
      renderStatsColsMenu();
      renderStatsTable(false);
    };
  }

  $('#nStatsAccts').textContent = rows.length;
  $('#nStatsModels').textContent = models.length;
  document.querySelectorAll('#statsTabs [data-stab]').forEach((btn) => btn.classList.toggle('on', btn.dataset.stab === statsTab));
  moveSlideIndicator($('#statsTabs'), 'button[data-stab]', '.ul');

  const columns = getStatsColumns(statsTab);
  const visibleKeys = getVisibleStatsCols(statsTab);
  updateStatsColsCount(statsTab, visibleKeys);
  const activeCols = columns.filter((col) => col.fixed || visibleKeys.has(col.key));
  const headHtml = activeCols.map((col) => `<th${col.align === 'r' ? ' class="r"' : ''}>${escapeHtml(col.label)}</th>`).join('');

  if (statsTab === 'models') {
    if (!models.length) {
      $('#statsTbl').innerHTML = '<div class="empty">Không có dữ liệu</div>';
      return;
    }
    const bodyHtml = models
      .map((row, idx) => {
        const cells = activeCols
          .map((col) => {
            const classes = [col.cls || '', col.align === 'r' ? 'r' : ''].filter(Boolean).join(' ');
            const classAttr = classes ? ` class="${classes}"` : '';
            return `<td${classAttr}>${col.render(row)}</td>`;
          })
          .join('');
        return `<tr style="animation-delay:${idx * 24}ms">${cells}</tr>`;
      })
      .join('');
    $('#statsTbl').innerHTML = `<table><thead><tr>${headHtml}</tr></thead><tbody${fadeAttr}>${bodyHtml}</tbody></table>`;
    return;
  }

  if (!rows.length) {
    $('#statsTbl').innerHTML = '<div class="empty">Không có dữ liệu trong khoảng thời gian này</div>';
    return;
  }

  const ctx = { grandTotal: totals.total_tokens || 0, rowCount: rows.length };
  const bodyHtml = rows
    .map((row, idx) => {
      const displayName = getDisplayName(row);
      const cells = activeCols
        .map((col) => {
          const classes = [col.cls || '', col.align === 'r' ? 'r' : ''].filter(Boolean).join(' ');
          const classAttr = classes ? ` class="${classes}"` : '';
          const titleAttr = col.title ? ` title="${escapeHtml(col.title(row))}"` : '';
          return `<td${classAttr}${titleAttr}>${col.render(row, ctx)}</td>`;
        })
        .join('');
      return `<tr class="stats-row" data-email="${escapeHtml(row.email)}" style="animation-delay:${idx * 24}ms" title="Xem chi tiết ${escapeHtml(displayName)}">${cells}</tr>`;
    })
    .join('');

  const footHtml =
    '<tr class="stats-total">' +
    activeCols
      .map((col) => {
        const classAttr = col.align === 'r' ? ' class="r"' : '';
        return `<td${classAttr}>${col.renderFoot ? col.renderFoot(totals, ctx) : ''}</td>`;
      })
      .join('') +
    '</tr>';

  $('#statsTbl').innerHTML = `<table><thead><tr>${headHtml}</tr></thead><tbody${fadeAttr}>${bodyHtml}</tbody><tfoot>${footHtml}</tfoot></table>`;
}

function renderStatsView(animate) {
  if (!statsData) return;
  const totals = statsData.totals;
  const rows = statsData.rows || [];
  const kpiKey = 'stats_' + statsRange;
  const rangeLabel = (TIME_RANGES.find(([key]) => key === statsRange) || ['', ''])[1];
  $('#statsSub').textContent = `${rows.length} tài khoản · ${rangeLabel}` + (totals.last ? ` · gần nhất ${formatTimeAgo(totals.last)}` : '');

  document.querySelectorAll('#statsRanges [data-srange]').forEach((btn) => {
    btn.classList.toggle('on', btn.dataset.srange === statsRange);
  });
  moveSlideIndicator($('#statsRanges'), 'button', '.pill');

  renderKpiPanel(totals, kpiKey, statsMetric, $('#sk1'), $('#sk2'));
  renderUsageChartInto(statsData, $('#statsChartBox'), $('#statsChartLbl'), $('#statsChart'), animate, 'sb', statsMetric, statsRange);
  renderStatsTable(animate);
}

export async function loadStatsView(animate) {
  if (animate) renderStatsSkeleton();
  const yearParam = statsRange === 'all' && statsYear ? `&year=${statsYear}` : '';
  statsData = await apiGet(`/api/stats?range=${statsRange}&tz=${TIMEZONE_OFFSET}${yearParam}`);
  if (statsData.year) statsYear = statsData.year;
  renderStatsView(animate);
}

export function isStatsOpen() {
  return statsOpen;
}

export function openStatsView() {
  statsOpen = true;
  statsTab = 'accounts';
  appState.selectedEmail = null;
  runViewTransition(() => {
    $('#list').hidden = true;
    $('#detail').hidden = true;
    $('#stats').hidden = false;
    scrollTo(0, 0);
  });
  loadStatsView(true).catch(() => {});
}

export function closeStatsView() {
  statsOpen = false;
  toggleStatsColumnsMenu(false);
  $('#stats').hidden = true;
}

export function initStatsView(hooks) {
  $('#statsRanges').insertAdjacentHTML(
    'beforeend',
    TIME_RANGES.map(([key, label]) => `<button type="button" data-srange="${key}">${label}</button>`).join('')
  );

  $('#summary').addEventListener('click', (event) => {
    if (event.target.closest('[data-action="open-stats"]')) {
      openStatsView();
    }
  });

  $('#statsBack').onclick = () => {
    statsOpen = false;
    toggleStatsColumnsMenu(false);
    runViewTransition(() => {
      $('#stats').hidden = true;
      $('#list').hidden = false;
      hooks.onBackToList();
    });
  };

  $('#stats').addEventListener('click', (event) => {
    const yearBtn = event.target.closest('[data-year]');
    if (yearBtn) {
      const nextYear = +yearBtn.dataset.year;
      if (nextYear && nextYear !== statsYear) {
        statsYear = nextYear;
        loadStatsView(true).catch(() => {});
      }
      return;
    }
    const metricBtn = event.target.closest('[data-metric]');
    if (metricBtn && statsData) {
      statsMetric = metricBtn.dataset.metric;
      document.querySelectorAll('#sk1 [data-metric]').forEach((btn) => {
        const isActive = btn === metricBtn;
        btn.classList.toggle('on', isActive);
        btn.setAttribute('aria-pressed', isActive);
      });
      renderUsageChartInto(statsData, $('#statsChartBox'), $('#statsChartLbl'), $('#statsChart'), true, 'sb', statsMetric, statsRange);
      return;
    }
    const rangeBtn = event.target.closest('[data-srange]');
    if (rangeBtn) {
      statsRange = rangeBtn.dataset.srange;
      document.querySelectorAll('#statsRanges [data-srange]').forEach((btn) => btn.classList.toggle('on', btn === rangeBtn));
      moveSlideIndicator($('#statsRanges'), 'button', '.pill');
      loadStatsView(true).catch(() => {});
      return;
    }
    const tabBtn = event.target.closest('[data-stab]');
    if (tabBtn) {
      statsTab = tabBtn.dataset.stab;
      toggleStatsColumnsMenu(false);
      renderStatsTable(true);
      return;
    }
    const row = event.target.closest('tr.stats-row');
    if (row && row.dataset.email) {
      statsOpen = false;
      toggleStatsColumnsMenu(false);
      $('#stats').hidden = true;
      hooks.onOpenDetail(row.dataset.email);
    }
  });
}
