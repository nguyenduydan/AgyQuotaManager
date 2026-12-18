# AgyQuotaManager Agent Framework (Thin Core)

> **Override:** Ghi đè mục `Task Sizing` của global `~/.gemini/GEMINI.md` cho toàn bộ thao tác trong repo `AgyQuotaManager`.

## 1. Phân luồng bắt buộc
- **Luồng Tra cứu — Hỏi đáp / Tra cứu thuần túy (không sửa file):**
  Chỉ chạy `S1` (nếu cần tra code) → trả lời → `S6`. Các bước `S2..S5` đánh dấu `[-]`.
- **Luồng Plan / Thảo luận — Lên kế hoạch, đánh giá, trao đổi phương án (chưa sửa code):**
  Chỉ chạy `S1–S3` (hoặc trả lời trực tiếp nếu không cần sửa code), **không** sửa file và **không** ép sang `S4–S5`.
- **Luồng Fast-track — Sửa nhỏ, rõ ràng (`<= 1` file, `< 20` dòng, không đổi API/DB/kiến trúc):**
  Chạy `S1` (check tái sử dụng) → gộp gọn `S2–S3` (2–3 dòng nêu file + thay đổi dự kiến) → **STOP chờ user duyệt** → sau khi được duyệt mới vào `S4` (sửa) → `S5` (`agyquota-verify`: UTF-8 + rules diff + `py_compile`/`unittest`) → `S6` (bàn giao). Không cần mở đọc lại các file workflow.
- **Luồng Thực thi — Mọi yêu cầu sửa code / bugfix / feature vừa và lớn:**
  **BẮT BUỘC** chạy tuần tự `S1 → S6`, không nhảy cóc:
  - `S1` **Phân tích, Phản biện & Truy vết tái sử dụng (HARD GATE):** Tìm module/service/helper có sẵn trong `app/core/`, `app/web/`, `scripts/` (**cấm viết lại cái đã có**); bắt buộc **tư duy phản biện** (phân tích lợi/hại, quét đủ tình huống/edge cases — cấm phán bừa), chủ động rà và dùng skill/plugin brainstorm hoặc gỡ lỗi có sẵn trong session khi thiết kế mới, gặp bug khó hoặc có nhiều phương án đánh đổi. *(Đọc `.agents/workflows/01-analyze-and-spec.md`)*
  - `S2` **Đọc file thật, Đọc Rules & Spec:** Gọi MCP/Tool đọc trực tiếp code liên quan (không đoán, không đọc nguyên file >300 dòng) + đọc đúng các file `.agents/rules/*.md` liên quan → chốt Spec ngắn.
  - `S3` **Lập Plan 2 mục & Cổng Duyệt / Re-plan Gate (HARD GATE):** Trình bày `1. Nguyên nhân / Lý do / Bối cảnh` và `2. Đề xuất chỉnh sửa` (rõ file + hàm/class kèm diff ngắn gọn các chỗ chỉnh sửa) rồi **BẮT BUỘC STOP chờ user duyệt** ở **MỌI chế độ** (Plan Mode, Auto Mode, Fast-track) — **CẤM** gọi `exit_plan_mode` hay sửa file trước khi user duyệt. Nếu user đổi hướng/chỉnh giải pháp/bổ sung yêu cầu so với Plan cũ → **BẮT BUỘC** viết lại Plan `S3` và STOP chờ duyệt lại. *(Đọc `.agents/workflows/02-plan-and-execute.md`)*
  - `S4` **Thực thi (chỉ chạy sau khi user duyệt Plan S3):** Bám đúng phạm vi Plan đã duyệt; ở Plan Mode nhúng rules trọng yếu vào Plan rồi gọi `exit_plan_mode`, ở Auto/Fast-track đọc lại `.agents/rules/*.md` liên quan trước khi sửa code.
  - `S5` **Verify & Code Review (HARD GATE):** UTF-8 (không BOM) + `check-rules-diff.mjs` + `py_compile` & `unittest` + Code Review 2 lớp trên `git diff` thật (Lớp 1: Logic/Edge-case/Regression + `.agents/rules/*.md` + dọn code thừa; Lớp 2: Independent Review bằng subagent/skill review độc lập cho task vừa/lớn) + quét bảo mật SAST (khi cần). *(Đọc `.agents/workflows/03-verify-and-review.md` hoặc dùng `agyquota-verify`)*
  - `S6` **Bàn giao:** Xuất **ngắn gọn, dễ hiểu** đúng 3 phần: `Đã làm / Cập nhật` (gạch đầu dòng file + thay đổi) → Block `WORKFLOW STATUS` → câu chốt vui tự sáng tạo (luôn xưng hô **"Đại ca"**, ví dụ: *"Xong xuôi hết rồi đó Đại ca, anh nghía qua phát nha 😎"*).

