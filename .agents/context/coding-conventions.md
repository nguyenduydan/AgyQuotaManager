# Tóm tắt Quy ước Code (`AgyQuotaManager`)

> **Lưu ý:** Bản tóm tắt tra cứu nhanh. Khi vào bước `S4` thực thi, vẫn **bắt buộc** đọc đúng các file `.agents/rules/*.md` liên quan.

- **Ngôn ngữ & Dependencies:** Python 3.10+ với **100% Standard Library** cho `app/`. Luôn có type hints.
- **Phân lớp:** `app/web/index.html` ↔ `app/core/server.py` ↔ `app/core/*.py` ↔ `app/agyquota.py`. Không nhồi SQLite vào `server.py` hay logic hệ thống vào UI.
- **Error Handling:** Cấm `except:` trần nuốt lỗi, cấm trả dữ liệu giả khi lỗi; dùng `ErrorLogger`.
- **Bảo mật:** Bind `127.0.0.1`, validate input API, parameterized SQLite, chống path traversal, cấm `eval`/`exec`, cấm lộ token/cookie vào log.
- **Encoding:** 100% **UTF-8 không BOM**.
- **Git & Release:** Conventional Commits (`feat:`, `fix:`, `refactor:`, `ci:`, `docs:`, `test:`, `chore:`) theo `AGENTS.md`.
