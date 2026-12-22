/**
 * Account detail view: KPIs, real quota panel, token usage chart, and paginated logs/models table.
 */

import {
  $,
  escapeHtml,
  formatCompact,
  formatAxis,
  formatNumber,
  formatTimeAgo,
  formatDateTime,
  formatCountdown,
  renderResetRow,
  getDisplayName,
  runViewTransition,
  animateCounts,
  renderAnimatedNumber,
  moveSlideIndicator,
} from '../utils.js';
import { appState, isAgyAvailable, getCurrentAccount, buildAccountQuery } from '../state.js';
import { apiGet } from '../api.js';
import {
  WINDOW_LABELS,
  getPercentColor,
  formatGroupName,
  renderActiveChip,
  getQuotaSummary,
} from '../quota.js';

const TIME_RANGES = [
  ['today', 'Hôm nay'],
  ['7d', '7 ngày'],
  ['30d', '30 ngày'],
  ['all', 'Tất cả'],
];

function formatHitRate(row) {
  const denominator = row.input + row.cache_read + row.cache_write;
  return denominator ? ((row.cache_read / denominator) * 100).toFixed(1) + '%' : '—';
}

export function formatModelName(name) {
  return String(name || '').replace(/^Gemini\s+/i, '');
}

export function renderEffortChip(effort) {
  const value = String(effort || '').trim();
  if (!value) return '<span style="color:var(--muted)">—</span>';
  const key = value.toLowerCase();
  const variant = key === 'xhigh' ? ' bad' : key === 'high' ? ' warn' : key === 'medium' ? ' now' : '';
  return `<span class="chip${variant}">${escapeHtml(value)}</span>`;
}

function renderDetailSkeleton() {
  const kpiSkeleton = (widthPct, heightPx) =>
    `<div><div class="sk" style="width:${widthPct}%"></div><div class="sk" style="height:${heightPx}px;width:55%;margin-top:10px"></div></div>`;

  $('#qbox').innerHTML = '';
  $('#k1').innerHTML = kpiSkeleton(45, 24).repeat(4);
  $('#k2').innerHTML = kpiSkeleton(35, 14).repeat(4);
  $('#chartLbl').innerHTML = '<div class="sk" style="width:90px"></div>';

  const barHeights = [30, 55, 20, 75, 45, 90, 35, 60, 25, 70];
  $('#chart').innerHTML =
    '<div style="display:flex;align-items:flex-end;gap:10px;height:150px">' +
    barHeights.map((h) => `<div class="sk" style="flex:1;height:${h}%"></div>`).join('') +
    '</div>';
  $('#tbl').innerHTML = `<div style="padding:12px 16px">${'<div class="sk" style="height:14px;margin:12px 0"></div>'.repeat(6)}</div>`;
  $('#foot').innerHTML = '';
}

function formatContextPct(row) {
  if (!row.ctxmax) return '—';
  return ((row.ctx / row.ctxmax) * 100).toFixed(1) + '%';
}

function getRowTotalTokens(row) {
  return (row.input || 0) + (row.output || 0) + (row.cache_read || 0) + (row.cache_write || 0);
}

function formatMsSec(ms) {
  if (!ms || ms <= 0) return '—';
  return (ms / 1000).toFixed(2) + 's';
}

function formatLogSpeedTps(row) {
  const totalMs = (row.ttft_ms || 0) + (row.gen_ms || 0);
  if (!totalMs || !row.output) return '—';
  return (row.output / (totalMs / 1000)).toFixed(1) + ' tok/s';
}

function formatLogSpeedTitle(row) {
  const totalMs = (row.ttft_ms || 0) + (row.gen_ms || 0);
  if (!totalMs) return '';
  const parts = [`TTFT: ${formatMsSec(row.ttft_ms)}`, `Stream: ${formatMsSec(row.gen_ms)}`, `Tổng: ${formatMsSec(totalMs)}`];
  if (row.gen_ms > 0 && row.output > 0) {
    parts.push(`Stream speed: ${(row.output / (row.gen_ms / 1000)).toFixed(1)} tok/s`);
  }
  return parts.join(' · ');
}

function formatModelSpeedTps(row) {
  if (row.speed_tps == null) return '—';
  return row.speed_tps.toFixed(1) + ' tok/s';
}

const COLUMN_GROUPS = ['Thông tin', 'Token & Cache', 'Hiệu năng', 'Context'];

