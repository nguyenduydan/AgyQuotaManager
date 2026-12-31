/**
 * Application entry point: wires components, polling loops, theme, and desktop guards.
 */

import {
  $,
  TIMEZONE_OFFSET,
  formatDuration,
  formatTimeAgo,
  runViewTransition,
  moveSlideIndicator,
} from './utils.js';
import { appState, networkState, normalizeView, IS_DEV_MODE } from './state.js';
import { apiGet, apiPost, initOfflineOverlay } from './api.js';
import { showToast } from './toast.js';
import { initSnowEffect } from './snow.js';
import {
  syncViewControls,
  setViewMode,
  renderAccountList,
  updateSummaryHtml,
  toggleListSizeMenu,
  initAccountList,
} from './components/account-list.js';
import {
  openAccountDetail,
  loadAccountDetail,
  renderDetailHeader,
  toggleDetailSizeMenu,
  toggleColumnsMenu,
  initAccountDetail,
} from './components/account-detail.js';
import {
  initStatsView,
  isStatsOpen,
  loadStatsView,
  closeStatsView,
  toggleStatsColumnsMenu,
} from './components/stats-view.js';
import {
  openAccountDialog,
  openLoginDialog,
  renderUpdateStatus,
  renderAppSettings,
  initModals,
} from './components/modals.js';
import {
  renderSummaryBar,
  setAutoRefreshValue,
  renderUpcomingResets,
  closeContextMenu,
  initHeaderMenus,
} from './components/header-menus.js';

let fastPollTimer = null;
let isRefreshing = false;

function updateBootOverlay(status, accounts) {
  const isDone = (accounts && accounts.length > 0) || (status && status.last_scan > 0);
  if (!isDone) {
    if (!status || status.scanning || !status.last_scan) {
      $('#bTxt').textContent =
        status && status.total ? `Đang quét log tài khoản (${status.done}/${status.total})…` : 'Đang quét log tài khoản…';
    } else {
      $('#bTxt').textContent = 'Đang khởi tạo dữ liệu…';
    }
    return false;
  }

  if (!appState.ready) {
    appState.ready = true;
    const bootEl = $('#boot');
    if (bootEl && !bootEl.hidden) {
      bootEl.classList.add('out');
      setTimeout(() => {
        bootEl.hidden = true;
        bootEl.classList.remove('out');
      }, 350);
    }
  }
  return true;
}

async function loadAccountList() {
  clearTimeout(fastPollTimer);
  try {
    const data = await apiGet('/api/accounts?tz=' + TIMEZONE_OFFSET);
    appState.accounts = data.accounts;
    appState.status = data.status;

    const serverView = data.status.prefs && data.status.prefs.ui_view;
    if (!appState.viewSaving && serverView && normalizeView(serverView) !== appState.view) {
      appState.view = normalizeView(serverView);
      localStorage.ui_view = appState.view;
      syncViewControls();
    }

    if ($('#autoMenu').hidden) {
      setAutoRefreshValue(data.status.refresh_minutes);
    }
    scheduleAutoRefresh(data.status);

    updateBootOverlay(data.status, data.accounts);
    renderUpcomingResets();

    if (appState.ready) {
      if (isStatsOpen()) {
        updateSummaryHtml();
        renderSummaryBar(renderUpdateStatus);
      } else if (appState.selectedEmail === null) {
        renderAccountList();
        syncViewControls();
        renderSummaryBar(renderUpdateStatus);
      } else {
        updateSummaryHtml();
        renderDetailHeader();
        renderSummaryBar(renderUpdateStatus);
      }
    }

    const updState = data.status.update && data.status.update.state;
    const isUrgentPoll =
      !appState.ready ||
      data.status.quota_fetching ||
      !data.status.quota_last ||
      updState === 'downloading' ||
      updState === 'applying';
    const shouldPollFast = isUrgentPoll || data.status.scanning;

    if (shouldPollFast) {
      fastPollTimer = setTimeout(loadAccountList, isUrgentPoll ? 700 : 1500);
    }
  } catch {
    // Offline overlay handles network loss
  }
}

