# Quy tắc Commit & Phát hành (Conventional Commits + Manual Release)

Dự án dùng **Conventional Commits** để chuẩn hoá lịch sử commit và tự động suy luận mức tăng version (**SemVer**) khi bạn bấm phát hành thủ công trên GitHub Actions.

## 1. Quy tắc viết Commit (bắt buộc)
Mọi commit đẩy lên `main` **phải** tuân theo định dạng:

```text
<type>(<scope>): <mô tả ngắn gọn>
```
*(hoặc `<type>: <mô tả>` khi không cần `<scope>`; thêm `!` sau type nếu có breaking change)*

| Prefix | Tác động Version (`auto`) | Khi nào dùng |
| :--- | :---: | :--- |
| `fix:` | **`PATCH`** (`x.y.Z`) | Sửa lỗi, vá giao diện, sửa lỗi build/runtime |
| `feat:` | **`MINOR`** (`x.Y.0`) | Thêm tính năng mới, chế độ giao diện mới, tuỳ chọn mới |
| `feat!:` / `BREAKING CHANGE:` | **`MAJOR`** (`X.0.0`) | Thay đổi không tương thích ngược (`data/`, `settings.json`, API) |
| `perf:` / `refactor:` / `ci:` / `docs:` / `test:` / `chore:` | `PATCH` (khi gộp phát hành) | Tối ưu, tái cấu trúc, CI/CD, tài liệu, test |

**Ví dụ đúng chuẩn:**
- `feat(ui): thêm chế độ hiển thị Tập trung với bể nước lớn`
- `fix(tray): sửa lỗi không hiện thông báo khi quota về 0%`
- `ci: đồng bộ release notes từ CHANGELOG.md`
- `feat!: đổi cấu trúc lưu trữ data/settings.json`

## 2. Quy trình phát hành thủ công
1. Commit/push bình thường lên `main` theo đúng định dạng trên (**không** sửa tay số version khi làm việc thường ngày).
2. Khi muốn phát hành bản mới, vào GitHub → **Actions → Release → Run workflow**, chọn mức tăng version:
   - `auto` *(mặc định)*: tự đọc các commit từ tag trước (`feat:` → `MINOR`, `fix:`/`ci:`/... → `PATCH`, `feat!:` → `MAJOR`), cập nhật `APP_VERSION` trong `app/agyquota.py` và `CHANGELOG.md`, commit + gắn tag `vx.y.z`, biên dịch `AgyQuota.exe`, chạy toàn bộ test và đăng GitHub Release.
   - `patch` / `minor` / `major`: ép tăng đúng bậc đó.
   - `none`: giữ nguyên `APP_VERSION` hiện tại để build/cập nhật lại Release hiện có.
3. Hoặc chạy trực tiếp từ máy local: `python scripts/bump_version.py auto --push`.
