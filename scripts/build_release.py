"""Dong goi ban release sach (khong kem thu muc data/ ca nhan)."""
import hashlib
import io
import os
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, "app"))

from agyquota import APP_VERSION, ensure_icon

WV2_VERSION = "1.0.2903.40"
WV2_DIR = os.path.join(BASE, "app", "webview2")
WV2_FILES = {
    "lib/net462/Microsoft.Web.WebView2.Core.dll": "Microsoft.Web.WebView2.Core.dll",
    "lib/net462/Microsoft.Web.WebView2.WinForms.dll": "Microsoft.Web.WebView2.WinForms.dll",
    "runtimes/win-x64/native/WebView2Loader.dll": "WebView2Loader.dll",
}

RELEASE_FILES = (
    "AgyQuota.exe",
    "README.md",
    os.path.join("app", "agyquota.py"),
    os.path.join("app", "webview2", "Microsoft.Web.WebView2.Core.dll"),
    os.path.join("app", "webview2", "Microsoft.Web.WebView2.WinForms.dll"),
    os.path.join("app", "webview2", "WebView2Loader.dll"),
)


def release_files(root=BASE):
    web_dir = os.path.join(root, "app", "web")
    web_files = []
    if os.path.isdir(web_dir):
        for cur, _dirs, names in os.walk(web_dir):
            for name in names:
                if os.path.splitext(name)[1].lower() in (".html", ".css", ".js", ".svg"):
                    web_files.append(os.path.relpath(os.path.join(cur, name), root))
    core_dir = os.path.join(root, "app", "core")
    core_py = sorted(
        os.path.join("app", "core", name)
        for name in os.listdir(core_dir)
        if name.endswith(".py")
    ) if os.path.isdir(core_dir) else []
    return list(RELEASE_FILES) + sorted(web_files) + core_py


def ensure_webview2():
    if all(os.path.exists(os.path.join(WV2_DIR, name)) for name in WV2_FILES.values()):
        return WV2_DIR
    os.makedirs(WV2_DIR, exist_ok=True)
    url = f"https://www.nuget.org/api/v2/package/Microsoft.Web.WebView2/{WV2_VERSION}"
    with urllib.request.urlopen(url, timeout=60) as r:
        data = r.read()
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        for src, dst_name in WV2_FILES.items():
            with open(os.path.join(WV2_DIR, dst_name), "wb") as f:
                f.write(zf.read(src))
    return WV2_DIR


def _find_csc():
    win = os.environ.get("WINDIR", r"C:\Windows")
    for fw in ("Framework64", "Framework"):
        p = os.path.join(win, "Microsoft.NET", fw, "v4.0.30319", "csc.exe")
        if os.path.exists(p):
            return p
    raise FileNotFoundError("Khong tim thay csc.exe (.NET Framework 4.x)")


def build_exe(out_path=None, icon_path=None):
    out_path = out_path or os.path.join(BASE, "AgyQuota.exe")
    cs = os.path.join(BASE, "scripts", "launcher.cs")
    ico = ensure_icon(icon_path) if icon_path else ensure_icon()
    wv2 = ensure_webview2()
    csc = _find_csc()
    asm_ver = ".".join((APP_VERSION.split(".") + ["0", "0", "0"])[:3]) + ".0"
    asm_info = (
        "using System.Reflection;\n"
        '[assembly: AssemblyTitle("Agy Quota")]\n'
        '[assembly: AssemblyProduct("Agy Quota")]\n'
        f'[assembly: AssemblyVersion("{asm_ver}")]\n'
        f'[assembly: AssemblyFileVersion("{asm_ver}")]\n'
    )
    tf = tempfile.NamedTemporaryFile("w", suffix=".cs", delete=False, encoding="utf-8")
    try:
        tf.write(asm_info)
        tf.close()
        cmd = [
            csc, "/nologo", "/target:winexe", "/platform:x64", "/optimize+", f"/win32icon:{ico}",
            "/reference:System.Drawing.dll",
            "/reference:System.Windows.Forms.dll",
            f"/reference:{os.path.join(wv2, 'Microsoft.Web.WebView2.Core.dll')}",
            f"/reference:{os.path.join(wv2, 'Microsoft.Web.WebView2.WinForms.dll')}",
            f"/out:{out_path}", cs, tf.name,
        ]
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode != 0:
            raise RuntimeError((r.stdout + r.stderr).strip() or "Bien dich AgyQuota.exe that bai")
        return out_path
    finally:
        if os.path.exists(tf.name):
            os.unlink(tf.name)


