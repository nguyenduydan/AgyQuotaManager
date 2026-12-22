"""Cấu hình, ghi log lỗi và lưu trữ cài đặt cho AgyQuota."""
from dataclasses import dataclass
from datetime import datetime
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from typing import Any, Callable, Optional

SCHEMA_VERSION = 5
SOURCE_LABEL = {"antigravity": "IDE", "antigravity-cli": "CLI"}
DEFAULT_ACCOUNT = {"alias": "", "hidden": False}
EMAIL_RE = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
WARN_CHOICES = (0, 10, 15, 20)
UI_VIEWS = ("1", "2", "4", "6", "list", "tank")
UI_VIEW_DEFAULT = "4"
LEGACY_UI_VIEWS = {"focus": "1", "classic": "4", "10": "list"}
REFRESH_CHOICES = (0, 1, 2, 5, 10, 15, 30, 60)
REFRESH_DEFAULT = 5
AUTOSTART_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
AUTOSTART_NAME = "AgyQuota"
AGY_INSTALL_CMD = "irm https://antigravity.google/cli/install.ps1 | iex"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

UPDATE_REPO = "nguyenduydan/AgyQuotaManager"
UPDATE_API = f"https://api.github.com/repos/{UPDATE_REPO}/releases/latest"
UPDATE_RELEASES_URL = f"https://github.com/{UPDATE_REPO}/releases"
UPDATE_CHECK_INTERVAL = 6 * 3600
UPDATE_PUSH_TOPIC = "agyquota-nguyenduydan-releases-7b4f9c2a"
UPDATE_SSE_URL = f"https://ntfy.sh/{UPDATE_PUSH_TOPIC}/sse"
UPDATE_SSE_COOLDOWN = 60
UPDATE_MAX_BYTES = 64 * 1024 * 1024


def pythonw_exe() -> str:
    """Trả về đường dẫn pythonw.exe trên Windows nếu tồn tại."""
    if sys.platform == "win32":
        pw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        if os.path.exists(pw):
            return pw
    return sys.executable


@dataclass
class AppConfig:
    """Đường dẫn và hằng số cấu hình dùng chung trong ứng dụng."""

    base_dir: str
    root_dir: str
    data_dir: str
    db_path: str
    settings_path: str
    profiles_dir: str
    quota_cache_path: str
    app_icon_path: str
    log_dir: str
    app_log_path: str
    gemini_dir: str
    app_storage_path: str
    agy_default: str
    port: int = 8765
    app_version: str = "1.8.0"
    app_aumid: str = "AgyQuota.App"

    @classmethod
    def from_base(cls, base_dir: str, app_version: str = "1.8.0") -> "AppConfig":
        """Khởi tạo cấu hình từ thư mục app/ (tách biệt dữ liệu dev khi AGYQUOTA_DEV=1)."""
        base = os.path.abspath(base_dir)
        root = os.path.dirname(base)
        is_dev = os.environ.get("AGYQUOTA_DEV") == "1"
        data = os.path.join(root, "data-dev" if is_dev else "data")
        log_dir = os.path.join(root, "log-dev" if is_dev else "log")
        return cls(
            base_dir=base,
            root_dir=root,
            data_dir=data,
            db_path=os.path.join(data, "usage.db"),
            settings_path=os.path.join(data, "settings.json"),
            profiles_dir=os.path.join(data, "profiles"),
            quota_cache_path=os.path.join(data, "quota_cache.json"),
            app_icon_path=os.path.join(data, "app.ico"),
            log_dir=log_dir,
            app_log_path=os.path.join(log_dir, f"app_{datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}.log"),
            gemini_dir=os.path.join(os.path.expanduser("~"), ".gemini"),
            app_storage_path=os.path.join(os.environ.get("APPDATA", ""), "Antigravity", "app_storage.json"),
            agy_default=os.path.join(os.environ.get("LOCALAPPDATA", ""), "agy", "bin", "agy.exe"),
            port=8766 if is_dev else 8765,
            app_version=app_version,
        )


