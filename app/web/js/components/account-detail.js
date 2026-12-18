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

function renderUsageChart(animate) {
  const detail = appState.detail;
  const series = detail.series;
  const isHourly = detail.step === 3600;
  $('#chartLbl').textContent = 'Token · ' + (isHourly ? 'theo giờ' : detail.step === 86400 ? 'theo ngày' : 'theo tuần');

  const width = 1180;
  const height = 170;
  const padLeft = 52;
  const padTop = 8;
  const padBottom = 22;
  const plotWidth = width - padLeft - 6;
  const plotHeight = height - padTop - padBottom;

  const maxTokens = Math.max(1, ...series.map((point) => point[2]));
  const magnitude = 10 ** Math.floor(Math.log10(maxTokens));
  const yTop = [1, 2, 2.5, 5, 10].map((factor) => factor * magnitude).find((val) => val >= maxTokens);
  const barSlotWidth = plotWidth / Math.max(1, series.length);
  const labelInterval = Math.ceil(series.length / 10);

  let svg = `<svg viewBox="0 0 ${width} ${height}" width="100%">`;
  [0, 0.5, 1].forEach((fraction) => {
    const y = padTop + plotHeight * (1 - fraction);
    const dash = fraction ? '3 4' : '';
    svg += `<line x1="${padLeft}" x2="${width}" y1="${y}" y2="${y}" stroke="var(--line)" stroke-dasharray="${dash}"/>`;
    svg += `<text x="${padLeft - 8}" y="${y + 4}" text-anchor="end">${formatAxis(yTop * fraction)}</text>`;
  });

  series.forEach(([timestamp, , tokens], index) => {
    const x = padLeft + index * barSlotWidth;
    const barHeight = (tokens / yTop) * plotHeight;
    const barWidth = Math.min(34, barSlotWidth * 0.62);

    if (index % labelInterval === 0) {
      const date = new Date(timestamp * 1000);
      const label = isHourly
        ? String(date.getHours()).padStart(2, '0') + ':00'
        : date.toLocaleDateString('vi-VN', { day: '2-digit', month: '2-digit' });
      svg += `<text x="${x + barSlotWidth / 2}" y="${height - 5}" text-anchor="middle">${label}</text>`;
    }

    if (tokens) {
      svg += `<rect class="b" id="b${index}" x="${x + (barSlotWidth - barWidth) / 2}" y="${padTop + plotHeight - barHeight}" width="${barWidth}" height="${Math.max(barHeight, 1.5)}" rx="3" style="animation-delay:${index * 18}ms"/>`;
    }
    svg += `<rect x="${x}" y="${padTop}" width="${barSlotWidth}" height="${plotHeight}" fill="transparent" data-c="${index}"/>`;
  });
  svg += '</svg>';

  $('#chartBox').classList.toggle('grow', !!animate);
  $('#chart').innerHTML = svg;

  const tooltip = $('#tip');
  let hoveredBar = null;
  $('#chart').onmousemove = (event) => {
    const hitEl = event.target.closest('[data-c]');
    if (hoveredBar) hoveredBar.classList.remove('hov');
    if (!hitEl) {
      tooltip.style.opacity = 0;
      return;
    }
    const index = +hitEl.dataset.c;
    const [timestamp, reqCount, tokens] = series[index];
    hoveredBar = document.getElementById('b' + index);
    if (hoveredBar) hoveredBar.classList.add('hov');
    const dateLabel = isHourly ? formatDateTime(timestamp) : new Date(timestamp * 1000).toLocaleDateString('vi-VN');
    tooltip.innerHTML = `<b>${dateLabel}</b><br>${formatNumber(reqCount)} lượt · ${formatNumber(tokens)} token`;
    tooltip.style.opacity = 1;
    tooltip.style.left = Math.min(event.clientX + 14, innerWidth - 200) + 'px';
    tooltip.style.top = event.clientY + 14 + 'px';
  };
  $('#chart').onmouseleave = () => {
    tooltip.style.opacity = 0;
    if (hoveredBar) hoveredBar.classList.remove('hov');
  };
}

