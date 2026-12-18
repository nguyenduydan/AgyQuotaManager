/**
 * Quota calculations and HTML renderers (horizontal bars & vertical water tanks).
 */

import {
  escapeHtml,
  formatTimeAgo,
  formatCompact,
  formatDateTime,
  formatNumber,
  renderResetRow,
  formatCountdown,
} from './utils.js';
import { appState, isAgyAvailable } from './state.js';

const LOW_QUOTA_THRESHOLD = 0.2;
export const WINDOW_LABELS = { '5h': '5 giờ', weekly: 'Tuần' };

const HORIZONTAL_WAVE_PATH = 'M0 0 H2.5 Q5.5 8 2.5 16 T2.5 32 T2.5 48 T2.5 64 H0 Z';
const VERTICAL_WAVE_PATH = 'M0 5 Q8 0 16 5 T32 5 T48 5 T64 5 T80 5 T96 5 T112 5 V10 H0 Z';

export function getPercentColor(percent) {
  if (percent == null) return 'var(--muted)';
  if (percent > 40) return 'var(--ok)';
  if (percent > 15) return 'var(--warn)';
  return 'var(--bad)';
}

export function getLowResetTimestamp(group) {
  const lowBuckets = group.buckets.filter(
    (bucket) => bucket.remaining != null && bucket.remaining <= LOW_QUOTA_THRESHOLD && bucket.reset
  );
  const exhaustedBuckets = lowBuckets.filter((bucket) => bucket.remaining <= 0);
  const timestamps = (exhaustedBuckets.length ? exhaustedBuckets : lowBuckets).map(
    (bucket) => bucket.reset
  );
  if (!timestamps.length) return undefined;
  return exhaustedBuckets.length ? Math.max(...timestamps) : Math.min(...timestamps);
}

export function formatGroupName(name) {
  return String(name || '')
    .replace(/\s*models?$/i, '')
    .replace(/ and /i, ' & ');
}

export function renderActiveChip(account) {
  if (!account.current || !account.current.length) return '';
  return '<span class="chip ok"><span class="cdot"></span>Đang sử dụng</span>';
}

export function getQuotaSummary(account) {
  const primaryGroup = account.quota && account.quota.groups && account.quota.groups[0];
  if (primaryGroup) {
    const validBuckets = primaryGroup.buckets.filter((bucket) => bucket.remaining != null);
    const lowest = validBuckets.reduce(
      (min, bucket) => (!min || bucket.remaining < min.remaining ? bucket : min),
      null
    );
    if (lowest) {
      const remainPct = lowest.remaining * 100;
      const chip =
        remainPct <= 0
          ? `<span class="chip bad">Hết quota · mở lại sau ${lowest.reset ? formatCountdown(lowest.reset) : '?'}</span>`
          : '';
      return {
        remain: remainPct,
        color: getPercentColor(remainPct),
        lbl: Math.round(remainPct) + '%',
        sub: 'còn lại',
        est: false,
        chip,
      };
    }
  }

  if (account.quota && account.quota.error) {
    return {
      remain: null,
      color: 'var(--muted)',
      lbl: '!',
      sub: 'lỗi quota',
      est: false,
      chip: `<span class="chip bad">${escapeHtml(account.quota.error)}</span>`,
    };
  }

  if (account.exhausted_until) {
    return {
      remain: 0,
      color: 'var(--bad)',
      lbl: '0%',
      sub: 'hết quota',
      est: true,
      chip: `<span class="chip bad">Hết quota · mở lại sau ${formatCountdown(account.exhausted_until)}</span>`,
    };
  }

  if (account.est) {
    if (account.est.remain != null) {
      const tokenNote = account.est.tokens ? ' · ' + formatCompact(account.est.tokens) + ' token' : ' · chưa dùng';
      return {
        remain: account.est.remain,
        color: getPercentColor(account.est.remain),
        lbl: '~' + Math.round(account.est.remain) + '%',
        sub: 'ước lượng 5h',
        est: true,
        chip: `<span class="chip">Ước lượng 5h${tokenNote}</span>`,
      };
    }
    if (account.est.tokens > 0) {
      return {
        remain: null,
        color: 'var(--accent)',
        lbl: formatCompact(account.est.tokens),
        sub: 'token 5h',
        est: true,
        chip: `<span class="chip">Ước lượng 5h · ${formatNumber(account.est.requests)} lượt</span>`,
      };
    }
  }

  return {
    remain: null,
    color: 'var(--accent)',
    lbl: '?',
    sub: 'chưa có quota',
    est: false,
    chip:
      account.logged_in || account.shared
        ? '<span class="chip">Đang lấy quota…</span>'
        : '<span class="chip">Chưa đăng nhập</span>',
  };
}

