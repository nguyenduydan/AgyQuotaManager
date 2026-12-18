"""Kiểm tra, tải và áp dụng bản cập nhật từ GitHub Releases."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any, Callable, Optional
from urllib.parse import urlparse
import urllib.error
import urllib.request
import zipfile

from core.agy_cli import hidden_startupinfo
from core.config import (
    AppConfig,
    ErrorLogger,
    NO_WINDOW,
    SettingsStore,
    UPDATE_API,
    UPDATE_CHECK_INTERVAL,
    UPDATE_MAX_BYTES,
    UPDATE_RELEASES_URL,
    UPDATE_SSE_COOLDOWN,
    UPDATE_SSE_URL,
    pythonw_exe,
)


def ver_tuple(v: Any) -> tuple[int, ...]:
    """Chuyển chuỗi SemVer thành tuple số nguyên để so sánh."""
    s = str(v or "").strip().lstrip("vV").split("-", 1)[0].split("+", 1)[0]
    if not s:
        return (0,)
    parts = []
    for p in s.split("."):
        if not p.isdigit():
            return (0,)
        parts.append(int(p))
    return tuple(parts) or (0,)


def is_newer_version(latest: Any, current: str) -> bool:
    """Trả về True nếu latest mới hơn current."""
    return ver_tuple(latest) > ver_tuple(current)


UPDATE_MAX_UNCOMPRESSED_BYTES = 256 * 1024 * 1024
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _parse_sha256(raw: Any) -> str:
    """Trích xuất mã SHA-256 (64 ký tự hex) từ chuỗi 'sha256:...' hoặc hex thuần."""
    s = str(raw or "").strip().lower()
    if s.startswith("sha256:"):
        s = s[7:].strip()
    return s if SHA256_RE.match(s) else ""


def _parse_sha256sums(text: str, filename: str) -> str:
    """Tìm mã SHA-256 của filename trong nội dung file SHA256SUMS.txt."""
    target = os.path.basename(filename).lower()
    for line in (text or "").splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) != 2:
            continue
        digest = _parse_sha256(parts[0])
        name = parts[1].lstrip("*").strip()
        if digest and os.path.basename(name).lower() == target:
            return digest
    return ""


def is_trusted_update_url(url: Any) -> bool:
    """Chỉ cho phép URL HTTPS thuộc github.com hoặc *.githubusercontent.com."""
    try:
        p = urlparse(str(url or ""))
        host = (p.hostname or "").lower()
        return p.scheme == "https" and (host == "github.com" or host.endswith(".githubusercontent.com"))
    except Exception:
        return False


def extract_update_zip(zip_path: str, staging_dir: str) -> None:
    """Giải nén gói cập nhật an toàn (chống zip-slip, symlink, zip-bomb, bỏ qua data/ và log/)."""
    abs_stage = os.path.abspath(staging_dir)
    os.makedirs(abs_stage, exist_ok=True)
    total_uncompressed = 0
    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            if ((info.external_attr >> 16) & 0o170000) == 0o120000:
                raise ValueError("Gói cập nhật không hợp lệ (chứa symlink)")
            total_uncompressed += max(0, int(info.file_size))
            if total_uncompressed > UPDATE_MAX_UNCOMPRESSED_BYTES:
                raise ValueError("Gói cập nhật vượt quá kích thước giải nén cho phép")
            norm = info.filename.replace("\\", "/").lstrip("/")
            if not norm or norm.endswith("/"):
                continue
            parts = [p for p in norm.split("/") if p]
            if not parts or ".." in parts or ":" in parts[0] or Path(norm).is_absolute():
                raise ValueError("Gói cập nhật không hợp lệ")
            if parts[0].lower() in ("data", "log"):
                continue
            dst = os.path.abspath(os.path.join(abs_stage, *parts))
            if not (dst == abs_stage or dst.startswith(abs_stage + os.sep)):
                raise ValueError("Gói cập nhật không hợp lệ")
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            copied = 0
            with zf.open(info, "r") as src, open(dst, "wb") as out:
                while True:
                    buf = src.read(65536)
                    if not buf:
                        break
                    copied += len(buf)
                    if total_uncompressed - max(0, int(info.file_size)) + copied > UPDATE_MAX_UNCOMPRESSED_BYTES:
                        raise ValueError("Gói cập nhật vượt quá kích thước giải nén cho phép")
                    out.write(buf)
    if not os.path.isfile(os.path.join(abs_stage, "app", "agyquota.py")):
        raise ValueError("Gói cập nhật thiếu app/agyquota.py")


def apply_staged_files(staging_dir: str, root_dir: str, retries: int = 15, delay: float = 0.3) -> None:
    """Sao chép các file đã giải nén vào thư mục gốc, bảo toàn data/ và log/, tự rollback nếu lỗi."""
    abs_stage = os.path.abspath(staging_dir)
    abs_root = os.path.abspath(root_dir)
    bak_dir = tempfile.mkdtemp(prefix="agyquota-bak-")
    backed_up: list[tuple[str, str]] = []
    created_new: list[str] = []
    try:
        for cur, _, files in os.walk(abs_stage):
            rel_dir = os.path.relpath(cur, abs_stage)
            top = "" if rel_dir == "." else rel_dir.split(os.sep)[0].lower()
            if top in ("data", "log"):
                continue
            for name in files:
                src = os.path.join(cur, name)
                rel_file = name if rel_dir == "." else os.path.join(rel_dir, name)
                dst = os.path.join(abs_root, rel_file)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                if os.path.exists(dst):
                    bak = os.path.join(bak_dir, rel_file)
                    os.makedirs(os.path.dirname(bak), exist_ok=True)
                    shutil.copy2(dst, bak)
                    backed_up.append((bak, dst))
                else:
                    created_new.append(dst)
                for attempt in range(retries):
                    try:
                        shutil.copy2(src, dst)
                        break
                    except (PermissionError, OSError):
                        if attempt == retries - 1:
                            raise
                        time.sleep(delay)
    except Exception:
        for p in created_new:
            try:
                if os.path.exists(p):
                    os.unlink(p)
            except OSError:
                pass
        for bak, dst in backed_up:
            try:
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(bak, dst)
            except OSError:
                pass
        raise
    finally:
        shutil.rmtree(bak_dir, ignore_errors=True)


class UpdateService:
    """Quản lý vòng đời kiểm tra, tải về và áp dụng bản cập nhật."""

    def __init__(
        self,
        config: AppConfig,
        settings: SettingsStore,
        logger: ErrorLogger,
        on_notify: Optional[Callable[[str, str], None]] = None,
        on_shutdown: Optional[Callable[[], None]] = None,
    ) -> None:
        self.config = config
        self.settings = settings
        self.logger = logger
        self.on_notify = on_notify
        self.on_shutdown = on_shutdown
        self._lock = threading.RLock()  # check()/start() gọi get_status() khi đang giữ lock
        self.wake_event = threading.Event()
        self._notified_ver: Optional[str] = None
        self._etag: Optional[str] = None
        self._last_sse_wake: float = 0.0
        self.state: dict[str, Any] = {
            "state": "idle",
            "latest": None,
            "available": False,
            "url": UPDATE_RELEASES_URL,
            "asset_url": "",
            "asset_name": "",
            "asset_sha256": "",
            "checksum_url": "",
            "notes": "",
            "checked": 0.0,
            "error": None,
        }

    def get_status(self) -> dict[str, Any]:
        """Trả về trạng thái cập nhật công khai cho UI."""
        with self._lock:
            res = dict(self.state)
            res["can_apply"] = bool(res.get("asset_url"))
            res.pop("asset_url", None)
            res.pop("asset_sha256", None)
            res.pop("checksum_url", None)
            return res

    def load_pending_error(self) -> Optional[str]:
        """Đọc lỗi cập nhật từ lần khởi động trước (nếu có) rồi xóa file tạm."""
        err_file = os.path.join(self.config.data_dir, "update_error.json")
        if not os.path.exists(err_file):
            return None
        msg = None
        try:
            with open(err_file, "r", encoding="utf-8") as f:
                info = json.load(f)
            msg = str(info.get("error") or "").strip() or "Cập nhật không thành công"
            ver = str(info.get("version") or "").strip()
            with self._lock:
                self.state["state"] = "error"
                self.state["error"] = msg
                if ver and not self.state.get("latest"):
                    self.state["latest"] = ver
        except Exception as e:
            self.logger.write(f"load_pending_error: {e}")
        finally:
            try:
                os.unlink(err_file)
            except OSError:
                pass
        return msg

    def check(self, manual: bool = False) -> dict[str, Any]:
        """Kiểm tra bản phát hành mới nhất từ GitHub."""
        with self._lock:
            if self.state["state"] in ("downloading", "applying"):
                return self.get_status()
            prev_error = None if manual else (self.state["error"] if self.state["state"] == "error" else None)
            if manual:
                self.state["state"] = "checking"
                self.state["error"] = None
        should_auto = False
        notify_ver = None
        try:
            headers = {"User-Agent": f"AgyQuota/{self.config.app_version}", "Accept": "application/vnd.github+json"}
            if self._etag and not manual:
                headers["If-None-Match"] = self._etag
            req = urllib.request.Request(UPDATE_API, headers=headers)
            with urllib.request.urlopen(req, timeout=10) as r:
                etag = r.headers.get("ETag") if hasattr(r, "headers") and r.headers else None
                if etag:
                    self._etag = etag
                data = json.loads(r.read().decode("utf-8", errors="replace"))
            tag = str(data.get("tag_name") or "").strip()
            latest = tag.lstrip("vV")
            raw_url = str(data.get("html_url") or UPDATE_RELEASES_URL)
            html_url = raw_url if is_trusted_update_url(raw_url) else UPDATE_RELEASES_URL
            notes = str(data.get("body") or "").strip()[:1500]
            asset_url = ""
            asset_name = ""
            asset_sha256 = ""
            checksum_url = ""
            assets = data.get("assets") or []
            zips = [a for a in assets if isinstance(a, dict) and str(a.get("name") or "").lower().endswith(".zip")]
            win_zips = [a for a in zips if "win" in str(a.get("name") or "").lower()]
            chosen = (win_zips or zips or [None])[0]
            if chosen and is_trusted_update_url(chosen.get("browser_download_url")):
                asset_url = str(chosen["browser_download_url"])
                asset_name = str(chosen.get("name") or "")
                asset_sha256 = _parse_sha256(chosen.get("digest"))
            for a in assets:
                if isinstance(a, dict) and str(a.get("name") or "").upper() == "SHA256SUMS.TXT":
                    u = a.get("browser_download_url")
                    if is_trusted_update_url(u):
                        checksum_url = str(u)
                    break

            with self._lock:
                now = time.time()
                if latest and is_newer_version(latest, self.config.app_version):
                    self.state.update(
                        state="error" if prev_error else "available",
                        latest=latest,
                        available=True,
                        url=html_url,
                        asset_url=asset_url,
                        asset_name=asset_name,
                        asset_sha256=asset_sha256,
                        checksum_url=checksum_url,
                        notes=notes,
                        checked=now,
                        error=prev_error,
                    )
                    if self._notified_ver != latest:
                        self._notified_ver = latest
                        notify_ver = latest
                    if self.settings.app_prefs()["auto_update"] and asset_url and not prev_error:
                        should_auto = True
                else:
                    self.state.update(
                        state="up_to_date",
                        latest=latest or self.config.app_version,
                        available=False,
                        url=html_url,
                        asset_url="",
                        asset_name="",
                        asset_sha256="",
                        checksum_url="",
                        notes="",
                        checked=now,
                        error=None,
                    )
            if notify_ver and self.on_notify:
                self.on_notify("Có bản cập nhật mới", f"Agy Quota v{notify_ver} đã sẵn sàng.")
            if should_auto:
                self.start()
        except Exception as e:
            if isinstance(e, urllib.error.HTTPError):
                code = e.code
                e.close()
                if code == 304:
                    with self._lock:
                        self.state["checked"] = time.time()
                    return self.get_status()
            self.logger.write(f"check_update: {e}")
            with self._lock:
                if manual:
                    self.state["state"] = "error"
                    self.state["error"] = "Không thể kiểm tra cập nhật (kiểm tra kết nối mạng)"
                    self.state["checked"] = time.time()
                else:
                    self.state["state"] = "error" if self.state["error"] else ("available" if self.state["available"] else "idle")
        return self.get_status()

    def spawn_updater_and_exit(
        self,
        staging_dir: str,
        root_dir: Optional[str] = None,
        err_file: Optional[str] = None,
        target_ver: str = "",
    ) -> None:
        """Khởi chạy script apply_update.py ẩn để thay thế file và mở lại app."""
        root = root_dir or self.config.root_dir
        err_path = err_file or os.path.join(self.config.data_dir, "update_error.json")
        tmp_parent = os.path.dirname(os.path.abspath(staging_dir))
        script_path = os.path.join(tmp_parent, "apply_update.py")
        script_body = """import ctypes, json, os, shutil, subprocess, sys, time