async function triggerManualRefresh() {
  if (isRefreshing) return;
  isRefreshing = true;
  $('#refresh').classList.add('spin');

  try {
    const startedAt = Date.now() / 1000;
    await apiPost('/api/rescan');
    await new Promise((resolve) => setTimeout(resolve, 600));

    for (let i = 0; i < 80; i++) {
      const data = await apiGet('/api/accounts?tz=' + TIMEZONE_OFFSET);
      const loggedAccounts = data.accounts.filter((account) => account.logged_in || account.shared);
      const quotasDone = loggedAccounts.every((account) => account.quota && account.quota.fetched >= startedAt - 1);
      if (!data.status.scanning && quotasDone) break;
      await new Promise((resolve) => setTimeout(resolve, 500));
    }

    await loadAccountList();
    if (appState.selectedEmail !== null) {
      await loadAccountDetail(false);
    }
    showToast('Đã cập nhật dữ liệu mới nhất');
  } catch (err) {
    showToast('Không làm mới được: ' + err.message);
  } finally {
    isRefreshing = false;
    $('#refresh').classList.remove('spin');
  }
}

// Theme initialization
document.documentElement.dataset.theme = localStorage.theme || 'dark';
$('#theme').onclick = () =>
  runViewTransition(() => {
    const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
    document.documentElement.dataset.theme = next;
    localStorage.theme = next;
  });

initSnowEffect();

$('#refresh').onclick = triggerManualRefresh;
if (IS_DEV_MODE) {
  const devReloadBtn = $('#devReload');
  if (devReloadBtn) {
    devReloadBtn.hidden = false;
    devReloadBtn.onclick = () => location.reload();
  }
}
initOfflineOverlay();

const modalHooks = {
  onReloadList: loadAccountList,
  onReloadDetail: loadAccountDetail,
};

initModals(modalHooks);

initAccountList({
  onOpenDetail: openAccountDetail,
  onOpenAccountDialog: openAccountDialog,
  onOpenLogin: (hint) => openLoginDialog(hint, modalHooks),
  onRefresh: triggerManualRefresh,
  onRenderSettings: renderAppSettings,
});

initAccountDetail({
  onBackToList: () => {
    renderAccountList();
    renderSummaryBar(renderUpdateStatus);
    syncViewControls();
  },
  onOpenAccountDialog: openAccountDialog,
  onOpenLogin: (hint) => openLoginDialog(hint, modalHooks),
});

initStatsView({
  onBackToList: () => {
    renderAccountList();
    renderSummaryBar(renderUpdateStatus);
    syncViewControls();
  },
  onOpenDetail: (email) => openAccountDetail(email),
});

initHeaderMenus({
  onReloadList: loadAccountList,
  onOpenDetail: (email) => {
    closeStatsView();
    openAccountDetail(email);
  },
  onOpenAccountDialog: openAccountDialog,
  onOpenLogin: (hint) => openLoginDialog(hint, modalHooks),
  onSetView: (view, save) => setViewMode(view, save, renderAppSettings),
  onRefreshIntervalChange: (minutes) => scheduleAutoRefresh({ refresh_minutes: minutes }),
  onCloseDetailSizeMenu: () => toggleDetailSizeMenu(false),
  onCloseListSizeMenu: () => toggleListSizeMenu(false),
  onCloseColumnsMenu: () => toggleColumnsMenu(false),
  onCloseStatsColumnsMenu: () => toggleStatsColumnsMenu(false),
});

// Background timers
apiGet('/api/ping').catch(() => {});
setInterval(() => {
  if (!networkState.offline) apiGet('/api/ping').catch(() => {});
}, 10000);

