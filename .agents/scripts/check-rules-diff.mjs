import fs from "node:fs";
import path from "node:path";
import { execSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { IGNORE_PREFIX_RE, resolveRepoRoot } from "./check-utf8.mjs";

const CODE_EXT_RE = /\.(py|html|js|css|cs)$/i;

function getChangedEntries(repoRoot) {
  const raw = execSync("git -c core.quotepath=false status --porcelain -uall", {
    cwd: repoRoot,
    encoding: "utf8",
    stdio: ["ignore", "pipe", "pipe"],
  });

  const entries = [];
  const seen = new Set();
  for (const line of raw.split(/\r?\n/)) {
    if (!line || line.length < 4) continue;
    const x = line[0];
    const y = line[1];
    if (x === "D" || y === "D") continue;

    let relPath = line.slice(3).trim();
    const renameIdx = relPath.indexOf(" -> ");
    if (renameIdx !== -1) {
      relPath = relPath.slice(renameIdx + 4).trim();
    }
    if (relPath.startsWith('"') && relPath.endsWith('"')) {
      relPath = relPath.slice(1, -1);
    }
    relPath = relPath.replace(/\\/g, "/");

    if (
      !(relPath.startsWith("app/") || relPath.startsWith("scripts/") || relPath.startsWith("tests/")) ||
      IGNORE_PREFIX_RE.test(relPath) ||
      seen.has(relPath)
    ) {
      continue;
    }
    seen.add(relPath);

    const isUntracked = x === "?" && y === "?";
    entries.push({ relPath, isUntracked });
  }
  return entries;
}

function getAddedLinesForTrackedFile(repoRoot, relPath) {
  let diffOut = "";
  try {
    diffOut = execSync(`git -c core.quotepath=false diff -U0 HEAD -- "${relPath}"`, {
      cwd: repoRoot,
      encoding: "utf8",
      stdio: ["ignore", "pipe", "pipe"],
    });
  } catch {
    return [];
  }

  const lines = [];
  let currentLine = 0;
  for (const rawLine of diffOut.split(/\r?\n/)) {
    const hunkMatch = rawLine.match(/^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@/);
    if (hunkMatch) {
      currentLine = Number(hunkMatch[1]);
      continue;
    }
    if (rawLine.startsWith("+++") || rawLine.startsWith("---")) continue;
    if (rawLine.startsWith("+")) {
      lines.push({ line: currentLine, text: rawLine.slice(1) });
      currentLine += 1;
    }
  }
  return lines;
}

function getAllLinesForUntrackedFile(repoRoot, relPath) {
  const absPath = path.join(repoRoot, relPath);
  if (!fs.existsSync(absPath)) return [];
  const raw = fs.readFileSync(absPath, "utf8");
  return raw.split(/\r?\n/).map((text, idx) => ({ line: idx + 1, text }));
}

export function inspectRuleViolations(startDir = process.cwd(), explicitPaths = []) {
  const repoRoot = resolveRepoRoot(startDir);
  let entries = getChangedEntries(repoRoot);

  if (Array.isArray(explicitPaths) && explicitPaths.length > 0) {
    const filterSet = new Set(explicitPaths.map((p) => p.replace(/\\/g, "/")));
    entries = entries.filter((e) => filterSet.has(e.relPath) || filterSet.has(path.join(repoRoot, e.relPath).replace(/\\/g, "/")));
  }

  const violations = [];

  for (const entry of entries) {
    if (!CODE_EXT_RE.test(entry.relPath)) continue;

    const addedLines = entry.isUntracked
      ? getAllLinesForUntrackedFile(repoRoot, entry.relPath)
      : getAddedLinesForTrackedFile(repoRoot, entry.relPath);

    const isPy = /\.py$/i.test(entry.relPath);
    const isTest = /^tests\//i.test(entry.relPath);

    for (const item of addedLines) {
      const trimmed = item.text.trim();
      if (!trimmed) continue;

      if (isPy) {
        if (/^except\s*:\s*(?:#.*)?$/.test(trimmed)) {
          violations.push({
            severity: "ERROR",
            file: entry.relPath,
            line: item.line,
            rule: "NO_BARE_EXCEPT",
            message: "Cấm dùng `except:` trần — phải bắt exception cụ thể (ví dụ `except Exception as exc:`) và log/xử lý rõ ràng.",
          });
        }
        if (/\b(?:eval|exec)\s*\(/.test(trimmed) && !trimmed.startsWith("#")) {
          violations.push({
            severity: "ERROR",
            file: entry.relPath,
            line: item.line,
            rule: "NO_EVAL_EXEC",
            message: "Cấm dùng `eval()` / `exec()` vì rủi ro thực thi mã tùy ý.",
          });
        }
        if (!isTest && /\b(?:api_key|secret_key|access_token|refresh_token|password)\s*=\s*["'][^"']{8,}["']/i.test(trimmed)) {
          violations.push({
            severity: "ERROR",
            file: entry.relPath,
            line: item.line,
            rule: "NO_HARDCODED_SECRET",
            message: "Nghi ngờ hardcode secret/token/password trong code Python.",
          });
        }
      }

      if (/\.(html|js)$/i.test(entry.relPath)) {
        if (/\beval\s*\(/.test(trimmed) && !trimmed.startsWith("//")) {
          violations.push({
            severity: "ERROR",
            file: entry.relPath,
            line: item.line,
            rule: "NO_JS_EVAL",
            message: "Cấm dùng `eval()` trong JS/HTML.",
          });
        }
      }
    }
  }

  return violations;
}

const isCli = process.argv[1] && path.resolve(process.argv[1]) === path.resolve(fileURLToPath(import.meta.url));
if (isCli) {
  const repoRoot = resolveRepoRoot(process.cwd());
  const violations = inspectRuleViolations(repoRoot);
  if (violations.length > 0) {
    console.error("[RulesDiff] Phát hiện vi phạm:");
    for (const v of violations) {
      console.error(`  [${v.severity}] ${v.file}:${v.line} (${v.rule}) - ${v.message}`);
    }
    const hasError = violations.some((v) => v.severity === "ERROR");
    if (hasError) process.exit(1);
  } else {
    console.log("[RulesDiff] OK (0 vi phạm trên diff).");
  }
}