pid = int(sys.argv[1])
stage = sys.argv[2]
root = sys.argv[3]
err_file = sys.argv[4]
target_ver = sys.argv[5] if len(sys.argv) > 5 else ""

if sys.platform == "win32":
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(0x00100000, False, pid)
    if h:
        k32.WaitForSingleObject(h, 15000)
        k32.CloseHandle(h)
else:
    for _ in range(50):
        try:
            os.kill(pid, 0)
            time.sleep(0.3)
        except OSError:
            break

failed_msg = None
bak_dir = os.path.join(os.path.dirname(stage), "backup")
backed_up = []
written_new = []
try:
    for cur, _, files in os.walk(stage):
        rel_dir = os.path.relpath(cur, stage)
        top = "" if rel_dir == "." else rel_dir.split(os.sep)[0].lower()
        if top in ("data", "log"):
            continue
        for name in files:
            src = os.path.join(cur, name)
            rel_file = name if rel_dir == "." else os.path.join(rel_dir, name)
            dst = os.path.join(root, rel_file)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if os.path.exists(dst):
                bak = os.path.join(bak_dir, rel_file)
                os.makedirs(os.path.dirname(bak), exist_ok=True)
                shutil.copy2(dst, bak)
                backed_up.append((bak, dst))
            else:
                written_new.append(dst)
            copied = False
            last_exc = None
            for attempt in range(20):
                try:
                    shutil.copy2(src, dst)
                    copied = True
                    break
                except (PermissionError, OSError) as exc:
                    last_exc = exc
                    time.sleep(0.3)
            if not copied:
                failed_msg = f"Không thể cập nhật {rel_file} (file đang được tiến trình khác sử dụng)"
                raise last_exc