function renderDetailTable(animate) {
  const detail = appState.detail;
  const logs = appState.logs;

  if (!$('#tabs button')) {
    $('#tabs').insertAdjacentHTML(
      'beforeend',
      '<button data-tab="logs">Request Logs<span class="n" id="nLogs"></span></button><button data-tab="models">Models<span class="n" id="nModels"></span></button>'
    );
  }
  $('#nLogs').textContent = formatNumber(logs.total);
  $('#nModels').textContent = detail.models.length;
  document.querySelectorAll('[data-tab]').forEach((btn) => btn.classList.toggle('on', btn.dataset.tab === appState.tab));
  moveSlideIndicator($('#tabs'), 'button', '.ul');

  const fadeAttr = animate ? ' class="fade"' : '';
  if (appState.tab === 'models') {
    if (!detail.models.length) {
      $('#tbl').innerHTML = '<div class="empty">Không có dữ liệu</div>';
    } else {
      const rowsHtml = detail.models
        .map(
          (model, idx) =>
            `<tr style="animation-delay:${idx * 30}ms"><td class="mono">${escapeHtml(model.model)}</td>` +
            `<td class="r">${formatNumber(model.requests)}</td><td class="r">${formatCompact(model.input)}</td>` +
            `<td class="r">${formatCompact(model.output)}</td><td class="r">${formatCompact(model.cache_read)}</td>` +
            `<td class="r">${formatCompact(model.cache_write)}</td><td class="r">${formatHitRate(model)}</td>` +
            `<td class="r">${formatTimeAgo(model.last)}</td></tr>`
        )
        .join('');
      $('#tbl').innerHTML =
        '<table><thead><tr><th>Model</th><th class="r">Lượt gọi</th><th class="r">Input mới</th><th class="r">Output</th>' +
        `<th class="r">Cache hit</th><th class="r">Cache write</th><th class="r">Hit rate</th><th class="r">Gần nhất</th></tr></thead><tbody${fadeAttr}>${rowsHtml}</tbody></table>`;
    }
    $('#foot').innerHTML = '';
    return;
  }

  const isToday = appState.range === 'today';
  if (!logs.rows.length) {
    $('#tbl').innerHTML = '<div class="empty">Không có lượt gọi trong khoảng này</div>';
  } else {
    const rowsHtml = logs.rows
      .map((row, idx) => {
        const timeStr = isToday ? new Date(row.ts * 1000).toLocaleTimeString('vi-VN') : formatDateTime(row.ts);
        return (
          `<tr style="animation-delay:${idx * 22}ms"><td>${timeStr}</td><td><span class="chip">${escapeHtml(row.source)}</span></td>` +
          `<td class="mono">${escapeHtml(row.model)}</td><td class="t" title="${escapeHtml(row.conv)}">${escapeHtml(row.conv)}</td>` +
          `<td class="r">${formatNumber(row.input)}</td><td class="r">${formatNumber(row.output)}</td>` +
          `<td class="r">${formatCompact(row.cache_read)}</td><td class="r">${formatNumber(row.cache_write)}</td>` +
          `<td class="r">${formatHitRate(row)}</td></tr>`
        );
      })
      .join('');
    $('#tbl').innerHTML =
      '<table><thead><tr><th>Thời gian</th><th>Nguồn</th><th>Model</th><th>Hội thoại</th><th class="r">Input mới</th>' +
      `<th class="r">Output</th><th class="r">Cache hit</th><th class="r">Cache write</th><th class="r">Hit rate</th></tr></thead><tbody${fadeAttr}>${rowsHtml}</tbody></table>`;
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

  const totalTokens = totals.input + totals.output + totals.cache_read + totals.cache_write;
  const cacheHitPct = (totals.cache_read / Math.max(1, totals.input + totals.cache_read + totals.cache_write)) * 100;

  $('#k1').innerHTML =
    `<div><div class="l">Tổng lượt gọi</div><div class="v">${renderAnimatedNumber(kpiKey + 'r', totals.requests)}</div></div>` +
    `<div><div class="l">Token xử lý</div><div class="v" title="${formatNumber(totalTokens)}">${renderAnimatedNumber(kpiKey + 'p', totalTokens, 'fmt')}</div></div>` +
    `<div><div class="l">Tỉ lệ cache hit</div><div class="v">${totalTokens ? cacheHitPct.toFixed(1) + '%' : '—'}</div></div>` +
    `<div><div class="l">Lần gọi gần nhất</div><div class="v" style="font-size:20px">${totals.last ? formatTimeAgo(totals.last) : '—'}</div></div>`;

  $('#k2').innerHTML = [
    ['Input mới', 'input'],
    ['Output', 'output'],
    ['Cache write', 'cache_write'],
    ['Cache hit', 'cache_read'],
  ]
    .map(([label, field]) => `<div><div class="l">${label}</div><div class="v" title="${formatNumber(totals[field])}">${renderAnimatedNumber(kpiKey + field, totals[field], 'fmt')}</div></div>`)
    .join('');

  animateCounts($('#k1'));
  animateCounts($('#k2'));
  renderUsageChart(animate);
  renderDetailTable(animate);
}

export async function loadAccountDetail(animate) {
  const query = buildAccountQuery();
  const [detail, logs] = await Promise.all([
    apiGet('/api/account?' + query),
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
  renderDetailView(animate);
}

export function openAccountDetail(email) {
  appState.selectedEmail = email;
  appState.page = 0;
  appState.tab = 'logs';
  appState.detail = null;
  appState.quotaKey = null;
  appState.detailKey = null;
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