## 2. Guardrails bất biến (Cấm vi phạm)
- **MCP / Plugin / Skill Discovery-First:** Luôn ưu tiên rà các MCP server, Plugin và Skill đang có sẵn trong session khớp năng lực trước khi dùng tool gốc; chỉ fallback khi môi trường không có hoặc đúng ngoại lệ tốc độ.
- **Batch-First & Tốc độ:** Gom mọi thao tác tìm/đọc/sửa/kiểm tra độc lập vào cùng 1 turn; file nhỏ đã biết path đọc thẳng không search thừa; đẩy việc kiểm tra ảnh sang subagent trả text-only để tránh vỡ prompt cache.
- **Circuit Breaker (Chống vòng lặp):** Thất bại 2 lần liên tiếp cùng 1 hướng/lệnh → cấm thử mù lần 3; bắt buộc dừng kiểm lại giả định gốc và đổi góc tiếp cận.
- **Kiến trúc phân lớp & 100% Stdlib:** `app/web/index.html` (UI) ↔ `app/core/server.py` (HTTP API) ↔ `app/core/{quota,storage,agy_cli,config,desktop,updater}.py` (Services) ↔ `app/agyquota.py` (Composition Root). **100% Python Stdlib** (không thêm dependency pip bên thứ ba cho runtime app).
- **Encoding & Clean Code:** Mọi file code/config phải là **UTF-8 không BOM**; giữ code đơn giản, tường minh, có type hints, **CẤM** `except:` trần nuốt lỗi hoặc trả dữ liệu giả khi lỗi; **CẤM** `eval`/`exec` và wrapper backward-compatibility thừa.
- **Thao tác & File bị cấm:** Không đọc/sửa `data/`, `log/`, `app/webview2/*.dll`, `AgyQuota.exe`, `__pycache__/`; không chạy lệnh xóa đệ quy (`rmdir /s`, `del /s`, `Remove-Item -Recurse`) hay `git checkout --`.
- **Zero Trust Local API & Secrets:** Server chỉ bind `127.0.0.1`; validate mọi input từ HTTP request/query/JSON body; chống path traversal khi thao tác file/profile/CSV; tuyệt đối **KHÔNG** ghi token/cookie/secret vào log hoặc hardcode trong code.

## 3. Luật `ZERO FAKE CHECK` (Xuyên suốt `S1 → S6`)
- Khi vào **Luồng Thực thi**, **BẮT BUỘC** khởi tạo `update_steps` đủ 6 bước `S1 → S6` ngay từ đầu (`S1: in_progress`, `S2..S6: pending`) và cập nhật `done` từng bước theo thời gian thực; đồng thời in block `WORKFLOW STATUS` chuẩn ở mọi mốc dừng/bàn giao.
- `[x]` Chỉ tick sau khi chạy thật (không viết thêm mô tả lặp lại vì đã có phần output ở trên) | `[>]` Đang chạy | `[ ]` Chưa chạy | `[-]` Không áp dụng.

## 4. Load-on-Demand Index (chỉ đọc đúng file khi tới bước)
| Mục đích | File cần đọc |
| :--- | :--- |
| Rules Python, Stdlib, Error handling, Encoding | `.agents/rules/coding-standards.md` |
| Rules phân lớp (`web <-> server <-> core <-> agyquota`) | `.agents/rules/architecture-and-layers.md` |
| Rules đặt tên Python, JS/CSS, API routes, Files | `.agents/rules/naming-conventions.md` |
| Rules WebView2 UI, HTML/CSS/JS trong `app/web/index.html` | `.agents/rules/web-ui-standards.md` |
| Rules bảo mật Local HTTP, Storage, CLI, Updater, Secrets | `.agents/rules/security-hardening.md` |
| Chi tiết S1–S2 / S3–S4 / S5–S6 / Subagent | `.agents/workflows/01..04-*.md` |
| Chọn MCP/Tool & Skill thực chiến | `.agents/weapons/{mcp-and-tools,skills-matrix}.md` |
| Bản đồ cấu trúc `app/`, `scripts/`, `tests/` | `.agents/context/project-map.md` |

---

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

**Scope chuẩn khuyến nghị:** `ui`, `core`, `server`, `quota`, `storage`, `cli`, `desktop`, `tray`, `updater`, `launcher`, `installer`, `security`, `release`, `test`, `docs`.

**Ví dụ đúng chuẩn:**
- `feat(ui): thêm chế độ hiển thị Bể nước`
- `fix(tray): sửa lỗi không hiện thông báo khi quota về 0%`
- `ci(release): đồng bộ release notes từ CHANGELOG.md`
- `feat!: đổi cấu trúc lưu trữ data/settings.json`

## 2. Quy trình phát hành chuẩn quốc tế (Immutable Release)
1. Commit/push bình thường lên `main` theo đúng định dạng trên (**không** sửa tay số version khi làm việc thường ngày).
2. Khi phát hành bản mới qua GitHub **Actions → Release → Run workflow** (`auto` / `patch` / `minor` / `major`):
   - Workflow chạy `scripts/bump_version.py --no-changelog` để tăng `APP_VERSION`, sau đó dùng **`git-cliff`** (`cliff.toml`) tự động sinh toàn bộ `CHANGELOG.md` từ Conventional Commits (không sửa tay `CHANGELOG.md`).
   - Tiếp theo chạy **kiểm tra cú pháp Python/JS + UTF-8 BOM → Build `.exe` / `.zip` / `Setup.exe` → chạy toàn bộ `unittest`**.
   - Chỉ khi **toàn bộ kiểm tra đều PASS**, workflow mới commit `chore(release): vx.y.z`, gắn tag `vx.y.z`, push lên `main`, tạo SLSA Build Provenance Attestation và phát hành **Immutable Release** (không ghi đè tag đã tồn tại).
3. Hoặc chạy trực tiếp từ local (yêu cầu đang ở nhánh `main` và working tree sạch): `python scripts/bump_version.py auto --push`.