except Exception as exc:
    for p in written_new:
        try:
            if os.path.exists(p):
                os.unlink(p)
        except OSError:
            pass
    for bak, dst in backed_up:
        try:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(bak, dst)
        except OSError:
            pass
    if not failed_msg:
        failed_msg = f"Lỗi cập nhật: {exc}"
    try:
        os.makedirs(os.path.dirname(err_file), exist_ok=True)
        with open(err_file, "w", encoding="utf-8") as ef:
            json.dump({"error": failed_msg, "version": target_ver, "ts": time.time()}, ef, ensure_ascii=False)
    except Exception:
        pass
    try:
        log_dir = os.path.join(root, "log")
        os.makedirs(log_dir, exist_ok=True)
        with open(os.path.join(log_dir, "error.txt"), "a", encoding="utf-8") as lf:
            lf.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] [updater] {failed_msg}: {exc}\\n")
    except Exception:
        pass
finally:
    shutil.rmtree(os.path.dirname(stage), ignore_errors=True)

exe_app = os.path.join(root, "AgyQuota.exe")
if os.path.exists(exe_app):
    cmd = [exe_app]
else:
    py = sys.executable
    pw = os.path.join(os.path.dirname(py), "pythonw.exe")
    cmd = [pw if os.path.exists(pw) else py, os.path.join(root, "app", "agyquota.py")]

flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
subprocess.Popen(cmd, cwd=root, stdin=subprocess.DEVNULL, creationflags=flags, close_fds=True)
"""
        with open(script_path, "w", encoding="utf-8") as f:
            f.write(script_body)
        subprocess.Popen(
            [pythonw_exe(), script_path, str(os.getpid()), staging_dir, root, err_path, str(target_ver or "")],
            cwd=tmp_parent,
            stdin=subprocess.DEVNULL,
            creationflags=NO_WINDOW,
            startupinfo=hidden_startupinfo(),
            close_fds=True,
        )

    def _run(self) -> None:
        tmp_dir = None
        try:
            with self._lock:
                asset_url = self.state.get("asset_url", "")
                asset_name = self.state.get("asset_name", "")
                expected_sha256 = self.state.get("asset_sha256", "")
                checksum_url = self.state.get("checksum_url", "")
                target_ver = self.state.get("latest") or ""
            if not is_trusted_update_url(asset_url):
                raise ValueError("Nguồn tải bản cập nhật không hợp lệ")
            try:
                with tempfile.NamedTemporaryFile(dir=self.config.root_dir, prefix=".agy-write-", delete=True):
                    pass
            except OSError:
                raise ValueError("Không có quyền ghi vào thư mục cài đặt — hãy cập nhật bằng bộ cài đặt")
            if not expected_sha256 and checksum_url and is_trusted_update_url(checksum_url) and asset_name:
                cs_req = urllib.request.Request(checksum_url, headers={"User-Agent": f"AgyQuota/{self.config.app_version}"})
                with urllib.request.urlopen(cs_req, timeout=15) as cr:
                    if hasattr(cr, "geturl") and not is_trusted_update_url(cr.geturl()):
                        raise ValueError("Chuyển hướng tải SHA256SUMS.txt không hợp lệ")
                    cs_text = cr.read(65536).decode("utf-8", errors="replace")
                expected_sha256 = _parse_sha256sums(cs_text, asset_name)
            if not expected_sha256:
                raise ValueError("Bản phát hành thiếu mã kiểm tra SHA-256 — từ chối cập nhật tự động")
            tmp_dir = tempfile.mkdtemp(prefix="agyquota-upd-")
            zip_path = os.path.join(tmp_dir, "update.zip")
            stage_dir = os.path.join(tmp_dir, "stage")
            req = urllib.request.Request(asset_url, headers={"User-Agent": f"AgyQuota/{self.config.app_version}"})
            total = 0
            h = hashlib.sha256()
            with urllib.request.urlopen(req, timeout=60) as r, open(zip_path, "wb") as out:
                if hasattr(r, "geturl") and not is_trusted_update_url(r.geturl()):
                    raise ValueError("Chuyển hướng tải bản cập nhật không hợp lệ")
                while True:
                    chunk = r.read(65536)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > UPDATE_MAX_BYTES:
                        raise ValueError("Gói cập nhật vượt quá kích thước cho phép")
                    h.update(chunk)
                    out.write(chunk)
            if h.hexdigest().lower() != expected_sha256:
                raise ValueError("Mã kiểm tra SHA-256 không khớp — gói cập nhật có thể đã bị thay đổi")
            extract_update_zip(zip_path, stage_dir)
            with self._lock:
                self.state["state"] = "applying"
            self.spawn_updater_and_exit(
                stage_dir,
                self.config.root_dir,
                os.path.join(self.config.data_dir, "update_error.json"),
                target_ver,
            )
            time.sleep(0.8)
            if self.on_shutdown:
                self.on_shutdown()
            os._exit(0)
        except Exception as e:
            if tmp_dir:
                shutil.rmtree(tmp_dir, ignore_errors=True)
            self.logger.write(f"_run_update: {e}", exc=e)
            with self._lock:
                self.state["state"] = "error"
                self.state["error"] = str(e)
            if self.on_notify:
                self.on_notify("Cập nhật thất bại", f"Không thể cập nhật: {e}")

    def start(self) -> dict[str, Any]:
        """Bắt đầu tải và cài đặt bản cập nhật ở luồng nền."""
        with self._lock:
            if self.state["state"] in ("downloading", "applying"):
                return self.get_status()
            if not self.state["available"] or not self.state["asset_url"]:
                raise ValueError("Chưa có gói cập nhật để cài đặt")
            self.state["state"] = "downloading"
            self.state["error"] = None
        threading.Thread(target=self._run, daemon=True).start()
        return self.get_status()

    def _handle_sse_payload(self, raw: str) -> bool:
        """Xác thực tín hiệu SSE từ ntfy.sh; chỉ đánh thức check() khi thấy SemVer mới hợp lệ và qua cooldown."""
        try:
            evt = json.loads(raw)
        except ValueError:
            return False
        if not isinstance(evt, dict) or evt.get("event") != "message":
            return False
        msg = str(evt.get("message") or "").strip()
        if not re.fullmatch(r"v?\d+(?:\.\d+)+", msg):
            return False
        if not is_newer_version(msg, self.config.app_version):
            return False
        now = time.time()
        if now - self._last_sse_wake < UPDATE_SSE_COOLDOWN:
            return False
        self._last_sse_wake = now
        self.wake_event.set()
        return True

    def _sse_loop(self) -> None:
        """Lắng nghe luồng SSE thụ động để phát hiện bản phát hành mới tức thì."""
        waits = (2, 5, 15, 30, 60)
        tries = 0
        while True:
            try:
                req = urllib.request.Request(
                    UPDATE_SSE_URL,
                    headers={"User-Agent": f"AgyQuota/{self.config.app_version}", "Accept": "text/event-stream"},
                )
                with urllib.request.urlopen(req, timeout=90) as r:
                    tries = 0
                    for raw_line in r:
                        line = raw_line.decode("utf-8", errors="replace").strip()
                        if line.startswith("data:"):
                            self._handle_sse_payload(line[5:].strip())
            except Exception:
                time.sleep(waits[min(tries, len(waits) - 1)])
                tries += 1

    def run_loop(self, pending_err: Optional[str] = None) -> None:
        """Vòng lặp kiểm tra cập nhật + luồng SSE tức thì."""
        if pending_err:
            time.sleep(2)
            if self.on_notify:
                self.on_notify("Cập nhật thất bại", pending_err)
        threading.Thread(target=self._sse_loop, daemon=True).start()
        self.wake_event.wait(5)
        while True:
            self.check(manual=False)
            self.wake_event.wait(UPDATE_CHECK_INTERVAL)
            self.wake_event.clear()
