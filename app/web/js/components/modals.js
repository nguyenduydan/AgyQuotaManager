/**
 * Modal dialogs: account settings, Google/agy CLI login, app settings, and updater.
 */

import {
  $,
  escapeHtml,
  formatTimeAgo,
  getDisplayName,
  moveSlideIndicator,
} from '../utils.js';
import { appState, loginState, isAgyAvailable } from '../state.js';
import { apiGet, apiPost } from '../api.js';
import { showToast } from '../toast.js';

const AGY_INSTALL_CMD = 'irm https://antigravity.google/cli/install.ps1 | iex';

let editingAccount = null;
let lastUpdateError = '';
let clearConfirmTimer = 0;

export function openAccountDialog(account) {
  editingAccount = account;
  const form = $('#form');
  form.reset();
  $('#dlgErr').textContent = '';
  $('#dlgTitle').textContent = 'Cài đặt tài khoản';
  $('#dlgSub').textContent = account.email;
  form.alias.value = account.alias;
  $('#logout').hidden = !account.logged_in;
  $('#relogin').hidden = account.logged_in || account.shared;

  const refreshMinutes = (appState.status && appState.status.refresh_minutes) ?? 5;
  const refreshText = refreshMinutes ? `Quota tự cập nhật mỗi ${refreshMinutes} phút.` : 'Tự động cập nhật quota đang tắt.';

  if (account.logged_in) {
    const quotaText = account.quota ? ' · quota cập nhật ' + formatTimeAgo(account.quota.fetched) : '';
    $('#dlgHint').textContent = `Đã đăng nhập trong app${quotaText}. ${refreshText}`;
  } else if (account.shared) {
    $('#dlgHint').textContent = 'Tài khoản này đang đăng nhập trong Antigravity nên app lấy quota trực tiếp.';
  } else {
    $('#dlgHint').textContent = 'Chưa đăng nhập: chỉ có thống kê sử dụng từ log, chưa có quota thật.';
  }

  $('#dlg').showModal();
  form.alias.focus();
}

