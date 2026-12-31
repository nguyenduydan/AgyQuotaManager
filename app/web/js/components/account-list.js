/**
 * Account list view: card grid (1/2/4/6 cols), tank mode, and paginated list table.
 */

import {
  $,
  escapeHtml,
  formatCompact,
  formatNumber,
  formatTimeAgo,
  formatDateTime,
  formatCountdown,
  getDisplayName,
  animateCounts,
  renderAnimatedNumber,
  moveSlideIndicator,
} from '../utils.js';
import { appState, GRID_COLUMNS, normalizeView, isAgyAvailable } from '../state.js';
import { apiPost } from '../api.js';
import { showToast } from '../toast.js';
import {
  WINDOW_LABELS,
  getPercentColor,
  getLowResetTimestamp,
  formatGroupName,
  renderActiveChip,
  getQuotaSummary,
  renderQuotaRows,
} from '../quota.js';

const renderedCards = new Map();
let renderedAgyOk = null;

function captureCardRects() {
  const rects = new Map();
  for (const cardEntry of renderedCards.values()) {
    rects.set(cardEntry.el, cardEntry.el.getBoundingClientRect());
  }
  return rects;
}

function animateCardFlip(prevRects, cardElements, container) {
  const moved = [];
  for (const el of cardElements) {
    const prev = prevRects.get(el);
    if (!prev) continue;
    const next = el.getBoundingClientRect();
    const dx = prev.left - next.left;
    const dy = prev.top - next.top;
    if (Math.abs(dx) < 0.5 && Math.abs(dy) < 0.5) continue;
    el.style.transition = 'none';
    el.style.transform = `translate3d(${dx}px, ${dy}px, 0)`;
    moved.push(el);
  }
  if (!moved.length) return;

  container.getBoundingClientRect();
  requestAnimationFrame(() => {
    for (const el of moved) {
      el.style.transition = 'transform var(--t-med) var(--ease)';
      el.style.transform = '';
      const onEnd = (event) => {
        if (event.target === el && event.propertyName === 'transform') {
          el.style.transition = '';
          el.removeEventListener('transitionend', onEnd);
        }
      };
      el.addEventListener('transitionend', onEnd);
    }
  });
}

export function syncViewControls() {
  const isList = appState.view === 'list';
  const isTank = appState.view === 'tank';

  document.querySelectorAll('#viewModeSeg button[data-mode]').forEach((btn) => {
    const active = btn.dataset.mode === (isList ? 'list' : isTank ? 'tank' : 'card');
    btn.classList.toggle('on', active);
    btn.setAttribute('aria-selected', active);
  });

  const colCtrl = $('#colCtrl');
  if (colCtrl) colCtrl.hidden = isList || isTank;

  const colIndex = Math.max(0, GRID_COLUMNS.indexOf(appState.cols));
  const slider = $('#colSlider');
  if (slider) slider.value = colIndex;
  const colVal = $('#colVal');
  if (colVal) colVal.textContent = appState.cols;

  document.querySelectorAll('#filterSeg button[data-filter]').forEach((btn) => {
    const active = btn.dataset.filter === appState.filter;
    btn.classList.toggle('on', active);
    btn.setAttribute('aria-selected', active);
  });

  document.querySelectorAll('#sortSeg button[data-sort]').forEach((btn) => {
    const active = btn.dataset.sort === appState.sort;
    btn.classList.toggle('on', active);
    btn.setAttribute('aria-selected', active);
  });

  requestAnimationFrame(() => {
    moveSlideIndicator($('#viewModeSeg'), 'button', '.pill');
    moveSlideIndicator($('#filterSeg'), 'button', '.pill');
    moveSlideIndicator($('#sortSeg'), 'button', '.pill');
  });
}

export async function setViewMode(view, shouldSave, onSettingsUpdated) {
  const normalized = normalizeView(view);
  const changed = normalized !== appState.view;
  appState.view = normalized;
  localStorage.ui_view = normalized;

  if (normalized !== 'list' && normalized !== 'tank') {
    appState.cols = normalized;
    localStorage.ui_cols = normalized;
  }

  syncViewControls();
  if (changed && appState.ready) {
    renderAccountList(false);
  }

  if (shouldSave) {
    appState.viewSaving = true;
    try {
      const updatedPrefs = await apiPost('/api/settings', { ui_view: normalized });
      if (appState.status) appState.status.prefs = updatedPrefs;
      if (!$('#settingsDlg').hidden && onSettingsUpdated) {
        onSettingsUpdated();
      }
    } catch (err) {
      showToast('Không lưu được giao diện: ' + err.message);
    } finally {
      appState.viewSaving = false;
    }
  }
}

