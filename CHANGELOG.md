# Changelog

All notable changes to **Agy Quota** are automatically generated from Conventional Commits.
## [1.10.2](https://github.com/nguyenduydan/AgyQuotaManager/compare/v1.10.1...v1.10.2) - 2026-12-31

### Bug Fixes

- **storage:** Lọc dòng log auth bị cắt ngang gây trùng tài khoản ([b9fca9f](https://github.com/nguyenduydan/AgyQuotaManager/commit/b9fca9ff2b901bb0853c17c15058f89302639856))

### Performance

- **core:** Cache metrics, cooldown trim RAM và đọc SQLite tăng dần ([800f37e](https://github.com/nguyenduydan/AgyQuotaManager/commit/800f37ede626e55afc8b025b32f00a49a6dc64f9))
- **storage:** Tối ưu rebind tài khoản và giảm CPU/RAM nền ([009a2ee](https://github.com/nguyenduydan/AgyQuotaManager/commit/009a2ee7a30fdbd7194272068af54812d1f1c610))
## [1.10.1](https://github.com/nguyenduydan/AgyQuotaManager/compare/v1.10.0...v1.10.1) - 2026-12-24

### Performance

- **ui:** Tối ưu RAM và CPU cho WebView2, tuyết rơi và giao diện ([a2031d3](https://github.com/nguyenduydan/AgyQuotaManager/commit/a2031d37d2045f9b8cca9c8e1c5b293606155e8e))
## [1.10.0](https://github.com/nguyenduydan/AgyQuotaManager/compare/v1.9.1...v1.10.0) - 2026-12-24

### Features

- **ui:** Thêm hiệu ứng tuyết rơi và đóng băng ([61dda5f](https://github.com/nguyenduydan/AgyQuotaManager/commit/61dda5f86bcaa96686e9dd94a4500d1e09faa974))

### Bug Fixes

- **ui:** Làm lớp tuyết đọng dày hơn và không trong suốt ([ec6255e](https://github.com/nguyenduydan/AgyQuotaManager/commit/ec6255e3a5984778df97abe1665d9b2288b77801))
- **release:** Bổ sung mục mặc định khi CHANGELOG.md thiếu version ([616f294](https://github.com/nguyenduydan/AgyQuotaManager/commit/616f294222cab638e0e15f564a4a9fbead439888))
## [1.9.1](https://github.com/nguyenduydan/AgyQuotaManager/compare/v1.9.0...v1.9.1) - 2026-12-22

### Bug Fixes

- **storage:** Ghi log lỗi quét và cảnh báo lượt gọi chưa gán tài khoản ([41c0e7a](https://github.com/nguyenduydan/AgyQuotaManager/commit/41c0e7a8e2ab92dac0de4d9696c0f8e54cac3aad))
- **ui:** Reset chi tiết tài khoản và đồng bộ lịch tự động làm mới ([f48afa9](https://github.com/nguyenduydan/AgyQuotaManager/commit/f48afa9946b67acb0543cbf259a6e626f38cc7ed))
## [1.9.0](https://github.com/nguyenduydan/AgyQuotaManager/compare/v1.8.1...v1.9.0) - 2026-12-22

### Features

- **ui:** Thêm trang Tổng hợp, filter KPI đổi chart và heatmap 12 tháng ([3272d01](https://github.com/nguyenduydan/AgyQuotaManager/commit/3272d01be2e3598c233534ca6722dbff41f44b15))
- **ui:** Thêm cột Effort, Context, tốc độ tok/s và menu ẩn/hiện cột ([48cfc05](https://github.com/nguyenduydan/AgyQuotaManager/commit/48cfc0534fd1e8ad36a77a4af891855012cd11de))
- **ui:** Tách Web UI sang ES Modules/CSS, đồng bộ animation/responsive, thêm Reload UI dev và git hooks ([aabac8c](https://github.com/nguyenduydan/AgyQuotaManager/commit/aabac8cad48b9bd5ac59e2c6d63c0702ceda8a5e))
- **dev:** Thêm scripts/dev.py tự reload backend và tự build AgyQuota.exe không khóa file ([4c1351b](https://github.com/nguyenduydan/AgyQuotaManager/commit/4c1351b8d815c3e4fc9303bbbf1a5da730399b84))

### Bug Fixes

- **release:** Reset LASTEXITCODE sau khi kiểm tra immutable tag chưa tồn tại ([12c38fd](https://github.com/nguyenduydan/AgyQuotaManager/commit/12c38fdba7568a39b4860196b0a324840ea465c2))
- **server:** Đọc bỏ request body trước khi trả 403 tránh WinError 10053 ([951d2c4](https://github.com/nguyenduydan/AgyQuotaManager/commit/951d2c4facec4855e0a80bc6014ce3683cbadbbc))
- **launcher:** Mở rộng tìm Python dự phòng và bỏ track binary AgyQuota.exe ([9fa0645](https://github.com/nguyenduydan/AgyQuotaManager/commit/9fa06454f6b5fcd3a221a3a3c63ce12cc572b3a8))
- **ui:** Sửa menu chuột phải chuyển giao diện, chu kỳ làm mới động và đóng menu ([bafdd1c](https://github.com/nguyenduydan/AgyQuotaManager/commit/bafdd1c8b065c95088a3056be106add510a702aa))
- **security:** Fail-closed SHA-256, rollback updater và siết bảo mật local API ([aca92f2](https://github.com/nguyenduydan/AgyQuotaManager/commit/aca92f299f27bdaf480808fa476d96e9c6226019))
## [1.8.1](https://github.com/nguyenduydan/AgyQuotaManager/compare/v1.8.0...v1.8.1) - 2026-12-17

### Bug Fixes

- **ui:** Nút cài đặt ở chế độ Danh sách mở hộp thoại tài khoản ([625672d](https://github.com/nguyenduydan/AgyQuotaManager/commit/625672d9d4b194700783c79575bfd0420d1cbdfb))
- **ui:** Mở menu thả xuống sẽ tự đóng các menu khác ([1c8a1e0](https://github.com/nguyenduydan/AgyQuotaManager/commit/1c8a1e0fd616b1d9e9f325474030f78d05276f57))
- **ui:** Badge Sắp hồi đếm theo tài khoản thay vì nhóm quota ([f67d4bb](https://github.com/nguyenduydan/AgyQuotaManager/commit/f67d4bb58f691b1714feb99947602ee1dd6fccb1))
- **ui:** Tính đúng thời điểm hồi quota và luôn hiện thời gian reset trong Danh sách ([e8476d1](https://github.com/nguyenduydan/AgyQuotaManager/commit/e8476d1a70c7ba8c1c8130e352f34d36895a3a58))
- **release:** Nhận diện footer BREAKING CHANGE khi bump auto ([5b28395](https://github.com/nguyenduydan/AgyQuotaManager/commit/5b2839525d1ff55ee3513da70fd3ff3ce4279c15))
- **install:** Timeout 180s khi cài agy thực sự kill tiến trình treo ([8efb465](https://github.com/nguyenduydan/AgyQuotaManager/commit/8efb46506fa14afb3e87919b7ce744986e8311b4))
- **login:** Giữ profile cũ cho tới khi thay profile mới thành công ([f4098ba](https://github.com/nguyenduydan/AgyQuotaManager/commit/f4098ba5e94e994b196bfb0c021a3c6df38c209a))
- **quota:** Tránh lỗi duyệt dict khi đang refresh quota song song ([5e971ea](https://github.com/nguyenduydan/AgyQuotaManager/commit/5e971eaa3346e5d9c69d0df8850015019cda28ed))
- **updater:** Sửa deadlock khi gọi start/check lúc đang tải bản cập nhật ([ca0faf9](https://github.com/nguyenduydan/AgyQuotaManager/commit/ca0faf92e2593db54ac61f42bf161911b0c41c5c))
## [1.8.0](https://github.com/nguyenduydan/AgyQuotaManager/compare/v1.7.0...v1.8.0) - 2026-12-17

### Features

- **ui:** Thêm popover Sắp hồi quota và cột Hồi quota trong Danh sách ([c45d39c](https://github.com/nguyenduydan/AgyQuotaManager/commit/c45d39c5657ea4473c0834f7876ff073868aed03))
## [1.7.0](https://github.com/nguyenduydan/AgyQuotaManager/compare/v1.6.1...v1.7.0) - 2026-12-17

### Features

- **tray:** Custom menu chuột phải dark mode kèm trạng thái tài khoản đang dùng ([81d3ce0](https://github.com/nguyenduydan/AgyQuotaManager/commit/81d3ce0dfe3f3bce17c99109119cc48fc4870455))
- **installer:** Thêm tùy chọn xóa sạch dữ liệu và log khi gỡ cài đặt ([8dfceae](https://github.com/nguyenduydan/AgyQuotaManager/commit/8dfceaeadcf84973defb033b685e7af484daf722))
- **ui:** Hiển thị badge Đang sử dụng và sắp xếp tài khoản đang dùng lên đầu ([becd8ad](https://github.com/nguyenduydan/AgyQuotaManager/commit/becd8ad90f28b50be3113c154222f8f2dbf396e2))

### Bug Fixes

- **tray:** Bổ sung import Any trong agyquota.py ([ffa3ab7](https://github.com/nguyenduydan/AgyQuotaManager/commit/ffa3ab7b01ca7461cd725acbde1ae3228b2194a1))
- **ui:** Căn badge Đang sử dụng cùng hàng với tên tài khoản ([d3c7a2e](https://github.com/nguyenduydan/AgyQuotaManager/commit/d3c7a2e27b53d779e1c0cb4706b3704b6206261f))

### Performance

- **core:** Tối ưu chạy nền, giảm polling cửa sổ và nén dữ liệu data ([91cfbcc](https://github.com/nguyenduydan/AgyQuotaManager/commit/91cfbccce104f4fbe213472597cb146ab4b5c842))
## [1.6.0](https://github.com/nguyenduydan/AgyQuotaManager/compare/v1.5.0...v1.6.0) - 2026-12-16

### Features

- **desktop:** Tự tạo shortcut Start Menu, thêm bộ cài Inno Setup và làm mới README ([6381eed](https://github.com/nguyenduydan/AgyQuotaManager/commit/6381eed6e445efb38501d24447f02f39841524f2))

### Bug Fixes

- **ui:** Tách thanh header và phân bổ đều nội dung trạng thái ([1b7c9e5](https://github.com/nguyenduydan/AgyQuotaManager/commit/1b7c9e5fa817861cd58192ac36718b100ff45428))
- **security:** Xác thực SHA-256, redirect và chống symlink/zip-bomb khi cập nhật ([a899c74](https://github.com/nguyenduydan/AgyQuotaManager/commit/a899c7404b09a08fce2277595fc8e0d398554a58))
- Sửa lỗi UI, gán nhầm log, tiến trình nền và cập nhật tức thì qua SSE ([14a372c](https://github.com/nguyenduydan/AgyQuotaManager/commit/14a372cf1b56e2b0e3863acf20ed827ea9d38e87))
## [1.5.0](https://github.com/nguyenduydan/AgyQuotaManager/compare/v1.4.1...v1.5.0) - 2026-12-15

### Features

- **ui:** Chuyển bể nước ngang, slider 1-2-4-6 cột và tab danh sách phân trang ([3c26f6d](https://github.com/nguyenduydan/AgyQuotaManager/commit/3c26f6d98d7ee2fec501718a0aca60a714c3f167))
## [1.4.1](https://github.com/nguyenduydan/AgyQuotaManager/compare/v1.4.0...v1.4.1) - 2026-12-15

### Bug Fixes

- **cli:** Ẩn triệt để cmd con, ghi log theo phiên và theo dõi console ([fa64c40](https://github.com/nguyenduydan/AgyQuotaManager/commit/fa64c40ddb614ed5023e2a64ec647282c9a131fe))
- **metrics:** Đồng bộ đo RAM Private Working Set và CPU theo Task Manager ([6479352](https://github.com/nguyenduydan/AgyQuotaManager/commit/6479352326eb3172891373c173b0a844673dd53e))
## [1.4.0](https://github.com/nguyenduydan/AgyQuotaManager/compare/v1.3.0...v1.4.0) - 2026-12-15

### Features

- Tái cấu trúc OOP app/core, chạy ngầm agy CLI, quét batch và hoàn thiện UI Tập trung ([73e45d3](https://github.com/nguyenduydan/AgyQuotaManager/commit/73e45d3f53af1e0e8ce2dfe2974362db3c7c39fd))
## [1.3.0](https://github.com/nguyenduydan/AgyQuotaManager/compare/v1.2.0...v1.3.0) - 2026-12-15

### Features

- **ui:** Nâng cấp bể ước lượng 5h, lọc/sắp xếp, UI đăng nhập và sửa lỗi tray/WebView2 ([f5f8129](https://github.com/nguyenduydan/AgyQuotaManager/commit/f5f8129345c207c161faf80db59c907c9de24cf4))
## [1.2.0](https://github.com/nguyenduydan/AgyQuotaManager/compare/v1.1.1...v1.2.0) - 2026-12-15

### Features

- **quota:** Thêm bể ước lượng 5h từ log local và cài tự động agy CLI ([45094ca](https://github.com/nguyenduydan/AgyQuotaManager/commit/45094ca98f673556cc9b4e596810698dc8555a19))
## [1.1.1](https://github.com/nguyenduydan/AgyQuotaManager/compare/v1.1.0...v1.1.1) - 2026-12-15

### Bug Fixes

- **launcher:** Tự động gỡ Mark of the Web khi tải WebView2 DLL ([1123774](https://github.com/nguyenduydan/AgyQuotaManager/commit/11237749fb32d677a2db0a7067380425bfa540ca))
## [1.1.0](https://github.com/nguyenduydan/AgyQuotaManager/compare/v1.0.1...v1.1.0) - 2026-12-15

### Features

- **log:** Thêm ghi log lỗi local vào log/error.txt và báo lỗi khởi chạy ([abb25f6](https://github.com/nguyenduydan/AgyQuotaManager/commit/abb25f6e3fd0f4b90fdadc66ded9914957623b47))
## [1.0.0](https://github.com/nguyenduydan/AgyQuotaManager/releases/tag/v1.0.0) - 2026-12-15
