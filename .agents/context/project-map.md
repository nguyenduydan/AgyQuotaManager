# Bản đồ Dự án (`AgyQuotaManager`)

> **Mục tiêu:** Định vị nhanh module, service, UI, script đóng gói và test trước khi đọc code.

## 1. Cấu trúc thư mục chính
| Đường dẫn | Vai trò |
| :--- | :--- |
| `app/agyquota.py` | Composition root (`AgyQuotaApp`), `APP_VERSION`, `ensure_icon`, entrypoint ứng dụng |
| `app/core/config.py` | `AppConfig`, `ErrorLogger`, `SettingsStore` (`data/settings.json`) |
| `app/core/quota.py` | `QuotaService` (quét quota đa tài khoản, chu kỳ 5h, cache snapshot, thông báo ngưỡng) |
| `app/core/storage.py` | `UsageDatabase` (SQLite), `LogScanner` (quét `~/.gemini/*`) |
| `app/core/agy_cli.py` | `HiddenProcessRunner`, `AgyClient`, `LoginManager`, `AgyInstaller` (giao tiếp `agy` CLI) |
| `app/core/server.py` | `QuotaHttpServer`, `QuotaRequestHandler` (Local HTTP API trên `127.0.0.1`) |
| `app/core/desktop.py` | `WindowManager` (WebView2 / Edge / Chrome App Mode), `TrayManager`, `SystemMetrics` |
| `app/core/updater.py` | `UpdateService` (kiểm tra & cập nhật từ GitHub Releases) |
| `app/web/index.html` | Giao diện Web UI (Chế độ Gọn Grid 1–6 cột & Chế độ Tập trung Focus View) |
| `app/webview2/` | DLL runtime của WebView2 (không chỉnh sửa) |
| `scripts/` | `build_release.py`, `bump_version.py`, `installer.iss`, `launcher.cs`, `run.bat` |
| `tests/test_agyquota.py` | Bộ unit test chuẩn (`python -m unittest discover -s tests`) |
| `data/`, `log/` | Dữ liệu runtime, `profiles/`, `quota_cache.json`, `settings.json`, log (không đọc/sửa trực tiếp) |
| `AGENTS.md` | Thin Core Agent Framework + Quy tắc Conventional Commits & Manual Release |