function syncHiddenState() {
  document.documentElement.dataset.hidden = document.hidden || !document.hasFocus() ? '1' : '0';
}
syncHiddenState();
document.addEventListener('visibilitychange', syncHiddenState);
addEventListener('blur', syncHiddenState);
addEventListener('focus', syncHiddenState);

setInterval(() => {
  if (!document.hidden && !$('#rsMenu').hidden) renderUpcomingResets();
}, 1000);

setInterval(() => {
  if (document.hidden || !document.hasFocus()) return;
  const now = Date.now() / 1000;
  document.querySelectorAll('[data-until]').forEach((el) => {
    const next = formatDuration(el.dataset.until - now);
    if (el.textContent !== next) el.textContent = next;
  });
  document.querySelectorAll('[data-ago]').forEach((el) => {
    const next = formatTimeAgo(+el.dataset.ago);
    if (el.textContent !== next) el.textContent = next;
  });
}, 1000);

let autoRefreshTimer = null;

function scheduleAutoRefresh(status) {
  if (autoRefreshTimer) {
    clearTimeout(autoRefreshTimer);
    autoRefreshTimer = null;
  }
  const minutes = Number(status && status.refresh_minutes) || 0;
  if (minutes <= 0) return;

  const nowSec = Date.now() / 1000;
  const quotaNext = Number(status && status.quota_next) || 0;
  const delayMs = quotaNext
    ? Math.max(2000, (quotaNext - nowSec) * 1000 + 2000)
    : minutes * 60 * 1000;

  autoRefreshTimer = setTimeout(() => {
    autoRefreshTimer = null;
    if (networkState.offline) {
      scheduleAutoRefresh(status);
      return;
    }
    loadAccountList();
    if (appState.selectedEmail !== null) {
      loadAccountDetail(false).catch(() => {});
    } else if (isStatsOpen()) {
      loadStatsView(false).catch(() => {});
    }
  }, delayMs);
}

loadAccountList();

// Window & desktop app guards
addEventListener('resize', () => {
  closeContextMenu();
  moveSlideIndicator($('#viewModeSeg'), 'button', '.pill');
  moveSlideIndicator($('#filterSeg'), 'button', '.pill');
  moveSlideIndicator($('#sortSeg'), 'button', '.pill');
  moveSlideIndicator($('#ranges'), 'button', '.pill');
  moveSlideIndicator($('#statsRanges'), 'button', '.pill');
  moveSlideIndicator($('#statsTabs'), 'button[data-stab]', '.ul');
  moveSlideIndicator($('#tabs'), 'button[data-tab]', '.ul');
});

addEventListener(
  'keydown',
  (event) => {
    const key = event.key.toLowerCase();
    const ctrl = event.ctrlKey || event.metaKey;
    if (
      IS_DEV_MODE &&
      (key === 'f5' ||
        key === 'f12' ||
        (ctrl && key === 'r') ||
        (ctrl && event.shiftKey && (key === 'r' || key === 'i')))
    ) {
      return;
    }
    const isBlockedFn = ['f1', 'f3', 'f5', 'f7', 'f11', 'f12'].includes(key);
    const isAltNav = event.altKey && (key === 'arrowleft' || key === 'arrowright');
    const isCtrlShortcut = ctrl && ['f', 'g', 'h', 'j', 'k', 'l', 'n', 'o', 'p', 'r', 's', 't', 'u', 'w', '+', '-', '=', '0'].includes(key);
    const isDevtools = ctrl && event.shiftKey && ['i', 'j', 'c', 'r', 'p', 'e', 'delete'].includes(key);

    if (isBlockedFn || isAltNav || isCtrlShortcut || isDevtools) {
      event.preventDefault();
      event.stopPropagation();
    }
  },
  true
);

addEventListener(
  'wheel',
  (event) => {
    if (event.ctrlKey) event.preventDefault();
  },
  { passive: false }
);
addEventListener('scroll', closeContextMenu, true);
addEventListener('blur', closeContextMenu);
