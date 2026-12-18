/**
 * Dynamic Island style toast notification helper.
 */

import { $, escapeHtml } from './utils.js';

export function showToast(message, onUndo) {
  const text = String(message || '');
  let kind = 'info';
  if (/thất bại|không thể|không lưu|không làm mới|lỗi/i.test(text)) {
    kind = 'bad';
  } else if (/^đã |mới nhất|phát hiện/i.test(text)) {
    kind = 'ok';
  }

  let iconPath = '<circle cx="12" cy="12" r="4" fill="currentColor" stroke="none"/>';
  if (kind === 'bad') {
    iconPath = '<path d="M18 6L6 18M6 6l12 12"/>';
  } else if (kind === 'ok') {
    iconPath = '<path d="M5 12l5 5 9-10"/>';
  }

  const container = $('#toasts');
  const activeToasts = [...container.querySelectorAll('.toast:not(.out)')];
  if (activeToasts.length >= 2) {
    activeToasts[0].click();
  }

  const toastEl = document.createElement('div');
  toastEl.className = `toast ${kind}`;
  toastEl.innerHTML =
    `<span class="ti"><svg viewBox="0 0 24 24">${iconPath}</svg></span>` +
    `<span class="tm">${escapeHtml(text)}</span>` +
    (onUndo ? '<button type="button">Hoàn tác</button>' : '');

  let dismissTimer = 0;
  let closed = false;

  const close = () => {
    if (closed) return;
    closed = true;
    clearTimeout(dismissTimer);
    toastEl.classList.add('out');
    setTimeout(() => {
      toastEl.remove();
      if (!container.children.length) {
        try {
          container.hidePopover();
        } catch {
          // Ignore if popover is already closed
        }
      }
    }, 260);
  };

  const armDismiss = (delayMs) => {
    clearTimeout(dismissTimer);
    dismissTimer = setTimeout(close, delayMs);
  };

  toastEl.onclick = (event) => {
    if (!event.target.closest('button')) {
      close();
    }
  };
  toastEl.onmouseenter = () => clearTimeout(dismissTimer);
  toastEl.onmouseleave = () => armDismiss(onUndo ? 3000 : 1400);

  if (onUndo) {
    toastEl.querySelector('button').onclick = (event) => {
      event.stopPropagation();
      onUndo();
      close();
    };
  }

  container.append(toastEl);
  try {
    if (container.matches(':popover-open')) {
      container.hidePopover();
    }
    container.showPopover();
  } catch {
    // Fallback gracefully when Popover API is unavailable
  }
  armDismiss(onUndo ? 6000 : 2800);
}
