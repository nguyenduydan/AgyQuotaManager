# Coding Standards (`AgyQuotaManager`)

## 1. Python 3.10+ & 100% Stdlib
- **100% Python Standard Library** cho runtime ứng dụng (`app/`): không thêm thư viện bên thứ ba (`pip install`) vào runtime.
- Luôn khai báo type hints rõ ràng cho tham số và giá trị trả về (`str`, `int`, `Optional[...]`, `dict[str, Any]`, `list[...]`).
- Viết code đơn giản, tường minh, dễ đọc: dùng `if`/`else`, vòng lặp rõ nghĩa, early return để giảm lồng nhau.

## 2. Xử lý lỗi & Logging
- **CẤM** dùng `except:` trần hoặc nuốt lỗi im lặng (`except Exception: pass` không log, không xử lý).
- Khi lỗi xảy ra, ghi log qua `ErrorLogger` (`app/core/config.py`) hoặc trả về trạng thái lỗi tường minh — **không** trả dữ liệu giả (fake data) để che lỗi.
- **CẤM** dùng `eval()`, `exec()`, hoặc chạy lệnh shell nối chuỗi không an toàn.

## 3. Encoding & Định dạng
- Toàn bộ file code/config (`.py`, `.html`, `.js`, `.css`, `.json`, `.md`, `.mjs`) phải là **UTF-8 không BOM**.
- Giữ nguyên docstring và comment có giá trị; chỉ comment phần *tại sao* (why), không comment thừa phần *cái gì* (what).
- Tuân thủ Conventional Commits trong `AGENTS.md` khi commit.