function renderCardBodyHtml(account) {
  const today = account.today;
  const key = account.email;
  const cols = appState.view;
  const isSingleCol = cols === '1';

  const quota = getQuotaSummary(account);
  const currentChip = renderActiveChip(account);
  const quotaChip = account.email ? quota.chip : '<span class="chip">Không gán được tài khoản</span>';
  const allChips = [currentChip, quotaChip].filter(Boolean).join('');

  const totalTokens = today.input + today.output + today.cache_read + today.cache_write;
  const cacheTotal = today.cache_read + today.cache_write;
  const cacheHitPct = (today.cache_read / Math.max(1, today.input + today.cache_read + today.cache_write)) * 100;

  if (isSingleCol) {
    const emailRow = account.email && account.alias ? `<div class="mail">${escapeHtml(account.email)}</div>` : '';
    const chipsHtml = allChips ? `<div class="chips">${allChips}</div>` : '';
    const hitSuffix = totalTokens ? ` · Cache hit ${cacheHitPct.toFixed(1)}%` : '';

    return (
      `<div class="fhead"><div><div class="name">${escapeHtml(getDisplayName(account))}</div>${emailRow}</div>${chipsHtml}</div>` +
      renderQuotaRows(account, cols) +
      '<div class="fsum">' +
      `<div class="fbox"><div class="flbl">Token đã dùng hôm nay</div><div class="fbig" title="${formatNumber(totalTokens)} token">${renderAnimatedNumber(key + 'ft', totalTokens, 'fmt')}</div>` +
      `<div class="fsub">${renderAnimatedNumber(key + 'fr', today.requests)} lượt gọi${hitSuffix}</div>` +
      `<div class="fbreak"><span>Input <b title="${formatNumber(today.input)}">${formatCompact(today.input)}</b></span>` +
      `<span>Output <b title="${formatNumber(today.output)}">${formatCompact(today.output)}</b></span>` +
      `<span>Cache <b title="Read: ${formatNumber(today.cache_read)} · Write: ${formatNumber(today.cache_write)}">${formatCompact(cacheTotal)}</b></span></div></div>` +
      `<div class="fbox" style="justify-content:space-between"><div class="flbl">Trạng thái</div>` +
      `<div class="fsub" style="font-size:14px;color:var(--text);font-weight:600">Hoạt động ${formatTimeAgo(account.last_active)}</div>` +
      '<div class="ffoot"><span></span><span class="fmore">Xem chi tiết →</span></div></div>' +
      '</div>'
    );
  }

  const emailRow = account.email && account.alias ? `<div class="mail">${escapeHtml(account.email)}</div>` : '';
  const quotaChipRow = quotaChip ? `<div class="chips">${quotaChip}</div>` : '';
  return (
    `<div class="acc-id"><div class="acc-top"><div class="name">${escapeHtml(getDisplayName(account))}</div>${currentChip}</div>${emailRow}</div>` +
    quotaChipRow +
    renderQuotaRows(account, cols) +
    `<div class="kvs"><div class="kv"><span>Hôm nay</span><b>${renderAnimatedNumber(key + 'tr', today.requests)} lượt · ${renderAnimatedNumber(key + 'tt', totalTokens, 'fmt')}</b></div>` +
    `<div class="kv"><span>Hoạt động</span><b>${formatTimeAgo(account.last_active)}</b></div></div>`
  );
}

function getSortQuotaScore(account) {
  const quota = getQuotaSummary(account);
  if (quota.remain == null) return -1;
  return quota.remain + (quota.est ? 0 : 0.01);
}

function renderListBarHtml(label, pct, color, opts = {}) {
  const displayValue = opts.lbl != null ? opts.lbl : pct == null ? '—' : Math.round(pct) + '%';
  const titleAttr = opts.title ? ` title="${escapeHtml(opts.title)}"` : '';
  return `<div class="qb"${titleAttr}><span>${escapeHtml(label)}</span><div class="bar"><div style="--p:${pct ?? 0}%;background:${color}"></div></div><b>${escapeHtml(displayValue)}</b></div>`;
}

