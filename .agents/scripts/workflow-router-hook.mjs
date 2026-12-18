import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

function readStdinJson() {
  try {
    const raw = fs.readFileSync(0, "utf8").trim();
    return raw ? JSON.parse(raw) : {};
  } catch {
    return {};
  }
}

function wb(pattern) {
  return new RegExp(`(?<![\\p{L}\\p{N}_])(?:${pattern})(?![\\p{L}\\p{N}_])`, "iu");
}

const READ_ONLY_RE = wb(
  "review|đánh giá|danh gia|nhận xét|nhan xet|audit|tóm tắt|tom tat|phân tích|phan tich|so sánh|so sanh|liệt kê|liet ke|giải thích|giai thich|là gì|la gi|ở đâu|o dau|tại sao|tai sao|như thế nào|nhu the nao|kiểm tra xem|xem giúp|tìm giúp|tra cứu|tra cuu"
);

const PLAN_DISCUSS_RE = wb(
  "lên kế hoạch|len ke hoach|lập kế hoạch|lap ke hoach|kế hoạch|ke hoach|đề xuất phương án|de xuat phuong an|thảo luận|thao luan|góp ý|gop y|tư vấn|tu van|nên làm|nen lam|chỉ cần|chi can|bộ khung|bo khung"
);

const FAST_TRACK_RE = wb(
  "đổi tên|doi ten|sửa typo|sua typo|fix typo|sửa chữ|sua chu|format lại|format lai"
);

const ACTION_VERB_RE = wb(
  "sửa|sua|thêm|them|tạo|tao|xóa|xoa|fix|cập nhật|cap nhat|refactor|triển khai|trien khai|cải tạo|cai tao|viết|viet|chỉnh|chinh|đổi|doi|nâng cấp|nang cap|tối ưu|toi uu|implement|add|update|delete|remove|migrate|duyệt|duyet|áp dụng|ap dung|làm luôn|lam luon|đóng gói|dong goi"
);

const QUESTION_PHRASE_RE =
  /(?:có thể|co the).+(?:được )?(?:không|khong)|(?:có|co)\s+(?:nên|nen|cần|can|thấy|thay|bị|bi|phải|phai)\b.+(?:không|khong)|(?<![\p{L}\p{N}_])(?:thế nào|the nao|ra sao|ổn không|on khong|được không|duoc khong)(?![\p{L}\p{N}_])/iu;

const DIRECT_REQUEST_RE = wb(
  "giúp|giup|hộ|ho|đi|di|nhé|nhe|nha|luôn|luon|ngay|duyệt|duyet|triển khai|trien khai|làm luôn|lam luon|điều chỉnh|dieu chinh|bắt tay|bat tay"
);

const BUG_RE = wb("bug|lỗi|loi|fix|exception|crash|không chạy|khong chay");
const UI_RE = wb("ui|ux|giao diện|giao dien|css|html|index\\.html|webview2|popup|tray|layout|bể nước|be nuoc");
const SECURITY_RE = wb("api|server|http|token|cookie|auth|storage|sqlite|db|csv|updater|github|url|path|secret");
const BUILD_RE = wb("build|exe|installer|iss|launcher|release|bump_version");

export function classifyPrompt(prompt) {
  const text = String(prompt || "").normalize("NFC");
  const hasAction = ACTION_VERB_RE.test(text);
  const isDirectCommand = DIRECT_REQUEST_RE.test(text);
  const hasQuestionPhrase = QUESTION_PHRASE_RE.test(text);
  const isQuestion = hasQuestionPhrase || text.trim().endsWith("?");
  const isReadOnly =
    (!hasAction && (READ_ONLY_RE.test(text) || isQuestion)) ||
    (isQuestion && !isDirectCommand && (hasQuestionPhrase || READ_ONLY_RE.test(text)));

  if (isReadOnly) {
    return {
      mode: "read_only",
      hints: [],
      message:
        "[AgyQuota Router] Luồng Tra cứu (Read-only) → Rà MCP search/graph sẵn có khi cần tra code, đánh `[-]` cho S2..S5, kết thúc S6 bằng block `WORKFLOW STATUS · TRA CỨU` gọn.",
    };
  }

  const isPlanDiscuss =
    PLAN_DISCUSS_RE.test(text) &&
    !DIRECT_REQUEST_RE.test(text) &&
    !/\b(?:triển khai|trien khai|implement|viết|viet|sửa|sua|fix|tạo|tao)\b/i.test(text);

  if (isPlanDiscuss) {
    return {
      mode: "plan_discuss",
      hints: [],
      message:
        "[AgyQuota Router] Luồng Plan / Thảo luận → Chỉ phân tích, lập kế hoạch hoặc góp ý phương án; không sửa file và không ép sang S4–S5.",
    };
  }

  if (FAST_TRACK_RE.test(text) && !BUG_RE.test(text) && !SECURITY_RE.test(text)) {
    return {
      mode: "fast_track",
      hints: [],
      message:
        "[AgyQuota Router] Luồng Fast-track → Check tái sử dụng nhanh (S1) → tóm tắt S2–S3 (2–3 dòng) và STOP chờ duyệt → S4 (sửa) → S5 (`agyquota-verify`) → S6.",
    };
  }

  const hints = [];
  if (BUG_RE.test(text)) {
    hints.push("Rà Skill/MCP gỡ lỗi có sẵn + tư duy Chứng cứ trước giả thuyết");
  }
  if (UI_RE.test(text)) {
    hints.push("Rules: `.agents/rules/web-ui-standards.md` | Rà Skill UI & MCP browser/devtools có sẵn");
  }
  if (SECURITY_RE.test(text)) {
    hints.push("Rules: `.agents/rules/security-hardening.md` | S5 bắt buộc rà MCP/Plugin SAST trên diff");
  }
  if (BUILD_RE.test(text)) {
    hints.push("Kiểm tra `scripts/build_release.py`, `scripts/launcher.cs` và Conventional Commits trong `AGENTS.md`");
  }

  return {
    mode: "execute",
    hints,
    message:
      "[AgyQuota Router] Luồng Thực thi → Bắt buộc chạy S1 → S2 (đọc code + `.agents/rules/*.md`) → S3 (STOP chờ duyệt Plan 2 mục + diff; nếu đổi hướng/yêu cầu mới phải Re-plan và chờ duyệt lại) → S4 → S5 (`agyquota-verify`) → S6. Luôn bật `update_steps` theo thời gian thực." +
      (hints.length > 0 ? ` Gợi ý: ${hints.join(" | ")}.` : ""),
  };
}

const isCli = process.argv[1] && path.resolve(process.argv[1]) === path.resolve(fileURLToPath(import.meta.url));
if (isCli) {
  let out = {};
  try {
    const payload = readStdinJson();
    const prompt = payload.prompt || payload.userMessage || payload.message || "";
    if (String(prompt).trim()) {
      const result = classifyPrompt(prompt);
      out = {
        hookSpecificOutput: {
          hookEventName: "PreInvocation",
          additionalContext: result.message,
        },
      };
    }
  } catch (err) {
    process.stderr.write(`[AgyQuota Router Error] ${err instanceof Error ? err.message : String(err)}\n`);
  }
  console.log(JSON.stringify(out));
}