function renderLoginDialog(hooks) {
  if (!isAgyAvailable()) {
    $('#login h3').textContent = 'Cài Antigravity CLI (agy)';
    $('#login .sub').textContent =
      'Cần agy CLI để đăng nhập nhiều tài khoản và xem % quota trực tiếp từ Google. Nếu không muốn cài, bạn vẫn xem được thống kê token từ log Antigravity 2.0.';
    $('#lmode').hidden = true;
    $('#lclose').textContent = 'Để sau';

    if (loginState.installing) {
      const statusMsg =
        loginState.installStep === 'verifying'
          ? 'Đang kiểm tra agy.exe…'
          : 'Đang tải và cài Antigravity CLI… (có thể mất 15–30 giây)';
      const detailHtml = loginState.installDetail
        ? `<div class="hint" style="margin-top:4px;word-break:break-word">${escapeHtml(loginState.installDetail)}</div>`
        : '';
      $('#lbody').innerHTML = `<div class="lstate"><span class="spinner"></span><div><div>${statusMsg}</div>${detailHtml}</div></div>`;
      $('#lgo').textContent = 'Đang cài…';
      $('#lgo').disabled = true;
      return;
    }

    $('#lbody').innerHTML =
      '<div class="hint" style="margin-top:12px">Cài tự động ngay tại đây, hoặc chạy lệnh PowerShell sau rồi bấm <b>Kiểm tra lại</b>:</div>' +
      `<div class="linkbox"><input readonly value="${AGY_INSTALL_CMD}"><button class="btn" id="icopy">Sao chép</button></div>` +
      '<div class="hint" style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-top:12px">' +
      '<a href="https://antigravity.google/docs/getting-started" target="_blank" style="color:var(--accent)">Tài liệu chính thức</a>' +
      '<button class="btn sm" id="lrecheck">Kiểm tra lại</button></div>';

    $('#lgo').textContent = 'Cài tự động';
    $('#lgo').disabled = false;

    const copyBtn = $('#icopy');
    if (copyBtn) {
      copyBtn.onclick = () => {
        navigator.clipboard.writeText(AGY_INSTALL_CMD);
        copyBtn.textContent = 'Đã chép';
      };
    }

    const recheckBtn = $('#lrecheck');
    if (recheckBtn) {
      recheckBtn.onclick = async () => {
        recheckBtn.disabled = true;
        $('#lerr').textContent = '';
        await hooks.onReloadList();
        if (isAgyAvailable()) {
          localStorage.removeItem('hide_agy_warn');
          showToast('Đã phát hiện Antigravity CLI');
          renderLoginDialog(hooks);
        } else {
          $('#lerr').textContent = 'Vẫn chưa tìm thấy agy.exe';
          recheckBtn.disabled = false;
        }
      };
    }
    return;
  }

  if (loginState.step === 'done') {
    $('#login h3').textContent = 'Đăng nhập thành công';
    $('#login .sub').textContent = 'Phiên đăng nhập đã được lưu cô lập, không ảnh hưởng IDE hay Desktop.';
    $('#lmode').hidden = true;
    $('#lclose').textContent = 'Thêm tài khoản khác';
    $('#lbody').innerHTML =
      '<div class="lokcard"><svg class="okmark" viewBox="0 0 52 52"><circle cx="26" cy="26" r="22"/><path d="M15 27l7 7 15-16"/></svg>' +
      `<div class="lokmail">${escapeHtml(loginState.email)}</div><span class="chip ok">Đã kết nối</span>` +
      '<div class="loksub">App đang tự động tải % quota thật cho tài khoản này.</div></div>';
    $('#lgo').textContent = 'Xong';
    $('#lgo').disabled = false;
    return;
  }

  $('#login h3').textContent = 'Thêm tài khoản';
  $('#login .sub').textContent =
    'Đăng nhập Google qua CLI chính thức của Antigravity để xem quota thật. Mỗi tài khoản có phiên riêng, không ảnh hưởng tài khoản đang dùng trong IDE.';
  $('#lmode').hidden = false;
  $('#lclose').textContent = 'Đóng';

  document.querySelectorAll('#lmode button').forEach((btn) => {
    btn.classList.toggle('on', btn.dataset.mode === loginState.mode);
    btn.disabled = loginState.step !== 'idle';
  });
  requestAnimationFrame(() => moveSlideIndicator($('#lmode'), 'button', '.pill'));

  const waitHtml = (text) => `<div class="lstate"><span class="spinner"></span>${text}</div>`;
  const linkHtml = loginState.url
    ? `<div class="linkbox"><input readonly value="${escapeHtml(loginState.url)}"><a class="btn" href="${escapeHtml(loginState.url)}" target="_blank">Mở</a><button class="btn" id="lcopy">Sao chép</button></div>`
    : '';

  let bodyHtml = '';
  let goText = '';
  let goEnabled = true;

  if (loginState.mode === 'browser') {
    if (loginState.step === 'idle') {
      bodyHtml = '<div class="hint" style="margin-top:14px">Trình duyệt sẽ mở trang đăng nhập Google. Chọn tài khoản muốn thêm — app tự nhận email và tải quota sau khi hoàn tất.</div>';
      goText = 'Mở trình duyệt';
    } else {
      bodyHtml = waitHtml('Đang chờ bạn đăng nhập trong trình duyệt…') + (loginState.url ? '<div class="hint">Không thấy trình duyệt mở? Dùng link dưới:</div>' + linkHtml : '');
      goText = 'Đang chờ…';
      goEnabled = false;
    }
  } else {
    if (loginState.step === 'idle') {
      bodyHtml = '<div class="hint" style="margin-top:14px">1. Bấm “Lấy link”, mở link và chọn tài khoản Google.<br>2. Google hiện mã xác thực — sao chép và dán vào đây.</div>';
      goText = 'Lấy link';
    } else if (loginState.step === 'code') {
      bodyHtml = linkHtml + '<label style="display:block;font-size:12px;color:var(--muted);margin:14px 0 5px">Mã xác thực (hoặc cả URL callback)</label><input id="lcode" style="width:100%" placeholder="4/0Ab…" autocomplete="off">';
      goText = 'Xác nhận';
    } else {
      bodyHtml = waitHtml('Đang xác thực…');
      goText = 'Đang xác thực…';
      goEnabled = false;
    }
  }

  $('#lbody').innerHTML = bodyHtml;
  $('#lgo').textContent = goText;
  $('#lgo').disabled = !goEnabled;

  const copyLinkBtn = $('#lcopy');
  if (copyLinkBtn) {
    copyLinkBtn.onclick = () => {
      navigator.clipboard.writeText(loginState.url);
      copyLinkBtn.textContent = 'Đã chép';
    };
  }

  const codeInput = $('#lcode');
  if (codeInput) {
    codeInput.focus();
    codeInput.onkeydown = (event) => {
      if (event.key === 'Enter') $('#lgo').click();
    };
  }
}