function renderListResetCell(account, groups) {
  const now = Date.now() / 1000;
  const soonestReset = (group) =>
    Math.min(...group.buckets.map((bucket) => (bucket.reset > now ? bucket.reset : Infinity)));

  const rows = groups
    .map((group) => [formatGroupName(group.name).replace(/ & .*/, ''), getLowResetTimestamp(group) || soonestReset(group)])
    .filter((entry) => entry[1] > now && entry[1] < Infinity);

  if (!groups.length && account.exhausted_until > now) {
    rows.push(['5 giờ', account.exhausted_until]);
  }

  if (!rows.length) {
    return '<span class="lrs-none">—</span>';
  }

  const itemsHtml = rows
    .map(
      ([label, ts]) =>
        `<span>${escapeHtml(label)}</span><b class="${ts - now < 3600 ? 'soon' : ''}" title="Hồi lúc ${formatDateTime(ts)}">${formatCountdown(ts)}</b>`
    )
    .join('');
  return `<div class="lrs">${itemsHtml}</div>`;
}

function renderListGroupCell(group, account, isPrimaryCol) {
  if (group) {
    const bars = group.buckets
      .map((bucket) => {
        const pct = bucket.remaining == null ? null : bucket.remaining * 100;
        return renderListBarHtml(WINDOW_LABELS[bucket.window] || escapeHtml(bucket.window), pct, getPercentColor(pct), {
          title: bucket.reset ? `Làm mới lúc ${formatDateTime(bucket.reset)}` : '',
        });
      })
      .join('');
    return `<div class="list-bars">${bars}</div>`;
  }

  if (isPrimaryCol && account.est && (account.est.remain != null || account.est.tokens > 0)) {
    const pct = account.est.remain == null ? null : Math.round(account.est.remain);
    return (
      '<div class="list-bars">' +
      renderListBarHtml('~5 giờ', pct, getPercentColor(pct), {
        title: 'Ước lượng 5 giờ',
        lbl: pct != null ? `~${pct}%` : formatCompact(account.est.tokens),
      }) +
      '</div>'
    );
  }

  if (isPrimaryCol) {
    if (!isAgyAvailable() && account.email) return '<button class="btn sm" data-login>Cài agy</button>';
    if (account.email && !account.shared && !account.logged_in) return '<button class="btn sm" data-login>Đăng nhập</button>';
    if (account.quota && account.quota.error) return '<button class="btn sm" data-login>Đăng nhập lại</button>';
  }
  return '<span style="color:var(--muted)">—</span>';
}

export function toggleListSizeMenu(open) {
  const menu = $('#listSizeMenu');
  const btn = $('#listSizeBtn');
  if (!menu || !btn) return;
  menu.hidden = !open;
  btn.setAttribute('aria-expanded', open);
  if (open) {
    (menu.querySelector('[aria-selected=true]') || menu.querySelector('button')).focus();
  }
}

