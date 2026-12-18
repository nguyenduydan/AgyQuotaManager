# Ma trận kích hoạt Skill & Plugin theo Năng lực (Precision Activation)

**Nguyên tắc:** Không nạp lan man gây loãng context. Ở mỗi stage, rà danh sách **Skill / Plugin** đang có trong session và chỉ kích hoạt **1–2 skill sát tác vụ nhất**. Nếu session không có skill tương ứng thì dùng quy trình chuẩn trong `.agents/workflows/`.

| Stage | Tác vụ | Nhóm năng lực Skill / Plugin cần rà trong session |
| :--- | :--- | :--- |
| **S1** | Fix bug / lỗi logic / exception | Skill/Plugin gỡ lỗi hệ thống (truy tìm root cause trước khi sửa) |
| **S1** | Thiết kế mới, đổi kiến trúc, hoặc `>=2` phương án đánh đổi | Skill/Plugin brainstorm / lập kế hoạch thiết kế |
| **S1–S4** | Thiết kế mới hoặc cải tạo UI/CSS (`app/web/index.html`) | Skill/Plugin thiết kế UI / redesign giao diện |
| **S4** | Task lớn nhiều module độc lập / nhiều worktree | Skill/Plugin điều phối subagent / worktree / terminal |
| **S5** | Dọn code thừa, chống over-engineering | Skill/Plugin review tinh gọn code / xóa dead code |
| **S5** | Task vừa/lớn (`>=2` file code hoặc đụng API/DB/CLI/bảo mật) | Skill/Plugin review độc lập (Independent Code Review) |
| **S5** | Đụng user input, HTTP server, SQLite, file I/O, network | Skill/Plugin SAST / audit bảo mật |
| **S5** | Verify trọn gói dự án `AgyQuotaManager` | `.agents/skills/agyquota-verify/SKILL.md` (local repo) |
| **S5–S6** | Trước khi kết luận pass / hoàn tất | Skill/Plugin xác minh bằng chứng thực thi trước khi chốt |
