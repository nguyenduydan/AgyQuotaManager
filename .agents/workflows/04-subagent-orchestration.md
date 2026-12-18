# S1 / S4 / S5: Điều phối Nhiều Subagent (Coordinator – Worker)

## 1. Khi nào mới chia Subagent
- Chỉ dùng cho **task rộng**: `S1` khảo sát song song nhiều thành phần (`app/core/` + `app/web/` + `scripts/`), hoặc `S4` sửa nhiều module độc lập không chung file.
- **CẤM** đẻ subagent cho task nhỏ (1–2 file).

## 2. Phân vai cứng (tránh lặp `S3/S5/S6` & phình context)
- **Main Agent (Coordinator):**
  - Độc quyền điều phối `S1→S6`, `update_steps`, cổng hỏi `S1` và Cổng Duyệt bắt buộc giữa `S3→S4` (chỉ chạy worker `S4` sau khi user duyệt Plan).
  - Chạy **Verify tập trung `S5` (`agyquota-verify`)** 1 lần duy nhất sau khi gom kết quả, rồi bàn giao `S6`.
- **Subagent (Worker):**
  - Chỉ làm đúng 1 mảnh việc + phạm vi file được giao (không sửa chồng file nhau).
  - **KHÔNG** chạy lại `S3/S5/S6`, **KHÔNG** tự in Bảng Trạng Thái hay câu chốt `Đại ca`.
  - Ưu tiên dùng MCP tiết kiệm token có sẵn trong session (batch search, code graph, outline).
  - Chỉ trả về **báo cáo nén <= 15 dòng**: `file:line`, hàm tái sử dụng, thay đổi đã làm — **cấm dump nguyên văn file/log dài**.
- **Xử lý ảnh / UI capture (Giữ Prompt Cache):** Không đọc ảnh trực tiếp trong session coding chính; đẩy sang subagent đọc và trả về danh sách findings dạng text-only.

## 3. Quy tắc gọi theo Stage
- **`S1` (Khảo sát):** Dùng subagent `research` chạy song song theo module.
- **`S4` (Thực thi — chỉ sau khi user duyệt Plan S3):** Nếu cần sửa song song nhiều module thì dùng `workspace: "share"` hoặc chia file tách biệt hoàn toàn.
- **`S5` (Independent Code Review — task vừa/lớn):** Dùng 1 subagent `research` (read-only), chỉ truyền Spec S2 / Plan S3 + `git diff` (không truyền lịch sử chat), yêu cầu trả về findings nén `<= 15` dòng phân loại `Critical / Important / Minor`.
