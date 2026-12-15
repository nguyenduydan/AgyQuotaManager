# Quy tắc Commit & Phát hành Tự động (Conventional Commits + release-please)

Dự án dùng **Conventional Commits** kết hợp **`release-please`** để tự động tính số version (**SemVer**), cập nhật `CHANGELOG.md`, đồng bộ `APP_VERSION` và phát hành lên GitHub Releases.

## 1. Quy tắc viết Commit (bắt buộc)
Mọi commit đẩy lên `main` (hoặc merge PR) **phải** tuân theo định dạng:

```text
<type>(<scope>): <mô tả ngắn gọn>
```
*(hoặc `<type>: <mô tả>` khi không cần `<scope>`; thêm `!` sau type nếu có breaking change)*

| Prefix | Tác động Version | Khi nào dùng |
| :--- | :---: | :--- |
| `fix:` | **`PATCH`** (`x.y.Z`) | Sửa lỗi, vá giao diện, sửa lỗi build/runtime |
| `feat:` | **`MINOR`** (`x.Y.0`) | Thêm tính năng mới, chế độ giao diện mới, tuỳ chọn mới |
| `feat!:` / `BREAKING CHANGE:` | **`MAJOR`** (`X.0.0`) | Thay đổi không tương thích ngược (`data/`, `settings.json`, API) |
| `perf:` | `PATCH` | Tối ưu hiệu năng, RAM, tốc độ quét |
| `refactor:` | `—` | Tái cấu trúc code, không đổi hành vi |
| `ci:` | `—` | Chỉnh sửa `.github/workflows/*`, build script |
| `docs:` | `—` | Cập nhật `README.md`, `CHANGELOG.md`, `AGENTS.md` |
| `test:` / `chore:` | `—` | Thêm test, dọn dẹp repo |

**Ví dụ đúng chuẩn:**
- `feat(ui): thêm chế độ hiển thị Tập trung với bể nước lớn`
- `fix(tray): sửa lỗi không hiện thông báo khi quota về 0%`
- `ci: đồng bộ release notes từ CHANGELOG.md`
- `feat!: đổi cấu trúc lưu trữ data/settings.json`

## 2. Cơ chế tăng Version & Phát hành tự động
1. **Không sửa tay số version** trong `app/agyquota.py`, `.release-please-manifest.json` hay `CHANGELOG.md` khi làm tính năng/sửa lỗi thông thường.
2. Khi commit lên `main`, workflow `Release` (`release-please`) tự gom các commit từ lần release trước, tạo/cập nhật sẵn **Release PR** với version mới, `CHANGELOG.md` mới và cập nhật `APP_VERSION` (đánh dấu `# x-release-please-version` trong `app/agyquota.py`).
3. Khi bấm **Merge Release PR**, GitHub Actions tự:
   - Gắn tag `vx.y.z`
   - Biên dịch `AgyQuota.exe` (tự nhúng version vào EXE metadata) và đóng gói `dist/AgyQuota-vx.y.z-win.zip`
   - Chạy toàn bộ `unittest` (gồm `test_version_consistency`)
   - Đăng bản phát hành lên GitHub Releases kèm link tải trực tiếp.