class ErrorLogger:
    """Ghi log theo ngày/phiên mở app ra thư mục log/ với xoay vòng và dọn file cũ."""

    def __init__(self, log_dir: str, app_log_path: str, max_files: int = 30, max_days: int = 14) -> None:
        self.log_dir = log_dir
        self.app_log_path = app_log_path
        self.max_files = max_files
        self.max_days = max_days
        self._pruned = False
        self._lock = threading.Lock()
        self._orig_sys_excepthook = sys.excepthook
        self._orig_threading_excepthook = getattr(threading, "excepthook", None)

    def _prune_old_logs(self) -> None:
        if self._pruned or not os.path.isdir(self.log_dir):
            return
        self._pruned = True
        cutoff = time.time() - self.max_days * 86400
        cur_name = os.path.basename(self.app_log_path)
        files: list[tuple[float, str]] = []
        try:
            for name in os.listdir(self.log_dir):
                if not (name.startswith("app_") and name.endswith(".log")) or name == cur_name:
                    continue
                p = os.path.join(self.log_dir, name)
                if not os.path.isfile(p):
                    continue
                mtime = os.path.getmtime(p)
                if mtime < cutoff:
                    os.unlink(p)
                else:
                    files.append((mtime, p))
            files.sort(reverse=True)
            for _, p in files[max(0, self.max_files - 1):]:
                os.unlink(p)
        except OSError:
            pass

    @staticmethod
    def _write_log_file(path: str, entry: str) -> None:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if os.path.exists(path) and os.path.getsize(path) > 524288:
            with open(path, "rb") as f:
                f.seek(-262144, os.SEEK_END)
                tail = f.read().decode("utf-8", "replace").splitlines(True)[1:]
            with open(path, "w", encoding="utf-8") as f:
                f.writelines(tail)
        with open(path, "a", encoding="utf-8") as f:
            f.write(entry)

    def write(self, msg: str, exc: Any = None, level: str = "ERROR", tag: str = "app") -> Optional[str]:
        """Ghi một dòng log kèm traceback (nếu có) và trả về đường dẫn file đã ghi."""
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        detail = ""
        if exc is True:
            tb = traceback.format_exc().strip()
            if tb and tb != "NoneType: None":
                detail = "\n" + tb
        elif isinstance(exc, BaseException):
            tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__)).strip()
            if tb:
                detail = "\n" + tb
        prefix = f"[{ts}] [{tag}]" if level == "ERROR" else f"[{ts}] [{level}] [{tag}]"
        entry = f"{prefix} {msg}{detail}\n"
        fallback_name = os.path.basename(self.app_log_path) or "error.txt"
        fallback = os.path.join(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir(), "AgyQuota", "log", fallback_name)
        with self._lock:
            self._prune_old_logs()
            for path in (self.app_log_path, fallback):
                try:
                    self._write_log_file(path, entry)
                    return path
                except OSError:
                    continue
        return None

    def install_hooks(self) -> None:
        """Gắn excepthook toàn cục cho main thread và worker threads."""
        def _sys_hook(exc_type, exc_value, exc_tb):
            if not issubclass(exc_type, KeyboardInterrupt):
                self.write(f"Uncaught exception: {exc_value}", exc=exc_value)
            self._orig_sys_excepthook(exc_type, exc_value, exc_tb)

        def _thread_hook(args):
            if not issubclass(args.exc_type, SystemExit):
                tname = getattr(args.thread, "name", "thread")
                self.write(f"Uncaught thread exception ({tname}): {args.exc_value}", exc=args.exc_value)
            if self._orig_threading_excepthook:
                self._orig_threading_excepthook(args)

        sys.excepthook = _sys_hook
        if self._orig_threading_excepthook is not None:
            threading.excepthook = _thread_hook


