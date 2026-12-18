/**
 * Shared DOM, formatting, and animation utilities.
 */

export const TIMEZONE_OFFSET = -new Date().getTimezoneOffset();

export function $(selector) {
  return document.querySelector(selector);
}

export function escapeHtml(value) {
  const map = {
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  };
  return String(value ?? '').replace(/[&<>"']/g, (ch) => map[ch]);
}

export function formatCompact(value) {
  const num = value || 0;
  if (num >= 1e9) return (num / 1e9).toFixed(2) + 'B';
  if (num >= 1e6) return (num / 1e6).toFixed(2) + 'M';
  if (num >= 1e3) return (num / 1e3).toFixed(1) + 'K';
  return String(Math.round(num));
}

export function formatAxis(value) {
  if (value >= 1e6) return +(value / 1e6).toFixed(1) + 'M';
  if (value >= 1e3) return +(value / 1e3).toFixed(1) + 'K';
  return String(value);
}

export function formatNumber(value) {
  return Math.round(value || 0).toLocaleString('vi-VN');
}

export function formatDuration(seconds) {
  const total = Math.max(0, seconds);
  const days = Math.floor(total / 86400);
  const hours = Math.floor((total % 86400) / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const secs = Math.floor(total % 60);

  if (days) return `${days}n ${hours}g`;
  if (hours) return `${hours}g ${minutes}p`;
  if (minutes) return `${minutes}p ${secs}s`;
  return `${secs}s`;
}

export function formatTimeAgo(timestamp) {
  if (!timestamp) return 'chưa có';
  const elapsed = Date.now() / 1000 - timestamp;
  if (elapsed < 60) return 'vừa xong';
  return formatDuration(elapsed).replace(/ \d+s$/, '') + ' trước';
}

export function formatDateTime(timestamp) {
  const date = new Date(timestamp * 1000);
  const pad = (n) => String(n).padStart(2, '0');
  return `${pad(date.getDate())}/${pad(date.getMonth() + 1)} - ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

export function formatCountdown(timestamp) {
  return `<span data-until="${timestamp}">${formatDuration(timestamp - Date.now() / 1000)}</span>`;
}

export function formatClockHms(seconds) {
  const total = Math.floor(seconds);
  if (total >= 86400) return formatDuration(total);
  const pad = (n) => String(n).padStart(2, '0');
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const secs = total % 60;
  return `${pad(hours)}:${pad(minutes)}:${pad(secs)}`;
}

export function renderResetRow(timestamp, className) {
  if (!timestamp) return '';
  const remaining = Math.max(0, timestamp - Date.now() / 1000);
  const badgeClass = remaining < 86400 ? 'ok' : 'warn';
  return `<div class="${className}">Làm mới sau <b>${formatCountdown(timestamp)}</b><span class="rbadge ${badgeClass}">${formatDateTime(timestamp)}</span></div>`;
}

export function getDisplayName(account) {
  if (account.alias) return account.alias;
  if (account.email) return account.email.split('@')[0];
  return 'Chưa xác định';
}

export function runViewTransition(callback) {
  const reducedMotion = matchMedia('(prefers-reduced-motion:reduce)').matches;
  if (document.startViewTransition && !reducedMotion) {
    return document.startViewTransition(callback);
  }
  return callback();
}

const previousAnimatedValues = new Map();

export function animateCounts(root) {
  root.querySelectorAll('[data-v]').forEach((el) => {
    const key = el.dataset.k;
    const target = +el.dataset.v;
    const start = previousAnimatedValues.has(key) ? previousAnimatedValues.get(key) : 0;
    const formatter = el.dataset.f === 'fmt' ? formatCompact : formatNumber;
    previousAnimatedValues.set(key, target);

    if (start === target) {
      el.textContent = formatter(target);
      return;
    }

    const startTime = performance.now();
    const durationMs = 700;
    const step = (now) => {
      const progress = Math.min(1, (now - startTime) / durationMs);
      const eased = 1 - Math.pow(1 - progress, 3);
      el.textContent = formatter(start + (target - start) * eased);
      if (progress < 1) {
        requestAnimationFrame(step);
      }
    };
    requestAnimationFrame(step);
  });
}

export function renderAnimatedNumber(key, value, formatType = 'full') {
  const display = formatType === 'fmt' ? formatCompact(value) : formatNumber(value);
  return `<span data-k="${escapeHtml(key)}" data-v="${value || 0}" data-f="${formatType}">${display}</span>`;
}

export function moveSlideIndicator(container, buttonSelector, indicatorSelector) {
  if (!container) return;
  const activeBtn = container.querySelector(`${buttonSelector}.on`);
  const indicator = container.querySelector(indicatorSelector);
  if (!activeBtn || !indicator) return;
  indicator.style.left = activeBtn.offsetLeft + 'px';
  indicator.style.width = activeBtn.offsetWidth + 'px';
}
