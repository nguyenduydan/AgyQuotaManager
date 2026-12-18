# S3–S4: Lập Plan, Cổng Duyệt & Thực thi

## S3 — Mẫu Plan bắt buộc (2 mục)
Mọi Plan trước khi sửa code **MUST** có đủ 2 mục ngắn gọn, rõ ràng:
1. **Nguyên nhân / Lý do / Bối cảnh:** Mô tả gốc rễ vấn đề hoặc yêu cầu, kèm lý do chọn hướng xử lý (tận dụng code cũ nào, tránh rủi ro gì).
2. **Đề xuất chỉnh sửa:** Liệt kê đích danh từng `file + hàm / class` sẽ thêm hoặc sửa, kèm **diff ngắn gọn** các chỗ chỉnh sửa dự kiến.

## Cổng Duyệt Bắt Buộc (HARD GATE giữa S3 → S4 — MỌI chế độ)
**Áp dụng tuyệt đối cho cả Plan Mode, Auto Mode và Luồng Fast-track** (không phân biệt độ lớn hay mức độ rõ ràng của yêu cầu):
- **Khi chưa có xác nhận duyệt Plan từ user:**
  1. **BẮT BUỘC STOP ngay sau S3** — **TUYỆT ĐỐI KHÔNG** gọi `exit_plan_mode` (ở Plan Mode) và **TUYỆT ĐỐI KHÔNG** sửa/ghi file hay chạy lệnh thay đổi trạng thái (ở Auto Mode / Fast-track).
  2. Trình bày Plan (đủ 2 mục kèm diff ngắn gọn ở Luồng Thực thi; hoặc tóm tắt ngắn 2–3 dòng file + thay đổi ở Luồng Fast-track) để user xem trước.
  3. Xuất block `WORKFLOW STATUS · THỰC THI` gọn (không lặp mô tả) với `S1..S3` là `[x]`, `S4..S6` bắt buộc là `[ ]`, giữ `update_steps` ở trạng thái `S1..S3: done`, `S4..S6: pending`, rồi mời **Đại ca** xác nhận duyệt.
- **Khi user đã xác nhận duyệt Plan** (ví dụ: *"duyệt"*, *"ok"*, *"đồng ý"*, *"triển khai"*, *"làm đi"* ở lượt phản hồi sau khi xem Plan): mới được mở khóa sang `S4`.
- **Re-plan Gate (Cấm nhảy cóc khi đổi hướng):** Nếu sau khi xem Plan (hoặc đang trao đổi), user **đổi hướng, chỉnh giải pháp hoặc bổ sung yêu cầu/phạm vi** so với Plan cũ → Plan cũ **hết hiệu lực**. **BẮT BUỘC** cập nhật lại Plan `S3` mới và **STOP chờ duyệt lại** (trừ khi user nói rõ *"làm luôn không cần duyệt lại"*). **CẤM** sửa file ngay rồi ghi chống chế `S3: Thực hiện theo chỉ đạo trực tiếp`.

## S4 — Thực thi (chỉ sau khi qua Cổng Duyệt)
- **Đọc lại Rules dự án trước khi viết code** *(bỏ qua nếu chỉ sửa tài liệu/config trong `.agents/`)*:
  - **Nếu ở Plan Mode:** Bắt buộc nhúng danh sách file `.agents/rules/*.md` liên quan và các ràng buộc trọng yếu vào nội dung `exit_plan_mode`; model thực thi đọc lại các file `.agents/rules/*.md` đó nếu chưa có trong context.
  - **Nếu ở Auto Mode / Fast-track:** Đọc trực tiếp các file `.agents/rules/*.md` liên quan (`coding-standards.md`, `architecture-and-layers.md`, `naming-conventions.md`, `web-ui-standards.md`, `security-hardening.md`).
- **Nếu đang ở Plan Mode của Antigravity:** Bàn giao Plan đã được user duyệt qua `exit_plan_mode` để chuyển sang thực thi ngay (không hỏi duyệt lại).
- **Nếu đang ở Auto Mode / Fast-track:**
  1. Thực thi bám sát đúng phạm vi Plan đã duyệt ở S3 (không tự ý mở rộng sang file ngoài Plan).
  2. Gom các thao tác sửa/kiểm tra độc lập vào cùng 1 turn; khi sửa `>=2` vùng trong 1 file hoặc `>=2` file, ưu tiên MCP/Plugin hỗ trợ batch edit an toàn có sẵn trong session (bật chế độ `bestEffort` nếu sửa nhiều file).
