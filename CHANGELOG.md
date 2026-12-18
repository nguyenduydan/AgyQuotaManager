# Changelog

Mọi thay đổi đáng chú ý của **Agy Quota** được ghi lại theo chuẩn [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) và [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [1.8.1] - 2026-12-17

### Thay đổi
- fix(ui): nút cài đặt ở chế độ Danh sách mở hộp thoại tài khoản
- fix(ui): mở menu thả xuống sẽ tự đóng các menu khác
- fix(ui): badge Sắp hồi đếm theo tài khoản thay vì nhóm quota
- fix(ui): tính đúng thời điểm hồi quota và luôn hiện thời gian reset trong Danh sách
- ci(release): cho phép chọn auto/patch/minor/major khi chạy Release
- fix(release): nhận diện footer BREAKING CHANGE khi bump auto
- fix(install): timeout 180s khi cài agy thực sự kill tiến trình treo
- fix(login): giữ profile cũ cho tới khi thay profile mới thành công
- fix(quota): tránh lỗi duyệt dict khi đang refresh quota song song
- fix(updater): sửa deadlock khi gọi start/check lúc đang tải bản cập nhật

### Hướng dẫn sử dụng nhanh
1. Tải `AgyQuota-v1.8.1-win.zip` và giải nén vào một thư mục.
2. Nhấp đúp **`AgyQuota.exe`** (yêu cầu Windows 10/11, Python 3.10+, CLI `agy`).

## [1.8.0] - 2026-12-17

### Thay đổi
- feat(ui): thêm popover Sắp hồi quota và cột Hồi quota trong Danh sách

### Hướng dẫn sử dụng nhanh
1. Tải `AgyQuota-v1.8.0-win.zip` và giải nén vào một thư mục.
2. Nhấp đúp **`AgyQuota.exe`** (yêu cầu Windows 10/11, Python 3.10+, CLI `agy`).

## [1.7.0] - 2026-12-17

### Thay đổi
- perf(core): tối ưu chạy nền, giảm polling cửa sổ và nén dữ liệu data
- fix(tray): bổ sung import Any trong agyquota.py
- feat(tray): custom menu chuột phải dark mode kèm trạng thái tài khoản đang dùng
- fix(ui): căn badge Đang sử dụng cùng hàng với tên tài khoản
- feat(installer): thêm tùy chọn xóa sạch dữ liệu và log khi gỡ cài đặt
- feat(ui): hiển thị badge Đang sử dụng và sắp xếp tài khoản đang dùng lên đầu

### Hướng dẫn sử dụng nhanh
1. Tải `AgyQuota-v1.7.0-win.zip` và giải nén vào một thư mục.
2. Nhấp đúp **`AgyQuota.exe`** (yêu cầu Windows 10/11, Python 3.10+, CLI `agy`).

## [1.6.1] - 2026-12-16

### Thay đổi
- chore(release): đổi tên file cài đặt thành AgyQuota-Setup.exe

### Hướng dẫn sử dụng nhanh
1. Tải `AgyQuota-v1.6.1-win.zip` và giải nén vào một thư mục.
2. Nhấp đúp **`AgyQuota.exe`** (yêu cầu Windows 10/11, Python 3.10+, CLI `agy`).

## [1.6.0] - 2026-12-16

### Thay đổi
- fix(ui): tách thanh header và phân bổ đều nội dung trạng thái
- fix(security): xác thực SHA-256, redirect và chống symlink/zip-bomb khi cập nhật
- feat(desktop): tự tạo shortcut Start Menu, thêm bộ cài Inno Setup và làm mới README
- fix: sửa lỗi UI, gán nhầm log, tiến trình nền và cập nhật tức thì qua SSE

### Hướng dẫn sử dụng nhanh
1. Tải `AgyQuota-v1.6.0-win.zip` và giải nén vào một thư mục.
2. Nhấp đúp **`AgyQuota.exe`** (yêu cầu Windows 10/11, Python 3.10+, CLI `agy`).

## [1.5.0] - 2026-12-15

### Thay đổi
- feat(ui): chuyển bể nước ngang, slider 1-2-4-6 cột và tab danh sách phân trang

### Hướng dẫn sử dụng nhanh
1. Tải `AgyQuota-v1.5.0-win.zip` và giải nén vào một thư mục.
2. Nhấp đúp **`AgyQuota.exe`** (yêu cầu Windows 10/11, Python 3.10+, CLI `agy`).

## [1.4.1] - 2026-12-15

### Thay đổi
- fix(cli): ẩn triệt để cmd con, ghi log theo phiên và theo dõi console
- fix(metrics): đồng bộ đo RAM Private Working Set và CPU theo Task Manager

### Hướng dẫn sử dụng nhanh
1. Tải `AgyQuota-v1.4.1-win.zip` và giải nén vào một thư mục.
2. Nhấp đúp **`AgyQuota.exe`** (yêu cầu Windows 10/11, Python 3.10+, CLI `agy`).

## [1.4.0] - 2026-12-15

### Thay đổi
- fix(test): dùng mốc thời gian quá khứ cho test_scan_once_progressive_batches_bind_early
- feat: tái cấu trúc OOP app/core, chạy ngầm agy CLI, quét batch và hoàn thiện UI Tập trung

### Hướng dẫn sử dụng nhanh
1. Tải `AgyQuota-v1.4.0-win.zip` và giải nén vào một thư mục.
2. Nhấp đúp **`AgyQuota.exe`** (yêu cầu Windows 10/11, Python 3.10+, CLI `agy`).

## [1.3.0] - 2026-12-15

### Thay đổi
- feat(ui): nâng cấp bể ước lượng 5h, lọc/sắp xếp, UI đăng nhập và sửa lỗi tray/WebView2

### Hướng dẫn sử dụng nhanh
1. Tải `AgyQuota-v1.3.0-win.zip` và giải nén vào một thư mục.
2. Nhấp đúp **`AgyQuota.exe`** (yêu cầu Windows 10/11, Python 3.10+, CLI `agy`).

## [1.2.0] - 2026-12-15

### Thay đổi
- fix(test): mock find_agy trong test_updates_done_and_total cho CI
- chore: cập nhật AgyQuota.exe
- feat(quota): thêm bể ước lượng 5h từ log local và cài tự động agy CLI
- chore: remove MIT license and its build/CI/test references

### Hướng dẫn sử dụng nhanh
1. Tải `AgyQuota-v1.2.0-win.zip` và giải nén vào một thư mục.
2. Nhấp đúp **`AgyQuota.exe`** (yêu cầu Windows 10/11, Python 3.10+, CLI `agy`).

## [1.1.1] - 2026-12-15

### Thay đổi
- fix(launcher): tự động gỡ Mark of the Web khi tải WebView2 DLL

### Hướng dẫn sử dụng nhanh
1. Tải `AgyQuota-v1.1.1-win.zip` và giải nén vào một thư mục.
2. Nhấp đúp **`AgyQuota.exe`** (yêu cầu Windows 10/11, Python 3.10+, CLI `agy`).

## [1.1.0] - 2026-12-15

### Thay đổi
- feat(log): thêm ghi log lỗi local vào log/error.txt và báo lỗi khởi chạy
- ci: remove manual bump selector and always auto-bump on Release
- ci: restore manual release workflow with Conventional Commits auto-bump
- ci: adopt release-please and add Conventional Commits rules

### Hướng dẫn sử dụng nhanh
1. Tải `AgyQuota-v1.1.0-win.zip` và giải nén vào một thư mục.
2. Nhấp đúp **`AgyQuota.exe`** (yêu cầu Windows 10/11, Python 3.10+, CLI `agy`).

## [1.0.1] - 2026-12-15

### Thay đổi
- Add Quick Start to README and automated SemVer bump script/workflow
- Fix UTF-8 encoding when extracting release notes on Windows
- Simplify release assets and add direct download link to release notes
- Add SemVer versioning rules, auto-sync EXE metadata, and consistency tests
- Add CHANGELOG.md and release notes extraction in CD
- Add GitHub Actions CI/CD workflows

### Hướng dẫn sử dụng nhanh
1. Tải `AgyQuota-v1.0.1-win.zip` và giải nén vào một thư mục.
2. Nhấp đúp **`AgyQuota.exe`** (yêu cầu Windows 10/11, Python 3.10+, CLI `agy`).

## [1.0.0] - 2026-12-15

### Tính năng chính
- **Theo dõi quota thực tế nhiều tài khoản:** Lấy trực tiếp từ `agy usage --json` với profile cô lập cho từng tài khoản trong `data/profiles/`, không ảnh hưởng phiên IDE đang dùng.
- **Hai chế độ giao diện (Gọn & Tập trung):**
  - **Gọn:** Hiển thị nhiều tài khoản dạng thẻ nhỏ gọn kèm bể nước chuyển động.
  - **Tập trung:** Bể nước `%` lớn rõ ràng, hiển thị nổi bật tổng token đã dùng hôm nay (tách `Input` / `Output` / `Cache`, tỉ lệ `Cache hit`) và thanh tiến trình dày cho từng nhóm model (`Gemini`, `Claude & GPT`).
  - Lựa chọn giao diện được lưu tự động vào cài đặt cá nhân (`data/settings.json`).
- **Thống kê chi tiết từ log local:** Đếm lượt gọi, token xử lý, cache hit rate, biểu đồ theo giờ / ngày / tuần, bảng log & model, xuất `CSV`.
- **Cửa sổ desktop WebView2 tích hợp:** Chạy trực tiếp từ `AgyQuota.exe` với icon chính chủ trên Taskbar, dark titlebar và menu chuột phải tuỳ chỉnh.
- **System Tray Windows:** Tooltip `%` quota các tài khoản, thông báo khi quota xuống thấp / hết / hồi lại, tùy chọn đóng cửa sổ ẩn xuống Tray và khởi động cùng Windows.

### Hướng dẫn sử dụng nhanh
1. Tải `AgyQuota-v1.0.0-win.zip` và giải nén vào một thư mục.
2. Nhấp đúp **`AgyQuota.exe`** (yêu cầu Windows 10/11, Python 3.10+, CLI `agy`).

[Unreleased]: https://github.com/nguyenduydan/AgyQuotaManager/compare/v1.8.1...HEAD
[1.8.1]: https://github.com/nguyenduydan/AgyQuotaManager/compare/v1.8.0...v1.8.1
[1.8.0]: https://github.com/nguyenduydan/AgyQuotaManager/compare/v1.7.0...v1.8.0
[1.7.0]: https://github.com/nguyenduydan/AgyQuotaManager/compare/v1.6.1...v1.7.0
[1.6.1]: https://github.com/nguyenduydan/AgyQuotaManager/compare/v1.6.0...v1.6.1
[1.6.0]: https://github.com/nguyenduydan/AgyQuotaManager/compare/v1.5.0...v1.6.0
[1.5.0]: https://github.com/nguyenduydan/AgyQuotaManager/compare/v1.4.1...v1.5.0
[1.4.1]: https://github.com/nguyenduydan/AgyQuotaManager/compare/v1.4.0...v1.4.1
[1.4.0]: https://github.com/nguyenduydan/AgyQuotaManager/compare/v1.3.0...v1.4.0
[1.3.0]: https://github.com/nguyenduydan/AgyQuotaManager/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/nguyenduydan/AgyQuotaManager/compare/v1.1.1...v1.2.0
[1.1.1]: https://github.com/nguyenduydan/AgyQuotaManager/compare/v1.1.0...v1.1.1
[1.1.0]: https://github.com/nguyenduydan/AgyQuotaManager/compare/v1.0.1...v1.1.0
[1.0.1]: https://github.com/nguyenduydan/AgyQuotaManager/compare/v1.0.0...v1.0.1
[1.0.0]: https://github.com/nguyenduydan/AgyQuotaManager/releases/tag/v1.0.0