function renderListTable(filteredAccounts) {
  const tbody = $('#listBody');
  const foot = $('#listFoot');
  const totalPages = Math.max(1, Math.ceil(filteredAccounts.length / appState.listSize));
  if (appState.listPage >= totalPages) appState.listPage = totalPages - 1;

  const start = appState.listPage * appState.listSize;
  const pageItems = filteredAccounts.slice(start, start + appState.listSize);

  if (!filteredAccounts.length) {
    const emptyMsg = appState.accounts.length ? 'Không có tài khoản nào khớp bộ lọc.' : 'Chưa có tài khoản nào.';
    tbody.innerHTML = `<tr><td colspan="7" style="text-align:center;padding:28px;color:var(--muted)">${emptyMsg}</td></tr>`;
  } else {
    tbody.innerHTML = pageItems
      .map((account) => {
        const groups = (account.quota && account.quota.groups) || [];
        const geminiGroup = groups.find((group) => /gemini/i.test(group.name || '')) || groups[0] || null;
        const otherGroup = groups.find((group) => group !== geminiGroup) || null;
        const today = account.today;
        const totalTokens = today.input + today.output + today.cache_read + today.cache_write;
        const quota = getQuotaSummary(account);
        const currentChip = renderActiveChip(account);
        const exhaustedChip = quota.remain === 0 ? '<span class="chip bad" style="margin-left:6px">Hết quota</span>' : '';
        const emailLine = account.email && account.alias ? `<div class="list-mail">${escapeHtml(account.email)}</div>` : '';

        return (
          `<tr data-email="${escapeHtml(account.email)}">` +
          `<td><div class="list-name">${escapeHtml(getDisplayName(account))}${currentChip ? `<span style="margin-left:6px">${currentChip}</span>` : ''}${exhaustedChip}</div>${emailLine}</td>` +
          `<td>${renderListGroupCell(geminiGroup, account, true)}</td>` +
          `<td>${renderListGroupCell(otherGroup, account, false)}</td>` +
          `<td>${renderListResetCell(account, groups)}</td>` +
          `<td class="r">${formatNumber(today.requests)} lượt · <b>${formatCompact(totalTokens)}</b></td>` +
          `<td class="r" style="color:var(--muted)">${formatTimeAgo(account.last_active)}</td>` +
          `<td class="r">${account.email ? '<button class="lgear" title="Cài đặt tài khoản"><svg><use href="#i-gear"/></svg></button>' : ''}</td>` +
          '</tr>'
        );
      })
      .join('');
  }

  const sizeOptions = [10, 20, 50]
    .map(
      (n) =>
        `<button type="button" role="option" data-lsz="${n}" aria-selected="${appState.listSize === n}">${n} dòng<svg class="ck"><use href="#i-check"/></svg></button>`
    )
    .join('');

  const rangeStart = filteredAccounts.length ? start + 1 : 0;
  const rangeEnd = Math.min(filteredAccounts.length, start + appState.listSize);

  foot.innerHTML =
    `<div class="foot-l"><span><b>${rangeStart}–${rangeEnd}</b> / ${filteredAccounts.length} tài khoản</span><span class="fsep"></span>` +
    `<div class="dd" id="listSizeDD"><button type="button" class="btn sm dd-btn" id="listSizeBtn" aria-haspopup="listbox" aria-expanded="false"><span>${appState.listSize} / trang</span><svg class="chev"><use href="#i-chev"/></svg></button>` +
    `<div class="menu up" id="listSizeMenu" role="listbox" hidden><div class="mh">Hiển thị mỗi trang</div>${sizeOptions}</div></div></div>` +
    '<div class="pager">' +
    `<button type="button" class="btn icon" id="lprev" title="Trang trước"${appState.listPage <= 0 ? ' disabled' : ''}><svg><use href="#i-back"/></svg></button>` +
    `<span class="pgbox" style="padding:0 10px"><span>${appState.listPage + 1} / ${totalPages}</span></span>` +
    `<button type="button" class="btn icon nxt" id="lnext" title="Trang sau"${appState.listPage + 1 >= totalPages ? ' disabled' : ''}><svg><use href="#i-back"/></svg></button>` +
    '</div>';

  $('#listSizeBtn').onclick = () => toggleListSizeMenu($('#listSizeMenu').hidden);
  $('#listSizeMenu').onclick = (event) => {
    const btn = event.target.closest('[data-lsz]');
    if (!btn) return;
    toggleListSizeMenu(false);
    appState.listSize = +btn.dataset.lsz;
    localStorage.list_size = appState.listSize;
    appState.listPage = 0;
    renderAccountList(false);
  };
  $('#lprev').onclick = () => {
    if (appState.listPage > 0) {
      appState.listPage -= 1;
      renderAccountList(false);
    }
  };
  $('#lnext').onclick = () => {
    if (appState.listPage + 1 < totalPages) {
      appState.listPage += 1;
      renderAccountList(false);
    }
  };
}

export function updateSummaryHtml() {
  const allAccounts = appState.accounts;
  const realAccounts = allAccounts.filter((account) => account.email);
  const exhaustedCount = realAccounts.filter((account) => getQuotaSummary(account).remain === 0).length;
  const totalRequests = allAccounts.reduce((sum, account) => sum + account.today.requests, 0);
  const totalTokens = allAccounts.reduce(
    (sum, account) => sum + (account.today.input || 0) + (account.today.output || 0) + (account.today.cache_read || 0) + (account.today.cache_write || 0),
    0
  );

  const summaryParts = [`<span class="sum-item"><b>${realAccounts.length}</b> tài khoản</span>`];
  if (exhaustedCount) {
    summaryParts.push(`<span class="sum-item"><b style="color:var(--bad)">${exhaustedCount}</b> hết quota</span>`);
  }
  summaryParts.push(`<span class="sum-item"><b>${formatNumber(totalRequests)}</b> lượt hôm nay</span>`);
  summaryParts.push(
    `<span class="sum-item" title="${formatNumber(totalTokens)} token"><b>${formatCompact(totalTokens)}</b> token</span>` +
      '<button type="button" class="sum-link" data-action="open-stats" title="Xem tổng hợp chi tiết từng tài khoản">Tổng hợp <span aria-hidden="true">→</span></button>'
  );
  appState.summaryHtml = summaryParts.join('<span class="sum-sep"></span>');
}