export function openLoginDialog(emailHint, hooks) {
  Object.assign(loginState, {
    id: null,
    url: null,
    hint: emailHint || '',
    step: 'idle',
    installing: false,
    installStep: '',
    installDetail: '',
  });
  $('#lerr').textContent = '';
  $('#login').showModal();
  renderLoginDialog(hooks);
}

function pollInstallStatus(hooks) {
  clearTimeout(loginState.installTimer);
  loginState.installTimer = setTimeout(async () => {
    try {
      const res = await apiGet('/api/agy/install');
      loginState.installStep = res.step || '';
      loginState.installDetail = res.detail || '';
      if (res.state === 'running' && !res.agy_ok) {
        renderLoginDialog(hooks);
        pollInstallStatus(hooks);
        return;
      }
      loginState.installing = false;
      if (res.agy_ok || res.state === 'done') {
        localStorage.removeItem('hide_agy_warn');
        await hooks.onReloadList();
        showToast('Đã cài Antigravity CLI');
        renderLoginDialog(hooks);
      } else {
        $('#lerr').textContent = res.error || 'Cài đặt Antigravity CLI thất bại';
        renderLoginDialog(hooks);
      }
    } catch (err) {
      loginState.installing = false;
      $('#lerr').textContent = err.message;
      renderLoginDialog(hooks);
    }
  }, 1200);
}

function pollLoginStatus(hooks) {
  clearTimeout(loginState.pollTimer);
  loginState.pollTimer = setTimeout(async () => {
    if (!loginState.id) return;
    try {
      const res = await apiGet('/api/login/status?id=' + loginState.id);
      if (res.state === 'waiting') {
        pollLoginStatus(hooks);
        return;
      }
      loginState.id = null;
      if (res.state === 'done') {
        loginState.step = 'done';
        loginState.email = res.email;
        renderLoginDialog(hooks);
        hooks.onReloadList();
        if (loginState.hint && res.email !== loginState.hint.toLowerCase()) {
          $('#lerr').textContent = `Lưu ý: bạn đã đăng nhập ${res.email}, không phải ${loginState.hint}. Tài khoản ${res.email} vẫn được thêm.`;
          return;
        }
        showToast(`Đã đăng nhập ${res.email}`);
      } else {
        loginState.step = 'idle';
        renderLoginDialog(hooks);
        $('#lerr').textContent = /invalid_grant|malformed/i.test(res.error || '')
          ? 'Mã xác thực sai hoặc đã hết hạn. Bấm “Lấy link” để thử lại.'
          : res.error || 'Đăng nhập thất bại';
      }
    } catch (err) {
      loginState.id = null;
      loginState.step = 'idle';
      renderLoginDialog(hooks);
      $('#lerr').textContent = err.message;
    }
  }, 1200);
}

