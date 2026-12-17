"""Tu dong tang version theo SemVer (auto/patch/minor/major) va cap nhat CHANGELOG.md."""
import argparse
from datetime import date
import os
import re
import subprocess
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VER_RE = re.compile(r'^(APP_VERSION\s*=\s*")(\d+\.\d+\.\d+)(").*$', re.M)


def read_version(agy_path):
    with open(agy_path, encoding="utf-8") as f:
        m = VER_RE.search(f.read())
    if not m:
        raise ValueError("Khong tim thay APP_VERSION hop le trong app/agyquota.py")
    return m.group(2)


def infer_part(commits):
    for c in commits:
        if "BREAKING CHANGE" in c or re.match(r"^[a-z]+(\([^)]+\))?!:", c):
            return "major"
    for c in commits:
        if re.match(r"^feat(\([^)]+\))?:", c):
            return "minor"
    return "patch"


def next_version(current, part):
    m = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", current.strip())
    if not m:
        raise ValueError(f"Version khong hop le: {current}")
    major, minor, patch = map(int, m.groups())
    if part == "patch":
        return f"{major}.{minor}.{patch + 1}"
    if part == "minor":
        return f"{major}.{minor + 1}.0"
    if part == "major":
        return f"{major + 1}.0.0"
    raise ValueError(f"Loai tang version khong hop le: {part}")


def git_breaking_since(tag, root=BASE):
    """True nếu có commit kể từ tag mang footer BREAKING CHANGE (subject không chứa footer)."""
    try:
        r = subprocess.run(
            ["git", "log", f"{tag}..HEAD", "--pretty=format:%B"],
            cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        return r.returncode == 0 and re.search(r"^BREAKING[ -]CHANGE:", r.stdout, re.M) is not None
    except OSError:
        return False


def git_changes_since(tag, root=BASE):
    try:
        r = subprocess.run(
            ["git", "log", f"{tag}..HEAD", "--pretty=format:%s"],
            cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        if r.returncode != 0:
            return ["Cập nhật và cải thiện độ ổn định."]
        lines = [
            ln.strip() for ln in r.stdout.splitlines()
            if ln.strip() and not ln.startswith(("Merge ", "Release v"))
        ]
        return lines or ["Cập nhật và cải thiện độ ổn định."]
    except OSError:
        return ["Cập nhật và cải thiện độ ổn định."]


def insert_changelog(text, new_ver, date_str, items):
    bullets = "\n".join(f"- {it}" for it in items)
    section = (
        f"## [{new_ver}] - {date_str}\n\n"
        f"### Thay đổi\n{bullets}\n\n"
        f"### Hướng dẫn sử dụng nhanh\n"
        f"1. Tải `AgyQuota-v{new_ver}-win.zip` và giải nén vào một thư mục.\n"
        f"2. Nhấp đúp **`AgyQuota.exe`** (yêu cầu Windows 10/11, Python 3.10+, CLI `agy`)."
    )
    m = re.search(r"^## \[?", text, re.M)
    if m:
        return text[:m.start()] + section + "\n\n" + text[m.start():]
    sep = "\n\n" if text.strip() else ""
    return text.rstrip() + sep + section + "\n"


def bump(part, notes=None, root=BASE):
    agy_path = os.path.join(root, "app", "agyquota.py")
    cl_path = os.path.join(root, "CHANGELOG.md")
    old_ver = read_version(agy_path)
    items = [n.strip() for n in notes if n.strip()] if notes else git_changes_since(f"v{old_ver}", root)
    if part != "auto":
        resolved_part = part
    elif not notes and git_breaking_since(f"v{old_ver}", root):
        resolved_part = "major"
    else:
        resolved_part = infer_part(items)
    new_ver = next_version(old_ver, resolved_part)

    with open(agy_path, encoding="utf-8") as f:
        src = f.read()
    updated = VER_RE.sub(rf"\g<1>{new_ver}\g<3>", src, count=1)
    with open(agy_path, "w", encoding="utf-8") as f:
        f.write(updated)

    cl_text = open(cl_path, encoding="utf-8").read() if os.path.exists(cl_path) else "# Changelog\n"
    with open(cl_path, "w", encoding="utf-8") as f:
        f.write(insert_changelog(cl_text, new_ver, date.today().isoformat(), items))

    return old_ver, new_ver


def main(argv=None):
    p = argparse.ArgumentParser(description="Tu dong tang version SemVer cho Agy Quota.")
    p.add_argument("part", choices=("auto", "patch", "minor", "major"), help="Muc tang version")
    p.add_argument("--note", action="append", help="Ghi chu thay doi (co the truyen nhieu lan)")
    p.add_argument("--tag", action="store_true", help="Commit app/agyquota.py + CHANGELOG.md va tao tag")
    p.add_argument("--push", action="store_true", help="Tu dong commit, tag va push len origin main")
    args = p.parse_args(argv)

    old_ver, new_ver = bump(args.part, args.note)
    print(f"Bumped {old_ver} -> {new_ver}")
    if args.tag or args.push:
        subprocess.run(["git", "add", "app/agyquota.py", "CHANGELOG.md"], cwd=BASE, check=True)
        subprocess.run(["git", "commit", "-m", f"Release v{new_ver}"], cwd=BASE, check=True)
        subprocess.run(["git", "tag", "-a", f"v{new_ver}", "-m", f"Release v{new_ver}"], cwd=BASE, check=True)
    if args.push:
        subprocess.run(["git", "push", "origin", "main"], cwd=BASE, check=True)
        subprocess.run(["git", "push", "origin", f"v{new_ver}"], cwd=BASE, check=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
