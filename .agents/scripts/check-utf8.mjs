import fs from "node:fs";
import path from "node:path";
import { execSync } from "node:child_process";
import { fileURLToPath } from "node:url";

export const BOM = Buffer.from([0xef, 0xbb, 0xbf]);
export const TARGET_EXT_RE = /\.(py|html|js|css|json|md|mjs|cs|iss|bat|yml|yaml)$/i;
export const IGNORE_PREFIX_RE =
  /^(?:data\/|log\/|__pycache__\/|app\/webview2\/|\.git\/|\.agents\/|\.aiops\/|build\/|dist\/)/i;

const utf8Decoder = new TextDecoder("utf-8", { fatal: true });

export function resolveRepoRoot(startDir) {
  const cwd = startDir || process.cwd();
  try {
    const out = execSync("git rev-parse --show-toplevel", {
      cwd,
      encoding: "utf8",
      stdio: ["ignore", "pipe", "pipe"],
    }).trim();
    if (out) return path.resolve(out);
  } catch {
    // Fallback to resolved startDir when git top-level cannot be resolved
  }
  return path.resolve(cwd);
}

export function hasUtf8Bom(buf) {
  return buf.length >= 3 && buf[0] === 0xef && buf[1] === 0xbb && buf[2] === 0xbf;
}

export function isUtf16Or32(buf) {
  if (buf.length >= 4 && buf[0] === 0x00 && buf[1] === 0x00 && buf[2] === 0xfe && buf[3] === 0xff) {
    return true;
  }
  if (buf.length >= 2 && ((buf[0] === 0xff && buf[1] === 0xfe) || (buf[0] === 0xfe && buf[1] === 0xff))) {
    return true;
  }
  return false;
}

export function isValidUtf8(buf) {
  try {
    utf8Decoder.decode(buf);
    return true;
  } catch {
    return false;
  }
}

export function toRepoRelPath(repoRoot, filePath) {
  const absPath = path.isAbsolute(filePath) ? path.resolve(filePath) : path.resolve(repoRoot, filePath);
  return path.relative(repoRoot, absPath).replace(/\\/g, "/");
}

export function parseChangedFiles(startDir) {
  const repoRoot = resolveRepoRoot(startDir);
  const raw = execSync("git -c core.quotepath=false status --porcelain -uall", {
    cwd: repoRoot,
    encoding: "utf8",
    stdio: ["ignore", "pipe", "pipe"],
  });

  const files = new Set();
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

    if (!TARGET_EXT_RE.test(relPath) || IGNORE_PREFIX_RE.test(relPath)) continue;
    files.add(relPath);
  }
  return Array.from(files);
}

export function inspectUtf8Issues(startDir, explicitPaths = []) {
  const repoRoot = resolveRepoRoot(startDir);
  let candidates;

  if (Array.isArray(explicitPaths) && explicitPaths.length > 0) {
    const set = new Set();
    for (const p of explicitPaths) {
      const rel = toRepoRelPath(repoRoot, p);
      if (!rel.startsWith("..") && TARGET_EXT_RE.test(rel) && !IGNORE_PREFIX_RE.test(rel)) {
        set.add(rel);
      }
    }
    candidates = Array.from(set);
  } else {
    candidates = parseChangedFiles(repoRoot);
  }

  const issues = [];
  for (const relPath of candidates) {
    const absPath = path.join(repoRoot, relPath);
    if (!fs.existsSync(absPath)) continue;
    const stat = fs.statSync(absPath);
    if (!stat.isFile()) continue;

    const buf = fs.readFileSync(absPath);
    if (isUtf16Or32(buf)) {
      issues.push({ file: relPath, reason: "INVALID_ENCODING_UTF16_OR_32" });
      continue;
    }
    if (!isValidUtf8(buf)) {
      issues.push({ file: relPath, reason: "INVALID_UTF8_BYTES" });
      continue;
    }
    if (hasUtf8Bom(buf)) {
      issues.push({ file: relPath, reason: "UNEXPECTED_UTF8_BOM" });
    }
  }
  return issues;
}

export function stripBomFiles(startDir, explicitPaths = []) {
  const repoRoot = resolveRepoRoot(startDir);
  const issues = inspectUtf8Issues(repoRoot, explicitPaths);
  const fixed = [];
  const unfixable = [];

  for (const item of issues) {
    if (item.reason !== "UNEXPECTED_UTF8_BOM") {
      unfixable.push(item);
      continue;
    }
    const absPath = path.join(repoRoot, item.file);
    const buf = fs.readFileSync(absPath);
    fs.writeFileSync(absPath, buf.subarray(3));
    fixed.push(item.file);
  }
  return { fixed, unfixable };
}

const isCli = process.argv[1] && path.resolve(process.argv[1]) === path.resolve(fileURLToPath(import.meta.url));
if (isCli) {
  const args = process.argv.slice(2);
  const fixMode = args.includes("--fix");
  const repoRoot = resolveRepoRoot(process.cwd());

  if (fixMode) {
    const { fixed, unfixable } = stripBomFiles(repoRoot);
    if (fixed.length > 0) {
      console.log(`[UTF-8] Đã gỡ BOM khỏi ${fixed.length} file: ${fixed.join(", ")}`);
    }
    if (unfixable.length > 0) {
      console.error("[UTF-8] Lỗi encoding không thể tự sửa:", JSON.stringify(unfixable));
      process.exit(1);
    }
    if (fixed.length === 0) {
      console.log("[UTF-8] OK (không có BOM dư hay lỗi UTF-8).");
    }
  } else {
    const issues = inspectUtf8Issues(repoRoot);
    if (issues.length > 0) {
      console.error("[UTF-8] Phát hiện lỗi encoding/BOM:", JSON.stringify(issues));
      process.exit(1);
    }
    console.log("[UTF-8] OK (100% UTF-8 không BOM).");
  }
}