export function renderUpdateStatus(update) {
  const pillBtn = $('#updBtn');
  const msgEl = $('#updMsg');
  const checkBtn = $('#updCheckBtn');
  const applyBtn = $('#updApplyBtn');
  const openBtn = $('#updOpenBtn');

  if (!update) {
    if (pillBtn) pillBtn.hidden = true;
    return;
  }

  if (update.state === 'error' && update.error) {
    if (update.error !== lastUpdateError) {
      lastUpdateError = update.error;
      showToast('Cập nhật thất bại: ' + update.error);
    }
  } else if (update.state !== 'error') {
    lastUpdateError = '';
  }

  const isBusy = update.state === 'downloading' || update.state === 'applying' || update.state === 'checking';

  if (pillBtn) {
    pillBtn.classList.toggle('err', update.state === 'error');
    if (update.state === 'downloading') {
      pillBtn.hidden = false;
      pillBtn.disabled = true;
      pillBtn.textContent = `Đang tải v${update.latest || ''}…`;
      pillBtn.title = '';
    } else if (update.state === 'applying') {
      pillBtn.hidden = false;
      pillBtn.disabled = true;
      pillBtn.textContent = 'Đang cài đặt…';
      pillBtn.title = '';
    } else if (update.state === 'error') {
      pillBtn.hidden = false;
      pillBtn.disabled = false;
      pillBtn.textContent = update.available ? 'Lỗi cập nhật · thử lại' : 'Lỗi cập nhật';
      pillBtn.title = update.error || 'Cập nhật thất bại';
    } else if (update.available && update.latest) {
      pillBtn.hidden = false;
      pillBtn.disabled = false;
      pillBtn.innerHTML = `<span class="udot"></span>Có bản mới v${escapeHtml(update.latest)}`;
      pillBtn.title = `Bấm để cập nhật lên v${update.latest} (giữ nguyên dữ liệu)`;
    } else {
      pillBtn.hidden = true;
    }
  }

  if (msgEl) {
    msgEl.classList.toggle('err', update.state === 'error');
    if (update.state === 'checking') msgEl.textContent = 'Đang kiểm tra phiên bản mới…';
    else if (update.state === 'downloading') msgEl.textContent = `Đang tải bản cập nhật v${update.latest || ''}…`;
    else if (update.state === 'applying') msgEl.textContent = 'Đang cài đặt và khởi động lại…';
    else if (update.state === 'error') msgEl.textContent = update.error || 'Cập nhật thất bại';
    else if (update.available && update.latest) msgEl.innerHTML = `Có phiên bản mới <b>v${escapeHtml(update.latest)}</b>`;
    else if (update.state === 'up_to_date') msgEl.textContent = 'Đang ở phiên bản mới nhất';
    else msgEl.textContent = 'Kiểm tra phiên bản mới từ GitHub';
  }

  if (checkBtn) checkBtn.disabled = isBusy;
  if (applyBtn) {
    applyBtn.hidden = !update.available || !update.can_apply;
    applyBtn.disabled = isBusy;
    applyBtn.textContent = update.state === 'error' ? 'Thử lại' : 'Cập nhật ngay';
  }
  if (openBtn) openBtn.hidden = !update.available;
}

export function renderAppSettings() {
  const status = appState.status || {};
  const prefs = status.prefs || {};
  const hiddenAccounts = status.hidden_accounts || [];

  $('#appVer').textContent = status.version ? `Phiên bản v${status.version}` : 'Agy Quota';
  renderUpdateStatus(status.update);

  $('#sTray').checked = prefs.close_to_tray !== false;
  $('#sAuto').checked = !!prefs.autostart;
  $('#sAutoUpd').checked = !!prefs.auto_update;

  const threshold = prefs.notify_threshold ?? 15;
  document.querySelectorAll('#sWarn button').forEach((btn) => btn.classList.toggle('on', +btn.dataset.w === threshold));
  requestAnimationFrame(() => moveSlideIndicator($('#sWarn'), 'button', '.pill'));

  $('#hiddenWrap').hidden = !hiddenAccounts.length;
  $('#hiddenBox').innerHTML = hiddenAccounts
    .map(
      (item) =>
        `<div class="hitem"><span>${escapeHtml(item.alias ? `${item.alias} (${item.email})` : item.email)}</span>` +
        `<button type="button" class="btn sm" data-unhide="${escapeHtml(item.email)}">Hiện lại</button></div>`
    )
    .join('');
}

function resetClearDataButton() {
  clearTimeout(clearConfirmTimer);
  clearConfirmTimer = 0;
  const btn = $('#clearDataBtn');
  if (btn) {
    btn.disabled = false;
    btn.textContent = 'Xoá dữ liệu';
    btn.dataset.arm = '';
  }
}

async function saveAppPreference(patch, onRollback) {
  $('#sErr').textContent = '';
  try {
    const updated = await apiPost('/api/settings', patch);
    if (appState.status) appState.status.prefs = updated;
    renderAppSettings();
    showToast('Đã lưu cài đặt');
  } catch (err) {
    $('#sErr').textContent = err.message;
    if (onRollback) onRollback();
  }
}

async function applyAppUpdate(hooks) {
  const update = appState.status && appState.status.update;
  if (!update) return;
  if (update.state === 'error' && !update.available) {
    $('#settingsBtn').click();
    return;
  }
  if (!update.available) return;
  if (!update.can_apply) {
    apiPost('/api/update/open').catch((err) => showToast(err.message));
    return;
  }
  try {
    const res = await apiPost('/api/update/apply', {});
    if (appState.status) appState.status.update = res;
    renderUpdateStatus(res);
    showToast(`Đang tải bản cập nhật v${res.latest || ''}…`);
    hooks.onReloadList();
  } catch (err) {
    showToast('Không thể cập nhật: ' + err.message);
    if ($('#sErr')) $('#sErr').textContent = err.message;
  }
}

