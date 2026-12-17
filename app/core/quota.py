"""Dịch vụ làm mới quota, lưu cache, lên lịch và cảnh báo ngưỡng quota."""
import json
import os
import threading
import time
from typing import Any, Callable, Optional

from core.agy_cli import AgyClient
from core.config import AppConfig, ErrorLogger, SettingsStore


class QuotaService:
    """Quản lý trạng thái quota của tất cả tài khoản và vòng lặp làm mới."""

    def __init__(
        self,
        config: AppConfig,
        settings: SettingsStore,
        agy: AgyClient,
        logger: ErrorLogger,
        on_notify: Optional[Callable[[str, str], None]] = None,
        on_tip_update: Optional[Callable[[], None]] = None,
        on_trim: Optional[Callable[[], None]] = None,
    ) -> None:
        self.config = config
        self.settings = settings
        self.agy = agy
        self.logger = logger
        self.on_notify = on_notify
        self.on_tip_update = on_tip_update
        self.on_trim = on_trim
        self.quota: dict[str, Any] = {}
        self.shared: dict[str, Optional[str]] = {"email": None}
        self.clock: dict[str, Any] = {"last": 0, "next": None, "fetching": False, "done": 0, "total": 0}
        self.now_event = threading.Event()
        self._lock = threading.Lock()
        self._alert_state: dict[str, tuple[str, Any]] = {}

    def load_cache(self) -> None:
        """Đọc cache quota gần nhất từ quota_cache.json."""
        try:
            with open(self.config.quota_cache_path, encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d.get("quota"), dict):
                self.quota.update(d["quota"])
            if d.get("shared"):
                self.shared["email"] = d["shared"]
        except (OSError, ValueError):
            pass

    def save_cache(self) -> None:
        """Ghi nguyên tử cache quota ra quota_cache.json."""
        os.makedirs(os.path.dirname(self.config.quota_cache_path), exist_ok=True)
        tmp = self.config.quota_cache_path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"shared": self.shared["email"], "quota": self.quota}, f, ensure_ascii=False, separators=(",", ":"))
            os.replace(tmp, self.config.quota_cache_path)
        except OSError:
            pass

    def clear(self) -> None:
        """Xóa sạch cache quota trong bộ nhớ và đặt lại đồng hồ."""
        with self._lock:
            self.quota = {}
            self.shared["email"] = None
            self.clock.update(last=0, next=None, done=0, total=0)
            self._alert_state.clear()

    def update_next_schedule(self, mins: int) -> None:
        """Cập nhật mốc làm mới kế tiếp ngay khi người dùng đổi refresh_minutes."""
        if self.clock["last"]:
            self.clock["next"] = self.clock["last"] + mins * 60 if mins else None

    def trigger(self) -> None:
        """Đánh thức vòng lặp để hỏi quota ngay."""
        self.now_event.set()

    def summary_tip(self) -> str:
        """Tạo chuỗi tooltip tóm tắt % quota còn lại cho biểu tượng khay hệ thống."""
        cfg = self.settings.load()["accounts"]
        parts = []
        for e, qd in self.quota.items():
            if cfg.get(e, {}).get("hidden"):
                continue
            gs = qd.get("groups") if isinstance(qd, dict) else None
            if not gs:
                continue
            bs = [b.get("remaining") for b in gs[0].get("buckets", []) if b.get("remaining") is not None]
            if bs:
                name = cfg.get(e, {}).get("alias") or e.split("@")[0]
                parts.append(f"{name}: {round(min(bs) * 100)}%")
        tip = "Agy Quota" + (" · " + " | ".join(parts) if parts else "")
        return tip[:127]

    def check_alerts(self) -> None:
        """Kiểm tra ngưỡng cảnh báo và gửi thông báo khi quota thấp/hết/hồi."""
        thr = self.settings.app_prefs()["notify_threshold"]
        if not thr or not self.on_notify:
            return
        cfg = self.settings.load()["accounts"]
        for e, qd in list(self.quota.items()):
            if cfg.get(e, {}).get("hidden"):
                continue
            gs = qd.get("groups") if isinstance(qd, dict) else None
            if not gs:
                continue
            bs = [b for b in gs[0].get("buckets", []) if b.get("remaining") is not None]
            if not bs:
                continue
            low = min(bs, key=lambda b: b["remaining"])
            pct = round(low["remaining"] * 100)
            name = cfg.get(e, {}).get("alias") or e.split("@")[0]
            prev = self._alert_state.get(e)
            reset_key = low.get("reset")
            if pct <= 0:
                if prev != ("zero", reset_key):
                    self._alert_state[e] = ("zero", reset_key)
                    self.on_notify("Hết quota", f"{name} đã hết quota (0%).")
            elif pct <= thr:
                if prev not in (("low", reset_key), ("zero", reset_key)):
                    self._alert_state[e] = ("low", reset_key)
                    self.on_notify("Quota thấp", f"{name} chỉ còn {pct}%.")
            else:
                if prev and prev[0] in ("zero", "low"):
                    self.on_notify("Đã hồi quota", f"{name} đã hồi lại {pct}%.")
                self._alert_state[e] = ("ok", reset_key)

    def refresh_all(self) -> None:
        """Hỏi song song quota cho các tài khoản có profile riêng và tài khoản chung."""
        if not self.agy.find_agy():
            self.shared["email"] = None
            self.clock.update(done=0, total=0)
            if self.on_tip_update:
                self.on_tip_update()
            return
        targets: dict[str, Optional[str]] = {
            e: os.path.join(self.config.profiles_dir, a["profile"])
            for e, a in self.settings.load()["accounts"].items()
            if a.get("profile") and os.path.isdir(os.path.join(self.config.profiles_dir, a["profile"]))
        }
        self.clock.update(done=0, total=len(targets))

        def _fetch(e: str, prof: Optional[str]) -> None:
            res = self.agy.fetch_quota(prof)
            with self._lock:
                # copy-on-write: các luồng HTTP/tray đang duyệt dict cũ không bị "changed size during iteration"
                self.quota = {**self.quota, e: res}
                self.clock["done"] += 1

        def _shared() -> None:
            sh = self.agy.signed_in_email()
            self.shared["email"] = sh
            if sh and sh not in targets:
                with self._lock:
                    targets[sh] = None
                    self.clock["total"] += 1
                _fetch(sh, None)

        threads = [threading.Thread(target=_shared, daemon=True)] + [
            threading.Thread(target=_fetch, args=(e, prof), daemon=True) for e, prof in list(targets.items())
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        with self._lock:
            self.quota = {e: v for e, v in self.quota.items() if e in targets}
        self.save_cache()
        self.check_alerts()
        if self.on_tip_update:
            self.on_tip_update()
        if self.on_trim:
            self.on_trim()

    def run_loop(self) -> None:
        """Vòng lặp tự động làm mới quota theo chu kỳ đã cấu hình."""
        while True:
            mins = self.settings.refresh_minutes()
            due = self.clock["last"] + mins * 60 if mins else None
            self.clock["next"] = due
            if not self.clock["last"] or self.now_event.is_set() or (due and time.time() >= due):
                self.now_event.clear()
                self.clock.update(fetching=True, done=0, total=0)
                try:
                    self.refresh_all()
                except Exception as e:
                    self.logger.write(f"quota_loop: {e}")
                finally:
                    self.clock["fetching"] = False
                    self.clock["last"] = int(time.time())
                continue
            self.now_event.wait(30 if due is None else min(30, max(1, due - time.time())))
