# Architecture & Layering (`AgyQuotaManager`)

## 1. Sơ đồ phân lớp bắt buộc
```text
app/web/index.html (UI: HTML/CSS/JS trên WebView2 / Browser)
        ↕  HTTP JSON API (127.0.0.1:<port>)
app/core/server.py (QuotaHttpServer, QuotaRequestHandler)
        ↕  Gọi service interfaces
app/core/{quota,storage,agy_cli,config,desktop,updater}.py
        ↕  Khởi tạo & ghép nối tại Composition Root
app/agyquota.py (AgyQuotaApp)
```

## 2. Trách nhiệm từng lớp
- **`app/web/index.html`**: Chỉ xử lý hiển thị, state UI, gọi API nội bộ (`fetch('/api/...')`), không chứa logic nghiệp vụ nặng hay thao tác hệ thống trực tiếp.
- **`app/core/server.py`**: Tiếp nhận HTTP request, parse & validate input, gọi service tương ứng, trả JSON/CSV/HTML response. Không viết SQL trực tiếp hay logic tính quota phức tạp trong handler.
- **`app/core/quota.py`**: Logic quét quota đa tài khoản, tính chu kỳ 5h, thông báo ngưỡng, cache snapshot.
- **`app/core/storage.py`**: `UsageDatabase` (SQLite) & `LogScanner` (quét `~/.gemini/*`). Mọi truy vấn SQLite nằm gọn trong `storage.py` và dùng parameterized queries.
- **`app/core/agy_cli.py`**: Giao tiếp với `agy` CLI (`HiddenProcessRunner`, `AgyClient`, `LoginManager`, `AgyInstaller`).
- **`app/core/config.py`**: `AppConfig`, `ErrorLogger`, `SettingsStore` (`data/settings.json`).
- **`app/core/desktop.py`**: `WindowManager` (WebView2 / Edge / Chrome App Mode), `TrayManager`, `SystemMetrics`.
- **`app/core/updater.py`**: `UpdateService` kiểm tra & cập nhật từ GitHub Releases.
- **`app/agyquota.py`**: Composition root (`AgyQuotaApp`), CLI flags, lifecycle khởi động và shutdown.

## 3. Nguyên tắc tái sử dụng
- Trước khi viết hàm mới, kiểm tra các helper/service sẵn có trong `app/core/`. Không nhân đôi logic giữa `server.py` và `quota.py`/`storage.py`.
- Không giữ wrapper backward-compatibility thừa khi refactor nội bộ (trừ entrypoint `ensure_icon` hoặc API được `scripts/build_release.py` / `tests/` gọi trực tiếp).