def build_zip(out_dir=None, exe_path=None, icon_path=None):
    exe_path = exe_path or os.path.join(BASE, "AgyQuota.exe")
    cs_path = os.path.join(BASE, "scripts", "launcher.cs")
    if not os.path.exists(exe_path) or os.path.getmtime(exe_path) < os.path.getmtime(cs_path):
        build_exe(exe_path, icon_path=icon_path)
    out_dir = out_dir or os.path.join(BASE, "dist")
    os.makedirs(out_dir, exist_ok=True)
    zip_path = os.path.join(out_dir, f"AgyQuota-v{APP_VERSION}-win.zip")
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel in release_files():
            arc = rel.replace("\\", "/")
            src = exe_path if arc == "AgyQuota.exe" else os.path.join(BASE, rel)
            if not os.path.exists(src):
                raise FileNotFoundError(f"Thieu file release: {rel}")
            zf.write(src, arcname=arc)
    return zip_path


import shutil


def _find_iscc():
    found = shutil.which("iscc")
    if found:
        return found
    for base in (os.environ.get("ProgramFiles(x86)", ""), os.environ.get("ProgramFiles", ""), os.environ.get("LOCALAPPDATA", "")):
        if not base:
            continue
        p = os.path.join(base, "Inno Setup 6", "ISCC.exe")
        if os.path.exists(p):
            return p
    return None


def build_installer(out_dir=None, required=False):
    iscc = _find_iscc()
    if not iscc:
        if required:
            raise FileNotFoundError("Khong tim thay ISCC.exe (Inno Setup 6)")
        return None
    exe_path = os.path.join(BASE, "AgyQuota.exe")
    cs_path = os.path.join(BASE, "scripts", "launcher.cs")
    if not os.path.exists(exe_path) or os.path.getmtime(exe_path) < os.path.getmtime(cs_path):
        build_exe(exe_path)
    ensure_icon()
    out_dir = out_dir or os.path.join(BASE, "dist")
    os.makedirs(out_dir, exist_ok=True)
    iss_path = os.path.join(BASE, "scripts", "installer.iss")
    r = subprocess.run(
        [iscc, "/Q", f"/DAppVersion={APP_VERSION}", f"/O{out_dir}", iss_path],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if r.returncode != 0:
        raise RuntimeError((r.stdout + r.stderr).strip() or "Bien dich AgyQuota-Setup.exe that bai")
    setup_path = os.path.join(out_dir, "AgyQuota-Setup.exe")
    if not os.path.exists(setup_path):
        raise FileNotFoundError(f"Khong thay file installer: {setup_path}")
    return setup_path


def write_checksums(paths, out_dir=None):
    out_dir = out_dir or os.path.join(BASE, "dist")
    os.makedirs(out_dir, exist_ok=True)
    lines = []
    for p in paths:
        if not p or not os.path.exists(p):
            continue
        h = hashlib.sha256()
        with open(p, "rb") as f:
            while True:
                chunk = f.read(65536)
                if not chunk:
                    break
                h.update(chunk)
        lines.append(f"{h.hexdigest()}  {os.path.basename(p)}\n")
    sums_path = os.path.join(out_dir, "SHA256SUMS.txt")
    with open(sums_path, "w", encoding="utf-8") as f:
        f.writelines(lines)
    return sums_path


if __name__ == "__main__":
    require_installer = "--installer" in sys.argv[1:]
    e = build_exe()
    p = build_zip()
    print(f"Built {e} ({os.path.getsize(e)} bytes)")
    print(f"Created {p} ({os.path.getsize(p)} bytes)")
    s = build_installer(required=require_installer)
    if s:
        print(f"Created {s} ({os.path.getsize(s)} bytes)")
    else:
        print("Skipped installer (Inno Setup 6 ISCC.exe not found)")
    c = write_checksums([p, s])
    print(f"Created {c}")
