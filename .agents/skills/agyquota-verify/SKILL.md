---
name: agyquota-verify
description: Chạy trọn gói block Verify & Code Review 2 lớp S5 cho dự án AgyQuotaManager (UTF-8 không BOM, rules diff, py_compile & unittest, Logic/Edge-case & Independent Review, SAST, và bảng trạng thái ZERO FAKE CHECK). Dùng ở bước S5 trước khi chốt câu bàn giao.
---

# AgyQuota Verify (S5–S6 Entrypoint)

Thực hiện đầy đủ 4 bước trong [03-verify-and-review.md](../../workflows/03-verify-and-review.md) (Single Source of Truth), tóm tắt thực thi nhanh:

1. **Auto Check (1 lượt):** Chạy `node .agents/scripts/check-utf8.mjs` (nếu dính BOM ngoài ý muốn chạy `--fix` rồi kiểm lại) và `node .agents/scripts/check-rules-diff.mjs`.
2. **Đọc `git diff` thật & Review 2 lớp:**
   - Rà `git diff` (không chỉ `--stat`) về Logic/Edge-case, `.agents/rules/*.md`, Zero Trust Local API, và dọn code thừa.
   - Task vừa/lớn (`>=2` file code hoặc đụng API/DB/CLI/bảo mật): chạy Independent Review qua subagent `research` (read-only, chỉ truyền Spec S2 / Plan S3 + `git diff`).
   - Sửa hết `Critical` / `Important` rồi chạy lại bước 1.
3. **SAST & Compile/Test Check:** Nếu chạm HTTP API, user input, SQLite, file I/O, CLI/updater hoặc secrets, rà và gọi MCP/Plugin SAST có sẵn trên diff/file; chạy `python -m py_compile` cho các file `.py` đã sửa và `python -m unittest discover -s tests -v`.
4. **Bàn giao S6:** Chỉ chốt pass khi có output chạy thật; xuất đúng mẫu `Đã làm / Cập nhật` → `WORKFLOW STATUS · THỰC THI` → câu chốt xưng hô **"Đại ca"**.