const LOG_COLUMNS = [
  { key: 'time', group: 'Thông tin', label: 'Thời gian', fixed: true, defaultOn: true, render: (row, ctx) => ctx.timeStr },
  { key: 'source', group: 'Thông tin', label: 'Nguồn', defaultOn: true, render: (row) => `<span class="chip">${escapeHtml(row.source)}</span>` },
  { key: 'model', group: 'Thông tin', label: 'Model', fixed: true, defaultOn: true, cls: 'mono', render: (row) => escapeHtml(formatModelName(row.model)) },
  { key: 'effort', group: 'Thông tin', label: 'Effort', defaultOn: true, render: (row) => renderEffortChip(row.effort) },
  {
    key: 'conv',
    group: 'Thông tin',
    label: 'Hội thoại',
    defaultOn: true,
    cls: 't',
    title: (row) => row.conv,
    render: (row) => escapeHtml(row.conv),
  },
  { key: 'step', group: 'Thông tin', label: 'Step', align: 'r', defaultOn: false, render: (row) => formatNumber(row.idx) },
  { key: 'input', group: 'Token & Cache', label: 'Input mới', align: 'r', defaultOn: true, render: (row) => formatNumber(row.input) },
  { key: 'output', group: 'Token & Cache', label: 'Output', align: 'r', defaultOn: true, render: (row) => formatNumber(row.output) },
  { key: 'think', group: 'Token & Cache', label: 'Thinking', align: 'r', defaultOn: false, render: (row) => (row.think ? formatNumber(row.think) : '—') },
  { key: 'cache_read', group: 'Token & Cache', label: 'Cache hit', align: 'r', defaultOn: true, render: (row) => formatCompact(row.cache_read) },
  { key: 'cache_write', group: 'Token & Cache', label: 'Cache write', align: 'r', defaultOn: true, render: (row) => formatNumber(row.cache_write) },
  { key: 'total', group: 'Token & Cache', label: 'Tổng token', align: 'r', defaultOn: false, render: (row) => formatCompact(getRowTotalTokens(row)) },
  { key: 'hit_rate', group: 'Token & Cache', label: 'Hit rate', align: 'r', defaultOn: true, render: (row) => formatHitRate(row) },
  { key: 'speed', group: 'Hiệu năng', label: 'Tốc độ', align: 'r', defaultOn: true, title: formatLogSpeedTitle, render: formatLogSpeedTps },
  { key: 'ttft', group: 'Hiệu năng', label: 'TTFT', align: 'r', defaultOn: false, render: (row) => formatMsSec(row.ttft_ms) },
  { key: 'duration', group: 'Hiệu năng', label: 'Thời lượng', align: 'r', defaultOn: false, render: (row) => formatMsSec((row.ttft_ms || 0) + (row.gen_ms || 0)) },
  { key: 'ctx', group: 'Context', label: 'Context', align: 'r', defaultOn: true, render: (row) => (row.ctx ? formatCompact(row.ctx) : '—') },
  { key: 'ctxmax', group: 'Context', label: 'Context max', align: 'r', defaultOn: false, render: (row) => (row.ctxmax ? formatCompact(row.ctxmax) : '—') },
  { key: 'ctx_pct', group: 'Context', label: 'Context %', align: 'r', defaultOn: true, render: (row) => formatContextPct(row) },
];

const MODEL_COLUMNS = [
  { key: 'model', group: 'Thông tin', label: 'Model', fixed: true, defaultOn: true, cls: 'mono', render: (row) => escapeHtml(formatModelName(row.model)) },
  { key: 'effort', group: 'Thông tin', label: 'Effort', defaultOn: true, render: (row) => renderEffortChip(row.effort) },
  { key: 'requests', group: 'Thông tin', label: 'Lượt gọi', align: 'r', defaultOn: true, render: (row) => formatNumber(row.requests) },
  { key: 'last', group: 'Thông tin', label: 'Gần nhất', align: 'r', defaultOn: true, render: (row) => formatTimeAgo(row.last) },
  { key: 'input', group: 'Token & Cache', label: 'Input mới', align: 'r', defaultOn: true, render: (row) => formatCompact(row.input) },
  { key: 'output', group: 'Token & Cache', label: 'Output', align: 'r', defaultOn: true, render: (row) => formatCompact(row.output) },
  { key: 'think', group: 'Token & Cache', label: 'Thinking', align: 'r', defaultOn: false, render: (row) => (row.think ? formatCompact(row.think) : '—') },
  { key: 'cache_read', group: 'Token & Cache', label: 'Cache hit', align: 'r', defaultOn: true, render: (row) => formatCompact(row.cache_read) },
  { key: 'cache_write', group: 'Token & Cache', label: 'Cache write', align: 'r', defaultOn: true, render: (row) => formatCompact(row.cache_write) },
  { key: 'total', group: 'Token & Cache', label: 'Tổng token', align: 'r', defaultOn: false, render: (row) => formatCompact(getRowTotalTokens(row)) },
  { key: 'hit_rate', group: 'Token & Cache', label: 'Hit rate', align: 'r', defaultOn: true, render: (row) => formatHitRate(row) },
  { key: 'speed', group: 'Hiệu năng', label: 'Tốc độ', align: 'r', defaultOn: true, render: formatModelSpeedTps },
  { key: 'ttft_avg', group: 'Hiệu năng', label: 'TB TTFT', align: 'r', defaultOn: false, render: (row) => formatMsSec(row.ttft_avg_ms) },
  { key: 'ctx_avg', group: 'Context', label: 'TB Context', align: 'r', defaultOn: true, render: (row) => (row.ctx_avg ? formatCompact(row.ctx_avg) : '—') },
  { key: 'ctx_max', group: 'Context', label: 'Max Context', align: 'r', defaultOn: false, render: (row) => (row.ctx_max ? formatCompact(row.ctx_max) : '—') },
];

function getTableColumns(tab) {
  return tab === 'models' ? MODEL_COLUMNS : LOG_COLUMNS;
}

function getColumnStorageKey(tab) {
  return tab === 'models' ? 'model_cols' : 'log_cols';
}