export function renderAccountList(animate = true, options = {}) {
  const cardsContainer = $('#cards');
  const listPanel = $('#listPanel');
  const allAccounts = appState.accounts;
  const seenEmails = new Set();
  const agyOk = isAgyAvailable();
  const isList = appState.view === 'list';
  const useFlip =
    !!options.flip &&
    !isList &&
    renderedCards.size > 0 &&
    !matchMedia('(prefers-reduced-motion: reduce)').matches;
  const prevRects = useFlip ? captureCardRects() : null;

  let filtered = allAccounts.filter((account) => {
    if (appState.filter === 'all') return true;
    const quota = getQuotaSummary(account);
    const isLow = !!account.exhausted_until || (quota.remain != null && quota.remain <= 15);
    return appState.filter === 'low' ? isLow : !isLow;
  });

  const currentRank = (account) => (account.current && account.current.length ? 1 : 0);
  if (appState.sort === 'quota') {
    filtered = [...filtered].sort(
      (x, y) => currentRank(y) - currentRank(x) || getSortQuotaScore(y) - getSortQuotaScore(x) || (y.last_active || 0) - (x.last_active || 0)
    );
  } else {
    filtered = [...filtered].sort((x, y) => currentRank(y) - currentRank(x) || (y.last_active || 0) - (x.last_active || 0));
  }

  updateSummaryHtml();

  cardsContainer.hidden = isList;
  listPanel.hidden = !isList;
  if (isList) {
    renderListTable(filtered);
    return;
  }

  cardsContainer.dataset.mode = appState.view === 'tank' ? 'tank' : 'card';
  cardsContainer.style.setProperty('--cols', appState.cols);
  cardsContainer.dataset.cols = appState.cols;

  if (renderedAgyOk !== agyOk) {
    renderedCards.clear();
    cardsContainer.innerHTML = '';
    renderedAgyOk = agyOk;
  }

  cardsContainer.querySelectorAll('.skel,.emptybox').forEach((el) => el.remove());

  const keptElements = [];
  filtered.forEach((account, index) => {
    let cardEntry = renderedCards.get(account.email);
    if (!cardEntry) {
      const cardEl = document.createElement('div');
      if (useFlip) {
        cardEl.className = 'acc filter-in';
      } else if (animate) {
        cardEl.className = 'acc enter';
        cardEl.style.setProperty('--d', index * 40 + 'ms');
      } else {
        cardEl.className = 'acc';
      }
      cardEl.dataset.email = account.email;
      cardEl.innerHTML =
        '<div class="body"></div>' +
        (account.email ? '<button class="gear" title="Cài đặt tài khoản"><svg><use href="#i-gear"/></svg></button>' : '');
      cardEl.addEventListener('animationend', (event) => {
        if (event.target === cardEl) cardEl.classList.remove('enter', 'filter-in');
      });
      cardEntry = { el: cardEl, html: '' };
      renderedCards.set(account.email, cardEntry);
    }

    cardEntry.el.classList.toggle('is-cur', !!(account.current && account.current.length));
    const nextHtml = renderCardBodyHtml(account);
    if (nextHtml !== cardEntry.html) {
      cardEntry.html = nextHtml;
      const bodyEl = cardEntry.el.querySelector('.body');
      bodyEl.innerHTML = nextHtml;
      if (animate) animateCounts(bodyEl);
    }
    if (cardsContainer.children[index] !== cardEntry.el) {
      cardsContainer.insertBefore(cardEntry.el, cardsContainer.children[index] || null);
    }
    keptElements.push(cardEntry.el);
    seenEmails.add(account.email);
  });

  for (const [email, cardEntry] of renderedCards) {
    if (!seenEmails.has(email)) {
      renderedCards.delete(email);
      cardEntry.el.remove();
    }
  }

  if (useFlip && prevRects) {
    animateCardFlip(prevRects, keptElements, cardsContainer);
  }

  if (!filtered.length) {
    if (allAccounts.length) {
      cardsContainer.insertAdjacentHTML(
        'beforeend',
        '<div class="emptybox">Không có tài khoản nào khớp bộ lọc.<br><button class="btn" id="resetFilter" style="margin-top:12px">Xem tất cả</button></div>'
      );
    } else if (agyOk) {
      cardsContainer.insertAdjacentHTML(
        'beforeend',
        '<div class="emptybox">Chưa có tài khoản nào.<br>Đăng nhập tài khoản Google bạn dùng cho Antigravity.<br>' +
          '<button class="btn primary" data-action="open-login"><svg><use href="#i-plus"/></svg>Thêm tài khoản</button></div>'
      );
    } else {
      cardsContainer.insertAdjacentHTML(
        'beforeend',
        '<div class="emptybox">Chưa có dữ liệu log từ Antigravity 2.0.<br>Hãy dùng Antigravity để tạo log, hoặc cài <code>agy</code> CLI để thêm tài khoản và xem % quota.<br>' +
          '<div style="display:flex;gap:8px;justify-content:center;margin-top:14px">' +
          '<button class="btn" data-action="refresh">Quét lại log</button>' +
          '<button class="btn primary" data-action="open-login">Cài agy CLI</button></div></div>'
      );
    }

    const resetBtn = $('#resetFilter');
    if (resetBtn) {
      resetBtn.onclick = () => {
        appState.filter = 'all';
        syncViewControls();
        renderAccountList(false, { flip: true });
      };
    }
  }
}

