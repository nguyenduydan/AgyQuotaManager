"""Dev daemon: chạy AgyQuota không khóa AgyQuota.exe, tự restart khi sửa .py và tự build khi sửa launcher.cs."""
import os
import subprocess
import sys
import time
from typing import Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_release


def _py_snapshot() -> dict[str, float]:
    files = [os.path.join(ROOT, "app", "agyquota.py")]
    core_dir = os.path.join(ROOT, "app", "core")
    if os.path.isdir(core_dir):
        files.extend(os.path.join(core_dir, f) for f in os.listdir(core_dir) if f.endswith(".py"))
    return {p: os.path.getmtime(p) for p in files if os.path.exists(p)}


def _cs_mtime() -> float:
    p = os.path.join(ROOT, "scripts", "launcher.cs")
    return os.path.getmtime(p) if os.path.exists(p) else 0.0


def _stop(proc: Optional[subprocess.Popen]) -> None:
    if not proc or proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=3)


def _start(extra_args: list[str]) -> subprocess.Popen:
    env = {**os.environ, "AGYQUOTA_DEV": "1"}
    cmd = [sys.executable, os.path.join(ROOT, "app", "agyquota.py"), *extra_args]
    return subprocess.Popen(cmd, cwd=ROOT, env=env)


def main() -> int:
    py_snap = _py_snapshot()
    cs_mt = _cs_mtime()
    proc = _start(sys.argv[1:])
    print("[dev] AgyQuota dang chay (AGYQUOTA_DEV=1). Nhan Ctrl+C de dung.")
    try:
        while True:
            time.sleep(1.0)
            cur_py = _py_snapshot()
            if cur_py != py_snap:
                py_snap = cur_py
                print("[dev] Phat hien thay doi Python -> khoi dong lai backend...")
                _stop(proc)
                args = sys.argv[1:] if "--no-window" in sys.argv[1:] else [*sys.argv[1:], "--no-window"]
                proc = _start(args)
            cur_cs = _cs_mtime()
            if cur_cs != cs_mt:
                cs_mt = cur_cs
                print("[dev] Phat hien thay doi launcher.cs -> bien dich lai AgyQuota.exe...")
                try:
                    out = build_release.build_exe()
                    print(f"[dev] Da build xong: {out}")
                except Exception as e:
                    print(f"[dev] Loi build AgyQuota.exe: {e}")
    except KeyboardInterrupt:
        print("\n[dev] Dang dung AgyQuota...")
        _stop(proc)
        return 0


if __name__ == "__main__":
    sys.exit(main())
