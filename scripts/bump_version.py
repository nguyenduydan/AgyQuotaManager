"""Tu dong tang version theo SemVer (auto/patch/minor/major) va cap nhat CHANGELOG.md."""
import argparse
from datetime import date
import os
import re
import subprocess
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VER_RE = re.compile(r'^(APP_VERSION\s*=\s*")(\d+\.\d+\.\d+)(").*$', re.M)
CC_RE = re.compile(r"^([a-z]+)(?:\(([^)]+)\))?(!)?:\s*(.+)$")
DEFAULT_REPO = "nguyenduydan/AgyQuotaManager"


def read_version(agy_path):
    with open(agy_path, encoding="utf-8") as f:
        m = VER_RE.search(f.read())
    if not m:
        raise ValueError("Khong tim thay APP_VERSION hop le trong app/agyquota.py")
    return m.group(2)


def infer_part(commits):
    for c in commits:
        if re.match(r"^[a-z]+(\([^)]+\))?!:", c):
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
        return [
            ln.strip() for ln in r.stdout.splitlines()
            if ln.strip() and not ln.strip().startswith(("Merge ", "Release v", "chore(release):"))
        ]
    except OSError:
        return ["Cập nhật và cải thiện độ ổn định."]


def _format_changelog_sections(items):
    """Phân nhóm Conventional Commits theo chuẩn Keep a Changelog và lọc commit nội bộ."""
    groups = {"feat": [], "security": [], "fix": [], "perf": [], "other": []}
    for raw in items:
        s = raw.strip()
        m = CC_RE.match(s)
        if not m:
            groups["other"].append(s)
            continue
        typ, scope, _bang, desc = m.groups()
        sc = (scope or "").strip().lower()
        if typ in ("ci", "test", "chore", "build", "style", "docs") or (typ == "fix" and sc in ("test", "ci")):
            continue
        line = f"**{scope}:** {desc}" if scope else desc
        if sc == "security":
            groups["security"].append(line)
        elif typ in ("feat", "fix", "perf"):
            groups[typ].append(line)
        else:
            groups["other"].append(line)

    labels = [
        ("feat", "### Tính năng mới"),
        ("security", "### Bảo mật"),
        ("fix", "### Sửa lỗi"),
        ("perf", "### Hiệu năng"),
        ("other", "### Thay đổi khác"),
    ]
    blocks = [
        f"{title}\n" + "\n".join(f"- {it}" for it in groups[key])
        for key, title in labels if groups[key]
    ]
    if not blocks:
        blocks = ["### Thay đổi khác\n- Cải thiện độ ổn định và bảo trì nội bộ."]
    return "\n\n".join(blocks)


def insert_changelog(text, new_ver, date_str, items, old_ver=None, repo=DEFAULT_REPO):
    section = f"## [{new_ver}] - {date_str}\n\n{_format_changelog_sections(items)}"
    unrel = re.search(r"^## \[Unreleased\][^\n]*\n", text, re.M)
    if unrel:
        pos = unrel.end()
        after = text[pos:].lstrip("\r\n")
        out = text[:pos] + "\n" + section + ("\n\n" + after if after else "\n")
    else:
        m = re.search(r"^## \[?", text, re.M)
        if m:
            out = text[:m.start()] + section + "\n\n" + text[m.start():]
        else:
            sep = "\n\n" if text.strip() else ""
            out = text.rstrip() + sep + section + "\n"

    if old_ver and repo:
        unrel_link = f"[Unreleased]: https://github.com/{repo}/compare/v{new_ver}...HEAD"
        ver_link = f"[{new_ver}]: https://github.com/{repo}/compare/v{old_ver}...v{new_ver}"
        out = re.sub(r"^\[Unreleased\]:.*\n?", "", out, flags=re.M).rstrip() + "\n"
        if re.search(r"^\[[^\]]+\]:\s*https://", out, re.M):
            first_link = re.search(r"^\[[^\]]+\]:\s*https://", out, re.M)
            out = out[:first_link.start()] + f"{unrel_link}\n{ver_link}\n" + out[first_link.start():]
        else:
            out += f"\n{unrel_link}\n{ver_link}\n"
    return out


def bump(part, notes=None, root=BASE, write_changelog=True):
    agy_path = os.path.join(root, "app", "agyquota.py")
    cl_path = os.path.join(root, "CHANGELOG.md")
    old_ver = read_version(agy_path)
    items = [n.strip() for n in notes if n.strip()] if notes else git_changes_since(f"v{old_ver}", root)
    if not items:
        raise ValueError(f"Không có commit mới nào kể từ v{old_ver}")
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

    if write_changelog:
        cl_text = open(cl_path, encoding="utf-8").read() if os.path.exists(cl_path) else "# Changelog\n"
        with open(cl_path, "w", encoding="utf-8") as f:
            f.write(insert_changelog(cl_text, new_ver, date.today().isoformat(), items, old_ver=old_ver))

    return old_ver, new_ver


def main(argv=None):
    p = argparse.ArgumentParser(description="Tu dong tang version SemVer cho Agy Quota.")
    p.add_argument("part", choices=("auto", "patch", "minor", "major"), help="Muc tang version")
    p.add_argument("--note", action="append", help="Ghi chu thay doi (co the truyen nhieu lan)")
    p.add_argument("--tag", action="store_true", help="Commit app/agyquota.py + CHANGELOG.md va tao tag")
    p.add_argument("--push", action="store_true", help="Tu dong commit, tag va push len origin main")
    p.add_argument("--allow-dirty", action="store_true", help="Bo qua kiem tra nhanh main / working tree sach")
    p.add_argument("--no-changelog", action="store_true", help="Chi cap nhat APP_VERSION, de git-cliff sinh CHANGELOG.md")
    args = p.parse_args(argv)

    if args.push and not args.allow_dirty:
        br = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=BASE, capture_output=True, text=True)
        if br.returncode != 0 or br.stdout.strip() != "main":
            raise RuntimeError("Chi duoc --push tu nhanh 'main'")
        st = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=BASE, capture_output=True, text=True)
        if st.stdout.strip():
            raise RuntimeError("Working tree dang ban — hay commit hoac stash truoc khi --push")

    old_ver, new_ver = bump(args.part, args.note, write_changelog=not args.no_changelog)
    print(f"Bumped {old_ver} -> {new_ver}")
    if args.tag or args.push:
        subprocess.run(["git", "add", "app/agyquota.py", "CHANGELOG.md"], cwd=BASE, check=True)
        subprocess.run(["git", "commit", "-m", f"chore(release): v{new_ver}"], cwd=BASE, check=True)
        subprocess.run(["git", "tag", "-a", f"v{new_ver}", "-m", f"Release v{new_ver}"], cwd=BASE, check=True)
    if args.push:
        subprocess.run(["git", "push", "origin", "main"], cwd=BASE, check=True)
        subprocess.run(["git", "push", "origin", f"v{new_ver}"], cwd=BASE, check=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
