/**
 * Header summary bar, auto-refresh dropdown, upcoming resets popover, and custom context menu.
 */

import {
  $,
  escapeHtml,
  formatDuration,
  formatTimeAgo,
  formatDateTime,
  formatCountdown,
  formatClockHms,
  getDisplayName,
} from '../utils.js';
import { appState, getCurrentAccount, IS_DEV_MODE } from '../state.js';
import { apiPost } from '../api.js';
import { showToast } from '../toast.js';
import { getLowResetTimestamp, formatGroupName } from '../quota.js';

const AUTO_REFRESH_INTERVALS = [0, 1, 2, 5, 10, 15, 30, 60];
const RESET_WINDOW_SEC = 86400;

let autoRefreshMinutes = 5;

function renderSystemMetrics(metrics) {
  const sysEl = $('#sys');
  if (!metrics) {
    sysEl.hidden = true;
    return;
  }
  sysEl.hidden = false;
  sysEl.innerHTML = `RAM <b>${metrics.ram_mb} MB</b> · CPU <b>${metrics.cpu_pct}%</b>`;
  const procCount = metrics.proc_count || 1;
  const breakdown =
    metrics.ui_ram_mb > 0
      ? `Python: ${metrics.py_ram_mb} MB · WebView2: ${metrics.ui_ram_mb} MB`
      : `Python: ${metrics.py_ram_mb ?? metrics.ram_mb} MB`;
  sysEl.title =
    `Cụm AgyQuota (${procCount} tiến trình, PID gốc ${metrics.pid})\n` +
    `RAM (Private WS): ${metrics.ram_mb} MB (${breakdown})\n` +
    `Working Set: ${metrics.ws_mb ?? metrics.ram_mb} MB · Commit: ${metrics.priv_mb} MB\n` +
    `CPU: ${metrics.cpu_pct}% · DB: ${metrics.db_mb} MB · Uptime: ${formatDuration(metrics.uptime)}`;
}

export function renderSummaryBar(onRenderUpdate) {
  const status = appState.status || {};
  const now = Date.now() / 1000;
  const topVer = $('#topVer');
  if (topVer && status.version) {
    topVer.textContent = 'v' + status.version;
    topVer.hidden = false;
  }

  onRenderUpdate(status.update);
  renderSystemMetrics(status.sys);
  $('#agyWarn').hidden = status.agy_ok !== false || localStorage.hide_agy_warn === '1';

  const isBusy = status.scanning || status.quota_fetching;
  const syncParts = [];
  if (!isBusy && status.quota_last) {
    syncParts.push(
      `<span class="sum-item">Cập nhật <b data-ago="${status.quota_last}" title="Cập nhật lúc ${formatDateTime(status.quota_last)}">${formatTimeAgo(status.quota_last)}</b></span>`
    );
    syncParts.push(
      status.quota_next
        ? `<span class="sum-item">Làm mới sau <b>${formatCountdown(status.quota_next)}</b></span>`
        : '<span class="sum-item">Tự động: <b>tắt</b></span>'
    );
  }

  let leftMsg = appState.summaryHtml || '';
  if (status.scanning) {
    leftMsg = `<span class="sum-item">Đang quét <b>${status.done}/${status.total}</b>…</span>`;
  } else if (status.quota_fetching) {
    leftMsg = status.quota_total
      ? `<span class="sum-item">Đang cập nhật quota <b>(${status.quota_done}/${status.quota_total})</b>…</span>`
      : '<span class="sum-item">Đang cập nhật quota…</span>';
  }

  if (status.quota_last) {
    const nextText = status.quota_next
      ? ' · lần tới sau ' + formatDuration(Math.max(status.quota_next - now, 0))
      : ' · tự động: tắt';
    $('#autoBtn').title = `Quota cập nhật ${formatTimeAgo(status.quota_last)}${nextText}`;
  } else {
    $('#autoBtn').title = 'Tự động hỏi lại quota từ server';
  }

  $('#summary').innerHTML =
    `<div class="sum-left"><span class="dot ${isBusy ? 'busy' : ''}"></span>${leftMsg}</div>` +
    (syncParts.length ? `<div class="sum-right">${syncParts.join('<span class="sum-sep"></span>')}</div>` : '');
}

