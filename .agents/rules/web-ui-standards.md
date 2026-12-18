# Web UI Standards (`app/web/index.html` & WebView2)

## 1. Môi trường chạy
- Giao diện chạy trong **Microsoft WebView2** (fallback Edge/Chrome App Mode) với kích thước cửa sổ desktop gọn và hỗ trợ 2 chế độ: **Chế độ Gọn (Grid)** và **Chế độ Tập trung (Focus View)**.
- Không phụ thuộc CDN ngoài bắt buộc để app hoạt động offline/local ổn định.

## 2. Quy chuẩn HTML / CSS / JS
- Giữ DOM sạch, tránh render lại toàn bộ DOM nếu chỉ cập nhật số liệu `%` quota hoặc metrics (CPU/RAM).
- Mọi dữ liệu hiển thị từ backend/tên tài khoản/log phải được escape an toàn (`textContent` thay vì nối chuỗi `innerHTML` thô) để tránh XSS cục bộ.
- **CẤM** dùng `eval()`, `new Function()`, hoặc inline script nguy hiểm.
- Đảm bảo tương thích DPI/resize của Windows 10/11 và không làm vỡ layout ở chế độ 1–6 cột hoặc Focus View.
