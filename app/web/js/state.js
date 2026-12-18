/**
 * Centralized UI, network, and login state.
 */

import { $, TIMEZONE_OFFSET } from './utils.js';

export const IS_DEV_MODE = $('meta[name="agy-dev"]')?.content === '1';

export const GRID_COLUMNS = ['1', '2', '4', '6'];

export function normalizeView(value) {
  const str = String(value || '');
  if (str === 'focus') return '1';
  if (str === 'classic') return '4';
  if (str === '10' || str === 'list') return 'list';
  if (str === 'tank') return 'tank';
  return GRID_COLUMNS.includes(str) ? str : '4';
}

const initialView = normalizeView(localStorage.ui_view);
const initialCols = GRID_COLUMNS.includes(localStorage.ui_cols) ? localStorage.ui_cols : '4';
const initialSort = ['default', 'quota', 'recent'].includes(localStorage.ui_sort)
  ? localStorage.ui_sort
  : 'default';

export const appState = {
  accounts: [],
  status: null,
  selectedEmail: null,
  range: 'today',
  tab: 'logs',
  page: 0,
  pageSize: 10,
  listPage: 0,
  listSize: +(localStorage.list_size || 10),
  detail: null,
  logs: null,
  detailKey: null,
  quotaKey: null,
  summaryHtml: '',
  ready: false,
  view: initialView,
  cols: initialView !== 'list' && initialView !== 'tank' ? initialView : initialCols,
  sort: initialSort,
  filter: 'all',
  viewSaving: false,
};

export const networkState = {
  offline: false,
  tries: 0,
  nextRetryAt: 0,
  retryTimer: null,
  tickInterval: null,
};

export const loginState = {
  mode: 'browser',
  id: null,
  url: null,
  hint: '',
  email: '',
  step: 'idle',
  pollTimer: null,
  installing: false,
  installTimer: null,
  installStep: '',
  installDetail: '',
};

export function isAgyAvailable() {
  return !(appState.status && appState.status.agy_ok === false);
}

export function getCurrentAccount() {
  return (
    appState.accounts.find((account) => account.email === appState.selectedEmail) || {
      email: appState.selectedEmail,
      alias: '',
      current: [],
      today: {},
    }
  );
}

export function buildAccountQuery() {
  return `email=${encodeURIComponent(appState.selectedEmail)}&range=${appState.range}&tz=${TIMEZONE_OFFSET}`;
}
