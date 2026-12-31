#!/usr/bin/env python3
"""AgyQuota - điểm khởi chạy và điều phối các thành phần OOP của ứng dụng."""
import glob
import json
import os
import sys
import threading
import time
from typing import Any, Optional
import urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

from core.agy_cli import AgyClient, AgyInstaller, HiddenProcessRunner, LoginManager
from core.config import AppConfig, ErrorLogger, SettingsStore
from core.desktop import SystemMetrics, TrayManager, WindowManager, compress_ntfs_tree, ensure_icon as _ensure_icon_file
from core.quota import QuotaService
from core.server import QuotaHttpServer, QuotaRequestHandler
from core.storage import LogScanner, UsageDatabase
from core.updater import UpdateService

APP_VERSION = "1.10.2"
APP_ICON = os.path.join(os.path.dirname(BASE), "data", "app.ico")


def ensure_icon(path: str = APP_ICON) -> str:
    """Tạo file icon ứng dụng (tương thích build_release.py)."""
    return _ensure_icon_file(path)


class AgyQuotaApp:
    """Composition root gắn kết các service cấu hình, lưu trữ, CLI, UI và HTTP server."""

    def __init__(self, config: Optional[AppConfig] = None) -> None:
        self.config = config or AppConfig.from_base(BASE, APP_VERSION)
        self.logger = ErrorLogger(self.config.log_dir, self.config.app_log_path)
        self.settings = SettingsStore(self.config, self.logger)
        self.db = UsageDatabase(self.config.db_path, self.config.gemini_dir, self.config.app_storage_path)
        self.metrics = SystemMetrics(self.config.db_path)
        self.runner = HiddenProcessRunner(self.logger)
        self.agy = AgyClient(self.config, self.runner)
        self.scanner = LogScanner(self.db, self.logger, on_trim=self.metrics.trim_memory)
        self.windows = WindowManager(self.config, self.settings, self.logger)
        self.port = self.config.port
        self.api_token: str = os.urandom(24).hex()
        self.last_ping = 0.0

        self.quota = QuotaService(
            self.config,
            self.settings,
            self.agy,
            self.logger,
            on_notify=self._notify,
            on_tip_update=lambda: self.tray.update_tip(),
            on_trim=self.metrics.trim_memory,
        )
        self.logins = LoginManager(
            self.config,
            self.agy,
            self.settings,
            on_login_done=self.quota.trigger,
        )
        self.installer = AgyInstaller(self.agy, self.logger, on_installed=self.quota.trigger)
        self.updater = UpdateService(
            self.config,
            self.settings,
            self.logger,
            on_notify=self._notify,
            on_shutdown=self.shutdown,
        )
        self.tray = TrayManager(
            self.config,
            self.windows,
            on_rescan=self.trigger_refresh,
            on_update=self.updater.start,
            on_get_update=self.updater.get_status,
            on_tip=self.quota.summary_tip,
            on_exit=self.shutdown,
            on_status=self.tray_status,
        )

    def tray_status(self) -> dict[str, Any]:
        """Trả về thông tin tài khoản đang sử dụng và % quota để hiện trên menu tray."""
        try:
            accts = self.db.accounts(0, self.settings.load()["accounts"], self.quota.quota, self.quota.shared["email"])
        except Exception:
            return {}
        cur = next((a for a in accts if a.get("current")), None)
        if not cur:
            return {}
        name = cur.get("alias") or cur["email"].split("@")[0]
        gs = (cur.get("quota") or {}).get("groups")
        if gs:
            bs = [b for b in gs[0].get("buckets", []) if b.get("remaining") is not None]
            if bs:
                pct = round(min(b["remaining"] for b in bs) * 100)
                win_lbl = {"5h": "5h", "weekly": "Tuần"}
                parts = [f"{win_lbl.get(b.get('window', ''), b.get('window', ''))} {round(b['remaining'] * 100)}%" for b in bs[:2]]
                return {"account": name, "quota": " · ".join(parts), "pct": pct}
        est = cur.get("est") or {}
        if est.get("remain") is not None:
            pct = round(est["remain"])
            return {"account": name, "quota": f"Ước lượng ~{pct}%", "pct": pct}
        return {"account": name, "quota": "Chưa có dữ liệu quota", "pct": None}

    def _notify(self, title: str, body: str) -> None:
        self.tray.notify(title, body)

    def trigger_refresh(self) -> None:
        """Kích hoạt quét lại log và hỏi lại quota ngay lập tức."""
        self.scanner.trigger()
        self.quota.trigger()

    def trigger_auto_update(self) -> None:
        """Tự động cập nhật nếu đã có gói tải sẵn."""
        upd = self.updater.get_status()
        if upd["available"] and upd["can_apply"]:
            try:
                self.updater.start()
            except ValueError:
                pass

    def clear_data(self) -> dict[str, bool]:
        """Xóa sạch dữ liệu cache DB, quota cache và file log (giữ cài đặt & profiles)."""
        self.db.clear()
        self.quota.clear()
        self.scanner.reset_status()
        for p in (
            self.config.quota_cache_path,
            self.config.quota_cache_path + ".tmp",
            os.path.join(self.config.data_dir, "agy.log"),
            self.config.app_log_path,
        ):
            try:
                if os.path.exists(p):
                    os.remove(p)
            except OSError:
                pass
        if os.path.isdir(self.config.profiles_dir):
            for p in glob.glob(os.path.join(self.config.profiles_dir, "*", "agy.log")):
                try:
                    os.remove(p)
                except OSError:
                    pass
        self.trigger_refresh()
        return {"ok": True}

    def shutdown(self) -> None:
        """Đóng cửa sổ UI, gỡ biểu tượng khay hệ thống và đóng desktop ẩn."""
        self.windows.close_all()
        self.tray.remove()
        self.runner.close_desktop()

    def watchdog(self, use_tray: bool = False) -> None:
        """Thoát tiến trình khi cửa sổ đóng (nếu tắt close_to_tray hoặc không có tray)."""
        last = time.time()
        while True:
            close_to_tray = use_tray and self.settings.app_prefs()["close_to_tray"]
            time.sleep(10 if close_to_tray else (2 if use_tray else 5))
            now = time.time()
            if use_tray:
                if self.windows.find_window():
                    self.windows.window_seen = True
                elif self.windows.window_seen:
                    self.windows.window_seen = False
                    if not close_to_tray:
                        self.shutdown()
                        os._exit(0)
                    self.metrics.trim_memory(force=True)
                continue
            if now - last > 20:
                self.last_ping = now
            last = now
            if self.last_ping and now - self.last_ping > 45:
                self.shutdown()
                os._exit(0)

    def run(self, argv: Optional[list[str]] = None) -> None:
        """Khởi tạo DB, server HTTP, các luồng nền và cửa sổ UI."""
        args = sys.argv[1:] if argv is None else argv
        os.makedirs(self.config.data_dir, exist_ok=True)
        self.tray.register_app_identity()
        self.db.init_schema()
        self.quota.load_cache()
        pending_upd_err = self.updater.load_pending_error()
        try:
            srv = QuotaHttpServer(("127.0.0.1", self.config.port), QuotaRequestHandler, self)
        except OSError:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{self.config.port}/api/ping", timeout=2) as r:
                    if json.load(r).get("app") == "agyquota":
                        self.windows.focus_or_open(f"http://127.0.0.1:{self.config.port}")
                        return
            except Exception:
                pass
            srv = QuotaHttpServer(("127.0.0.1", 0), QuotaRequestHandler, self)

        self.port = srv.server_address[1]
        url = f"http://127.0.0.1:{self.port}"
        self.logger.write(f"Khởi động AgyQuota v{self.config.app_version} (PID {os.getpid()})", level="INFO", tag="session")
        self.logins.cleanup_pending()

        threading.Thread(target=self.scanner.run_loop, daemon=True).start()
        threading.Thread(target=self.quota.run_loop, daemon=True).start()
        threading.Thread(target=self.updater.run_loop, args=(pending_upd_err,), daemon=True).start()
        use_tray = sys.platform == "win32" and "--no-tray" not in args
        if use_tray:
            threading.Thread(target=self.tray.run_loop, args=(url,), daemon=True).start()
        threading.Thread(target=self.watchdog, args=(use_tray,), daemon=True).start()
        threading.Thread(target=compress_ntfs_tree, args=(self.config.data_dir,), daemon=True).start()
        if "--no-window" not in args:
            self.windows.open(url)
        self.metrics.trim_memory(force=True)
        srv.serve_forever()


def main(argv: Optional[list[str]] = None) -> None:
    app = AgyQuotaApp()
    app.logger.install_hooks()
    try:
        app.run(argv)
    except Exception as e:
        app.logger.write("main crash", exc=e)
        raise


if __name__ == "__main__":
    main()
