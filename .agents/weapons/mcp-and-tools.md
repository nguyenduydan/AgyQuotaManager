# Bản đồ Vũ khí: Discovery-First & Tốc độ (`Capability → MCP/Plugin → Fallback`)

## 1. Nguyên tắc chọn công cụ (Bắt buộc)
1. **Discovery-First (Không hardcode tên tool):** Trước khi dùng tool gốc, luôn rà danh sách **MCP server / Plugin / Skill** đang khả dụng trong session để chọn công cụ khớp đúng năng lực cần dùng.
2. **Batch-First (Giảm số turn):** Mọi thao tác tìm kiếm, đọc đoạn code, sửa nhiều vùng/file hoặc chạy nhiều lệnh độc lập **BẮT BUỘC** gom vào cùng 1 turn.
3. **Speed & Cache Hygiene:**
   - Đã biết đường dẫn và file nhỏ (`<=300` dòng) → đọc trực tiếp bằng tool đọc file gốc, không search thừa.
   - Đã biết line range (`>150` dòng) → đọc song song theo `StartLine`/`EndLine`, tránh trần payload của MCP.
   - Đúng 1 lệnh shell nhẹ (`git status`, `check-utf8.mjs`) → gọi shell gốc luôn cho nhanh.
   - Kiểm tra ảnh/screenshot/UI capture → đẩy sang subagent trả kết quả text-only, không load ảnh vào session chính.

## 2. Bảng quyết định theo Năng lực

| Tình huống / Năng lực cần dùng | Ưu tiên rà MCP / Plugin trong session | Fallback nếu session không có |
| :--- | :--- | :--- |
| Tìm text, regex, glob, git read-only (`>=2` query) | MCP search/batch search (truyền `cwd` tuyệt đối) | Chạy nhiều lệnh search/read song song |
| Đọc khung file lớn (`>300` dòng) | MCP quick outline / symbol outline trước, rồi đọc theo range | Tìm dòng định nghĩa hàm/class trước khi đọc theo range |
| Truy vết caller/callee, kiến trúc, tìm code tái sử dụng | MCP code graph / semantic index | Batch search theo tên hàm/class + đọc theo range |
| Tra cứu API / tài liệu thư viện, framework | MCP docs / library lookup | Web search chính thức hoặc đọc source/metadata cục bộ |
| Phân tích bug/thiết kế phức tạp nhiều nhánh | MCP structured thinking / reasoning | Tự phân tích có cấu trúc trong S1 (Chứng cứ → Phương án → Pre-mortem) |
| Sửa `>=2` vùng/file hoặc chạy `>=2` lệnh độc lập | MCP batch edit (ưu tiên `bestEffort`) / parallel command runner | Gọi song song edit/write hoặc gộp lệnh bằng `;` |
| Kiểm tra UI chạy thật, console/network | MCP browser / devtools | Yêu cầu user kiểm tra trực tiếp trên app |
| Quét bảo mật diff / file ở bước S5 | MCP SAST / security scanner | Tự rà bảo mật thủ công (Zero Trust, SQLite, Path traversal, Secrets) |