function renderHorizontalTank(label, pct, color, opts = {}) {
  const clamped = pct == null ? 0 : Math.max(0, Math.min(100, pct));
  const estClass = opts.est ? ' est' : '';
  const liveClass = opts.live ? ' live' : '';
  const emptyClass = pct == null ? ' empty' : '';
  const displayValue = opts.lbl != null ? opts.lbl : pct == null ? '—' : Math.round(pct) + '%';
  const titleAttr = opts.title ? ` title="${escapeHtml(opts.title)}"` : '';

  return (
    `<div class="htank${estClass}${liveClass}${emptyClass}"${titleAttr}>` +
    `<div class="hfill" style="--p:${clamped}%;--w:${color || 'var(--accent)'}">` +
    `<svg class="hwave" viewBox="0 0 8 64" preserveAspectRatio="none"><path class="water hw1" d="${HORIZONTAL_WAVE_PATH}"/></svg>` +
    '</div>' +
    '<div class="hbub">' +
    '<span style="left:22%;width:2.5px;height:2.5px"></span>' +
    '<span style="left:64%;width:3px;height:3px;animation-delay:1.2s"></span>' +
    '</div>' +
    `<span class="hlbl">${escapeHtml(label)}</span>` +
    `<span class="hpct">${escapeHtml(displayValue)}</span>` +
    '</div>'
  );
}

function renderVerticalTank(label, pct, color, opts = {}) {
  const clamped = pct == null ? 0 : Math.max(0, Math.min(100, pct));
  const estClass = opts.est ? ' est' : '';
  const liveClass = opts.live ? ' live' : '';
  const emptyClass = pct == null ? ' empty' : '';
  const displayValue = opts.lbl != null ? opts.lbl : pct == null ? '—' : Math.round(pct) + '%';
  const titleAttr = opts.title ? ` title="${escapeHtml(opts.title)}"` : '';

  let resetBlock = '';
  if (opts.reset) {
    const remaining = Math.max(0, opts.reset - Date.now() / 1000);
    const badgeClass = remaining < 86400 ? 'ok' : 'warn';
    resetBlock =
      `<div class="vtank-rs"><b>${formatCountdown(opts.reset)}</b>` +
      `<span class="rbadge ${badgeClass}">${formatDateTime(opts.reset)}</span></div>`;
  } else if (opts.sub) {
    resetBlock = `<div class="vtank-rs"><span style="color:var(--muted)">${escapeHtml(opts.sub)}</span></div>`;
  }

  return (
    '<div class="vtank-col">' +
    `<div class="tank${estClass}${liveClass}${emptyClass}"${titleAttr}>` +
    `<div class="wfill" style="--p:${clamped}%;--w:${color || 'var(--accent)'}">` +
    `<svg class="twave" viewBox="0 0 64 10" preserveAspectRatio="none">` +
    `<path class="water w1" d="${VERTICAL_WAVE_PATH}"/><path class="water w2" d="${VERTICAL_WAVE_PATH}"/>` +
    '</svg>' +
    '</div>' +
    '<div class="bub">' +
    '<span style="left:22%;width:3px;height:3px"></span>' +
    '<span style="left:58%;width:4px;height:4px;animation-delay:1s"></span>' +
    '<span style="left:76%;width:2.5px;height:2.5px;animation-delay:1.9s"></span>' +
    '</div>' +
    `<div class="tval"><span class="tlbl">${escapeHtml(label)}</span><span class="lbl">${escapeHtml(displayValue)}</span></div>` +
    '</div>' +
    resetBlock +
    '</div>'
  );
}

