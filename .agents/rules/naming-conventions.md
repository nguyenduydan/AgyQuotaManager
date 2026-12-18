# Naming Conventions (`AgyQuotaManager`)

## 1. Python (`app/`, `scripts/`, `tests/`)
- **Files / Modules / Functions / Variables:** `snake_case` (ví dụ: `agy_cli.py`, `trigger_refresh`, `app_log_path`).
- **Classes:** `PascalCase` (ví dụ: `AgyQuotaApp`, `QuotaService`, `UsageDatabase`).
- **Constants:** `UPPER_SNAKE_CASE` (ví dụ: `APP_VERSION`, `APP_ICON`).
- **Private methods/helpers:** tiền tố `_` (ví dụ: `_notify`, `_ensure_icon_file`).

## 2. Web UI (`app/web/index.html`) & API
- **API routes:** lowercase kebab/snake nhất quán theo convention hiện có trong `app/core/server.py` (`/api/...`).
- **CSS classes & DOM IDs:** `kebab-case` (ví dụ: `focus-view`, `quota-tank`).
- **JS functions & variables:** `camelCase`.

## 3. Git Commits & Tests
- **Tests:** `tests/test_*.py` với class `Test*` và method `test_*`.
- **Commits:** Tuân thủ Conventional Commits (`feat:`, `fix:`, `refactor:`, `perf:`, `docs:`, `test:`, `ci:`, `chore:`) theo `AGENTS.md`.
