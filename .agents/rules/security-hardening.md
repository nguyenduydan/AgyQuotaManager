# Security Hardening (`AgyQuotaManager`)

## 1. Zero Trust Local HTTP Server (`app/core/server.py`)
- Server **chỉ** bind `127.0.0.1` (localhost), tuyệt đối không bind `0.0.0.0`.
- Validate toàn bộ query params, path và JSON body từ client; kiểm tra kiểu dữ liệu, giới hạn độ dài và giá trị hợp lệ trước khi gọi service.
- Tránh trả chi tiết stacktrace nội bộ ra HTTP response; ghi chi tiết vào `ErrorLogger` và trả thông báo lỗi an toàn.

## 2. Path Traversal & File I/O (`storage.py`, `config.py`, `updater.py`)
- Mọi thao tác đọc/xóa profile (`data/profiles/`), xuất CSV hoặc giải nén bản cập nhật phải chuẩn hóa đường dẫn (`os.path.realpath` / `os.path.abspath`) và xác nhận nằm trong thư mục cho phép.
- Truy vấn SQLite trong `UsageDatabase` bắt buộc dùng parameterized queries (`?`), cấm nối chuỗi SQL.

## 3. Subprocess & CLI (`agy_cli.py`, `updater.py`)
- Chạy tiến trình con bằng danh sách đối số (`list[str]`), **CẤM** dùng `shell=True` với dữ liệu động từ người dùng.
- Kiểm tra URL tải bản cập nhật (`updater.py`) chỉ cho phép HTTPS từ nguồn GitHub Releases hợp lệ của repo.

## 4. Bảo vệ Secrets & Logs
- Tuyệt đối **KHÔNG** hardcode token, API key, cookie hay mật khẩu trong source code.
- Không ghi nội dung token/cookie/auth từ `data/profiles/` hoặc `~/.gemini/` vào `log/` hoặc `data/agy.log`.