class SettingsStore:
    """Quản lý đọc/ghi nguyên tử settings.json và autostart Windows."""

    def __init__(self, config: AppConfig, logger: ErrorLogger) -> None:
        self.config = config
        self.logger = logger
        self._lock = threading.Lock()

    def load(self) -> dict[str, Any]:
        """Đọc settings.json, luôn đảm bảo có khóa accounts là dict."""
        try:
            with open(self.config.settings_path, encoding="utf-8") as f:
                s = json.load(f)
            return s if isinstance(s.get("accounts"), dict) else {"accounts": {}}
        except (OSError, ValueError):
            return {"accounts": {}}

    def _write(self, data: dict[str, Any]) -> None:
        os.makedirs(os.path.dirname(self.config.settings_path), exist_ok=True)
        tmp = self.config.settings_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.config.settings_path)

    def update_account(self, email: str, **fields: Any) -> dict[str, Any]:
        """Cập nhật thiết lập cho một tài khoản cụ thể."""
        with self._lock:
            s = self.load()
            cur = {**DEFAULT_ACCOUNT, **s["accounts"].get(email, {}), **fields}
            s["accounts"][email] = cur
            self._write(s)
            return cur

    def save_account_settings(self, raw: dict[str, Any]) -> dict[str, Any]:
        """Lưu alias/trạng thái ẩn cho tài khoản từ UI."""
        email = str(raw.get("email", "")).strip().lower()[:200]
        if email and not EMAIL_RE.fullmatch(email):
            raise ValueError("Email không hợp lệ")
        fields: dict[str, Any] = {"hidden": bool(raw.get("hidden", False))}
        if "alias" in raw:
            fields["alias"] = str(raw["alias"]).strip()[:40]
        return self.update_account(email, **fields)

    def hidden_accounts(self) -> list[dict[str, str]]:
        """Danh sách tài khoản đang bị ẩn."""
        cfg = self.load()["accounts"]
        return [{"email": e, "alias": a.get("alias", "")} for e, a in sorted(cfg.items()) if a.get("hidden")]

    def refresh_minutes(self) -> int:
        """Chu kỳ làm mới quota (phút)."""
        v = self.load().get("refresh_minutes", REFRESH_DEFAULT)
        return v if v in REFRESH_CHOICES else REFRESH_DEFAULT

    def set_refresh_minutes(self, value: Any, on_change: Optional[Callable[[int], None]] = None) -> int:
        """Cập nhật chu kỳ làm mới quota và gọi callback nếu có."""
        v = int(value)
        if v not in REFRESH_CHOICES:
            raise ValueError("Thời gian làm mới không hợp lệ")
        with self._lock:
            s = self.load()
            s["refresh_minutes"] = v
            self._write(s)
        if on_change:
            on_change(v)
        return v

    def get_autostart(self) -> bool:
        """Kiểm tra trạng thái khởi động cùng Windows trong Registry."""
        if sys.platform != "win32":
            return False
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY, 0, winreg.KEY_READ) as k:
                winreg.QueryValueEx(k, AUTOSTART_NAME)
                return True
        except OSError:
            return False

    def launch_cmd(self, extra: str = "") -> str:
        """Tạo dòng lệnh khởi chạy AgyQuota (ưu tiên AgyQuota.exe)."""
        exe_app = os.path.join(self.config.root_dir, "AgyQuota.exe")
        if os.path.exists(exe_app):
            return f'"{exe_app}"' + (f" {extra}" if extra else "")
        script = os.path.join(self.config.base_dir, "agyquota.py")
        return f'"{pythonw_exe()}" "{script}"' + (f" {extra}" if extra else "")

    def set_autostart(self, enabled: bool) -> bool:
        """Bật/tắt khởi động cùng Windows."""
        if sys.platform != "win32":
            return False
        import winreg
        try:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY) as k:
                if enabled:
                    winreg.SetValueEx(k, AUTOSTART_NAME, 0, winreg.REG_SZ, self.launch_cmd("--no-window"))
                else:
                    try:
                        winreg.DeleteValue(k, AUTOSTART_NAME)
                    except FileNotFoundError:
                        pass
        except OSError as e:
            self.logger.write(f"autostart: {e}")
            raise ValueError("Không thể cập nhật Registry khởi động cùng Windows")
        return bool(enabled)

    def app_prefs(self) -> dict[str, Any]:
        """Trả về toàn bộ tùy chọn ứng dụng hiện tại."""
        s = self.load()
        rm = s.get("refresh_minutes", REFRESH_DEFAULT)
        nt = s.get("notify_threshold", 15)
        uv = str(s.get("ui_view", UI_VIEW_DEFAULT))
        uv = LEGACY_UI_VIEWS.get(uv, uv)
        return {
            "refresh_minutes": rm if rm in REFRESH_CHOICES else REFRESH_DEFAULT,
            "close_to_tray": bool(s.get("close_to_tray", True)),
            "notify_threshold": nt if nt in WARN_CHOICES else 15,
            "ui_view": uv if uv in UI_VIEWS else UI_VIEW_DEFAULT,
            "autostart": self.get_autostart(),
            "auto_update": bool(s.get("auto_update", False)),
        }

    def save_app_settings(
        self,
        raw: dict[str, Any],
        on_refresh_change: Optional[Callable[[int], None]] = None,
        on_auto_update: Optional[Callable[[], None]] = None,
    ) -> dict[str, Any]:
        """Xác thực và lưu cài đặt ứng dụng từ UI."""
        if not isinstance(raw, dict):
            raise ValueError("Dữ liệu không hợp lệ")
        if "refresh_minutes" in raw:
            self.set_refresh_minutes(raw["refresh_minutes"], on_change=on_refresh_change)
        with self._lock:
            s = self.load()
            if "close_to_tray" in raw:
                s["close_to_tray"] = bool(raw["close_to_tray"])
            if "notify_threshold" in raw:
                nt = int(raw["notify_threshold"])
                if nt not in WARN_CHOICES:
                    raise ValueError("Ngưỡng thông báo không hợp lệ")
                s["notify_threshold"] = nt
            if "ui_view" in raw:
                uv = str(raw["ui_view"]).strip().lower()
                uv = LEGACY_UI_VIEWS.get(uv, uv)
                if uv not in UI_VIEWS:
                    raise ValueError("Chế độ giao diện không hợp lệ")
                s["ui_view"] = uv
            if "auto_update" in raw:
                s["auto_update"] = bool(raw["auto_update"])
            self._write(s)
        if "autostart" in raw:
            self.set_autostart(bool(raw["autostart"]))
        if raw.get("auto_update") and on_auto_update:
            on_auto_update()
        return self.app_prefs()
