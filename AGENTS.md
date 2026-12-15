# Quy tắc tăng Version & Phát hành (SemVer)

Mọi lần tăng version của **Agy Quota** phải tuân theo **Semantic Versioning (`MAJOR.MINOR.PATCH`)** và cập nhật đồng bộ toàn bộ dự án.

## 1. Quy tắc tăng số version (`MAJOR.MINOR.PATCH`)
- **`PATCH` (`x.y.Z`)**: Sửa lỗi (bug fix), chỉnh sửa nhỏ ở UI/CI/tài liệu, không thêm tính năng mới.
- **`MINOR` (`x.Y.0`)**: Thêm tính năng mới, chế độ giao diện mới, hoặc tuỳ chọn mới nhưng vẫn tương thích ngược.
- **`MAJOR` (`X.0.0`)**: Thay đổi kiến trúc lớn hoặc thay đổi định dạng `data/` / `settings.json` / API không tương thích ngược.

## 2. Danh sách cập nhật bắt buộc khi tăng version
`APP_VERSION` trong `app/agyquota.py` là **nguồn sự thật duy nhất** (single source of truth).

**Cách nhanh (tự động):** chạy `python scripts/bump_version.py patch|minor|major [--note "..."] [--tag] [--push]` (hoặc chọn `bump` khi chạy **Actions → Release → Run workflow** trên GitHub). Script tự tăng `APP_VERSION`, thêm mục mới vào `CHANGELOG.md` từ lịch sử commit, và tuỳ chọn commit + gắn tag + push.

Khi tăng version (dù tự động hay thủ công), đảm bảo đủ các bước sau:

1. **Cập nhật `APP_VERSION` trong `app/agyquota.py`** (dòng `APP_VERSION = "x.y.z"`):
   - Giá trị này tự động đồng bộ ra: API `/api/accounts`, nhãn `#topVer` trên header UI, `#appVer` trong modal Cài đặt, metadata của `AgyQuota.exe`, tên file `dist/AgyQuota-vx.y.z-win.zip` và bước kiểm tra tag của GitHub Actions.
   - Không hardcode chuỗi version ở nơi khác trong code UI hay script.
2. **Cập nhật `CHANGELOG.md`**:
   - Thêm mục mới ngay dưới phần đầu: `## [x.y.z] - YYYY-MM-DD` với mô tả rõ ràng các thay đổi.
   - GitHub Actions (`release.yml`) sẽ tự trích xuất mục này làm nội dung trang GitHub Release.
3. **Build lại & chạy kiểm tra**:
   - Đóng `AgyQuota.exe` (nếu đang chạy) rồi chạy `python scripts/build_release.py` để nhúng version mới vào `AgyQuota.exe` và tạo gói zip mới.
   - Chạy `python -m unittest discover -s tests -v` — bài test `test_version_consistency` sẽ kiểm tra `APP_VERSION` hợp lệ SemVer, khớp với `CHANGELOG.md` và không bị hardcode lệch ở UI.
4. **Commit, gắn tag & push**:
   - Commit các thay đổi, gắn tag `git tag -a vx.y.z -m "Release vx.y.z"`, rồi `git push origin main` và `git push origin vx.y.z` để CI/CD tự phát hành.