export function initAccountList(hooks) {
  $('#viewModeSeg').onclick = (event) => {
    const btn = event.target.closest('[data-mode]');
    if (!btn) return;
    const mode = btn.dataset.mode;
    const targetView = mode === 'list' ? 'list' : mode === 'tank' ? 'tank' : appState.cols;
    setViewMode(targetView, true, hooks.onRenderSettings);
  };

  $('#colSlider').oninput = (event) => setViewMode(GRID_COLUMNS[+event.target.value], false, hooks.onRenderSettings);
  $('#colSlider').onchange = (event) => setViewMode(GRID_COLUMNS[+event.target.value], true, hooks.onRenderSettings);

  $('#filterSeg').onclick = (event) => {
    const btn = event.target.closest('[data-filter]');
    if (btn && btn.dataset.filter !== appState.filter) {
      appState.filter = btn.dataset.filter;
      syncViewControls();
      renderAccountList(false, { flip: true });
    }
  };

  $('#sortSeg').onclick = (event) => {
    const btn = event.target.closest('[data-sort]');
    if (btn && btn.dataset.sort !== appState.sort) {
      appState.sort = btn.dataset.sort;
      localStorage.ui_sort = appState.sort;
      syncViewControls();
      renderAccountList(false, { flip: true });
    }
  };

  $('#listBody').addEventListener('click', (event) => {
    const row = event.target.closest('tr[data-email]');
    if (!row) return;
    const account = appState.accounts.find((item) => item.email === row.dataset.email);
    if (!account) return;
    if (event.target.closest('[data-login]')) {
      hooks.onOpenLogin(account.email);
      return;
    }
    if (event.target.closest('.lgear')) {
      hooks.onOpenAccountDialog(account);
      return;
    }
    if (account.email) {
      hooks.onOpenDetail(account.email);
    }
  });

  $('#cards').addEventListener('click', (event) => {
    const actionBtn = event.target.closest('[data-action]');
    if (actionBtn) {
      if (actionBtn.dataset.action === 'open-login') hooks.onOpenLogin();
      if (actionBtn.dataset.action === 'refresh') hooks.onRefresh();
      return;
    }

    const card = event.target.closest('.acc');
    if (!card) return;
    const account = appState.accounts.find((item) => item.email === card.dataset.email);
    if (!account) return;
    if (event.target.closest('.gear')) {
      hooks.onOpenAccountDialog(account);
      return;
    }
    if (event.target.closest('[data-login]')) {
      hooks.onOpenLogin(account.email);
      return;
    }
    hooks.onOpenDetail(account.email);
  });

  syncViewControls();
}