function getVisibleColumnKeys(tab) {
  const columns = getTableColumns(tab);
  const validKeys = new Set(columns.map((col) => col.key));
  const defaultKeys = new Set(columns.filter((col) => col.fixed || col.defaultOn).map((col) => col.key));
  try {
    const saved = JSON.parse(localStorage.getItem(getColumnStorageKey(tab)) || 'null');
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

function saveVisibleColumnKeys(tab, keys) {
  localStorage.setItem(getColumnStorageKey(tab), JSON.stringify([...keys]));
}

function renderDynamicTable(rows, columns, visibleKeys, animate, rowDelayMs, ctxBuilder) {
  const activeCols = columns.filter((col) => col.fixed || visibleKeys.has(col.key));
  const headHtml = activeCols.map((col) => `<th${col.align === 'r' ? ' class="r"' : ''}>${escapeHtml(col.label)}</th>`).join('');
  const fadeAttr = animate ? ' class="fade"' : '';
  const rowsHtml = rows
    .map((row, idx) => {
      const ctx = ctxBuilder ? ctxBuilder(row) : {};
      const cells = activeCols
        .map((col) => {
          const classes = [col.cls || '', col.align === 'r' ? 'r' : ''].filter(Boolean).join(' ');
          const classAttr = classes ? ` class="${classes}"` : '';
          const titleAttr = col.title ? ` title="${escapeHtml(col.title(row))}"` : '';
          return `<td${classAttr}${titleAttr}>${col.render(row, ctx)}</td>`;
        })
        .join('');
      return `<tr style="animation-delay:${idx * rowDelayMs}ms">${cells}</tr>`;
    })
    .join('');
  return `<table><thead><tr>${headHtml}</tr></thead><tbody${fadeAttr}>${rowsHtml}</tbody></table>`;
}

function updateColumnsCount(tab, visibleKeys) {
  const cntEl = $('#colsCnt');
  if (!cntEl) return;
  const columns = getTableColumns(tab);
  const shown = columns.filter((col) => col.fixed || visibleKeys.has(col.key)).length;
  cntEl.textContent = `${shown}/${columns.length}`;
}

export function buildColumnsMenuHtml(columns, visibleKeys, groups = COLUMN_GROUPS) {
  const shown = columns.filter((col) => col.fixed || visibleKeys.has(col.key)).length;
  const allShown = shown === columns.length;
  const groupsHtml = groups
    .map((groupName) => {
      const groupCols = columns.filter((col) => col.group === groupName);
      if (!groupCols.length) return '';
      const itemsHtml = groupCols
        .map((col) => {
          const isChecked = col.fixed || visibleKeys.has(col.key);
          const lockTag = col.fixed ? '<span class="col-lock">Khoá</span>' : '';
          return (
            `<button type="button" class="col-item${isChecked ? ' on' : ''}${col.fixed ? ' fixed' : ''}" role="menuitemcheckbox" ` +
            `data-col="${col.key}" aria-checked="${isChecked}"${col.fixed ? ' disabled' : ''}>` +
            `<span class="col-chk" aria-hidden="true"><svg><use href="#i-check"/></svg></span>` +
            `<span class="col-lbl">${escapeHtml(col.label)}</span>${lockTag}</button>`
          );
        })
        .join('');
      return `<div class="cols-group"><div class="cols-gt">${escapeHtml(groupName)}</div><div class="cols-grid">${itemsHtml}</div></div>`;
    })
    .join('');

  return (
    `<div class="cols-head"><span class="mh">Hiển thị cột</span><span class="cols-badge">${shown}/${columns.length}</span></div>` +
    `<div class="cols-body">${groupsHtml}</div>` +
    '<div class="cols-foot">' +
    `<button type="button" class="cols-act" data-col-all="1"${allShown ? ' disabled' : ''}>Hiện tất cả</button>` +
    '<button type="button" class="cols-act" data-col-reset="1">Mặc định</button>' +
    '</div>'
  );
}

function renderColumnsMenu() {
  const menu = $('#colsMenu');
  if (!menu) return;
  const tab = appState.tab;
  const columns = getTableColumns(tab);
  const visibleKeys = getVisibleColumnKeys(tab);
  updateColumnsCount(tab, visibleKeys);
  menu.innerHTML = buildColumnsMenuHtml(columns, visibleKeys);
}

export function positionColumnsMenu(btn, menu) {
  const rect = btn.getBoundingClientRect();
  const spaceBelow = window.innerHeight - rect.bottom;
  const spaceAbove = rect.top;
  const openUp = spaceBelow < 360 && spaceAbove > spaceBelow;
  menu.classList.toggle('up', openUp);
  const available = Math.max(180, Math.min(420, (openUp ? spaceAbove : spaceBelow) - 16));
  menu.style.maxHeight = `${available}px`;
}

export function toggleColumnsMenu(open) {
  const menu = $('#colsMenu');
  const btn = $('#colsBtn');
  if (!menu || !btn) return;
  if (open) {
    renderColumnsMenu();
    positionColumnsMenu(btn, menu);
  }
  menu.hidden = !open;
  btn.setAttribute('aria-expanded', open);
  if (open) {
    const first = menu.querySelector('button:not([disabled])');
    if (first) first.focus();
  }
}

export function toggleDetailSizeMenu(open) {
  const menu = $('#sizeMenu');
  const btn = $('#sizeBtn');
  if (!menu || !btn) return;
  menu.hidden = !open;
  btn.setAttribute('aria-expanded', open);
  if (open) {
    (menu.querySelector('[aria-selected=true]') || menu.querySelector('button')).focus();
  }
}

export function renderDetailQuota() {
  const account = getCurrentAccount();
  const groups = account.quota && account.quota.groups;
  const agyOk = isAgyAvailable();
  const cacheKey = JSON.stringify([
    account.email,
    groups,
    account.quota && account.quota.error,
    account.est,
    account.logged_in,
    account.shared,
    agyOk,
  ]);
  if (cacheKey === appState.quotaKey) return;
  appState.quotaKey = cacheKey;

  if (!account.email) {
    $('#qbox').innerHTML = '';
    return;
  }

  let estInfo = '';
  if (account.est) {
    const capText = account.est.calibrated ? `, ngưỡng ~${formatCompact(account.est.cap)} token` : '';
    const resetText = account.est.reset ? ' · hồi sau ' + formatCountdown(account.est.reset) : '';
    estInfo = ` · 5h qua: <b>${formatNumber(account.est.requests)}</b> lượt (${formatCompact(account.est.tokens)} token${capText})${resetText}`;
  }

  if (!agyOk) {
    $('#qbox').innerHTML =
      `<div class="qmsg">Đang hiển thị bể ước lượng 5h từ log local (chưa cài <code>agy</code> CLI)${estInfo}.` +
      '<span style="flex:1"></span><button class="btn sm primary" data-action="open-login">Cài agy CLI</button></div>';
    return;
  }

  if (!groups) {
    let statusText;
    if (account.quota && account.quota.error) {
      statusText = escapeHtml(account.quota.error) + '.';
    } else if (account.logged_in || account.shared) {
      statusText = '<span class="spinner"></span>Đang lấy quota từ server…';
    } else {
      statusText = `Chưa đăng nhập tài khoản này nên đang hiển thị ước lượng 5h${estInfo}.`;
    }
    const loginBtn = account.logged_in || account.shared ? '' : '<button class="btn sm" data-action="login-current">Đăng nhập</button>';
    $('#qbox').innerHTML = `<div class="qmsg">${statusText}<span style="flex:1"></span>${loginBtn}</div>`;
    return;
  }

  const panelsHtml = groups
    .map((group) => {
      const bucketsHtml = group.buckets
        .map((bucket) => {
          const pct = bucket.remaining == null ? null : bucket.remaining * 100;
          const pctText = pct == null ? '—' : Math.round(pct) + '%';
          return (
            `<div class="qb"><span>${WINDOW_LABELS[bucket.window] || escapeHtml(bucket.window)}</span>` +
            `<div class="bar"><div style="--p:${pct ?? 0}%;background:${getPercentColor(pct)}"></div></div>` +
            `<b>${pctText}</b></div>${renderResetRow(bucket.reset, 'rs')}`
          );
        })
        .join('');
      return `<div><div class="gn">${escapeHtml(formatGroupName(group.name))}<span>cập nhật ${formatTimeAgo(account.quota.fetched)}</span></div>${bucketsHtml}</div>`;
    })
    .join('');

  $('#qbox').innerHTML = `<div id="qpanel">${panelsHtml}</div>`;
}

export function renderDetailHeader() {
  const account = getCurrentAccount();
  const quota = getQuotaSummary(account);
  const currentChip = renderActiveChip(account);
  $('#dName').textContent = getDisplayName(account);
  $('#dMail').innerHTML =
    escapeHtml(account.email || 'Các lượt gọi chưa gán được tài khoản') +
    (currentChip ? ' ' + currentChip : '') +
    (account.email && quota.chip ? ' ' + quota.chip : '');
  $('#dEdit').hidden = !account.email;
  if (appState.detail) {
    renderDetailQuota();
  }
}

const CHART_METRICS = {
  tokens: { index: 2, label: 'Token', formatAxis: formatAxis, formatTip: (v) => `${formatNumber(v)} token` },
  requests: { index: 1, label: 'Lượt gọi', formatAxis: (v) => String(Math.round(v)), formatTip: (v) => `${formatNumber(v)} lượt` },
  hit_rate: { index: 3, label: 'Tỉ lệ cache hit', maxCap: 100, formatAxis: (v) => `${Math.round(v)}%`, formatTip: (v) => `${Number(v || 0).toFixed(1)}%` },
  speed: { index: 4, label: 'Tốc độ', formatAxis: (v) => String(Math.round(v)), formatTip: (v) => `${Number(v || 0).toFixed(1)} tok/s` },
};

function renderHeatmapInto(data, boxEl, lblEl, chartEl, metric, metricKey, idPrefix) {
  const series = data.series || [];
  const selectedYear = data.year || new Date().getFullYear();
  const years = Array.isArray(data.years) && data.years.length ? data.years : [selectedYear];
  const yearsHtml = years
    .map(
      (yr) =>
        `<button type="button" class="hm-yr${yr === selectedYear ? ' on' : ''}" data-year="${yr}" aria-pressed="${yr === selectedYear}">${yr}</button>`
    )
    .join('');
  lblEl.innerHTML =
    `<span class="chart-head"><span>${escapeHtml(metric.label)} · lịch hoạt động năm ${selectedYear}</span>` +
    `<span class="hm-years" role="group" aria-label="Chọn năm">${yearsHtml}</span></span>`;
  boxEl.classList.remove('grow');

  if (!series.length) {
    chartEl.innerHTML = '<div class="empty">Không có dữ liệu</div>';
    return;
  }

  const getValue = (point) => Number(point[metric.index] || 0);
  const maxVal = metric.maxCap || Math.max(0, ...series.map(getValue));

  // Build local-date keyed map and align to Monday..Sunday weeks
  const toDayKey = (d) => `${d.getFullYear()}-${d.getMonth() + 1}-${d.getDate()}`;
  const pointByDay = new Map();
  series.forEach((pt) => {
    const d = new Date(pt[0] * 1000);
    pointByDay.set(toDayKey(d), pt);
  });

  const firstDate = new Date(series[0][0] * 1000);
  const lastDate = new Date(series[series.length - 1][0] * 1000);
  const start = new Date(firstDate.getFullYear(), firstDate.getMonth(), firstDate.getDate());
  const startDow = (start.getDay() + 6) % 7; // Mon=0..Sun=6
  start.setDate(start.getDate() - startDow);

  const end = new Date(lastDate.getFullYear(), lastDate.getMonth(), lastDate.getDate());
  const endDow = (end.getDay() + 6) % 7;
  end.setDate(end.getDate() + (6 - endDow));

  const weeks = [];
  const cursor = new Date(start);
  while (cursor <= end) {
    const week = [];
    for (let i = 0; i < 7; i += 1) {
      week.push(new Date(cursor));
      cursor.setDate(cursor.getDate() + 1);
    }
    weeks.push(week);
  }

  const getLevel = (val) => {
    if (!val || val <= 0 || maxVal <= 0) return 0;
    const ratio = val / maxVal;
    if (ratio <= 0.25) return 1;
    if (ratio <= 0.5) return 2;
    if (ratio <= 0.75) return 3;
    return 4;
  };

  let lastMonth = -1;
  const monthRow = weeks
    .map((week) => {
      const m = week[0].getMonth();
      if (m !== lastMonth) {
        lastMonth = m;
        return `<span class="hm-m">Th${m + 1}</span>`;
      }
      return '<span class="hm-m"></span>';
    })
    .join('');

  const dayLabels = ['T2', '', 'T4', '', 'T6', '', ''];
  const dayColHtml = dayLabels.map((lbl) => `<span class="hm-d">${lbl}</span>`).join('');

  const cellsList = [];
  const weeksHtml = weeks
    .map((week, wIdx) => {
      const colCells = week
        .map((d, dIdx) => {
          const inRange = d >= new Date(firstDate.getFullYear(), firstDate.getMonth(), firstDate.getDate()) && d <= new Date(lastDate.getFullYear(), lastDate.getMonth(), lastDate.getDate());
          if (!inRange) {
            return '<span class="hm-cell pad"></span>';
          }
          const pt = pointByDay.get(toDayKey(d));
          const val = pt ? getValue(pt) : 0;
          const level = getLevel(val);
          const idx = cellsList.length;
          cellsList.push({ date: d, pt, val });
          return `<span class="hm-cell lv${level}" data-hm="${idPrefix}:${idx}" style="animation-delay:${Math.min(wIdx * 8 + dIdx * 4, 240)}ms"></span>`;
        })
        .join('');
      return `<div class="hm-col">${colCells}</div>`;
    })
    .join('');

  chartEl.innerHTML =
    '<div class="hm-wrap">' +
    `<div class="hm-grid" style="--weeks:${weeks.length}">` +
    `<div class="hm-months"><span class="hm-d-pad"></span>${monthRow}</div>` +
    `<div class="hm-body"><div class="hm-days">${dayColHtml}</div><div class="hm-cols">${weeksHtml}</div></div>` +
    '</div>' +
    '<div class="hm-foot">' +
    '<span>Ít</span>' +
    '<span class="hm-sw lv0"></span><span class="hm-sw lv1"></span><span class="hm-sw lv2"></span><span class="hm-sw lv3"></span><span class="hm-sw lv4"></span>' +
    '<span>Nhiều</span>' +
    '</div>' +
    '</div>';

  const tooltip = $('#tip');
  let hoveredCell = null;
  chartEl.onmousemove = (event) => {
    const cell = event.target.closest('[data-hm]');
    if (hoveredCell) hoveredCell.classList.remove('hov');
    if (!cell) {
      tooltip.style.opacity = 0;
      return;
    }
    const idx = +cell.dataset.hm.split(':')[1];
    const item = cellsList[idx];
    if (!item) return;
    hoveredCell = cell;
    cell.classList.add('hov');
    const dateLabel = item.date.toLocaleDateString('vi-VN', { weekday: 'short', day: '2-digit', month: '2-digit', year: 'numeric' });
    const reqCount = item.pt ? item.pt[1] : 0;
    const tokens = item.pt ? item.pt[2] : 0;
    const detailLine =
      metricKey === 'tokens' || metricKey === 'requests'
        ? `${formatNumber(reqCount)} lượt · ${formatNumber(tokens)} token`
        : `${metric.formatTip(item.val)} · ${formatNumber(reqCount)} lượt`;
    tooltip.innerHTML = `<b>${dateLabel}</b><br>${detailLine}`;
    tooltip.style.opacity = 1;
    tooltip.style.left = Math.min(event.clientX + 14, innerWidth - 220) + 'px';
    tooltip.style.top = event.clientY + 14 + 'px';
  };
  chartEl.onmouseleave = () => {
    tooltip.style.opacity = 0;
    if (hoveredCell) hoveredCell.classList.remove('hov');
  };
}

export function renderUsageChartInto(data, boxEl, lblEl, chartEl, animate, idPrefix = 'b', metricKey = 'tokens', rangeKey = '') {
  const series = data.series || [];
  const metric = CHART_METRICS[metricKey] || CHART_METRICS.tokens;
  if (rangeKey === 'all') {
    renderHeatmapInto(data, boxEl, lblEl, chartEl, metric, metricKey, idPrefix);
    return;
  }
  const isHourly = data.step === 3600;
  lblEl.textContent = `${metric.label} · ` + (isHourly ? 'theo giờ' : data.step === 86400 ? 'theo ngày' : 'theo tuần');

  const width = 1180;
  const height = 170;
  const padLeft = 52;
  const padTop = 8;
  const padBottom = 22;
  const plotWidth = width - padLeft - 6;
  const plotHeight = height - padTop - padBottom;

  const getValue = (point) => Number(point[metric.index] || 0);
  let yTop;
  if (metric.maxCap) {
    yTop = metric.maxCap;
  } else {
    const maxVal = Math.max(1, ...series.map(getValue));
    const magnitude = 10 ** Math.floor(Math.log10(maxVal));
    yTop = [1, 2, 2.5, 5, 10].map((factor) => factor * magnitude).find((val) => val >= maxVal);
  }
  const barSlotWidth = plotWidth / Math.max(1, series.length);
  const labelInterval = Math.ceil(series.length / 10);

  let svg = `<svg viewBox="0 0 ${width} ${height}" width="100%">`;
  [0, 0.5, 1].forEach((fraction) => {
    const y = padTop + plotHeight * (1 - fraction);
    const dash = fraction ? '3 4' : '';
    svg += `<line x1="${padLeft}" x2="${width}" y1="${y}" y2="${y}" stroke="var(--line)" stroke-dasharray="${dash}"/>`;
    svg += `<text x="${padLeft - 8}" y="${y + 4}" text-anchor="end">${metric.formatAxis(yTop * fraction)}</text>`;
  });

  series.forEach((point, index) => {
    const timestamp = point[0];
    const value = getValue(point);
    const x = padLeft + index * barSlotWidth;
    const barHeight = (value / yTop) * plotHeight;
    const barWidth = Math.min(34, barSlotWidth * 0.62);

    if (index % labelInterval === 0) {
      const date = new Date(timestamp * 1000);
      const label = isHourly
        ? String(date.getHours()).padStart(2, '0') + ':00'
        : date.toLocaleDateString('vi-VN', { day: '2-digit', month: '2-digit' });
      svg += `<text x="${x + barSlotWidth / 2}" y="${height - 5}" text-anchor="middle">${label}</text>`;
    }

    if (value) {
      svg += `<rect class="b" id="${idPrefix}${index}" x="${x + (barSlotWidth - barWidth) / 2}" y="${padTop + plotHeight - barHeight}" width="${barWidth}" height="${Math.max(barHeight, 1.5)}" rx="3" style="animation-delay:${index * 18}ms"/>`;
    }
    svg += `<rect x="${x}" y="${padTop}" width="${barSlotWidth}" height="${plotHeight}" fill="transparent" data-c="${index}"/>`;
  });
  svg += '</svg>';

  boxEl.classList.toggle('grow', !!animate);
  chartEl.innerHTML = svg;

  const tooltip = $('#tip');
  let hoveredBar = null;
  chartEl.onmousemove = (event) => {
    const hitEl = event.target.closest('[data-c]');
    if (hoveredBar) hoveredBar.classList.remove('hov');
    if (!hitEl) {
      tooltip.style.opacity = 0;
      return;
    }
    const index = +hitEl.dataset.c;
    const point = series[index];
    const [timestamp, reqCount, tokens] = point;
    hoveredBar = document.getElementById(idPrefix + index);
    if (hoveredBar) hoveredBar.classList.add('hov');
    const dateLabel = isHourly ? formatDateTime(timestamp) : new Date(timestamp * 1000).toLocaleDateString('vi-VN');
    const detailLine =
      metricKey === 'tokens' || metricKey === 'requests'
        ? `${formatNumber(reqCount)} lượt · ${formatNumber(tokens)} token`
        : `${metric.formatTip(point[metric.index])} · ${formatNumber(reqCount)} lượt`;
    tooltip.innerHTML = `<b>${dateLabel}</b><br>${detailLine}`;
    tooltip.style.opacity = 1;
    tooltip.style.left = Math.min(event.clientX + 14, innerWidth - 200) + 'px';
    tooltip.style.top = event.clientY + 14 + 'px';
  };
  chartEl.onmouseleave = () => {
    tooltip.style.opacity = 0;
    if (hoveredBar) hoveredBar.classList.remove('hov');
  };
}

let detailMetric = 'tokens';
let detailYear = null;

export function renderKpiPanel(totals, kpiKey, activeMetric, k1El, k2El) {
  const totalTokens = totals.total_tokens ?? (totals.input + totals.output + totals.cache_read + totals.cache_write);
  const cacheHitDenom = (totals.input || 0) + (totals.cache_read || 0) + (totals.cache_write || 0);
  const cacheHitPct = cacheHitDenom ? ((totals.cache_read / cacheHitDenom) * 100).toFixed(1) + '%' : '—';
  const speedText = totals.speed_tps == null ? '—' : totals.speed_tps.toFixed(1) + ' tok/s';

  const kpiCards = [
    { key: 'requests', label: 'Tổng lượt gọi', html: renderAnimatedNumber(kpiKey + 'r', totals.requests), title: '' },
    { key: 'tokens', label: 'Token xử lý', html: renderAnimatedNumber(kpiKey + 'p', totalTokens, 'fmt'), title: formatNumber(totalTokens) },
    { key: 'hit_rate', label: 'Tỉ lệ cache hit', html: cacheHitPct, title: '' },
    { key: 'speed', label: 'TB tốc độ', html: speedText, title: '', small: true },
  ];

  k1El.innerHTML = kpiCards
    .map(
      (card) =>
        `<button type="button" class="kpi-filter${activeMetric === card.key ? ' on' : ''}" data-metric="${card.key}" aria-pressed="${activeMetric === card.key}">` +
        `<div class="l">${card.label}</div>` +
        `<div class="v"${card.title ? ` title="${card.title}"` : ''}${card.small ? ' style="font-size:20px"' : ''}>${card.html}</div>` +
        '</button>'
    )
    .join('');

  k2El.innerHTML = [
    ['Input mới', 'input'],
    ['Output', 'output'],
    ['Cache write', 'cache_write'],
    ['Cache hit', 'cache_read'],
  ]
    .map(
      ([label, field]) =>
        `<div><div class="l">${label}</div><div class="v" title="${formatNumber(totals[field])}">${renderAnimatedNumber(kpiKey + field, totals[field], 'fmt')}</div></div>`
    )
    .join('');

  animateCounts(k1El);
  animateCounts(k2El);
}

function renderUsageChart(animate) {
  renderUsageChartInto(appState.detail, $('#chartBox'), $('#chartLbl'), $('#chart'), animate, 'b', detailMetric, appState.range);
}

function renderDetailTable(animate) {
  const detail = appState.detail;
  const logs = appState.logs;

  if (!$('#tabs button[data-tab]')) {
    $('#tabs').insertAdjacentHTML(
      'beforeend',
      '<button data-tab="logs">Request Logs<span class="n" id="nLogs"></span></button>' +
        '<button data-tab="models">Models<span class="n" id="nModels"></span></button>' +
        '<div class="dd cols-dd" id="colsDD">' +
        '<button type="button" class="btn sm dd-btn cols-btn" id="colsBtn" aria-haspopup="menu" aria-expanded="false">' +
        '<span>Cột</span><span class="cols-cnt" id="colsCnt"></span><svg class="chev"><use href="#i-chev"/></svg></button>' +
        '<div class="menu cols-menu" id="colsMenu" role="menu" hidden></div>' +
        '</div>'
    );
    $('#colsBtn').onclick = () => toggleColumnsMenu($('#colsMenu').hidden);
    $('#colsMenu').onkeydown = (event) => {
      if (event.key === 'Escape') {
        toggleColumnsMenu(false);
        $('#colsBtn').focus();
      }
    };
    $('#colsMenu').onclick = (event) => {
      const allBtn = event.target.closest('[data-col-all]');
      if (allBtn && !allBtn.disabled) {
        const allKeys = getTableColumns(appState.tab).map((col) => col.key);
        saveVisibleColumnKeys(appState.tab, allKeys);
        renderColumnsMenu();
        renderDetailTable(false);
        return;
      }
      const resetBtn = event.target.closest('[data-col-reset]');
      if (resetBtn) {
        localStorage.removeItem(getColumnStorageKey(appState.tab));
        renderColumnsMenu();
        renderDetailTable(false);
        return;
      }
      const colBtn = event.target.closest('[data-col]');
      if (!colBtn || colBtn.disabled) return;
      const key = colBtn.dataset.col;
      const visibleKeys = getVisibleColumnKeys(appState.tab);
      if (visibleKeys.has(key)) {
        visibleKeys.delete(key);
      } else {
        visibleKeys.add(key);
      }
      saveVisibleColumnKeys(appState.tab, visibleKeys);
      renderColumnsMenu();
      renderDetailTable(false);
    };
  }
  $('#nLogs').textContent = formatNumber(logs.total);
  $('#nModels').textContent = detail.models.length;
  document.querySelectorAll('[data-tab]').forEach((btn) => btn.classList.toggle('on', btn.dataset.tab === appState.tab));
  moveSlideIndicator($('#tabs'), 'button[data-tab]', '.ul');

  const visibleKeys = getVisibleColumnKeys(appState.tab);
  updateColumnsCount(appState.tab, visibleKeys);
  if (appState.tab === 'models') {
    if (!detail.models.length) {
      $('#tbl').innerHTML = '<div class="empty">Không có dữ liệu</div>';
    } else {
      $('#tbl').innerHTML = renderDynamicTable(detail.models, MODEL_COLUMNS, visibleKeys, animate, 30);
    }
    $('#foot').innerHTML = '';
    return;
  }

  const isToday = appState.range === 'today';
  if (!logs.rows.length) {
    $('#tbl').innerHTML = '<div class="empty">Không có lượt gọi trong khoảng này</div>';
  } else {
    $('#tbl').innerHTML = renderDynamicTable(logs.rows, LOG_COLUMNS, visibleKeys, animate, 22, (row) => ({
      timeStr: isToday ? new Date(row.ts * 1000).toLocaleTimeString('vi-VN') : formatDateTime(row.ts),
    }));
  }

  const totalPages = Math.max(1, Math.ceil(logs.total / appState.pageSize));
  const fromRow = logs.total ? appState.page * appState.pageSize + 1 : 0;
  const toRow = Math.min(logs.total, (appState.page + 1) * appState.pageSize);
  const sizeOptions = [10, 25, 50, 100]
    .map(
      (n) =>
        `<button role="option" data-sz="${n}" aria-selected="${n === appState.pageSize}">${n} dòng<svg class="ck"><use href="#i-check"/></svg></button>`
    )
    .join('');

  $('#foot').innerHTML =
    `<div class="foot-l"><span>${logs.total ? `<b>${formatNumber(fromRow)}–${formatNumber(toRow)}</b> / ${formatNumber(logs.total)} bản ghi` : '0 bản ghi'}</span><span class="fsep"></span>` +
    '<div class="dd" id="sizeDD">' +
    `<button class="btn sm dd-btn" id="sizeBtn" aria-haspopup="listbox" aria-expanded="false"><span>${appState.pageSize} / trang</span><svg class="chev"><use href="#i-chev"/></svg></button>` +
    `<div class="menu up" id="sizeMenu" role="listbox" hidden><div class="mh">Hiển thị mỗi trang</div>${sizeOptions}</div>` +
    '</div></div>' +
    '<div class="pager">' +
    `<button class="btn icon" data-pg="-1" title="Trang trước" ${appState.page <= 0 ? 'disabled' : ''}><svg><use href="#i-back"/></svg></button>` +
    `<label class="pgbox" title="Nhập số trang rồi nhấn Enter"><input id="pg" type="number" inputmode="numeric" min="1" max="${totalPages}" value="${appState.page + 1}" aria-label="Trang"><span>/ ${formatNumber(totalPages)}</span></label>` +
    `<button class="btn icon nxt" data-pg="1" title="Trang sau" ${appState.page >= totalPages - 1 ? 'disabled' : ''}><svg><use href="#i-back"/></svg></button>` +
    '</div>';

  $('#sizeBtn').onclick = () => toggleDetailSizeMenu($('#sizeMenu').hidden);
  $('#sizeMenu').onkeydown = (event) => {
    const items = [...document.querySelectorAll('#sizeMenu button')];
    const index = items.indexOf(document.activeElement);
    if (event.key === 'Escape') {
      toggleDetailSizeMenu(false);
      $('#sizeBtn').focus();
    } else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      const delta = event.key === 'ArrowDown' ? 1 : -1;
      items[(index + delta + items.length) % items.length].focus();
    }
  };
  $('#sizeMenu').onclick = (event) => {
    const btn = event.target.closest('[data-sz]');
    if (!btn) return;
    const nextSize = +btn.dataset.sz;
    toggleDetailSizeMenu(false);
    if (!event.detail) $('#sizeBtn').focus();
    if (nextSize !== appState.pageSize) {
      appState.pageSize = nextSize;
      appState.page = 0;
      loadAccountDetail(true);
    }
  };

  const pageInput = $('#pg');
  pageInput.onfocus = () => pageInput.select();
  pageInput.onkeydown = (event) => {
    if (event.key === 'Enter') pageInput.blur();
  };
  pageInput.onchange = () => {
    const nextPage = Math.min(totalPages, Math.max(1, parseInt(pageInput.value, 10) || 1));
    pageInput.value = nextPage;
    if (nextPage - 1 !== appState.page) {
      appState.page = nextPage - 1;
      loadAccountDetail(true);
    }
  };
}

function renderDetailView(animate) {
  const totals = appState.detail.totals;
  const kpiKey = appState.selectedEmail + appState.range;
  const query = buildAccountQuery();

  renderDetailHeader();
  $('#csv').href = '/api/export.csv?' + query;

  document.querySelectorAll('[data-range]').forEach((btn) => btn.classList.toggle('on', btn.dataset.range === appState.range));
  moveSlideIndicator($('#ranges'), 'button', '.pill');

  renderKpiPanel(totals, kpiKey, detailMetric, $('#k1'), $('#k2'));
  renderUsageChart(animate);
  renderDetailTable(animate);
}

export async function loadAccountDetail(animate) {
  const query = buildAccountQuery();
  const yearParam = appState.range === 'all' && detailYear ? `&year=${detailYear}` : '';
  const [detail, logs] = await Promise.all([
    apiGet('/api/account?' + query + yearParam),
    apiGet(`/api/logs?${query}&page=${appState.page}&size=${appState.pageSize}`),
  ]);
  const cacheKey = JSON.stringify([detail, logs]);
  if (!animate && cacheKey === appState.detailKey) {
    renderDetailHeader();
    return;
  }
  appState.detailKey = cacheKey;
  appState.detail = detail;
  appState.logs = logs;
  if (detail.year) detailYear = detail.year;
  renderDetailView(animate);
}

export function openAccountDetail(email) {
  appState.selectedEmail = email;
  appState.range = 'today';
  appState.page = 0;
  appState.tab = 'logs';
  appState.detail = null;
  appState.quotaKey = null;
  appState.detailKey = null;
  detailMetric = 'tokens';
  detailYear = null;
  renderDetailSkeleton();
  runViewTransition(() => {
    $('#list').hidden = true;
    $('#detail').hidden = false;
    scrollTo(0, 0);
  });
  loadAccountDetail(true).catch(() => {});
}

export function initAccountDetail(hooks) {
  $('#ranges').insertAdjacentHTML('beforeend', TIME_RANGES.map(([key, label]) => `<button data-range="${key}">${label}</button>`).join(''));

  $('#back').onclick = () => {
    appState.selectedEmail = null;
    runViewTransition(() => {
      $('#detail').hidden = true;
      $('#list').hidden = false;
      hooks.onBackToList();
    });
  };

  $('#dEdit').onclick = () => hooks.onOpenAccountDialog(getCurrentAccount());

  $('#detail').addEventListener('click', (event) => {
    const yearBtn = event.target.closest('[data-year]');
    if (yearBtn) {
      const nextYear = +yearBtn.dataset.year;
      if (nextYear && nextYear !== detailYear) {
        detailYear = nextYear;
        loadAccountDetail(true).catch(() => {});
      }
      return;
    }

    const metricBtn = event.target.closest('[data-metric]');
    if (metricBtn && appState.detail) {
      detailMetric = metricBtn.dataset.metric;
      document.querySelectorAll('#k1 [data-metric]').forEach((btn) => {
        const isActive = btn === metricBtn;
        btn.classList.toggle('on', isActive);
        btn.setAttribute('aria-pressed', isActive);
      });
      renderUsageChart(true);
      return;
    }

    const actionBtn = event.target.closest('[data-action]');
    if (actionBtn) {
      if (actionBtn.dataset.action === 'open-login') hooks.onOpenLogin();
      if (actionBtn.dataset.action === 'login-current') hooks.onOpenLogin(getCurrentAccount().email);
      return;
    }

    const rangeBtn = event.target.closest('[data-range]');
    if (rangeBtn) {
      appState.range = rangeBtn.dataset.range;
      appState.page = 0;
      document.querySelectorAll('[data-range]').forEach((btn) => btn.classList.toggle('on', btn === rangeBtn));
      moveSlideIndicator($('#ranges'), 'button', '.pill');
      loadAccountDetail(true);
      return;
    }

    const tabBtn = event.target.closest('[data-tab]');
    if (tabBtn) {
      appState.tab = tabBtn.dataset.tab;
      renderDetailTable(true);
      return;
    }

    const pageBtn = event.target.closest('[data-pg]');
    if (pageBtn && !pageBtn.disabled) {
      appState.page += +pageBtn.dataset.pg;
      loadAccountDetail(true);
    }
  });
}
