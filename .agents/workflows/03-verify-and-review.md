# S5–S6: Verify, Self-Review & Bàn giao

## S5 — Block Verify & Code Review bắt buộc (KHÔNG skip khi có sửa code)
Có thể gọi skill `.agents/skills/agyquota-verify/SKILL.md` hoặc chạy tuần tự 4 bước sau:
1. **UTF-8 & Rule Scan tự động:**
   - Chạy `node .agents/scripts/check-utf8.mjs` (nếu dính BOM ngoài ý muốn, chạy `--fix` rồi kiểm lại).
   - Chạy `node .agents/scripts/check-rules-diff.mjs` để quét tự động vi phạm rule trên `git diff`. Nếu có `ERROR`, bắt buộc sửa dứt điểm rồi chạy lại.
2. **Code Review 2 lớp & Tinh gọn code (Bắt buộc đọc `git diff` thật):**
   - Chạy `git diff` (xem nội dung từng dòng thay đổi, **KHÔNG** chỉ chạy `--stat` hoặc `--name-only`).
   - **Lớp 1 — Review Logic, Nghiệp vụ, Rule & Tinh gọn (mọi task):**
     - *Logic & Edge Cases:* Đối chiếu đúng yêu cầu/Spec S2 & Plan S3; kiểm tra `None`/rỗng/dữ liệu biên, luồng threading/tray/WebView2, SQLite parameterized query, và nguy cơ regression.
     - *Tinh gọn & Quy chuẩn:* Rà và áp dụng skill/plugin review tinh gọn code có sẵn để xóa code chết, biến/import thừa, wrapper thừa; đối chiếu `.agents/rules/*.md` và **Zero Trust Local API**.
   - **Lớp 2 — Independent Code Review (task vừa/lớn: sửa `>= 2` file code, hoặc đụng API/DB/CLI/bảo mật):**
     - Gọi 1 subagent `research` (read-only) chỉ truyền Spec S2 / Plan S3 + `git diff` (không truyền lịch sử chat) để review độc lập và trả về findings nén theo mức `Critical / Important / Minor`.
   - **Fix-then-Reverify:** Bắt buộc sửa dứt điểm mọi lỗi `Critical` và `Important` trước khi sang S6. Nếu có sửa code sau review, bắt buộc chạy lại mục 1, mục 3 và mục 4.
3. **SAST Lite & Security Checklist:** Nếu thay đổi chạm HTTP server, user input, storage/SQLite, CSV export, `agy_cli.py`, `updater.py` hoặc secrets, đối chiếu checklist trong `.agents/rules/security-hardening.md` và rà/gọi MCP/Plugin quét bảo mật (SAST diff/file) có sẵn trong session.
4. **Compile, Unit Test & Verification Gate:**
   - Chạy `python -m py_compile` trên các file `.py` đã sửa/thêm và `python -m unittest discover -s tests -v`.
   - Đối chiếu `git diff --stat` với Plan ở S3; chỉ được kết luận pass/hoàn tất ở S6 khi đã có bằng chứng output chạy lệnh thật.

## S6 — Mẫu Output Bàn Giao (Ngắn gọn, đọc 5s hiểu ngay)
Chỉ kết luận khi S5 đã pass 100%. Xuất đúng 3 phần gọn gàng:

```markdown
### Đã làm / Cập nhật
- `<file hoặc nhóm>` — `<đã thêm/sửa gì cụ thể, 1 dòng dễ hiểu>`
```

```markdown
### WORKFLOW STATUS · THỰC THI
- [x] **S1 · Phân tích & Truy vết**
- [x] **S2 · Đọc file & Lập Spec**
- [x] **S3 · Lập Plan**
- [x] **S4 · Thực thi**
- [x] **S5 · Verify & Review**
- [x] **S6 · Bàn giao**
```

*(Nếu là **Luồng Tra cứu**, dùng block rút gọn:)*
```markdown
### WORKFLOW STATUS · TRA CỨU
- [x] **S1 · Tra cứu & Đối chiếu**
- [-] **S2–S5 · Spec / Plan / Code / Verify**
- [x] **S6 · Bàn giao**
```

<1 câu chốt vui tự nhiên, không lặp cứng — miễn luôn xưng hô với user là "Đại ca">
