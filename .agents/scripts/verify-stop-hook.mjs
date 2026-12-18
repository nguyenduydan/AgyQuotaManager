import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { inspectUtf8Issues, resolveRepoRoot } from "./check-utf8.mjs";
import { inspectRuleViolations } from "./check-rules-diff.mjs";
import { extractWrittenPaths } from "./post-write-utf8-hook.mjs";

const MAX_TRANSCRIPT_TAIL_BYTES = 256 * 1024;

function readStdinJson() {
  try {
    const raw = fs.readFileSync(0, "utf8").trim();
    return raw ? JSON.parse(raw) : {};
  } catch {
    return {};
  }
}

export function extractTurnToolCalls(transcriptPath) {
  if (!transcriptPath || !fs.existsSync(transcriptPath)) return null;
  try {
    const stat = fs.statSync(transcriptPath);
    if (!stat.isFile() || stat.size === 0) return [];

    const start = Math.max(0, stat.size - MAX_TRANSCRIPT_TAIL_BYTES);
    const len = stat.size - start;
    const fd = fs.openSync(transcriptPath, "r");
    const buf = Buffer.alloc(len);
    fs.readSync(fd, buf, 0, len, start);
    fs.closeSync(fd);

    const rawLines = buf.toString("utf8").split(/\r?\n/);
    const lines = start > 0 ? rawLines.slice(1) : rawLines;

    const entries = [];
    for (const line of lines) {
      const trimmed = line.trim();
      if (!trimmed) continue;
      try {
        entries.push(JSON.parse(trimmed));
      } catch {
        // Ignore malformed tail line
      }
    }

    let lastUserIdx = -1;
    for (let i = entries.length - 1; i >= 0; i--) {
      const e = entries[i];
      if (e && (e.type === "USER_INPUT" || e.role === "user")) {
        lastUserIdx = i;
        break;
      }
    }

    const turnEntries = lastUserIdx >= 0 ? entries.slice(lastUserIdx + 1) : entries;
    const toolCalls = [];
    for (const e of turnEntries) {
      if (e && e.type === "PLANNER_RESPONSE" && Array.isArray(e.tool_calls)) {
        for (const tc of e.tool_calls) {
          if (tc && typeof tc.name === "string") {
            toolCalls.push(tc);
          }
        }
      }
    }
    return toolCalls;
  } catch {
    return null;
  }
}

function isWriteToolCall(tc) {
  const name = String(tc?.name || "").toLowerCase();
  if (/^(?:edit_file|write_file|write_to_file|replace_file_content|apply_edits)$/.test(name)) {
    return true;
  }
  if (/^mcp_.*(?:edit|write|apply|patch|create|update)/.test(name)) {
    return true;
  }
  return false;
}

export function extractMutatedPaths(toolCalls) {
  if (!Array.isArray(toolCalls)) return [];
  const set = new Set();
  for (const tc of toolCalls) {
    if (!isWriteToolCall(tc)) continue;
    for (const p of extractWrittenPaths(tc.name, tc.args || {})) {
      set.add(p);
    }
  }
  return Array.from(set);
}

const isCli = process.argv[1] && path.resolve(process.argv[1]) === path.resolve(fileURLToPath(import.meta.url));
if (isCli) {
  let out = {};
  try {
    const payload = readStdinJson();
    const repoRoot = resolveRepoRoot(payload.cwd || process.cwd());
    const toolCalls = extractTurnToolCalls(payload.transcriptPath || payload.transcript_path);
    const mutated = extractMutatedPaths(toolCalls);

    if (mutated.length > 0) {
      const utf8Issues = inspectUtf8Issues(repoRoot, mutated);
      const ruleViolations = inspectRuleViolations(repoRoot).filter((v) => v.severity === "ERROR");

      if (utf8Issues.length > 0 || ruleViolations.length > 0) {
        const msgs = [];
        if (utf8Issues.length > 0) {
          msgs.push(`Lỗi UTF-8/BOM: ${JSON.stringify(utf8Issues)}`);
        }
        if (ruleViolations.length > 0) {
          msgs.push(`Vi phạm Rules: ${ruleViolations.map((v) => `${v.file}:${v.line} (${v.rule})`).join(", ")}`);
        }
        out = {
          decision: "block",
          reason: `[AgyQuota Stop Guard] ${msgs.join(" | ")}. Hãy sửa trước khi bàn giao.`,
        };
      }
    }
  } catch (err) {
    process.stderr.write(`[AgyQuota StopGuard Error] ${err instanceof Error ? err.message : String(err)}\n`);
  }
  console.log(JSON.stringify(out));
}
