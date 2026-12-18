import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { resolveRepoRoot, toRepoRelPath } from "./check-utf8.mjs";

const MAX_ALLOWED_FULL_FILE_LINES = 300;
const MAX_ALLOWED_CHUNK_LINES = 350;

const FORBIDDEN_READ_PATTERNS = [
  /[\\/]__pycache__[\\/]/i,
  /\.pyc$/i,
  /[\\/]app[\\/]webview2[\\/]/i,
  /\.dll$/i,
  /\.exe$/i,
  /\.db$/i,
  /\.sqlite$/i,
  /[\\/]data[\\/]profiles?[\\/]/i,
  /[\\/]log[\\/]/i,
];

const FORBIDDEN_WRITE_PATTERNS = [
  ...FORBIDDEN_READ_PATTERNS,
  /[\\/]data[\\/]/i,
];

const FORBIDDEN_CMD_PATTERNS = [
  {
    re: /\bgit\s+checkout\s+--/i,
    reason: "Cấm chạy lệnh phá hủy `git checkout --`.",
  },
  {
    re: /\b(?:rmdir|rd)\s+\/[sq]/i,
    reason: "Cấm xóa thư mục đệ quy (`rmdir /s`, `rd /s`).",
  },
  {
    re: /\bdel\s+\/[sqf]/i,
    reason: "Cấm xóa file hàng loạt (`del /s`, `del /q`, `del /f`).",
  },
  {
    re: /\bremove-item\b.*-recurse/i,
    reason: "Cấm xóa đệ quy (`Remove-Item -Recurse`).",
  },
];

function readStdinJson() {
  try {
    const raw = fs.readFileSync(0, "utf8").trim();
    return raw ? JSON.parse(raw) : {};
  } catch {
    return {};
  }
}

export function checkFileRead(toolArgs = {}, repoRoot = process.cwd()) {
  const filePath = String(toolArgs.Path || toolArgs.TargetFile || toolArgs.FilePath || "");
  if (!filePath) return { decision: "allow" };

  for (const re of FORBIDDEN_READ_PATTERNS) {
    if (re.test(filePath)) {
      return {
        decision: "deny",
        reason: `Anti-Token-Drain Guard: Chặn đọc file runtime/binary/cache '${filePath}'.`,
      };
    }
  }

  const startLine = toolArgs.StartLine;
  const endLine = toolArgs.EndLine;
  if (startLine !== undefined && startLine !== null && endLine !== undefined && endLine !== null) {
    const span = Number(endLine) - Number(startLine) + 1;
    if (Number.isFinite(span) && span > MAX_ALLOWED_CHUNK_LINES) {
      return {
        decision: "deny",
        reason: `Anti-Token-Drain Guard: Range đọc (${span} dòng) vượt giới hạn ${MAX_ALLOWED_CHUNK_LINES} dòng. Hãy chia nhỏ StartLine/EndLine.`,
      };
    }
    return { decision: "allow" };
  }

  const absPath = path.isAbsolute(filePath) ? path.resolve(filePath) : path.resolve(repoRoot, filePath);
  const relPath = toRepoRelPath(repoRoot, absPath);
  const insideRepoCode = !relPath.startsWith("..") && !relPath.startsWith(".agents/");

  if (insideRepoCode && fs.existsSync(absPath)) {
    const stat = fs.statSync(absPath);
    if (stat.isFile() && stat.size > MAX_ALLOWED_FULL_FILE_LINES) {
      const content = fs.readFileSync(absPath, "utf8");
      const lineCount = content.split(/\r?\n/).length;
      if (lineCount > MAX_ALLOWED_FULL_FILE_LINES) {
        return {
          decision: "deny",
          reason: `Anti-Token-Drain Guard: File '${path.basename(absPath)}' dài ${lineCount} dòng (>${MAX_ALLOWED_FULL_FILE_LINES}). Hãy ưu tiên MCP/Plugin outline có sẵn trước rồi đọc theo StartLine/EndLine.`,
        };
      }
    }
  }

  return { decision: "allow" };
}

export function checkFileWrite(toolName, toolArgs = {}) {
  const paths = [];
  const collect = (obj) => {
    if (!obj || typeof obj !== "object") return;
    const single = obj.Path || obj.TargetFile || obj.FilePath || obj.path;
    if (single) paths.push(String(single));
    if (Array.isArray(obj.edits)) {
      for (const ed of obj.edits) {
        if (ed && ed.path) paths.push(String(ed.path));
      }
    }
  };
  collect(toolArgs);
  if (String(toolName || "").toLowerCase() === "call_mcp_tool" && toolArgs.Arguments) {
    collect(toolArgs.Arguments);
  }

  for (const p of paths) {
    for (const re of FORBIDDEN_WRITE_PATTERNS) {
      if (re.test(p)) {
        return {
          decision: "deny",
          reason: `Protected File Guard: Cấm sửa/ghi vào vùng runtime/binary '${p}'.`,
        };
      }
    }
  }

  return { decision: "allow" };
}

export function checkCommand(toolArgs = {}) {
  const cmd = String(toolArgs.CommandLine || toolArgs.command || "");
  if (!cmd) return { decision: "allow" };

  for (const rule of FORBIDDEN_CMD_PATTERNS) {
    if (rule.re.test(cmd)) {
      return {
        decision: "deny",
        reason: `Command Guard: ${rule.reason}`,
      };
    }
  }

  return { decision: "allow" };
}

export function evaluatePreToolUse(payload = {}) {
  const toolCall = payload.toolCall || {};
  const toolName = String(toolCall.name || "").toLowerCase();
  const args = toolCall.args || {};
  const repoRoot = resolveRepoRoot(payload.cwd || process.cwd());

  if (/^(?:read_file|analyze_file|view_file)$/.test(toolName)) {
    return checkFileRead(args, repoRoot);
  }

  if (/^(?:edit_file|write_file|write_to_file|replace_file_content|apply_edits)$/.test(toolName)) {
    return checkFileWrite(toolName, args);
  }

  if (/^mcp_.*(?:edit|write|apply|patch|create|update)/.test(toolName) || toolName === "call_mcp_tool") {
    const writeRes = checkFileWrite(toolName, args);
    if (writeRes.decision === "deny") return writeRes;
  }

  if (/^(?:run_command|execute_command)$/.test(toolName)) {
    return checkCommand(args);
  }

  return { decision: "allow" };
}

const isCli = process.argv[1] && path.resolve(process.argv[1]) === path.resolve(fileURLToPath(import.meta.url));
if (isCli) {
  let result = { decision: "allow" };
  try {
    const payload = readStdinJson();
    result = evaluatePreToolUse(payload);
  } catch (err) {
    process.stderr.write(`[AgyQuota PreToolGuard Error] ${err instanceof Error ? err.message : String(err)}\n`);
    result = { decision: "allow" };
  }

  if (result.decision === "deny") {
    process.stderr.write(`${result.reason}\n`);
    process.exit(2);
  }
  console.log("{}");
}
