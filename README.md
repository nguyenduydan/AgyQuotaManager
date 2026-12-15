# Agy Quota

Công cụ gọn nhẹ (100% Python stdlib, không cần cài thêm thư viện ngoài) giúp theo dõi quota Google Antigravity theo từng tài khoản, thống kê token sử dụng từ log local và hiển thị trên giao diện desktop qua Edge/Chrome App Mode + System Tray.

## Hướng dẫn sử dụng nhanh

1. Tải `AgyQuota-v<version>-win.zip` tại [Releases](https://github.com/nguyenduydan/AgyQuotaManager/releases/latest) và giải nén vào một thư mục.
2. Nhấp đúp **`AgyQuota.exe`** (yêu cầu Windows 10/11, Python 3.10+, CLI `agy`).

## Tính năng chính

- **Theo dõi quota thực tế nhiều tài khoản** qua CLI chính thức `agy usage --json` (mỗi tài khoản một profile cô lập trong `data/profiles/`, không đụng phiên IDE đang dùng).
- **Thống kê sử dụng chi tiết** từ log/SQLite local (`~/.gemini/*`): lượt gọi, token input/output/cache, biểu đồ theo giờ/ngày/tuần, lọc theo khoảng thời gian, xuất CSV.
- **System Tray chính chủ trên Windows:**
  - Click trái để mở/đưa cửa sổ lên trước; click phải để mở nhanh, làm mới ngay hoặc thoát app.
  - Tooltip hiển thị % quota các tài khoản; bắn thông báo Windows khi quota chạm ngưỡng thấp hoặc hồi lại.
  - Tùy chọn **Đóng cửa sổ ẩn xuống System Tray** hoặc **Đóng cửa sổ là thoát hẳn app**, **Khởi động cùng Windows**, quản lý **Tài khoản đã ẩn** ngay trong mục Cài đặt (⚙).
- **Nhẹ hệ thống:** Tải quota song song, cache snapshot khởi động nhanh, tự thu hồi RAM Working Set và hiển thị chỉ số RAM/CPU ngay trên header.

## Yêu cầu

- Windows 10 / 11 (khuyến nghị)
- Python 3.10 trở lên (có sẵn `pythonw` / `python`)
- Microsoft Edge hoặc Google Chrome (để mở cửa sổ giao diện app)
- CLI `agy` (để lấy quota trực tiếp từ Google)

## Cách chạy

Nhấp đúp **`AgyQuota.exe`** (hoặc chạy `python app/agyquota.py`).

Tuỳ chọn dòng lệnh:
- `--no-window`: chạy ngầm dưới System Tray, không mở cửa sổ ngay.
- `--no-tray`: chạy không tạo icon System Tray (tự thoát sau 45s khi đóng cửa sổ).

## Đóng gói bản Release

Chạy:
```bash
python scripts/build_release.py
```
File phát hành sạch (không chứa thư mục `data/` cá nhân) sẽ được tạo tại `dist/AgyQuota-v<version>-win.zip`.

Tăng version tự động theo SemVer (`patch` / `minor` / `major`) và phát hành:
```bash
python scripts/bump_version.py patch --push
```

Quy tắc tăng version (SemVer) và checklist phát hành được quy định tại [AGENTS.md](AGENTS.md) và lịch sử thay đổi tại [CHANGELOG.md](CHANGELOG.md).

## Bảo mật dữ liệu

Toàn bộ dữ liệu (SQLite cache, cài đặt, token phiên CLI của từng tài khoản, log lỗi) được lưu cục bộ trong thư mục `data/` và chỉ giao tiếp qua `127.0.0.1`.
