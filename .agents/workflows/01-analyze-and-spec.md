# S1–S2: Phân tích, Tư duy Phản biện & Lập Spec

## S1 — Truy vết code có sẵn & Tư duy thông minh (HARD GATE)
1. **Định vị & Discovery-First:** Nếu chưa rõ vị trí module/hàm, đọc `.agents/context/project-map.md`. Trước khi dùng tool gốc, rà nhanh MCP/Plugin/Skill sẵn có trong session phù hợp tác vụ (code graph, batch search, outline, gỡ lỗi, thiết kế).
2. **Truy vết tái sử dụng trước khi viết mới:** Tìm toàn bộ class, service, helper liên quan trong `app/core/`, `app/web/`, `scripts/` và trả lời:
   > *"Trong `app/core/`, `app/web/` hoặc `scripts/` đã có hàm/class/helper nào tương tự để tái sử dụng chưa?"*
   - Nếu có: **tái sử dụng hoặc mở rộng**, tuyệt đối không viết trùng logic.
3. **Adaptive Thinking Depth (Điều chỉnh độ sâu suy nghĩ theo rủi ro):**
   - *Task nhỏ, rõ ràng:* Giữ gọn, không vẽ vời.
   - *Bug / Thiết kế mới / Đổi luồng / Nhiều phương án:*
     - **Chứng cứ trước giả thuyết:** Đọc code/log/stacktrace thật trước khi kết luận nguyên nhân; kích hoạt skill/plugin gỡ lỗi hoặc brainstorm có sẵn trong session ngay tại S1.
     - **So sánh & Pre-mortem:** Đưa ra ít nhất 2 hướng (nếu có đánh đổi), phân tích Pros/Cons và tự hỏi *"Giải pháp này có thể vỡ ở đâu khi chạy thật trên Windows / WebView2?"*.
     - **Quét 5 nhóm Edge-case:** (1) Happy path, (2) Dữ liệu biên/rỗng/None, (3) Input bất thường từ HTTP API/WebView2 (**Zero Trust**), (4) Đồng thời & luồng nền (threading, tray, refresh quota, SQLite lock), (5) Ảnh hưởng chéo (`server.py`, `desktop.py`, `tests/`, `build_release.py`).
4. **Circuit Breaker (Chống vòng lặp):** Nếu thử cùng một giả định/cách sửa/lệnh kiểm tra **thất bại 2 lần liên tiếp**, **CẤM** thử mù lần 3 — dừng lại, kiểm tra lại giả định gốc và đổi hướng tiếp cận.
5. **Clarification Gate:** Chỉ hỏi bằng `ask_question` (gom 1 lần duy nhất kèm lựa chọn đề xuất) khi thiếu thông tin nghiệp vụ không thể suy ra và đoán sai sẽ phải làm lại lớn. Nếu lựa chọn dễ đảo ngược → tự chọn hợp lý và ghi 1 dòng giả định.

## S2 — Đọc file thật, Đọc Rules & Chốt Spec ngắn
1. File nhỏ đã biết path (`<=300` dòng) đọc trực tiếp; file lớn (`>300` dòng) dùng MCP outline trước rồi đọc song song theo line range; **cấm đoán nội dung file chưa đọc**.
2. **Đọc Rules dự án trước khi lập Plan S3** *(bỏ qua nếu chỉ sửa tài liệu/config trong `.agents/`)*:
   - Nếu chạm `.py`: đọc `.agents/rules/coding-standards.md`, `.agents/rules/architecture-and-layers.md`, `.agents/rules/naming-conventions.md`.
   - Nếu chạm `app/web/index.html` hoặc WebView2 UI: đọc `.agents/rules/web-ui-standards.md`.
   - Nếu chạm `server.py`, `storage.py`, `agy_cli.py`, `updater.py` hoặc secrets/file I/O: đọc `.agents/rules/security-hardening.md`.
3. Chốt Spec gọn đúng 4 dòng:
   - **Phạm vi:** (file / module / API / UI nào)
   - **Input / Output:** (tham số, kiểu dữ liệu, kết quả mong đợi)
   - **Tái sử dụng:** (tên hàm / class dùng lại hoặc "Không có — lý do")
   - **Rủi ro / Lưu ý:** (ảnh hưởng chéo, threading, SQLite, WebView2, bảo mật)
