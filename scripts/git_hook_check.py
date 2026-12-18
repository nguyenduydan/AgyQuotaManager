"""Git hooks helper: kiểm tra pre-commit (UTF-8, syntax, rules diff) và commit-msg."""
import pathlib
import py_compile
import re
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
TEXT_SUFFIXES = (".py", ".html", ".js", ".css", ".yml", ".yaml", ".iss", ".cs", ".md", ".json", ".mjs")
CONVENTIONAL_RE = re.compile(
    r"^(feat|fix|perf|refactor|ci|docs|test|chore|build|style)(\([a-z0-9_-]+\))?!?: .+"
)


def get_staged_files() -> list[pathlib.Path]:
    out = subprocess.check_output(
        ["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR"],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
    )
    paths = []
    for line in out.splitlines():
        rel = line.strip()
        if not rel:
            continue
        p = ROOT / rel
        if p.is_file():
            paths.append(p)
    return paths


def check_utf8_no_bom(paths: list[pathlib.Path]) -> list[str]:
    bad = []
    for p in paths:
        if p.suffix.lower() not in TEXT_SUFFIXES and ".githooks" not in p.parts:
            continue
        data = p.read_bytes()
        if data.startswith(b"\xef\xbb\xbf"):
            bad.append(f"{p.relative_to(ROOT)} (có UTF-8 BOM)")
            continue
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            bad.append(f"{p.relative_to(ROOT)} (không phải UTF-8)")
    return bad


def run_pre_commit() -> int:
    staged = get_staged_files()
    if not staged:
        print("[hook] Không có file staged, bỏ qua.")
        return 0

    bad_utf8 = check_utf8_no_bom(staged)
    if bad_utf8:
        print("[pre-commit] LỖI UTF-8 / BOM:")
        for item in bad_utf8:
            print(f"  - {item}")
        return 1

    py_files = [p for p in staged if p.suffix.lower() == ".py"]
    for p in py_files:
        try:
            py_compile.compile(str(p), doraise=True)
        except py_compile.PyCompileError as exc:
            print(f"[pre-commit] LỖI cú pháp Python ở {p.relative_to(ROOT)}: {exc}")
            return 1

    node_bin = shutil.which("node")
    js_files = [p for p in staged if p.suffix.lower() == ".js" and "app/web/js" in p.as_posix()]
    if js_files and node_bin:
        for p in js_files:
            res = subprocess.run([node_bin, "--input-type=module", "--check"], input=p.read_bytes())
            if res.returncode != 0:
                print(f"[pre-commit] LỖI cú pháp ES Module ở {p.relative_to(ROOT)}")
                return res.returncode

    rules_script = ROOT / ".agents" / "scripts" / "check-rules-diff.mjs"
    if rules_script.is_file() and node_bin:
        res = subprocess.run([node_bin, str(rules_script)], cwd=ROOT)
        if res.returncode != 0:
            return res.returncode

    print(f"[pre-commit] OK ({len(staged)} file staged sạch sẽ).")
    return 0


def validate_commit_message(raw_text: str) -> tuple[bool, str]:
    first_line = ""
    for line in raw_text.splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            first_line = stripped
            break
    if not first_line:
        return False, ""
    ok = bool(CONVENTIONAL_RE.match(first_line)) or first_line.startswith(("Merge ", "Release v"))
    return ok, first_line


def run_commit_msg(msg_file: str) -> int:
    text = pathlib.Path(msg_file).read_text(encoding="utf-8")
    ok, subject = validate_commit_message(text)
    if ok:
        return 0
    print(f"[commit-msg] LỖI: Commit message không đúng chuẩn Conventional Commits: '{subject}'")
    print("  Định dạng đúng: <type>(<scope>): <mô tả ngắn>")
    print("  Ví dụ: feat(ui): làm mượt animation filter card")
    print("         fix(server): chặn path traversal khi đọc asset")
    return 1


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = argv if argv is not None else sys.argv[1:]
    if not args:
        print("Usage: python scripts/git_hook_check.py <pre-commit|commit-msg <file>>")
        return 2
    if args[0] == "pre-commit":
        return run_pre_commit()
    if args[0] == "commit-msg" and len(args) >= 2:
        return run_commit_msg(args[1])
    print("Lệnh không hợp lệ.")
    return 2


if __name__ == "__main__":
    sys.exit(main())
