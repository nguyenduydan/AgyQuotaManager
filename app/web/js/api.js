/**
 * Local HTTP API client and offline reconnection overlay.
 */

import { $ } from './utils.js';
import { networkState } from './state.js';

const API_TOKEN = $('meta[name="agy-token"]')?.content || '';

function renderOfflineStatus(isTrying) {
  const remainingSec = Math.max(0, Math.ceil((networkState.nextRetryAt - Date.now()) / 1000));
  $('#oStat').classList.toggle('trying', !!isTrying);
  if (isTrying) {
    $('#oTxt').textContent = 'Đang kết nối lại…';
    return;
  }
  const triesSuffix = networkState.tries ? ` · đã thử ${networkState.tries} lần` : '';
  $('#oTxt').textContent = `Tự thử lại sau ${remainingSec}s${triesSuffix}`;
}

function scheduleReconnect() {
  const backoffSec = [2, 4, 8, 15][Math.min(networkState.tries, 3)];
  networkState.nextRetryAt = Date.now() + backoffSec * 1000;
  clearTimeout(networkState.retryTimer);
  networkState.retryTimer = setTimeout(retryConnection, backoffSec * 1000);
  renderOfflineStatus(false);
}

async function retryConnection() {
  clearTimeout(networkState.retryTimer);
  renderOfflineStatus(true);
  try {
    const response = await fetch('/api/ping', { cache: 'no-store' });
    if (response.ok) {
      exitOfflineMode();
      return;
    }
  } catch {
    // Server still unreachable
  }
  await new Promise((resolve) => setTimeout(resolve, 500));
  networkState.tries += 1;
  scheduleReconnect();
}

function enterOfflineMode() {
  if (networkState.offline) return;
  networkState.offline = true;
  networkState.tries = 0;

  const overlay = $('#offline');
  overlay.classList.remove('out');
  overlay.hidden = false;
  $('#summary').innerHTML = '<span class="dot" style="background:var(--bad)"></span>Mất kết nối tới app';
  document.querySelectorAll('dialog[open]').forEach((dialog) => dialog.close());

  scheduleReconnect();
  networkState.tickInterval = setInterval(() => renderOfflineStatus(false), 250);
}

function exitOfflineMode() {
  if (!networkState.offline) return;
  networkState.offline = false;
  clearTimeout(networkState.retryTimer);
  clearInterval(networkState.tickInterval);
  location.reload();
}

export function initOfflineOverlay() {
  $('#oRetry').onclick = () => retryConnection();
}

export async function apiGet(path, options) {
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    enterOfflineMode();
    throw new Error('Mất kết nối tới app');
  }

  if (networkState.offline) {
    exitOfflineMode();
  }

  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(payload.error || String(response.status));
  }
  return payload;
}

export function apiPost(path, body) {
  return apiGet(path, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-Agy-Token': API_TOKEN,
    },
    body: JSON.stringify(body || {}),
  });
}