export function initModals(hooks) {
  $('#add').onclick = () => openLoginDialog('', hooks);
  $('#cancel').onclick = () => $('#dlg').close();
  $('#relogin').onclick = () => {
    $('#dlg').close();
    openLoginDialog(editingAccount.email, hooks);
  };

  $('#logout').onclick = async () => {
    const target = editingAccount;
    $('#logout').disabled = true;
    try {
      await apiPost('/api/logout', { email: target.email });
      $('#dlg').close();
      showToast(`Đã đăng xuất ${getDisplayName(target)}`);
      hooks.onReloadList();
    } catch (err) {
      $('#dlgErr').textContent = err.message;
    } finally {
      $('#logout').disabled = false;
    }
  };

  $('#hide').onclick = async () => {
    const target = editingAccount;
    $('#dlg').close();
    await apiPost('/api/account-settings', { email: target.email, hidden: true });
    if (appState.selectedEmail === target.email) $('#back').click();
    showToast(`Đã ẩn ${getDisplayName(target)}`, async () => {
      await apiPost('/api/account-settings', { email: target.email, hidden: false });
      hooks.onReloadList();
    });
    hooks.onReloadList();
  };

  $('#form').onsubmit = async (event) => {
    event.preventDefault();
    $('#save').disabled = true;
    try {
      await apiPost('/api/account-settings', { email: editingAccount.email, alias: event.target.alias.value });
      $('#dlg').close();
      showToast('Đã lưu');
      await hooks.onReloadList();
      if (appState.selectedEmail !== null) hooks.onReloadDetail(false);
    } catch (err) {
      $('#dlgErr').textContent = err.message;
    } finally {
      $('#save').disabled = false;
    }
  };

  $('#lmode').onclick = (event) => {
    const btn = event.target.closest('[data-mode]');
    if (btn && loginState.step === 'idle') {
      loginState.mode = btn.dataset.mode;
      renderLoginDialog(hooks);
    }
  };

  $('#lgo').onclick = async () => {
    $('#lerr').textContent = '';
    if (!isAgyAvailable()) {
      if (loginState.installing) return;
      loginState.installing = true;
      renderLoginDialog(hooks);
      try {
        const res = await apiPost('/api/agy/install');
        if (res.agy_ok || res.state === 'done') {
          loginState.installing = false;
          localStorage.removeItem('hide_agy_warn');
          await hooks.onReloadList();
          showToast('Đã cài Antigravity CLI');
          renderLoginDialog(hooks);
        } else if (res.state === 'error') {
          loginState.installing = false;
          $('#lerr').textContent = res.error;
          renderLoginDialog(hooks);
        } else {
          pollInstallStatus(hooks);
        }
      } catch (err) {
        loginState.installing = false;
        $('#lerr').textContent = err.message;
        renderLoginDialog(hooks);
      }
      return;
    }

    if (loginState.step === 'done') {
      $('#login').close();
      return;
    }

    try {
      if (loginState.step === 'idle') {
        $('#lgo').disabled = true;
        const res = await apiPost('/api/login/start', { mode: loginState.mode });
        if (res.state === 'error') throw new Error(res.error);
        loginState.id = res.id;
        loginState.url = res.url && loginState.hint ? res.url + '&login_hint=' + encodeURIComponent(loginState.hint) : res.url;
        loginState.step = loginState.mode === 'code' ? 'code' : 'wait';
        renderLoginDialog(hooks);
        pollLoginStatus(hooks);
      } else if (loginState.step === 'code') {
        const code = $('#lcode').value.trim();
        if (!code) {
          $('#lerr').textContent = 'Hãy dán mã xác thực';
          return;
        }
        loginState.step = 'verify';
        renderLoginDialog(hooks);
        await apiPost('/api/login/code', { id: loginState.id, code });
      }
    } catch (err) {
      $('#lerr').textContent = err.message;
      loginState.step = loginState.id && loginState.mode === 'code' ? 'code' : 'idle';
      renderLoginDialog(hooks);
    }
  };

  $('#lclose').onclick = () => {
    if (loginState.step === 'done') {
      Object.assign(loginState, { id: null, url: null, hint: '', email: '', step: 'idle' });
      $('#lerr').textContent = '';
      renderLoginDialog(hooks);
      return;
    }
    $('#login').close();
  };

  $('#login').addEventListener('close', () => {
    clearTimeout(loginState.pollTimer);
    clearTimeout(loginState.installTimer);
    loginState.installing = false;
    if (loginState.id) {
      apiPost('/api/login/cancel', { id: loginState.id });
      loginState.id = null;
    }
  });

  $('#warnInstall').onclick = () => openLoginDialog('', hooks);
  $('#warnHide').onclick = () => {
    localStorage.hide_agy_warn = '1';
    $('#agyWarn').hidden = true;
  };

  $('#settingsBtn').onclick = () => {
    $('#sErr').textContent = '';
    resetClearDataButton();
    $('#settingsDlg').showModal();
    renderAppSettings();
  };
  $('#setClose').onclick = () => {
    resetClearDataButton();
    $('#settingsDlg').close();
  };
  $('#openDataBtn').onclick = () => apiPost('/api/open-data').catch((err) => ($('#sErr').textContent = err.message));

  $('#clearDataBtn').onclick = async () => {
    const btn = $('#clearDataBtn');
    $('#sErr').textContent = '';
    if (!btn.dataset.arm) {
      btn.dataset.arm = '1';
      btn.textContent = 'Bấm lại để xác nhận';
      clearTimeout(clearConfirmTimer);
      clearConfirmTimer = setTimeout(resetClearDataButton, 4000);
      return;
    }
    clearTimeout(clearConfirmTimer);
    btn.disabled = true;
    btn.textContent = 'Đang xoá…';
    try {
      await apiPost('/api/clear-data', {});
      appState.quotaKey = '';
      appState.detailKey = null;
      appState.page = 0;
      appState.range = 'today';
      appState.detail = null;
      appState.logs = null;
      resetClearDataButton();
      $('#settingsDlg').close();
      showToast('Đã xoá cache & dữ liệu tạm, đang quét lại…');
      hooks.onReloadList();
      if (appState.selectedEmail !== null) hooks.onReloadDetail(true).catch(() => {});
    } catch (err) {
      resetClearDataButton();
      $('#sErr').textContent = err.message;
      showToast('Không thể xoá dữ liệu: ' + err.message);
    }
  };

  $('#sTray').onchange = (event) =>
    saveAppPreference({ close_to_tray: event.target.checked }, () => {
      event.target.checked = !event.target.checked;
    });
  $('#sAuto').onchange = (event) =>
    saveAppPreference({ autostart: event.target.checked }, () => {
      event.target.checked = !event.target.checked;
    });
  $('#sAutoUpd').onchange = (event) =>
    saveAppPreference({ auto_update: event.target.checked }, () => {
      event.target.checked = !event.target.checked;
    });

  $('#updBtn').onclick = () => applyAppUpdate(hooks);
  $('#updApplyBtn').onclick = () => applyAppUpdate(hooks);
  $('#updOpenBtn').onclick = () => apiPost('/api/update/open').catch((err) => ($('#sErr').textContent = err.message));
  $('#updCheckBtn').onclick = async () => {
    $('#sErr').textContent = '';
    $('#updCheckBtn').disabled = true;
    if ($('#updMsg')) $('#updMsg').textContent = 'Đang kiểm tra phiên bản mới…';
    try {
      const res = await apiPost('/api/update/check', {});
      if (appState.status) appState.status.update = res;
      renderUpdateStatus(res);
      if (res.state !== 'error') {
        showToast(res.available ? `Có phiên bản mới v${res.latest}` : 'Bạn đang dùng phiên bản mới nhất');
      }
    } catch (err) {
      $('#sErr').textContent = err.message;
      showToast('Cập nhật thất bại: ' + err.message);
    } finally {
      renderUpdateStatus(appState.status && appState.status.update);
    }
  };

  $('#sWarn').onclick = (event) => {
    const btn = event.target.closest('[data-w]');
    if (btn) saveAppPreference({ notify_threshold: +btn.dataset.w });
  };

  $('#hiddenBox').onclick = async (event) => {
    const btn = event.target.closest('[data-unhide]');
    if (!btn) return;
    btn.disabled = true;
    try {
      await apiPost('/api/account-settings', { email: btn.dataset.unhide, hidden: false });
      await hooks.onReloadList();
      renderAppSettings();
      showToast('Đã hiện lại tài khoản');
    } catch (err) {
      $('#sErr').textContent = err.message;
      btn.disabled = false;
    }
  };
}