export function renderQuotaRows(account, viewCols) {
  const groups = account.quota && account.quota.groups;
  const isLive = !!(account.last_active && Date.now() / 1000 - account.last_active < 600);
  const isTank = viewCols === 'tank';
  const isDense = !isTank && +viewCols >= 6;
  const isSingleCol = viewCols === '1';
  const showReset = !isTank && +viewCols <= 4;

  if (!groups) {
    let actionHtml = '';
    if (!isAgyAvailable() && account.email) {
      actionHtml = `<button class="btn sm" data-login>${isDense ? 'Cài agy' : 'Cài agy để xem % thật'}</button>`;
    } else if (account.email && !account.shared && !account.logged_in) {
      actionHtml = `<button class="btn sm" data-login>${isDense ? 'Đăng nhập' : 'Đăng nhập để xem quota'}</button>`;
    } else if (account.quota && account.quota.error) {
      actionHtml = '<button class="btn sm" data-login>Đăng nhập lại</button>';
    } else if (
      (account.logged_in || account.shared) &&
      appState.status &&
      (appState.status.quota_fetching || !appState.status.quota_last)
    ) {
      actionHtml = '<div class="qload"><span class="spinner"></span>Đang tải quota…</div>';
    }

    let estimateHtml = '';
    if (account.est && (account.est.remain != null || account.est.tokens > 0)) {
      const pct = account.est.remain == null ? null : Math.round(account.est.remain);
      const color = getPercentColor(pct);
      const displayLbl = pct != null ? `~${pct}%` : formatCompact(account.est.tokens);

      if (isTank) {
        const subText = account.est.reset
          ? ''
          : account.est.calibrated
            ? 'đã hiệu chuẩn'
            : 'chưa hiệu chuẩn';
        estimateHtml =
          '<div class="vtanks"><div class="qg"><div class="qn"><span class="qn-l">5 giờ</span></div>' +
          `<div class="vtank-row">${renderVerticalTank('Ước lượng', pct, color, {
            est: true,
            live: isLive && !!pct,
            lbl: displayLbl,
            reset: account.est.reset,
            sub: subText,
            title: account.est.reset ? `Làm mới lúc ${formatDateTime(account.est.reset)}` : '',
          })}</div></div></div>`;
      } else {
        const barHtml = renderHorizontalTank(isDense ? '5h' : 'Ước lượng 5h', pct, color, {
          est: true,
          live: isLive && !!pct,
          lbl: displayLbl,
        });
        const resetHtml = showReset && account.est.reset ? renderResetRow(account.est.reset, 'fqrs') : '';
        const calibLabel = isSingleCol
          ? `<span class="qago">${account.est.calibrated ? 'đã hiệu chuẩn' : 'chưa hiệu chuẩn'}</span>`
          : '';
        estimateHtml =
          `<div class="qgroups"><div class="qg"><div class="qn"><span class="qn-l">5 giờ</span>${calibLabel}</div>` +
          `<div class="qbs">${barHtml}${resetHtml}</div></div></div>`;
      }
    }
    return estimateHtml + actionHtml;
  }

  if (isTank) {
    const groupCards = groups
      .map((group) => {
        const gemClass = /gemini/i.test(group.name || '') ? ' gem' : '';
        const tanksHtml = group.buckets
          .map((bucket) => {
            const pct = bucket.remaining == null ? null : bucket.remaining * 100;
            return renderVerticalTank(WINDOW_LABELS[bucket.window] || escapeHtml(bucket.window), pct, getPercentColor(pct), {
              live: isLive && !!pct,
              reset: bucket.reset,
              title: bucket.reset ? `Làm mới lúc ${formatDateTime(bucket.reset)}` : '',
            });
          })
          .join('');
        return `<div class="qg${gemClass}"><div class="qn"><span class="qn-l">${escapeHtml(formatGroupName(group.name))}</span></div><div class="vtank-row">${tanksHtml}</div></div>`;
      })
      .join('');
    return `<div class="vtanks">${groupCards}</div>`;
  }

  const groupRows = groups
    .map((group) => {
      const gemClass = /gemini/i.test(group.name || '') ? ' gem' : '';
      const fetchedAgo = isSingleCol ? `<span class="qago">cập nhật ${formatTimeAgo(account.quota.fetched)}</span>` : '';
      const bucketsHtml = group.buckets
        .map((bucket) => {
          const pct = bucket.remaining == null ? null : bucket.remaining * 100;
          const label = isDense
            ? bucket.window === 'weekly'
              ? 'Tuần'
              : '5h'
            : WINDOW_LABELS[bucket.window] || escapeHtml(bucket.window);
          const barHtml = renderHorizontalTank(label, pct, getPercentColor(pct), {
            live: isLive && !!pct,
            title: bucket.reset ? `Làm mới lúc ${formatDateTime(bucket.reset)}` : '',
          });
          const resetHtml = showReset ? renderResetRow(bucket.reset, 'fqrs') : '';
          return `<div class="qb-wrap">${barHtml}${resetHtml}</div>`;
        })
        .join('');
      return `<div class="qg${gemClass}"><div class="qn"><span class="qn-l">${escapeHtml(formatGroupName(group.name))}</span>${fetchedAgo}</div><div class="qbs">${bucketsHtml}</div></div>`;
    })
    .join('');

  return `<div class="qgroups">${groupRows}</div>`;
}
