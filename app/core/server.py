"""HTTP API server phục vụ giao diện web và các endpoint /api/*."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import json
import os
import sys
import time
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from core.config import UPDATE_RELEASES_URL
from core.desktop import ensure_icon
from core.updater import is_trusted_update_url


class QuotaHttpServer(ThreadingHTTPServer):
    """HTTP server đa luồng gắn với instance AgyQuotaApp."""

    allow_reuse_address = False
    daemon_threads = True

    def __init__(self, server_address: tuple[str, int], handler_cls: type[BaseHTTPRequestHandler], app: Any) -> None:
        self.app = app
        super().__init__(server_address, handler_cls)


class QuotaRequestHandler(BaseHTTPRequestHandler):
    """Xử lý các request GET/POST cho UI và REST API nội bộ."""

    def log_message(self, *a: Any) -> None:
        pass

    def _send(
        self,
        code: int,
        body: Any,
        ctype: str = "application/json; charset=utf-8",
        extra: dict[str, str] | None = None,
    ) -> None:
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _host_ok(self) -> bool:
        port = self.server.app.port
        return self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")

    WEB_ASSET_TYPES = {
        ".css": "text/css; charset=utf-8",
        ".js": "text/javascript; charset=utf-8",
        ".svg": "image/svg+xml",
    }

    def _serve_web_asset(self, url_path: str) -> None:
        raw_path = unquote(url_path).lstrip("/")
        if not raw_path or "\\" in raw_path:
            return self._send(404, {"error": "not found"})
        parts = raw_path.split("/")
        if any(p in ("", ".", "..") for p in parts):
            return self._send(404, {"error": "not found"})
        ext = os.path.splitext(parts[-1])[1].lower()
        content_type = self.WEB_ASSET_TYPES.get(ext)
        if not content_type:
            return self._send(404, {"error": "not found"})
        web_root = os.path.realpath(os.path.join(self.server.app.config.base_dir, "web"))
        target = os.path.realpath(os.path.join(web_root, *parts))
        if os.path.commonpath([web_root, target]) != web_root or not os.path.isfile(target):
            return self._send(404, {"error": "not found"})
        with open(target, "rb") as f:
            return self._send(200, f.read(), content_type)

    def do_GET(self) -> None:
        if not self._host_ok():
            return self._send(403, {"error": "forbidden"})
        app = self.server.app
        u = urlparse(self.path)
        qs = {k: v[0] for k, v in parse_qs(u.query, keep_blank_values=True).items()}
        try:
            tz = int(qs.get("tz", 0))
            rng = qs.get("range") if qs.get("range") in ("today", "7d", "30d", "all") else "today"
            email = qs.get("email", "")
            if u.path in ("/", "/index.html"):
                with open(os.path.join(app.config.base_dir, "web", "index.html"), "rb") as f:
                    html = f.read().replace(
                        b'<meta name="agy-token" content="">',
                        f'<meta name="agy-token" content="{getattr(app, "api_token", "")}">'.encode("ascii"),
                        1,
                    )
                    if os.environ.get("AGYQUOTA_DEV") == "1":
                        html = html.replace(
                            b'<meta name="agy-dev" content="">',
                            b'<meta name="agy-dev" content="1">',
                            1,
                        )
                    return self._send(200, html, "text/html; charset=utf-8")
            if u.path.startswith(("/styles/", "/js/")):
                return self._serve_web_asset(u.path)
            if u.path == "/favicon.ico":
                with open(ensure_icon(app.config.app_icon_path), "rb") as f:
                    return self._send(200, f.read(), "image/x-icon")
            if u.path == "/api/ping":
                app.last_ping = time.time()
                return self._send(200, {"app": "agyquota"})
            if u.path == "/api/accounts":
                st = app.scanner.get_status()
                view_proc = getattr(getattr(app, "windows", None), "view_proc", None)
                extra_pids = [view_proc.pid] if view_proc is not None and view_proc.poll() is None else None
                st.update(
                    refresh_minutes=app.settings.refresh_minutes(),
                    quota_last=app.quota.clock["last"],
                    quota_next=app.quota.clock["next"],
                    quota_fetching=app.quota.clock["fetching"],
                    quota_done=app.quota.clock["done"],
                    quota_total=app.quota.clock["total"],
                    sys=app.metrics.collect(extra_pids=extra_pids) if extra_pids else app.metrics.collect(),
                    version=app.config.app_version,
                    agy_ok=bool(app.agy.find_agy()),
                    prefs=app.settings.app_prefs(),
                    hidden_accounts=app.settings.hidden_accounts(),
                    data_dir=app.config.data_dir,
                    update=app.updater.get_status(),
                )
                accts = app.db.accounts(
                    tz,
                    app.settings.load()["accounts"],
                    app.quota.quota,
                    app.quota.shared["email"],
                )
                return self._send(200, {"accounts": accts, "status": st})
            if u.path == "/api/stats":
                yr_raw = qs.get("year", "")
                year = int(yr_raw) if yr_raw.isdigit() and 1970 <= int(yr_raw) <= 9999 else None
                return self._send(200, app.db.accounts_summary(rng, tz, app.settings.load()["accounts"], year))
            if u.path == "/api/account":
                yr_raw = qs.get("year", "")
                year = int(yr_raw) if yr_raw.isdigit() and 1970 <= int(yr_raw) <= 9999 else None
                return self._send(200, app.db.account_detail(email, rng, tz, year))
            if u.path == "/api/logs":
                size = max(1, min(100, int(qs.get("size", 10))))
                return self._send(200, app.db.account_logs(email, rng, tz, max(0, int(qs.get("page", 0))), size))
            if u.path == "/api/login/status":
                st = app.logins.get_status(qs.get("id", ""))
                if not st:
                    return self._send(404, {"error": "Phiên đăng nhập không tồn tại"})
                return self._send(200, st)
            if u.path == "/api/agy/install":
                return self._send(200, app.installer.get_status())
            if u.path == "/api/export.csv":
                return self._send(
                    200,
                    app.db.export_csv(email, rng, tz),
                    "text/csv; charset=utf-8",
                    {"Content-Disposition": f'attachment; filename="agyquota-{rng}.csv"'},
                )
            return self._send(404, {"error": "not found"})
        except Exception as e:
            app.logger.write(f"GET {self.path}: {e}", exc=e)
            return self._send(500, {"error": "Lỗi máy chủ nội bộ"})

    def _drain_body(self) -> None:
        try:
            n = int(self.headers.get("Content-Length", 0))
        except (ValueError, TypeError):
            return
        if n <= 0 or n > 10_000:
            return
        old_timeout = self.connection.gettimeout()
        try:
            self.connection.settimeout(0.5)
            self.rfile.read(n)
        except OSError:
            pass
        finally:
            self.connection.settimeout(old_timeout)

    def do_POST(self) -> None:
        app = self.server.app
        origin = self.headers.get("Origin")
        token = self.headers.get("X-Agy-Token") or ""
        expected_token = getattr(app, "api_token", "")
        if (
            not self._host_ok()
            or origin not in (None, f"http://127.0.0.1:{app.port}")
            or "application/json" not in (self.headers.get("Content-Type") or "")
            or (expected_token and not hmac.compare_digest(token, expected_token))
        ):
            self._drain_body()
            return self._send(403, {"error": "forbidden"})
        try:
            path = urlparse(self.path).path
            n = int(self.headers.get("Content-Length", 0))
            if n < 0 or n > 10_000:
                return self._send(413, {"error": "too large"})
            body = json.loads(self.rfile.read(n) or b"{}")
            if path == "/api/rescan":
                app.trigger_refresh()
                return self._send(200, {"ok": True})
            if path == "/api/account-settings":
                return self._send(200, app.settings.save_account_settings(body))
            if path == "/api/settings":
                prefs = app.settings.save_app_settings(
                    body,
                    on_refresh_change=app.quota.update_next_schedule,
                    on_auto_update=app.trigger_auto_update,
                )
                return self._send(200, prefs)
            if path == "/api/open-data":
                if sys.platform == "win32":
                    os.startfile(app.config.data_dir)
                return self._send(200, {"ok": True})
            if path == "/api/clear-data":
                return self._send(200, app.clear_data())
            if path == "/api/login/start":
                return self._send(200, app.logins.start("code" if body.get("mode") == "code" else "browser"))
            if path == "/api/agy/install":
                return self._send(200, app.installer.start())
            if path == "/api/login/code":
                app.logins.submit_code(str(body.get("id", "")), body.get("code", ""))
                return self._send(200, {"ok": True})
            if path == "/api/login/cancel":
                app.logins.cancel(str(body.get("id", "")))
                return self._send(200, {"ok": True})
            if path == "/api/logout":
                app.agy.logout(str(body.get("email", "")).lower(), app.settings, app.quota.quota)
                return self._send(200, {"ok": True})
            if path == "/api/update/check":
                return self._send(200, app.updater.check(manual=True))
            if path == "/api/update/apply":
                return self._send(200, app.updater.start())
            if path == "/api/update/open":
                u = app.updater.get_status().get("url") or UPDATE_RELEASES_URL
                if is_trusted_update_url(u):
                    import webbrowser
                    webbrowser.open(u)
                return self._send(200, {"ok": True})
            return self._send(404, {"error": "not found"})
        except (ValueError, TypeError, AttributeError, OSError) as e:
            return self._send(400, {"error": str(e)})
        except Exception as e:
            app.logger.write(f"POST {self.path}: {e}", exc=e)
            return self._send(500, {"error": "Lỗi máy chủ nội bộ"})