export function setAutoRefreshValue(minutes) {
  autoRefreshMinutes = minutes;
  $('#autoLbl').textContent = minutes ? minutes + ' phút' : 'Tắt';
  $('#autoBtn').classList.toggle('off', !minutes);
  document.querySelectorAll('#autoItems [data-v]').forEach((btn) => btn.setAttribute('aria-selected', +btn.dataset.v === minutes));
}

function toggleAutoMenu(open) {
  $('#autoMenu').hidden = !open;
  $('#autoBtn').setAttribute('aria-expanded', open);
  if (open) {
    (document.querySelector('#autoItems [aria-selected=true]') || document.querySelector('#autoItems button')).focus();
  }
}

function getUpcomingResets(now = Date.now() / 1000) {
  const items = [];
  for (const account of appState.accounts || []) {
    const groups = (account.quota && account.quota.groups) || [];
    for (const group of groups) {
      const resetTs = getLowResetTimestamp(group);
      const minRemaining = Math.min(...group.buckets.filter((bucket) => bucket.remaining != null).map((bucket) => bucket.remaining));
      if (resetTs > now - 60 && resetTs < now + RESET_WINDOW_SEC) {
        items.push({
          id: account.email || getDisplayName(account),
          name: getDisplayName(account),
          sub: `${formatGroupName(group.name)} · ${Math.round(minRemaining * 100)}%`,
          t: resetTs,
        });
      }
    }
    if (!groups.length && account.exhausted_until > now - 60 && account.exhausted_until < now + RESET_WINDOW_SEC) {
      items.push({
        id: account.email || getDisplayName(account),
        name: getDisplayName(account),
        sub: 'Ước lượng 5h · 0%',
        t: account.exhausted_until,
      });
    }
  }
  return items.sort((x, y) => x.t - y.t);
}

export function renderUpcomingResets() {
  const now = Date.now() / 1000;
  const items = getUpcomingResets(now);
  const pendingCount = new Set(items.filter((item) => item.t > now).map((item) => item.id)).size;

  $('#rsN').hidden = !pendingCount;
  $('#rsN').textContent = pendingCount;
  if ($('#rsMenu').hidden) return;

  if (!items.length) {
    $('#rsList').innerHTML = '<div class="rsempty">Không có tài khoản nào hồi trong 24 giờ tới</div>';
    return;
  }

  $('#rsList').innerHTML = items
    .map((item) => {
      const remaining = item.t - now;
      const stateClass = remaining <= 0 ? ' done' : remaining < 3600 ? ' soon' : '';
      const timeText = remaining <= 0 ? 'Đã hồi' : formatClockHms(remaining);
      return (
        `<div class="rsrow${stateClass}" title="Hồi lúc ${formatDateTime(item.t)}">` +
        `<div class="rsl"><div class="rsname">${escapeHtml(item.name)}</div><div class="rssub">${escapeHtml(item.sub)}</div></div>` +
        `<div class="rst">${timeText}</div></div>`
      );
    })
    .join('');
}

function toggleResetMenu(open) {
  $('#rsMenu').hidden = !open;
  $('#rsBtn').setAttribute('aria-expanded', open);
  renderUpcomingResets();
}

export function closeContextMenu() {
  $('#ctx').hidden = true;
}

