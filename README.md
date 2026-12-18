# ⚡ Agy Quota

> **Trình theo dõi quota Google Antigravity & thống kê token local siêu nhẹ cho Windows**

[![Platform](https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011-0078D4?style=flat-square&logo=windows)](https://github.com/nguyenduydan/AgyQuotaManager)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![Dependencies](https://img.shields.io/badge/Dependencies-100%25%20Stdlib-10B981?style=flat-square)](https://docs.python.org/3/library/)
[![Release](https://img.shields.io/github/v/release/nguyenduydan/AgyQuotaManager?style=flat-square&color=8B5CF6&label=Release)](https://github.com/nguyenduydan/AgyQuotaManager/releases/latest)

[Cài đặt nhanh](#-cài-đặt--khởi-chạy-nhanh) · [Tính năng](#-tính-năng-nổi-bật) · [Tham số dòng lệnh](#-tham-số-dòng-lệnh) · [Cấu trúc dự án](#-cấu-trúc-dự-án) · [Đóng gói & Phát hành](#-đóng-gói--phát-hành)

---

**Agy Quota** giúp bạn giám sát hạn mức (`quota`) thực tế của nhiều tài khoản Google Antigravity cùng lúc, phân tích chi tiết mức tiêu thụ token từ log nội bộ (`~/.gemini/*`), và hoạt động gọn gàng như một ứng dụng desktop Windows chính chủ (WebView2 + System Tray) — **không cần cài thêm bất kỳ thư viện Python bên thứ ba nào**.

---

## ✨ Tính năng nổi bật

### 1. Theo dõi Quota đa tài khoản cô lập
- Lấy số liệu trực tiếp từ CLI chính thức `agy usage --json` (chạy ngầm hoàn toàn, không bật cửa sổ console).
- Mỗi tài khoản sử dụng một **profile độc lập** trong `data/profiles/`, không xung đột với phiên IDE đang mở.
- Hỗ trợ đăng nhập thêm tài khoản và tự động cài đặt `agy` CLI ngay trong giao diện ứng dụng.
- Bổ sung **bể ước lượng chu kỳ 5h** tính từ log local khi cần theo dõi nhanh.

### 2. Ba chế độ giao diện & Bể nước trực quan
- **Chế độ Thẻ (Grid 1–2–4–6 cột):** Bể nước ngang chuyển động, thanh trượt điều chỉnh **1 – 2 – 4 – 6 cột** (1 cột hiển thị thẻ Tập trung với tổng token `Input` / `Output` / `Cache`, tỉ lệ `Cache hit`).
- **Chế độ Bể nước (Tank View):** Bể nước đứng `%` lớn rõ ràng cho từng nhóm model (`Gemini`, `Claude & GPT`), kèm mốc hồi quota.
- **Chế độ Danh sách (List View):** Bảng tổng hợp phân trang (10 / 20 / 50 dòng), cột nhóm quota và cột **Hồi quota** kèm popover **Sắp hồi** trong 24h.
- Hỗ trợ lọc, sắp xếp và tự động ghi nhớ tuỳ chọn cá nhân vào `data/settings.json`.

### 3. Thống kê Token chuyên sâu từ Log Local
- Quét và tổng hợp dữ liệu sử dụng từ `~/.gemini/*` vào SQLite cache nội bộ.
- Theo dõi số lượt gọi, token `Input` / `Output` / `Cache`, và tỉ lệ `Cache hit`.
- Biểu đồ trực quan theo **giờ / ngày / tuần**, lọc theo khoảng thời gian, bảng chi tiết theo log & model, hỗ trợ **xuất file CSV**.

### 4. Trải nghiệm Desktop Windows & System Tray
- **Cửa sổ Native:** Khởi chạy qua `AgyQuota.exe` (tích hợp **WebView2**, tự động fallback sang Microsoft Edge / Google Chrome App Mode), dark titlebar và icon riêng trên Taskbar.
- **System Tray thông minh:**
  - *Click trái:* Mở hoặc đưa cửa sổ lên trên cùng.
  - *Click phải:* Mở nhanh, làm mới dữ liệu ngay, kiểm tra cập nhật hoặc thoát app.
  - *Tooltip & Thông báo:* Hiển thị `%` quota các tài khoản; gửi thông báo Windows khi quota chạm ngưỡng thấp, hết hoặc hồi lại.
- **Tuỳ biến linh hoạt (`⚙ Cài đặt`):** Đóng cửa sổ ẩn xuống Tray hoặc thoát hẳn, khởi động cùng Windows, quản lý tài khoản đã ẩn, xoá cache dữ liệu.
- **Tự động cập nhật:** Kiểm tra và nâng cấp phiên bản mới trực tiếp từ GitHub Releases ngay trong ứng dụng.

### 5. Tối ưu hiệu năng & Tài nguyên
- Quét quota song song theo batch, nạp snapshot cache để hiển thị tức thì khi mở app.
- Tự động thu hồi RAM Working Set định kỳ và hiển thị chỉ số **RAM (Private Working Set) / CPU** chuẩn Task Manager ngay trên thanh tiêu đề.

---

## 🚀 Cài đặt & Khởi chạy nhanh

### Yêu cầu hệ thống
| Thành phần | Yêu cầu |
| :--- | :--- |
| **Hệ điều hành** | Windows 10 / 11 |
| **Python** | Python **3.10+** (có sẵn `python` / `pythonw`, không cần `pip install`) |
| **Trình duyệt / Runtime** | WebView2 Runtime (khuyến nghị) hoặc Microsoft Edge / Google Chrome |
| **CLI** | `agy` CLI *(có thể tự cài đặt tự động ngay trong app)* |

### Các bước sử dụng
- **Cách 1 — Bộ cài đặt Windows (Khuyên dùng cho người dùng mới):**
  1. Tải `AgyQuota-Setup.exe` tại [**GitHub Releases**](https://github.com/nguyenduydan/AgyQuotaManager/releases/latest) và chạy để cài đặt (không cần quyền Admin).
  2. Bấm phím `Win`, gõ **`Agy Quota`** để mở app bất kỳ lúc nào.
- **Cách 2 — Bản Portable (`.zip`):**
  1. Tải `AgyQuota-v<version>-win.zip`, giải nén vào một thư mục bất kỳ và nhấp đúp **`AgyQuota.exe`** *(hoặc chạy `python app/agyquota.py`)*.
  2. App tự động tạo shortcut **`Agy Quota`** trong Start Menu để bạn tìm nhanh qua Windows Search.

---

## ⌨️ Tham số dòng lệnh

```bash
AgyQuota.exe [tuỳ-chọn]
# hoặc
python app/agyquota.py [tuỳ-chọn]
```

| Tham số | Mô tả |
| :--- | :--- |
| `--no-window` | Chạy ngầm dưới System Tray, không mở cửa sổ giao diện ngay khi khởi động. |
| `--no-tray` | Không tạo biểu tượng System Tray (tiến trình tự thoát sau 45s khi đóng cửa sổ). |

---

## 🗂️ Cấu trúc dự án

```text
AgyQuotaManager/
├── .github/workflows/       # CI/CD song song (lint, test, build, security) & release
├── app/
│   ├── agyquota.py          # Điểm khởi chạy & composition root (AgyQuotaApp)
│   ├── core/                # Các module nghiệp vụ tách biệt (OOP)
│   │   ├── agy_cli.py       # Tích hợp agy CLI, ẩn console, đăng nhập & cài đặt CLI
│   │   ├── config.py        # Cấu hình ứng dụng, SettingsStore & ErrorLogger
│   │   ├── desktop.py       # WindowManager, TrayManager & SystemMetrics
│   │   ├── quota.py         # QuotaService (quét batch, cache, cảnh báo ngưỡng)
│   │   ├── server.py        # HTTP server nội bộ (127.0.0.1) phục vụ UI & API
│   │   ├── storage.py       # LogScanner & UsageDatabase (SQLite)
│   │   └── updater.py       # UpdateService (kiểm tra & tự động cập nhật)
│   ├── web/                 # Giao diện người dùng (HTML/CSS/JS thuần)
│   └── webview2/            # Thư viện nhúng Microsoft Edge WebView2
├── scripts/
│   ├── launcher.cs          # Mã nguồn launcher C# (biên dịch ra AgyQuota.exe khi build)
│   ├── installer.iss        # Script Inno Setup tạo AgyQuota-Setup.exe
│   ├── build_release.py     # Đóng gói AgyQuota.exe, zip & installer vào dist/
│   ├── bump_version.py      # Tự động tăng SemVer theo Conventional Commits
│   └── dev.py               # Dev daemon (tự reload backend & tự build không khóa .exe)
├── tests/                   # Bộ kiểm thử đơn vị (unittest)
├── cliff.toml               # Cấu hình git-cliff tự động sinh CHANGELOG.md
├── CHANGELOG.md             # Lịch sử thay đổi theo từng phiên bản (tự sinh khi release)
└── AGENTS.md                # Quy tắc Conventional Commits & quy trình phát hành
```

---

## 🛠️ Kiểm thử, Đóng gói & Phát hành

### Chạy Dev Daemon (môi trường phát triển)
```bash
python scripts/dev.py
```
Khởi chạy ở chế độ `AGYQUOTA_DEV=1` (mở UI qua Edge/Chrome App Mode nên không khóa `AgyQuota.exe`), tự động khởi động lại backend khi sửa file `.py` và tự biên dịch lại `AgyQuota.exe` khi sửa `scripts/launcher.cs`.

### Chạy kiểm thử
```bash
python -m unittest discover -s tests
```

### Đóng gói bản Release cục bộ
```bash
python scripts/build_release.py
```
Lệnh trên sẽ biên dịch `AgyQuota.exe` từ `scripts/launcher.cs` và xuất gói zip sạch (không kèm `data/`) tại `dist/AgyQuota-v<version>-win.zip`. *(Nếu chạy từ mã nguồn clone lần đầu, chạy lệnh này để tạo `AgyQuota.exe` hoặc mở trực tiếp `python app/agyquota.py`.)*

### Kích hoạt Git Hooks giám sát commit
```bash
git config core.hooksPath .githooks
```
Tự động kiểm tra UTF-8 không BOM, cú pháp Python/ES Module, rules diff (`pre-commit`) và chuẩn Conventional Commits (`commit-msg`) trước mỗi lần commit.

### Quy trình phát hành phiên bản mới
- Dự án tuân thủ **Conventional Commits** (chi tiết xem tại [AGENTS.md](AGENTS.md) và lịch sử tại [CHANGELOG.md](CHANGELOG.md)).
- Chạy phát hành tự động qua GitHub **Actions → Release → Run workflow**: tự động tăng SemVer, sinh `CHANGELOG.md` bằng **`git-cliff`** (`cliff.toml`), kiểm tra cú pháp Python/JS + UTF-8 BOM, build `.exe`/`.zip`/`Setup.exe`, chạy toàn bộ `unittest`, tạo **SLSA Build Provenance Attestation** và phát hành **Immutable Release**. Hoặc chạy tăng version từ local:
  ```bash
  python scripts/bump_version.py auto --push
  ```

---

## 🔒 Bảo mật & Quyền riêng tư

- **100% Local-First:** Toàn bộ dữ liệu cá nhân (SQLite cache, cài đặt `settings.json`, token phiên CLI theo từng profile trong `data/profiles/`, log hoạt động trong `log/`) đều được lưu trữ cục bộ trên máy bạn.
- **Giao tiếp nội bộ:** Máy chủ HTTP của giao diện chỉ lắng nghe trên địa chỉ loopback `127.0.0.1`, xác thực mọi yêu cầu `POST` bằng token phiên `X-Agy-Token` và không gửi dữ liệu sử dụng ra máy chủ trung gian nào.
- **Toàn vẹn gói tải về & Tự rollback:** Mọi bản phát hành đều đi kèm `SHA256SUMS.txt` và SLSA Provenance. Trình tự cập nhật chỉ tải qua HTTPS từ `github.com` / `*.githubusercontent.com` (kiểm tra cả URL sau chuyển hướng), bắt buộc đối chiếu mã **SHA-256** (fail-closed), giới hạn kích thước, chống Zip-Slip / Zip-Bomb / symlink và tự động rollback nếu ghi file thất bại.
- **Kiểm tra bảo mật tự động:** Mọi Pull Request đều được quét song song qua CI (`lint`, `test`, `build`) và **Strix Security Scan** (`.github/workflows/security.yml`, xuất SARIF).
