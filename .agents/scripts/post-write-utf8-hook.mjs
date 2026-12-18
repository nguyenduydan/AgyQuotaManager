import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { resolveRepoRoot, stripBomFiles } from "./check-utf8.mjs";

function readStdinJson() {
  try {
    const raw = fs.readFileSync(0, "utf8").trim();
    return raw ? JSON.parse(raw) : {};
  } catch {
    return {};
  }
}

export function extractWrittenPaths(toolName, toolArgs = {}) {
  const paths = [];
  const collectFromObj = (obj) => {
    if (!obj || typeof obj !== "object") return;
    const single = obj.Path || obj.TargetFile || obj.FilePath || obj.path;
    if (single) paths.push(String(single));
    if (Array.isArray(obj.edits)) {
      for (const ed of obj.edits) {
        if (ed && ed.path) paths.push(String(ed.path));
      }
    }
  };

  collectFromObj(toolArgs);
  if (String(toolName || "").toLowerCase() === "call_mcp_tool" && toolArgs.Arguments) {
    collectFromObj(toolArgs.Arguments);
  }

  return Array.from(new Set(paths));
}

const isCli = process.argv[1] && path.resolve(process.argv[1]) === path.resolve(fileURLToPath(import.meta.url));
if (isCli) {
  try {
    const payload = readStdinJson();
    const toolCall = payload.toolCall || {};
    const toolName = String(toolCall.name || "").toLowerCase();
    const args = toolCall.args || {};
    const repoRoot = resolveRepoRoot(payload.cwd || process.cwd());

    const targets = extractWrittenPaths(toolName, args);
    if (targets.length > 0) {
      stripBomFiles(repoRoot, targets);
    }
  } catch (err) {
    process.stderr.write(`[AgyQuota PostWriteUTF8 Error] ${err instanceof Error ? err.message : String(err)}\n`);
  }

  console.log("{}");
}