function openContextMenu(x, y, items) {
  const menu = $('#ctx');
  menu.innerHTML = items
    .map((item, idx) => {
      if (item.head) return `<div class="mh">${escapeHtml(item.head)}</div>`;
      if (item.sep) return '<div class="sep"></div>';
      const iconHtml = item.icon ? `<svg><use href="#${item.icon}"/></svg>` : '';
      return `<button type="button" role="menuitem" data-ci="${idx}" class="${item.danger ? 'danger' : ''}">${iconHtml}<span>${escapeHtml(item.label)}</span></button>`;
    })
    .join('');

  menu.querySelectorAll('[data-ci]').forEach((btn) => {
    btn.onclick = () => {
      closeContextMenu();
      items[+btn.dataset.ci].fn();
    };
  });

  menu.hidden = false;
  const rect = menu.getBoundingClientRect();
  menu.style.left = Math.max(8, Math.min(x, innerWidth - rect.width - 8)) + 'px';
  menu.style.top = Math.max(8, Math.min(y, innerHeight - rect.height - 8)) + 'px';
}

export function initHeaderMenus(hooks) {
  $('#autoItems').innerHTML = AUTO_REFRESH_INTERVALS.map((minutes) => {
    const sep = minutes === 1 ? '<div class="sep"></div>' : '';
    const label = minutes ? `${minutes} phút` : 'Tắt <span class="sub">· chỉ khi bấm Làm mới</span>';
    return `${sep}<button role="option" data-v="${minutes}">${label}<svg class="ck"><use href="#i-check"/></svg></button>`;
  }).join('');

  $('#autoBtn').onclick = () => toggleAutoMenu($('#autoMenu').hidden);

  $('#autoMenu').onkeydown = (event) => {
    const items = [...document.querySelectorAll('#autoItems button')];
    const index = items.indexOf(document.activeElement);
    if (event.key === 'Escape') {
      toggleAutoMenu(false);
      $('#autoBtn').focus();
    } else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      const delta = event.key === 'ArrowDown' ? 1 : -1;
      items[(index + delta + items.length) % items.length].focus();
    }
  };

  $('#autoItems').onclick = async (event) => {
    const btn = event.target.closest('[data-v]');
    if (!btn) return;
    const nextVal = +btn.dataset.v;
    const prevVal = autoRefreshMinutes;
    setAutoRefreshValue(nextVal);
    toggleAutoMenu(false);
    if (!event.detail) $('#autoBtn').focus();
    if (nextVal === prevVal) return;

    try {
      const res = await apiPost('/api/settings', { refresh_minutes: nextVal });
      showToast(res.refresh_minutes ? `Tự động làm mới quota mỗi ${res.refresh_minutes} phút` : 'Đã tắt tự động làm mới');
      if (hooks.onRefreshIntervalChange) hooks.onRefreshIntervalChange(res.refresh_minutes);
      hooks.onReloadList();
    } catch (err) {
      setAutoRefreshValue(prevVal);
      showToast('Không lưu được: ' + err.message);
    }
  };

  $('#rsBtn').onclick = () => toggleResetMenu($('#rsMenu').hidden);

  document.addEventListener('click', (event) => {
    if (!event.target.closest('#autoDD')) toggleAutoMenu(false);
    if (!event.target.closest('#sizeDD')) hooks.onCloseDetailSizeMenu();
    if (!event.target.closest('#listSizeDD')) hooks.onCloseListSizeMenu();
    if (!event.target.closest('#colsDD')) hooks.onCloseColumnsMenu();
    if (!event.target.closest('#statsColsDD')) hooks.onCloseStatsColumnsMenu();
    if (!event.target.closest('#rsDD')) toggleResetMenu(false);
    if (!event.target.closest('#ctx')) closeContextMenu();
  });

  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && !$('#rsMenu').hidden) toggleResetMenu(false);
    const ctxMenu = $('#ctx');
    if (ctxMenu.hidden) return;
    if (event.key === 'Escape') {
      closeContextMenu();
      return;
    }
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      const buttons = [...ctxMenu.querySelectorAll('button')];
      const index = buttons.indexOf(document.activeElement);
      if (buttons.length) {
        const delta = event.key === 'ArrowDown' ? 1 : -1;
        buttons[(index + delta + buttons.length) % buttons.length].focus();
      }
    }
  });

  document.addEventListener('contextmenu', (event) => {
    if (event.target.closest('input,textarea,[contenteditable]')) return;
    event.preventDefault();
    toggleAutoMenu(false);
    hooks.onCloseDetailSizeMenu();
    toggleResetMenu(false);
    hooks.onCloseListSizeMenu();
    hooks.onCloseColumnsMenu();
    hooks.onCloseStatsColumnsMenu();

    const items = [];
    const selection = window.getSelection().toString().trim();
    if (selection) {
      items.push({ label: 'Sao chép', fn: () => navigator.clipboard.writeText(selection).then(() => showToast('Đã sao chép')) });
      items.push({ sep: true });
    }

    const card = event.target.closest('.acc');
    const account = card ? appState.accounts.find((item) => item.email === card.dataset.email) : null;
    if (account) {
      items.push({ head: getDisplayName(account) });
      items.push({ label: 'Xem chi tiết', fn: () => hooks.onOpenDetail(account.email) });
      if (account.email) {
        items.push({ label: 'Sao chép email', fn: () => navigator.clipboard.writeText(account.email).then(() => showToast('Đã sao chép email')) });
        items.push({ label: 'Cài đặt tài khoản', icon: 'i-gear', fn: () => hooks.onOpenAccountDialog(account) });
        if ((!account.logged_in && !account.shared) || (account.quota && account.quota.error)) {
          items.push({ label: 'Đăng nhập tài khoản', icon: 'i-plus', fn: () => hooks.onOpenLogin(account.email) });
        }
        items.push({
          label: 'Ẩn tài khoản',
          danger: true,
          fn: async () => {
            await apiPost('/api/account-settings', { email: account.email, hidden: true });
            showToast(`Đã ẩn ${getDisplayName(account)}`, async () => {
              await apiPost('/api/account-settings', { email: account.email, hidden: false });
              hooks.onReloadList();
            });
            hooks.onReloadList();
          },
        });
      }
      items.push({ sep: true });
      items.push({ label: 'Làm mới ngay', icon: 'i-refresh', fn: () => $('#refresh').click() });
    } else {
      items.push({ head: 'Agy Quota' });
      if (appState.selectedEmail !== null) {
        items.push({ label: 'Quay lại danh sách', icon: 'i-back', fn: () => $('#back').click() });
        items.push({ label: 'Xuất CSV', icon: 'i-down', fn: () => $('#csv').click() });
        if (getCurrentAccount().email) {
          items.push({ label: 'Cài đặt tài khoản', icon: 'i-gear', fn: () => hooks.onOpenAccountDialog(getCurrentAccount()) });
        }
        items.push({ sep: true });
      } else {
        items.push({
          label: `Chuyển giao diện ${appState.view === '1' ? 'Gọn' : 'Tập trung'}`,
          fn: () => hooks.onSetView(appState.view === '1' ? '4' : '1', true),
        });
        items.push({ label: 'Thêm tài khoản', icon: 'i-plus', fn: () => hooks.onOpenLogin('') });
        items.push({ sep: true });
      }
      items.push({ label: 'Làm mới ngay', icon: 'i-refresh', fn: () => $('#refresh').click() });
      if (IS_DEV_MODE) {
        items.push({ label: 'Tải lại UI (Dev)', icon: 'i-refresh', fn: () => location.reload() });
      }
      items.push({
        label: `Chuyển chế độ ${document.documentElement.dataset.theme === 'dark' ? 'Sáng' : 'Tối'}`,
        icon: 'i-moon',
        fn: () => $('#theme').click(),
      });
      items.push({ label: 'Cài đặt ứng dụng', icon: 'i-gear', fn: () => $('#settingsBtn').click() });
      items.push({ label: 'Mở thư mục dữ liệu', fn: () => apiPost('/api/open-data').catch((err) => showToast(err.message)) });
    }

    openContextMenu(event.clientX, event.clientY, items);
  });
}
