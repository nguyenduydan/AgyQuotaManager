from datetime import datetime
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import agyquota as A
from core.agy_cli import AgyClient, AgyInstaller, HiddenProcessRunner, LoginManager, hidden_startupinfo
from core.config import AppConfig, ErrorLogger, NO_WINDOW, REFRESH_DEFAULT, SettingsStore, UPDATE_RELEASES_URL
from core.desktop import SystemMetrics, WindowManager, ensure_icon
from core.quota import QuotaService
from core.storage import LogScanner, SCHEMA, UsageDatabase, parse_duration, parse_log_file
from core.updater import UpdateService, apply_staged_files, extract_update_zip, is_newer_version
import build_release
import bump_version

LOG = """\
I1231 23:59:00.000000 1 server.go:1432] Created conversation 11111111-1111-1111-1111-111111111111 (backend=X)
I1231 23:59:01.000000 1 server_oauth.go:314] applyAuthResult: email=A@X.com, authMethod=consumer, quotaProject=
I0101 00:00:05.000000 1 server.go:1811] Streaming conversation 22222222-2222-2222-2222-222222222222
E0101 00:01:00.000000 1 errorreport.go:282] agent executor error: Individual quota reached. Please upgrade. Resets in 2h33m19s.: RESOURCE_EXHAUSTED
"""


def _make_config(tmp_dir: str) -> AppConfig:
    cfg = AppConfig.from_base(os.path.join(ROOT, "app"), A.APP_VERSION)
    cfg.root_dir = tmp_dir
    cfg.data_dir = os.path.join(tmp_dir, "data")
    cfg.db_path = os.path.join(cfg.data_dir, "usage.db")
    cfg.settings_path = os.path.join(cfg.data_dir, "settings.json")
    cfg.profiles_dir = os.path.join(cfg.data_dir, "profiles")
    cfg.quota_cache_path = os.path.join(cfg.data_dir, "quota_cache.json")
    cfg.app_icon_path = os.path.join(cfg.data_dir, "app.ico")
    cfg.log_dir = os.path.join(tmp_dir, "log")
    cfg.app_log_path = os.path.join(cfg.log_dir, "error.txt")
    return cfg


class ParseLog(unittest.TestCase):
    def parse(self, name):
        d = tempfile.mkdtemp()
        p = os.path.join(d, name)
        with open(p, "w", encoding="utf-8") as f:
            f.write(LOG)
        return p, parse_log_file(p)

    def test_cli_log(self):
        p, (auth, convs, exh) = self.parse("cli-20261231_235800.log")
        t_auth = int(datetime(2026, 12, 31, 23, 59, 1).timestamp())
        self.assertEqual(auth, [(t_auth, "a@x.com", "cli", p)])
        self.assertEqual(
            [(c, e) for c, _, e, _ in convs],
            [("11111111-1111-1111-1111-111111111111", "a@x.com"),
             ("22222222-2222-2222-2222-222222222222", "a@x.com")],
        )
        t_exh = int(datetime(2027, 1, 1, 0, 1, 0).timestamp())
        self.assertEqual(exh, [(t_exh, "a@x.com", t_exh + 2 * 3600 + 33 * 60 + 19, p)])

    def test_acp_log_is_ide(self):
        _, (auth, _, _) = self.parse("acp-login-20261231_235800-1.log")
        self.assertEqual(auth[0][2], "ide")

    def test_duration(self):
        self.assertEqual(parse_duration("61h3m12s"), 61 * 3600 + 192)
        self.assertEqual(parse_duration("29m3s"), 29 * 60 + 3)
        self.assertEqual(parse_duration("4.5s"), 4)

    def test_corrupted_interleaved_auth_line_is_ignored(self):
        content = "\n".join([
            "I1231 10:58:00.890912       1 server_oauth.go:390] applyAuthResult: email=dan.nguyen@sweetsoE1231 10:58:01.195910     578 customization.go:809] Failed",
            "I1231 10:58:02.000000       1 server_oauth.go:390] applyAuthResult: email=dan.nguyen@sweetsoft.vE1231 10:58:03.000000     578 customization.go:809] Failed",
            "I1231 10:58:04.000000       1 server_oauth.go:390] applyAuthResult: email=a@b.comE1231 10:58:05.000000     578 customization.go:809] Failed",
            "I1231 10:58:06.000000       1 server_oauth.go:390] applyAuthResult: email=invalid@nodot, authMethod=consumer, quotaProject=",
            "I1231 10:58:07.000000       1 server_oauth.go:390] applyAuthResult: email=Dan.Nguyen@SweetSoft.VN, authMethod=consumer, quotaProject=",
        ]) + "\n"
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "cli-20261231_105757.log")
            with open(p, "w", encoding="utf-8") as f:
                f.write(content)
            auth, _, _ = parse_log_file(p)
        self.assertEqual([email for _, email, _, _ in auth], ["dan.nguyen@sweetsoft.vn"])

    def test_ide_account_validates_email(self):
        with tempfile.TemporaryDirectory() as d:
            storage_path = os.path.join(d, "app_storage.json")
            db = UsageDatabase(os.path.join(d, "usage.db"), d, storage_path)
            for bad in ("dan.nguyen@sweetso", 123, None, ""):
                with open(storage_path, "w", encoding="utf-8") as f:
                    json.dump({"agy.onboarding.lastLoginUsername": bad}, f)
                self.assertIsNone(db.ide_account(), f"Expected None for {bad!r}")
            with open(storage_path, "w", encoding="utf-8") as f:
                json.dump({"agy.onboarding.lastLoginUsername": " Dan.Nguyen@SweetSoft.VN "}, f)
            self.assertEqual(db.ide_account(), "dan.nguyen@sweetsoft.vn")


class ParseUsage(unittest.TestCase):
    def test_groups_and_reset(self):
        text = (
            '{"status":"SUCCESS","command":{"name":"usage","data":{"groups":[{"name":"Gemini Models","buckets":['
            '{"window":"weekly","remaining_fraction":0.4,"reset_time":"2026-12-19T09:45:09Z"},'
            '{"window":"5h","remaining_fraction":1}]}]}}}'
        )
        self.assertEqual(
            AgyClient.parse_usage(text),
            [{
                "name": "Gemini Models",
                "buckets": [
                    {"window": "weekly", "remaining": 0.4, "reset": int(datetime.fromisoformat("2026-12-19T09:45:09+00:00").timestamp())},
                    {"window": "5h", "remaining": 1, "reset": None},
                ],
            }],
        )

    def test_not_json(self):
        self.assertIsNone(AgyClient.parse_usage("Error: not signed in"))


class AccountSettings(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = _make_config(self.tmp)
        self.logger = ErrorLogger(self.cfg.log_dir, self.cfg.app_log_path)
        self.store = SettingsStore(self.cfg, self.logger)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_rename_hide_keeps_profile(self):
        self.store.update_account("new@mail.com", profile="new_mail_com")
        self.store.save_account_settings({"email": " New@Mail.com ", "alias": "Phụ"})
        self.store.save_account_settings({"email": "new@mail.com", "hidden": True})
        self.assertEqual(
            self.store.load()["accounts"]["new@mail.com"],
            {"alias": "Phụ", "hidden": True, "profile": "new_mail_com"},
        )

    def test_refresh_minutes(self):
        self.assertEqual(self.store.refresh_minutes(), REFRESH_DEFAULT)
        self.store.update_account("a@b.com", alias="x")
        self.store.set_refresh_minutes(15)
        self.assertEqual(self.store.refresh_minutes(), 15)
        self.assertEqual(self.store.load()["accounts"]["a@b.com"]["alias"], "x")
        with self.assertRaises(ValueError):
            self.store.set_refresh_minutes(7)

    def test_rejects_bad_email(self):
        with self.assertRaises(ValueError):
            self.store.save_account_settings({"email": "khong-phai-email"})


class RefreshQuotasProgress(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = _make_config(self.tmp)
        self.app = A.AgyQuotaApp(self.cfg)
        os.makedirs(os.path.join(self.cfg.profiles_dir, "u1_mail_com"), exist_ok=True)
        self.app.settings.update_account("u1@mail.com", profile="u1_mail_com")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_updates_done_and_total(self):
        self.app.agy.find_agy = lambda: "agy"
        self.app.agy.signed_in_email = lambda prof=None: "u2@mail.com"
        self.app.agy.fetch_quota = lambda prof=None: {"groups": [], "fetched": 1, "error": None}
        self.app.quota.refresh_all()
        self.assertEqual(self.app.quota.clock["total"], 2)
        self.assertEqual(self.app.quota.clock["done"], 2)
        self.assertEqual(set(self.app.quota.quota.keys()), {"u1@mail.com", "u2@mail.com"})
        self.assertTrue(os.path.exists(self.cfg.quota_cache_path))

    def test_app_metrics(self):
        m = SystemMetrics(self.cfg.db_path).collect()
        if os.name == "nt":
            self.assertIsNotNone(m)
            self.assertGreater(m["ram_mb"], 0)
            self.assertGreaterEqual(m["cpu_pct"], 0)
            self.assertEqual(m["pid"], os.getpid())

    def test_ensure_icon(self):
        p = os.path.join(self.tmp, "app.ico")
        ensure_icon(p)
        with open(p, "rb") as f:
            data = f.read()
        self.assertTrue(data.startswith(b"\x00\x00\x01\x00"))
        self.assertIn(b"\x89PNG\r\n\x1a\n", data)

    def test_profile_env_isolation(self):
        env_p = AgyClient.profile_env("C:/tmp/prof1")
        self.assertEqual(env_p["USERPROFILE"], "C:/tmp/prof1")
        self.assertEqual(env_p["HOME"], "C:/tmp/prof1")
        self.assertEqual(env_p["AGY_CLI_FORCE_FILE_TOKEN_STORAGE"], "1")
        env_d = AgyClient.profile_env(None)
        self.assertEqual(env_d.get("USERPROFILE"), os.environ.get("USERPROFILE"))


class AppSettingsAndRelease(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = _make_config(self.tmp)
        self.logger = ErrorLogger(self.cfg.log_dir, self.cfg.app_log_path)
        self.store = SettingsStore(self.cfg, self.logger)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_save_app_settings_and_hidden_accounts(self):
        self.store.update_account("h1@mail.com", alias="An1", hidden=True)
        self.store.update_account("v1@mail.com", alias="Hien1", hidden=False)
        self.assertEqual(self.store.hidden_accounts(), [{"email": "h1@mail.com", "alias": "An1"}])
        self.assertEqual(self.store.app_prefs()["ui_view"], "4")

        p = self.store.save_app_settings(
            {"close_to_tray": False, "notify_threshold": 10, "refresh_minutes": 15, "ui_view": "6"}
        )
        self.assertFalse(p["close_to_tray"])
        self.assertEqual(p["notify_threshold"], 10)
        self.assertEqual(p["refresh_minutes"], 15)
        self.assertEqual(p["ui_view"], "6")
        self.assertEqual(self.store.save_app_settings({"ui_view": "classic"})["ui_view"], "4")
        self.assertEqual(self.store.save_app_settings({"ui_view": "focus"})["ui_view"], "1")
        self.assertEqual(self.store.save_app_settings({"ui_view": "list"})["ui_view"], "list")
        self.assertEqual(self.store.save_app_settings({"ui_view": "10"})["ui_view"], "list")
        self.assertEqual(self.store.save_app_settings({"ui_view": "tank"})["ui_view"], "tank")

        with self.assertRaises(ValueError):
            self.store.save_app_settings({"notify_threshold": 99})
        with self.assertRaises(ValueError):
            self.store.save_app_settings({"ui_view": "grid"})

    def test_build_release_zip_excludes_data(self):
        tmp_exe = os.path.join(self.tmp, "AgyQuota.exe")
        tmp_ico = os.path.join(self.tmp, "app.ico")
        zp = build_release.build_zip(self.tmp, exe_path=tmp_exe, icon_path=tmp_ico)
        self.assertTrue(os.path.exists(zp))
        with zipfile.ZipFile(zp) as zf:
            names = set(zf.namelist())
            exe_hdr = zf.read("AgyQuota.exe")[:2]
        expected = {p.replace("\\", "/") for p in build_release.release_files()}
        self.assertEqual(names, expected)
        self.assertIn("app/core/__init__.py", names)
        self.assertIn("app/core/config.py", names)
        self.assertIn("app/web/index.html", names)
        self.assertIn("app/web/styles/tokens.css", names)
        self.assertIn("app/web/js/main.js", names)
        self.assertEqual(exe_hdr, b"MZ")
        self.assertFalse(any(n.startswith(("data/", "log/")) for n in names))

    def test_start_menu_shortcut_creation(self):
        from core.desktop import ensure_start_menu_shortcut
        if os.name != "nt":
            self.skipTest("Windows only")
        root_tmp = os.path.join(self.tmp, "app_root")
        programs_tmp = os.path.join(self.tmp, "programs")
        os.makedirs(root_tmp, exist_ok=True)
        # Không có AgyQuota.exe thì bỏ qua, trả về False
        self.assertFalse(ensure_start_menu_shortcut(root_tmp, "", programs_dir=programs_tmp))
        # Có AgyQuota.exe thì tạo Agy Quota.lnk trong programs_dir
        exe_stub = os.path.join(root_tmp, "AgyQuota.exe")
        with open(exe_stub, "wb") as f:
            f.write(b"MZ")
        ico = A.ensure_icon(os.path.join(root_tmp, "data", "app.ico"))
        ok = ensure_start_menu_shortcut(root_tmp, ico, programs_dir=programs_tmp)
        self.assertTrue(ok)
        self.assertTrue(os.path.exists(os.path.join(programs_tmp, "Agy Quota.lnk")))

    def test_installer_script_and_build_helper(self):
        iss = os.path.join(ROOT, "scripts", "installer.iss")
        self.assertTrue(os.path.exists(iss))
        with open(iss, encoding="utf-8") as f:
            txt = f.read()
        self.assertIn("OutputBaseFilename=AgyQuota-Setup", txt)
        self.assertIn(r"{autoprograms}\Agy Quota", txt)
        with mock.patch.object(build_release, "_find_iscc", return_value=None):
            self.assertIsNone(build_release.build_installer(self.tmp, required=False))
            with self.assertRaises(FileNotFoundError):
                build_release.build_installer(self.tmp, required=True)

    def test_version_consistency(self):
        self.assertRegex(A.APP_VERSION, r"^\d+\.\d+\.\d+$")
        with open(os.path.join(ROOT, "CHANGELOG.md"), encoding="utf-8") as f:
            cl = f.read()
        m = re.search(rf"^## \[?{re.escape(A.APP_VERSION)}\]?(?:\([^\n]*\))?[^\n]*\n(.*?)(?=^## |\Z)", cl, re.M | re.S)
        self.assertIsNotNone(m, f"CHANGELOG.md thieu muc [{A.APP_VERSION}]")
        self.assertTrue(m.group(1).strip())
        with open(os.path.join(ROOT, "app", "web", "index.html"), encoding="utf-8") as f:
            html = f.read()
        self.assertNotIn("st.version||'1.0.0'", html)
        exe_out = build_release.build_exe(
            os.path.join(self.tmp, "AgyQuota_test.exe"),
            icon_path=os.path.join(self.tmp, "app.ico"),
        )
        self.assertTrue(os.path.exists(exe_out))

    def test_launcher_loads_webview2_with_motw(self):
        if os.name != "nt":
            self.skipTest("Windows only")
        tmp = tempfile.mkdtemp()
        proc = None
        try:
            exe = build_release.build_exe(
                os.path.join(tmp, "AgyQuota.exe"),
                icon_path=os.path.join(tmp, "app.ico"),
            )
            wv2_dst = os.path.join(tmp, "app", "webview2")
            os.makedirs(wv2_dst, exist_ok=True)
            for name in build_release.WV2_FILES.values():
                shutil.copy2(os.path.join(ROOT, "app", "webview2", name), os.path.join(wv2_dst, name))
            winforms_dll = os.path.join(wv2_dst, "Microsoft.Web.WebView2.WinForms.dll")
            core_dll = os.path.join(wv2_dst, "Microsoft.Web.WebView2.Core.dll")
            for dll in (winforms_dll, core_dll):
                try:
                    with open(dll + ":Zone.Identifier", "w", encoding="ascii") as f:
                        f.write("[ZoneTransfer]\nZoneId=3\n")
                except OSError as e:
                    self.skipTest(f"NTFS ADS not supported: {e}")

            proc = subprocess.Popen([exe, "--view", "about:blank"], cwd=tmp)
            log_path = os.path.join(tmp, "log", "error.txt")
            log_text = ""
            for _ in range(30):
                if os.path.exists(log_path):
                    with open(log_path, encoding="utf-8", errors="replace") as f:
                        log_text = f.read()
                    if any(k in log_text for k in ("0x80131515", "FileLoadException", "loadFromRemoteSources")):
                        break
                if not os.path.exists(winforms_dll + ":Zone.Identifier"):
                    time.sleep(0.3)
                    if os.path.exists(log_path):
                        with open(log_path, encoding="utf-8", errors="replace") as f:
                            log_text = f.read()
                    break
                time.sleep(0.1)

            self.assertNotIn("0x80131515", log_text)
            self.assertNotIn("FileLoadException", log_text)
            self.assertNotIn("loadFromRemoteSources", log_text)
            self.assertFalse(os.path.exists(winforms_dll + ":Zone.Identifier"))
        finally:
            if proc is not None and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)
            shutil.rmtree(tmp, ignore_errors=True)

    def test_bump_version_helpers(self):
        self.assertEqual(bump_version.next_version("1.0.0", "patch"), "1.0.1")
        self.assertEqual(bump_version.next_version("1.0.9", "minor"), "1.1.0")
        self.assertEqual(bump_version.next_version("1.2.3", "major"), "2.0.0")
        with self.assertRaises(ValueError):
            bump_version.next_version("1.0.0", "invalid")
        self.assertEqual(bump_version.infer_part(["fix: a", "docs: b"]), "patch")
        self.assertEqual(bump_version.infer_part(["fix(release): nhận diện footer BREAKING CHANGE khi bump auto"]), "patch")
        self.assertEqual(bump_version.infer_part(["fix: a", "feat(ui): b"]), "minor")
        self.assertEqual(bump_version.infer_part(["feat!: breaking"]), "major")
        cl = bump_version.insert_changelog(
            "# Changelog\n\n## [Unreleased]\n\n## [1.0.0] - 2026-12-15\n- Init\n",
            "1.0.1", "2026-12-16",
            ["feat(ui): new view", "fix(security): check hash", "ci: skip me"],
            old_ver="1.0.0",
        )
        self.assertLess(cl.index("## [1.0.1] - 2026-12-16"), cl.index("## [1.0.0] - 2026-12-15"))
        self.assertGreater(cl.index("## [1.0.1] - 2026-12-16"), cl.index("## [Unreleased]"))
        self.assertIn("### Tính năng mới", cl)
        self.assertIn("### Bảo mật", cl)
        self.assertNotIn("skip me", cl)
        self.assertIn("[1.0.1]: https://github.com/nguyenduydan/AgyQuotaManager/compare/v1.0.0...v1.0.1", cl)

        # Chặn release rỗng khi không có commit mới kể từ tag
        empty_root = os.path.join(self.tmp, "empty_bump")
        os.makedirs(os.path.join(empty_root, "app"), exist_ok=True)
        with open(os.path.join(empty_root, "app", "agyquota.py"), "w", encoding="utf-8") as f:
            f.write('APP_VERSION = "1.8.0"\n')
        with mock.patch.object(bump_version, "git_changes_since", return_value=[]):
            with self.assertRaises(ValueError):
                bump_version.bump("auto", root=empty_root)

        # --no-changelog (write_changelog=False) chỉ tăng APP_VERSION, không tạo CHANGELOG.md
        no_cl_root = os.path.join(self.tmp, "no_cl_bump")
        os.makedirs(os.path.join(no_cl_root, "app"), exist_ok=True)
        with open(os.path.join(no_cl_root, "app", "agyquota.py"), "w", encoding="utf-8") as f:
            f.write('APP_VERSION = "1.8.1"\n')
        bump_version.bump("patch", notes=["fix: x"], root=no_cl_root, write_changelog=False)
        self.assertEqual(bump_version.read_version(os.path.join(no_cl_root, "app", "agyquota.py")), "1.8.2")
        self.assertFalse(os.path.exists(os.path.join(no_cl_root, "CHANGELOG.md")))

        # cliff.toml tồn tại và cấu hình chuẩn open-source
        cliff_path = os.path.join(ROOT, "cliff.toml")
        self.assertTrue(os.path.exists(cliff_path))
        with open(cliff_path, encoding="utf-8") as f:
            cliff_txt = f.read()
        for token in ("conventional_commits = true", "Features", "Bug Fixes", "Breaking Changes"):
            self.assertIn(token, cliff_txt)


class ErrorLogging(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.log_dir = os.path.join(self.tmp, "log")
        self.app_log = os.path.join(self.log_dir, "error.txt")
        self.logger = ErrorLogger(self.log_dir, self.app_log)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_log_path_and_traceback(self):
        try:
            1 / 0
        except ZeroDivisionError as e:
            written = self.logger.write("chia cho 0", exc=e)
        self.assertEqual(written, self.app_log)
        with open(self.app_log, encoding="utf-8") as f:
            txt = f.read()
        self.assertRegex(txt, r"^\[\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\] \[app\] chia cho 0\n")
        self.assertIn("ZeroDivisionError: division by zero", txt)

    def test_log_rotation(self):
        os.makedirs(self.log_dir, exist_ok=True)
        with open(self.app_log, "w", encoding="utf-8") as f:
            f.write(("x" * 99 + "\n") * 5500)
        self.assertGreater(os.path.getsize(self.app_log), 524288)
        self.logger.write("sau xoay vong")
        self.assertLessEqual(os.path.getsize(self.app_log), 300000)
        with open(self.app_log, encoding="utf-8") as f:
            self.assertIn("sau xoay vong", f.read())

    def test_dev_config_separates_data_log_and_port(self):
        app_dir = os.path.join(self.tmp, "app")
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("AGYQUOTA_DEV", None)
            prod = AppConfig.from_base(app_dir, "1.9.0")
        with mock.patch.dict(os.environ, {"AGYQUOTA_DEV": "1"}, clear=False):
            dev = AppConfig.from_base(app_dir, "1.9.0")
        self.assertEqual(os.path.basename(prod.data_dir), "data")
        self.assertEqual(os.path.basename(prod.log_dir), "log")
        self.assertEqual(prod.port, 8765)
        self.assertEqual(os.path.basename(dev.data_dir), "data-dev")
        self.assertEqual(os.path.basename(dev.log_dir), "log-dev")
        self.assertEqual(dev.port, 8766)

    def test_session_log_filename_and_prune(self):
        cfg = AppConfig.from_base(os.path.join(self.tmp, "app"), "1.4.0")
        self.assertRegex(os.path.basename(cfg.app_log_path), r"^app_\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}\.log$")
        os.makedirs(self.log_dir, exist_ok=True)
        now = time.time()
        for i in range(5):
            p = os.path.join(self.log_dir, f"app_2026-01-0{i + 1}_00-00-00.log")
            with open(p, "w", encoding="utf-8") as f:
                f.write("old")
            os.utime(p, (now - 60 + i, now - 60 + i))
        cur_log = os.path.join(self.log_dir, "app_2026-12-15_16-00-00.log")
        logger = ErrorLogger(self.log_dir, cur_log, max_files=2, max_days=3650)
        logger.write("bat dau phien", level="INFO", tag="session")
        rem = [n for n in os.listdir(self.log_dir) if n.startswith("app_")]
        self.assertEqual(len(rem), 2)
        with open(cur_log, encoding="utf-8") as f:
            self.assertIn("[INFO] [session] bat dau phien", f.read())

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_cmd_watch_logs_spawned_cmd(self):
        from core.agy_cli import HiddenProcessRunner
        cur_log = os.path.join(self.log_dir, "app_2026-12-15_16-00-00.log")
        logger = ErrorLogger(self.log_dir, cur_log)
        runner = HiddenProcessRunner(logger)
        try:
            r = runner.run(
                [sys.executable, "-c", "import subprocess, time; p = subprocess.Popen(['cmd.exe', '/c', 'ping -n 2 127.0.0.1 >nul']); p.wait()"],
                timeout=10,
            )
            self.assertEqual(r.returncode, 0)
        finally:
            runner.close_desktop()
        with open(cur_log, encoding="utf-8") as f:
            txt = f.read()
        self.assertIn("[WARN] [cmd-watch]", txt)
        self.assertIn("cmd.exe", txt)


class TokenModeAndUnassigned(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = _make_config(self.tmp)
        os.makedirs(self.cfg.profiles_dir, exist_ok=True)
        self.app = A.AgyQuotaApp(self.cfg)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_accounts_excludes_empty_email_and_includes_week(self):
        now = int(time.time())
        c = self.app.db.connect()
        try:
            c.executescript(SCHEMA)
            c.execute(
                "INSERT INTO gen(conv,idx,ts,source,model,inp,out,cw,cr,acct) VALUES(?,?,?,?,?,?,?,?,?,?)",
                ("c1", 0, now, "antigravity", "m1", 10, 20, 5, 15, ""),
            )
            c.execute(
                "INSERT INTO gen(conv,idx,ts,source,model,inp,out,cw,cr,acct) VALUES(?,?,?,?,?,?,?,?,?,?)",
                ("c2", 0, now - 86400 * 2, "antigravity", "m1", 100, 200, 50, 150, "u@x.com"),
            )
            c.commit()
        finally:
            c.close()

        res = self.app.db.accounts(0, self.app.settings.load()["accounts"], self.app.quota.quota, self.app.quota.shared["email"])
        self.assertEqual([a["email"] for a in res], ["u@x.com"])
        self.assertEqual(res[0]["today"]["requests"], 0)
        self.assertEqual(res[0]["week"]["requests"], 1)
        self.assertEqual(res[0]["week"]["input"], 100)
        self.assertEqual(res[0]["week"]["output"], 200)

    def test_start_login_without_agy_raises_and_cleans_up(self):
        self.app.agy.find_agy = lambda: None
        with self.assertRaises(FileNotFoundError):
            self.app.logins.start("browser")
        self.assertEqual(os.listdir(self.cfg.profiles_dir), [])

    def test_estimate_5h_modes(self):
        now = int(time.time())
        c = self.app.db.connect()
        try:
            c.executescript(SCHEMA)
            est_idle = self.app.db.estimate_5h(c, "idle@x.com", now, None)
            self.assertEqual(est_idle["remain"], 100)
            self.assertFalse(est_idle["calibrated"])
            self.assertEqual(est_idle["tokens"], 0)

            c.execute(
                "INSERT INTO gen(conv,idx,ts,source,model,inp,out,cw,cr,acct) VALUES(?,?,?,?,?,?,?,?,?,?)",
                ("c1", 0, now - 600, "antigravity", "m1", 100, 150, 0, 50, "uncal@x.com"),
            )
            est_uncal = self.app.db.estimate_5h(c, "uncal@x.com", now, None)
            self.assertIsNone(est_uncal["remain"])
            self.assertEqual(est_uncal["tokens"], 300)
            self.assertEqual(est_uncal["requests"], 1)
            self.assertFalse(est_uncal["calibrated"])

            past_ex = now - 10 * 3600
            c.execute("INSERT INTO exhaust(ts,email,reset,file) VALUES(?,?,?,?)", (past_ex, "cal@x.com", past_ex + 3600, "f1.log"))
            c.execute(
                "INSERT INTO gen(conv,idx,ts,source,model,inp,out,cw,cr,acct) VALUES(?,?,?,?,?,?,?,?,?,?)",
                ("c2", 0, past_ex - 1000, "antigravity", "m1", 500, 500, 0, 0, "cal@x.com"),
            )
            c.execute(
                "INSERT INTO gen(conv,idx,ts,source,model,inp,out,cw,cr,acct) VALUES(?,?,?,?,?,?,?,?,?,?)",
                ("c3", 0, now - 300, "antigravity", "m1", 200, 200, 0, 0, "cal@x.com"),
            )
            c.commit()

            est_cal = self.app.db.estimate_5h(c, "cal@x.com", now, None)
            self.assertTrue(est_cal["calibrated"])
            self.assertEqual(est_cal["cap"], 1000)
            self.assertEqual(est_cal["remain"], 60)

            est_ex = self.app.db.estimate_5h(c, "cal@x.com", now, now + 1800)
            self.assertEqual(est_ex["remain"], 0)
            self.assertEqual(est_ex["reset"], now + 1800)
        finally:
            c.close()

    def test_refresh_quotas_without_agy_skips_fetch(self):
        self.app.agy.find_agy = lambda: None
        self.app.quota.shared["email"] = "old@x.com"
        self.app.agy.fetch_quota = lambda prof=None: (_ for _ in ()).throw(AssertionError("fetch_quota should not be called"))
        self.app.quota.refresh_all()
        self.assertIsNone(self.app.quota.shared["email"])
        self.assertEqual(self.app.quota.clock["total"], 0)
        self.assertEqual(self.app.quota.clock["done"], 0)

    def test_get_agy_install_reflects_find_agy(self):
        self.app.agy.find_agy = lambda: None
        st = self.app.installer.get_status()
        self.assertFalse(st["agy_ok"])
        self.assertIn("step", st)
        self.assertIn("detail", st)
        self.app.agy.find_agy = lambda: "C:/agy/agy.exe"
        self.assertTrue(self.app.installer.get_status()["agy_ok"])

    def test_estimate_5h_model_group_and_median_cap(self):
        now = int(time.time())
        c = self.app.db.connect()
        try:
            c.executescript(SCHEMA)
            for i, tot in enumerate((500, 1000, 9000)):
                ex_ts = now - (10 + i * 10) * 3600
                c.execute("INSERT INTO exhaust(ts,email,reset,file) VALUES(?,?,?,?)", (ex_ts, "med@x.com", ex_ts + 3600, f"f{i}.log"))
                c.execute(
                    "INSERT INTO gen(conv,idx,ts,source,model,inp,out,cw,cr,acct) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (f"cg{i}", 0, ex_ts - 600, "antigravity", "gemini-4-neon", tot, 0, 0, 0, "med@x.com"),
                )
                c.execute(
                    "INSERT INTO gen(conv,idx,ts,source,model,inp,out,cw,cr,acct) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (f"cc{i}", 0, ex_ts - 500, "antigravity", "claude-sonnet", 4000, 0, 0, 0, "med@x.com"),
                )
            c.execute(
                "INSERT INTO gen(conv,idx,ts,source,model,inp,out,cw,cr,acct) VALUES(?,?,?,?,?,?,?,?,?,?)",
                ("now_g", 0, now - 300, "antigravity", "gemini-4-neon", 300, 0, 0, 0, "med@x.com"),
            )
            c.execute(
                "INSERT INTO gen(conv,idx,ts,source,model,inp,out,cw,cr,acct) VALUES(?,?,?,?,?,?,?,?,?,?)",
                ("now_c", 0, now - 200, "antigravity", "claude-sonnet", 5000, 0, 0, 0, "med@x.com"),
            )
            c.execute(
                "INSERT INTO gen(conv,idx,ts,source,model,inp,out,cw,cr,acct) VALUES(?,?,?,?,?,?,?,?,?,?)",
                ("only_c", 0, now - 200, "antigravity", "claude-sonnet", 250, 0, 0, 0, "claudeonly@x.com"),
            )
            c.commit()

            est_gem = self.app.db.estimate_5h(c, "med@x.com", now, None)
            self.assertEqual(est_gem["group"], "gemini")
            self.assertEqual(est_gem["cap"], 1000)
            self.assertEqual(est_gem["tokens"], 300)
            self.assertEqual(est_gem["remain"], 70)

            est_all = self.app.db.estimate_5h(c, "claudeonly@x.com", now, None)
            self.assertEqual(est_all["group"], "all")
            self.assertEqual(est_all["tokens"], 250)
            self.assertIsNone(est_all["remain"])
        finally:
            c.close()

    def test_account_logs_and_models_include_effort(self):
        from core.storage import parse_duration_ms
        # protobuf Duration: field 1 (seconds=2 -> 0x08 0x02), field 2 (nanos=500000000 -> 0x10 ...)
        self.assertEqual(parse_duration_ms(b"\x08\x02\x10\x80\x88\xb5\xee\x01"), 2500)
        self.assertEqual(parse_duration_ms(b""), 0)

        now = int(time.time())
        c = self.app.db.connect()
        try:
            c.executescript(SCHEMA)
            c.execute(
                "INSERT INTO gen(conv,idx,ts,source,model,effort,inp,out,cw,cr,ctx,ctxmax,ttft_ms,gen_ms,think,acct) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                ("c1", 0, now - 60, "IDE", "Gemini Neon", "High", 10, 200, 0, 100, 12000, 200000, 1500, 2500, 50, "e@x.com"),
            )
            c.execute(
                "INSERT INTO gen(conv,idx,ts,source,model,effort,inp,out,cw,cr,ctx,ctxmax,ttft_ms,gen_ms,think,acct) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                ("c1", 1, now - 30, "IDE", "Gemini Neon", "Medium", 15, 25, 0, 150, 20000, 200000, 0, 0, 0, "e@x.com"),
            )
            c.execute(
                "INSERT INTO gen(conv,idx,ts,source,model,effort,inp,out,cw,cr,ctx,ctxmax,ttft_ms,gen_ms,think,acct) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                ("c2", 0, now - 10, "CLI", "Gemini Helium", "", 5, 10, 0, 50, 4000, 100000, 1000, 1000, 0, "e@x.com"),
            )
            c.commit()
        finally:
            c.close()

        logs = self.app.db.account_logs("e@x.com", "all", 0, 0, 10)
        self.assertEqual(logs["total"], 3)
        self.assertEqual([r["effort"] for r in logs["rows"]], ["", "Medium", "High"])
        self.assertEqual([r["idx"] for r in logs["rows"]], [0, 1, 0])
        self.assertEqual([r["ctx"] for r in logs["rows"]], [4000, 20000, 12000])
        self.assertEqual([r["ctxmax"] for r in logs["rows"]], [100000, 200000, 200000])
        self.assertEqual([r["ttft_ms"] for r in logs["rows"]], [1000, 0, 1500])
        self.assertEqual([r["gen_ms"] for r in logs["rows"]], [1000, 0, 2500])
        self.assertEqual([r["think"] for r in logs["rows"]], [0, 0, 50])

        detail = self.app.db.account_detail("e@x.com", "all", 0)
        by_key = {(m["model"], m["effort"]): m for m in detail["models"]}
        self.assertEqual(set(by_key), {("Gemini Neon", "High"), ("Gemini Neon", "Medium"), ("Gemini Helium", "")})
        self.assertEqual(by_key[("Gemini Neon", "High")]["ctx_avg"], 12000)
        self.assertEqual(by_key[("Gemini Neon", "High")]["ctx_max"], 12000)
        self.assertEqual(by_key[("Gemini Neon", "High")]["speed_tps"], 50.0)
        self.assertEqual(by_key[("Gemini Neon", "High")]["ttft_avg_ms"], 1500)
        self.assertEqual(by_key[("Gemini Neon", "High")]["think"], 50)
        self.assertIsNone(by_key[("Gemini Neon", "Medium")]["speed_tps"])
        self.assertEqual(detail["totals"]["speed_tps"], 35.0)
        self.assertTrue(all(len(pt) == 5 for pt in detail["series"]))

    def test_accounts_summary_aggregates_per_account_and_excludes_hidden(self):
        now = int(time.time())
        c = self.app.db.connect()
        try:
            c.executescript(SCHEMA)
            c.execute(
                "INSERT INTO gen(conv,idx,ts,source,model,effort,inp,out,cw,cr,ctx,ctxmax,ttft_ms,gen_ms,think,acct) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                ("c1", 0, now - 60, "IDE", "Gemini Neon", "High", 100, 200, 10, 500, 10000, 200000, 1000, 1000, 40, "a@x.com"),
            )
            c.execute(
                "INSERT INTO gen(conv,idx,ts,source,model,effort,inp,out,cw,cr,ctx,ctxmax,ttft_ms,gen_ms,think,acct) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                ("c2", 0, now - 30, "IDE", "Gemini Helium", "", 50, 100, 0, 250, 5000, 100000, 500, 500, 10, "b@x.com"),
            )
            c.execute(
                "INSERT INTO gen(conv,idx,ts,source,model,effort,inp,out,cw,cr,ctx,ctxmax,ttft_ms,gen_ms,think,acct) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                ("c3", 0, now - 10, "CLI", "Gemini Neon", "Low", 999, 999, 0, 999, 5000, 100000, 500, 500, 0, "hidden@x.com"),
            )
            c.commit()
        finally:
            c.close()

        settings_accounts = {
            "a@x.com": {"alias": "Acc A"},
            "hidden@x.com": {"alias": "Hidden", "hidden": True},
        }
        summary = self.app.db.accounts_summary("all", 0, settings_accounts)
        self.assertEqual([r["email"] for r in summary["rows"]], ["a@x.com", "b@x.com"])
        self.assertEqual(summary["rows"][0]["alias"], "Acc A")
        self.assertEqual(summary["rows"][0]["total_tokens"], 810)
        self.assertEqual(summary["rows"][0]["speed_tps"], 100.0)
        self.assertEqual(summary["totals"]["requests"], 2)
        self.assertEqual(summary["totals"]["total_tokens"], 1210)
        self.assertEqual(summary["totals"]["think"], 50)
        self.assertEqual(summary["totals"]["speed_tps"], 100.0)
        self.assertEqual(summary["step"], 86400)
        self.assertIn(len(summary["series"]), (365, 366))
        self.assertIn(summary["year"], summary["years"])
        self.assertTrue(all(len(pt) == 5 for pt in summary["series"]))
        self.assertTrue(any(pt[1] == 2 and pt[2] == 1210 and pt[3] == 82.4 and pt[4] == 100.0 for pt in summary["series"]))
        self.assertEqual({(m["model"], m["effort"]) for m in summary["models"]}, {("Gemini Neon", "High"), ("Gemini Helium", "")})

    def test_close_windows_closes_hwnd_and_terminates_view_proc(self):
        class DummyProc:
            def __init__(self):
                self.terminated = False

            def poll(self):
                return None

            def wait(self, timeout=None):
                raise subprocess.TimeoutExpired("dummy", timeout)

            def terminate(self):
                self.terminated = True

        proc = DummyProc()
        self.app.windows.view_proc = proc
        self.app.windows.find_windows = lambda: []
        self.app.windows.close_all()
        self.assertTrue(proc.terminated)
        self.assertIsNone(self.app.windows.view_proc)

    def test_hidden_startupinfo(self):
        si = hidden_startupinfo()
        if os.name == "nt":
            self.assertIsNotNone(si)
            self.assertTrue(si.dwFlags & getattr(subprocess, "STARTF_USESHOWWINDOW", 1))
            self.assertEqual(si.wShowWindow, 0)
        else:
            self.assertIsNone(si)


class TestUpdateMechanism(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = _make_config(self.tmp)
        self.logger = ErrorLogger(self.cfg.log_dir, self.cfg.app_log_path)
        self.settings = SettingsStore(self.cfg, self.logger)
        self.notifies = []
        self.updater = UpdateService(
            self.cfg,
            self.settings,
            self.logger,
            on_notify=lambda t, b: self.notifies.append((t, b)),
        )

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_is_newer_version(self):
        self.assertTrue(is_newer_version("v1.2.1", "1.2.0"))
        self.assertTrue(is_newer_version("2.0.0", "1.9.9"))
        self.assertFalse(is_newer_version("1.2.0", "1.2.0"))
        self.assertFalse(is_newer_version("v1.1.9", "1.2.0"))
        self.assertFalse(is_newer_version("bad-ver", "1.2.0"))

    def test_start_and_check_while_downloading_do_not_deadlock(self):
        self.updater.state["state"] = "downloading"
        for fn in (self.updater.start, self.updater.check):
            t = threading.Thread(target=fn, daemon=True)
            t.start()
            t.join(2)
            self.assertFalse(t.is_alive(), fn.__name__)

    def test_auto_update_setting_persists(self):
        self.assertFalse(self.settings.app_prefs()["auto_update"])
        p = self.settings.save_app_settings({"auto_update": True})
        self.assertTrue(p["auto_update"])
        self.assertTrue(self.settings.app_prefs()["auto_update"])

    def test_check_update_available_and_up_to_date(self):
        payload_new = json.dumps({
            "tag_name": "v9.9.9",
            "html_url": "https://github.com/nguyenduydan/AgyQuotaManager/releases/tag/v9.9.9",
            "body": "Release notes",
            "assets": [{
                "name": "AgyQuota-v9.9.9-win.zip",
                "browser_download_url": "https://github.com/nguyenduydan/AgyQuotaManager/releases/download/v9.9.9/AgyQuota-v9.9.9-win.zip",
            }],
        }).encode("utf-8")

        class _Resp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        with mock.patch.object(urllib.request, "urlopen", return_value=_Resp(payload_new)):
            st = self.updater.check(manual=True)
        self.assertTrue(st["available"])
        self.assertEqual(st["state"], "available")
        self.assertEqual(st["latest"], "9.9.9")
        self.assertTrue(st["can_apply"])
        self.assertEqual(len(self.notifies), 1)

        payload_same = json.dumps({
            "tag_name": f"v{A.APP_VERSION}",
            "html_url": UPDATE_RELEASES_URL,
            "assets": [],
        }).encode("utf-8")
        with mock.patch.object(urllib.request, "urlopen", return_value=_Resp(payload_same)):
            st2 = self.updater.check(manual=True)
        self.assertFalse(st2["available"])
        self.assertEqual(st2["state"], "up_to_date")
        self.assertFalse(st2["can_apply"])

    def test_check_update_auto_triggers_start_update(self):
        self.settings.save_app_settings({"auto_update": True})
        payload = json.dumps({
            "tag_name": "v9.9.9",
            "html_url": "https://github.com/nguyenduydan/AgyQuotaManager/releases/tag/v9.9.9",
            "assets": [{
                "name": "AgyQuota-v9.9.9-win.zip",
                "browser_download_url": "https://github.com/nguyenduydan/AgyQuotaManager/releases/download/v9.9.9/AgyQuota-v9.9.9-win.zip",
            }],
        }).encode("utf-8")

        class _Resp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        with mock.patch.object(urllib.request, "urlopen", return_value=_Resp(payload)), \
             mock.patch.object(self.updater, "start") as m_start:
            self.updater.check(manual=False)
        m_start.assert_called_once()

    def test_extract_and_apply_preserves_data_and_blocks_zip_slip(self):
        root_dir = os.path.join(self.tmp, "root")
        os.makedirs(os.path.join(root_dir, "data"), exist_ok=True)
        os.makedirs(os.path.join(root_dir, "app"), exist_ok=True)
        with open(os.path.join(root_dir, "data", "settings.json"), "w", encoding="utf-8") as f:
            f.write('{"keep": true}')
        with open(os.path.join(root_dir, "app", "agyquota.py"), "w", encoding="utf-8") as f:
            f.write("# old")

        good_zip = os.path.join(self.tmp, "good.zip")
        with zipfile.ZipFile(good_zip, "w") as zf:
            zf.writestr("app/agyquota.py", "# new")
            zf.writestr("app/web/index.html", "<h1>new</h1>")
            zf.writestr("data/settings.json", '{"keep": false}')

        stage = os.path.join(self.tmp, "stage")
        extract_update_zip(good_zip, stage)
        self.assertFalse(os.path.exists(os.path.join(stage, "data", "settings.json")))
        apply_staged_files(stage, root_dir, retries=2, delay=0.01)
        with open(os.path.join(root_dir, "data", "settings.json"), encoding="utf-8") as f:
            self.assertEqual(f.read(), '{"keep": true}')
        with open(os.path.join(root_dir, "app", "agyquota.py"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "# new")
        with open(os.path.join(root_dir, "app", "web", "index.html"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "<h1>new</h1>")

        bad_zip = os.path.join(self.tmp, "bad.zip")
        with zipfile.ZipFile(bad_zip, "w") as zf:
            zf.writestr("../escape.txt", "pwn")
        with self.assertRaises(ValueError):
            extract_update_zip(bad_zip, os.path.join(self.tmp, "bad_stage"))

        sym_zip = os.path.join(self.tmp, "sym.zip")
        with zipfile.ZipFile(sym_zip, "w") as zf:
            zi = zipfile.ZipInfo("app/agyquota.py")
            zi.external_attr = (0o120777 << 16)
            zf.writestr(zi, "/etc/passwd")
        with self.assertRaises(ValueError):
            extract_update_zip(sym_zip, os.path.join(self.tmp, "sym_stage"))

    def test_update_rejects_sha256_mismatch_and_untrusted_redirect(self):
        import io
        good_zip = os.path.join(self.tmp, "upd.zip")
        with zipfile.ZipFile(good_zip, "w") as zf:
            zf.writestr("app/agyquota.py", "# new")
        with open(good_zip, "rb") as f:
            payload = f.read()

        class FakeResp(io.BytesIO):
            def __init__(self, data, url):
                super().__init__(data)
                self._url = url
            def geturl(self):
                return self._url
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False

        # 1) Redirect sang host lạ phải bị chặn
        self.updater.state.update({
            "state": "downloading",
            "latest": "9.9.9",
            "asset_url": "https://github.com/nguyenduydan/AgyQuotaManager/releases/download/v9.9.9/upd.zip",
            "asset_name": "upd.zip",
            "asset_sha256": "a" * 64,
            "checksum_url": "",
        })
        with mock.patch("urllib.request.urlopen", return_value=FakeResp(payload, "https://evil.example.com/upd.zip")):
            self.updater._run()
        self.assertEqual(self.updater.get_status()["state"], "error")
        self.assertIn("Chuyển hướng", self.updater.get_status()["error"])

        # 2) Sai SHA-256 phải bị chặn
        self.updater.state.update({
            "state": "downloading",
            "latest": "9.9.9",
            "asset_url": "https://github.com/nguyenduydan/AgyQuotaManager/releases/download/v9.9.9/upd.zip",
            "asset_name": "upd.zip",
            "asset_sha256": "0" * 64,
            "checksum_url": "",
            "error": None,
        })
        with mock.patch("urllib.request.urlopen", return_value=FakeResp(payload, "https://objects.githubusercontent.com/upd.zip")):
            self.updater._run()
        self.assertEqual(self.updater.get_status()["state"], "error")
        self.assertIn("SHA-256", self.updater.get_status()["error"])

        # 3) Thiếu SHA-256 phải từ chối (fail-closed)
        self.updater.state.update({
            "state": "downloading",
            "latest": "9.9.9",
            "asset_url": "https://github.com/nguyenduydan/AgyQuotaManager/releases/download/v9.9.9/upd.zip",
            "asset_name": "upd.zip",
            "asset_sha256": "",
            "checksum_url": "",
            "error": None,
        })
        self.updater._run()
        self.assertEqual(self.updater.get_status()["state"], "error")
        self.assertIn("SHA-256", self.updater.get_status()["error"])

    def test_apply_staged_files_rolls_back_on_error(self):
        root_dir = os.path.join(self.tmp, "rb_root")
        stage_dir = os.path.join(self.tmp, "rb_stage")
        os.makedirs(os.path.join(root_dir, "app"), exist_ok=True)
        os.makedirs(os.path.join(stage_dir, "app", "core"), exist_ok=True)
        old_file = os.path.join(root_dir, "app", "agyquota.py")
        new_file = os.path.join(root_dir, "app", "core", "added.py")
        with open(old_file, "w", encoding="utf-8") as f:
            f.write("# original")
        with open(os.path.join(stage_dir, "app", "agyquota.py"), "w", encoding="utf-8") as f:
            f.write("# overwritten")
        with open(os.path.join(stage_dir, "app", "core", "added.py"), "w", encoding="utf-8") as f:
            f.write("# new")

        real_copy = shutil.copy2
        calls = {"n": 0}

        def _flaky_copy(src, dst, *a, **kw):
            if os.path.abspath(dst).startswith(os.path.abspath(root_dir)):
                calls["n"] += 1
                if calls["n"] == 2:
                    raise PermissionError("locked")
            return real_copy(src, dst, *a, **kw)

        with mock.patch("shutil.copy2", side_effect=_flaky_copy):
            with self.assertRaises(PermissionError):
                apply_staged_files(stage_dir, root_dir, retries=1, delay=0.0)
        with open(old_file, encoding="utf-8") as f:
            self.assertEqual(f.read(), "# original")
        self.assertFalse(os.path.exists(new_file))

    def test_write_checksums(self):
        sample = os.path.join(self.tmp, "AgyQuota-test.zip")
        with open(sample, "wb") as f:
            f.write(b"hello-agy")
        sums = build_release.write_checksums([sample, None], out_dir=self.tmp)
        self.assertTrue(os.path.exists(sums))
        with open(sums, encoding="utf-8") as f:
            content = f.read().strip()
        self.assertRegex(content, r"^[0-9a-f]{64}  AgyQuota-test\.zip$")

    def test_load_pending_update_error(self):
        os.makedirs(self.cfg.data_dir, exist_ok=True)
        err_path = os.path.join(self.cfg.data_dir, "update_error.json")
        with open(err_path, "w", encoding="utf-8") as f:
            json.dump({"error": "Không thể cập nhật AgyQuota.exe", "version": "9.9.9"}, f)
        msg = self.updater.load_pending_error()
        self.assertEqual(msg, "Không thể cập nhật AgyQuota.exe")
        self.assertFalse(os.path.exists(err_path))
        st = self.updater.get_status()
        self.assertEqual(st["state"], "error")
        self.assertEqual(st["error"], "Không thể cập nhật AgyQuota.exe")
        self.assertEqual(st["latest"], "9.9.9")

    def test_run_update_failure_sets_error_and_notifies(self):
        self.updater.state.update({
            "state": "downloading",
            "latest": "9.9.9",
            "available": True,
            "asset_url": "https://github.com/nguyenduydan/AgyQuotaManager/releases/download/v9.9.9/AgyQuota-v9.9.9-win.zip",
            "asset_sha256": "a" * 64,
        })
        with mock.patch.object(urllib.request, "urlopen", side_effect=OSError("network down")):
            self.updater._run()
        st = self.updater.get_status()
        self.assertEqual(st["state"], "error")
        self.assertIn("network down", st["error"])
        self.assertTrue(st["available"])
        self.assertEqual(len(self.notifies), 1)
        self.assertEqual(self.notifies[0][0], "Cập nhật thất bại")

    def test_launch_update_helper_hides_console_window(self):
        stage = os.path.join(self.tmp, "stage")
        os.makedirs(stage, exist_ok=True)
        with mock.patch.object(subprocess, "Popen") as m_popen:
            self.updater.spawn_updater_and_exit(stage, self.tmp, target_ver="1.3.1")
        m_popen.assert_called_once()
        kw = m_popen.call_args.kwargs
        self.assertEqual(kw["stdin"], subprocess.DEVNULL)
        self.assertEqual(kw["creationflags"], NO_WINDOW)
        detached = getattr(subprocess, "DETACHED_PROCESS", 0)
        if detached:
            self.assertFalse(kw["creationflags"] & detached)
        if sys.platform == "win32":
            self.assertIsNotNone(kw["startupinfo"])
        with open(os.path.join(self.tmp, "apply_update.py"), encoding="utf-8") as f:
            helper_src = f.read()
        self.assertNotIn("DETACHED_PROCESS", helper_src)

    def test_clear_data_preserves_settings_and_profiles(self):
        app = A.AgyQuotaApp(self.cfg)
        c = app.db.connect()
        try:
            c.executescript(SCHEMA)
            c.execute("INSERT OR REPLACE INTO files VALUES('f1', 1.0, 10)")
            c.execute("INSERT OR REPLACE INTO gen VALUES('c1',0,100,'m1','','IDE',1,2,0,0,0,0,0,0,0,'u@x.com')")
            c.commit()
        finally:
            c.close()
        os.makedirs(self.cfg.data_dir, exist_ok=True)
        with open(self.cfg.settings_path, "w", encoding="utf-8") as f:
            json.dump({"accounts": {"u@x.com": {"profile": "p1"}}}, f)
        prof = os.path.join(self.cfg.profiles_dir, "p1")
        os.makedirs(prof, exist_ok=True)
        tok = os.path.join(prof, "token.json")
        plog = os.path.join(prof, "agy.log")
        dlog = os.path.join(self.cfg.data_dir, "agy.log")
        for p in (tok, plog, dlog, self.cfg.quota_cache_path, self.cfg.app_log_path):
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8") as f:
                f.write("x")
        app.quota.quota["u@x.com"] = {"groups": []}
        app.quota.shared["email"] = "u@x.com"
        app.scanner.rescan_event.clear()
        app.quota.now_event.clear()

        res = app.clear_data()
        self.assertEqual(res, {"ok": True})
        c = app.db.connect()
        try:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM gen").fetchone()[0], 0)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM files").fetchone()[0], 0)
        finally:
            c.close()
        self.assertEqual(app.quota.quota, {})
        self.assertIsNone(app.quota.shared["email"])
        self.assertFalse(os.path.exists(self.cfg.quota_cache_path))
        self.assertFalse(os.path.exists(dlog))
        self.assertFalse(os.path.exists(plog))
        self.assertFalse(os.path.exists(self.cfg.app_log_path))
        self.assertTrue(os.path.exists(self.cfg.settings_path))
        self.assertTrue(os.path.exists(tok))
        self.assertTrue(app.scanner.rescan_event.is_set())
        self.assertTrue(app.quota.now_event.is_set())

    def test_run_hidden_captures_output_and_timeout(self):
        runner = HiddenProcessRunner()
        try:
            res = runner.run(
                [sys.executable, "-c", "import sys; print('ok'); print('err', file=sys.stderr)"],
                timeout=10,
            )
            self.assertEqual(res.returncode, 0)
            self.assertIn("ok", res.stdout)
            self.assertIn("err", res.stderr)
            with self.assertRaises(subprocess.TimeoutExpired):
                runner.run([sys.executable, "-c", "import time; time.sleep(5)"], timeout=0.2)
        finally:
            runner.close_desktop()

    def test_run_agy_uses_profile_or_data_cwd(self):
        runner = HiddenProcessRunner()
        agy = AgyClient(self.cfg, runner)
        prof = os.path.join(self.tmp, "p_cwd")
        with mock.patch.object(agy, "find_agy", return_value="agy.exe"), \
             mock.patch.object(runner, "run") as m_run:
            agy.run(["usage", "--json"], profile=prof, timeout=15)
            self.assertEqual(m_run.call_args.kwargs["cwd"], prof)
            self.assertTrue(os.path.isdir(prof))
            self.assertTrue(os.path.exists(os.path.join(prof, ".gemini", "antigravity-cli", "last_check.timestamp")))
            agy.run(["login", "--status"], profile=None, timeout=15)
            self.assertEqual(m_run.call_args.kwargs["cwd"], self.cfg.data_dir)
            self.assertTrue(os.path.isdir(self.cfg.data_dir))

    def test_run_hidden_concurrent_threads(self):
        import concurrent.futures

        runner = HiddenProcessRunner()
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
                futs = [
                    pool.submit(runner.run, [sys.executable, "-c", f"print('t{i}')"], timeout=10)
                    for i in range(6)
                ]
                results = [f.result() for f in futs]
            for i, res in enumerate(results):
                self.assertEqual(res.returncode, 0)
                self.assertIn(f"t{i}", res.stdout)
        finally:
            runner.close_desktop()

    def test_scan_once_progressive_batches_bind_early(self):
        import sqlite3
        import core.storage as storage_mod

        gem = os.path.join(self.tmp, "gemini")
        log_dir = os.path.join(gem, "antigravity", "log")
        conv_dir = os.path.join(gem, "antigravity", "conversations")
        os.makedirs(log_dir, exist_ok=True)
        os.makedirs(conv_dir, exist_ok=True)
        with open(os.path.join(log_dir, "cli-20200101_000000.log"), "w", encoding="utf-8") as f:
            f.write("I0101 00:00:00.000000 1 server_oauth.go:314] applyAuthResult: email=b@x.com, authMethod=consumer, quotaProject=\n")
        for i in range(5):
            dbp = os.path.join(conv_dir, f"conv-{i}.db")
            sc = sqlite3.connect(dbp)
            sc.execute("CREATE TABLE steps (idx INT, metadata BLOB)")
            sc.execute("CREATE TABLE gen_metadata (idx INT, data BLOB)")
            sc.execute("INSERT INTO gen_metadata VALUES (0, X'')")
            sc.commit()
            sc.close()

        db = UsageDatabase(self.cfg.db_path, gem, os.path.join(self.tmp, "missing.json"))
        db.init_schema()
        scanner = LogScanner(db, self.logger)
        seen_last_scan = []
        orig_sleep = storage_mod.time.sleep
        caller = threading.current_thread()

        def _spy_sleep(sec):
            if threading.current_thread() is caller:
                seen_last_scan.append(scanner.get_status()["last_scan"])
            orig_sleep(0)

        with mock.patch.object(storage_mod, "FIRST_SCAN_BATCH", 2), \
             mock.patch.object(storage_mod, "NEXT_SCAN_BATCH", 2), \
             mock.patch.object(storage_mod.time, "sleep", side_effect=_spy_sleep):
            scanner.scan_once()

        self.assertGreaterEqual(len(seen_last_scan), 2)
        self.assertTrue(all(ts > 0 for ts in seen_last_scan))
        st = scanner.get_status()
        self.assertFalse(st["scanning"])
        self.assertEqual(st["done"], 6)
        self.assertEqual(st["total"], 6)
        c = db.connect()
        try:
            accts = {r[0] for r in c.execute("SELECT acct FROM gen")}
        finally:
            c.close()
        self.assertEqual(accts, {"b@x.com"})

    def test_ide_conv_not_split_when_scanner_starts_mid_conversation(self):
        import sqlite3

        gem = os.path.join(self.tmp, "gemini")
        conv_dir = os.path.join(gem, "antigravity", "conversations")
        os.makedirs(conv_dir, exist_ok=True)
        now = int(time.time())
        dbp = os.path.join(conv_dir, "conv-ide.db")
        sc = sqlite3.connect(dbp)
        sc.execute("CREATE TABLE steps (idx INT, metadata BLOB)")
        sc.execute("CREATE TABLE gen_metadata (idx INT, data BLOB)")
        sc.execute("INSERT INTO gen_metadata VALUES (0, X''), (1, X'')")
        sc.commit()
        sc.close()
        os.utime(dbp, (now - 120, now - 120))

        app_storage = os.path.join(self.tmp, "app_storage.json")
        with open(app_storage, "w", encoding="utf-8") as f:
            json.dump({"agy.onboarding.lastLoginUsername": "new@x.com"}, f)

        db = UsageDatabase(self.cfg.db_path, gem, app_storage)
        db.init_schema()
        c = db.connect()
        try:
            with c:
                c.execute("INSERT INTO auth VALUES (?, 'old@x.com', 'ide', '')", (now - 86400,))
        finally:
            c.close()

        scanner = LogScanner(db, self.logger)
        scanner.scan_once()

        c = db.connect()
        try:
            accts = {r[0] for r in c.execute("SELECT acct FROM gen")}
        finally:
            c.close()
        self.assertEqual(accts, {"new@x.com"})

    def test_scanner_logs_parse_error_and_unbound_once(self):
        import sqlite3

        gem = os.path.join(self.tmp, "gemini")
        conv_dir = os.path.join(gem, "antigravity", "conversations")
        os.makedirs(conv_dir, exist_ok=True)
        # DB hỏng để kích hoạt lỗi parse_conv_file
        bad_db = os.path.join(conv_dir, "broken.db")
        with open(bad_db, "wb") as f:
            f.write(b"not a sqlite db")
        # DB hợp lệ nhưng không có auth/log nên acct sẽ rỗng
        good_db = os.path.join(conv_dir, "unbound.db")
        sc = sqlite3.connect(good_db)
        sc.execute("CREATE TABLE steps (idx INT, metadata BLOB)")
        sc.execute("CREATE TABLE gen_metadata (idx INT, data BLOB)")
        sc.execute("INSERT INTO gen_metadata VALUES (0, X'')")
        sc.commit()
        sc.close()

        db = UsageDatabase(self.cfg.db_path, gem, os.path.join(self.tmp, "missing.json"))
        db.init_schema()
        scanner = LogScanner(db, self.logger)
        scanner.scan_once()
        scanner.scan_once()

        with open(self.cfg.app_log_path, encoding="utf-8") as f:
            content = f.read()
        self.assertEqual(content.count("parse_conv_file failed"), 1)
        self.assertIn("broken.db", content)
        self.assertEqual(content.count("chưa gán được tài khoản"), 1)

    def test_rebind_accounts_priority_and_skip_unchanged_log(self):
        import core.storage as storage_mod

        gem = os.path.join(self.tmp, "gemini")
        log_dir = os.path.join(gem, "antigravity-cli", "log")
        os.makedirs(log_dir, exist_ok=True)
        log_path = os.path.join(log_dir, "cli-20260101_000000.log")
        with open(log_path, "w", encoding="utf-8") as f:
            f.write("I0101 00:01:00.000000 1 s.go:1] noise line\n")

        db = UsageDatabase(self.cfg.db_path, gem, os.path.join(self.tmp, "missing.json"))
        db.init_schema()
        c = db.connect()
        try:
            with c:
                c.executemany(
                    "INSERT INTO auth VALUES (?, ?, ?, '')",
                    [
                        (100, "ide1@x.com", "ide"),
                        (500, "ide2@x.com", "ide"),
                        (50, "cli1@x.com", "cli"),
                    ],
                )
                c.executemany(
                    "INSERT INTO convacct VALUES (?, ?, ?, '')",
                    [
                        ("conv-ca", 200, "ca1@x.com"),
                        ("conv-ca", 400, "ca2@x.com"),
                    ],
                )
                c.executemany(
                    "INSERT INTO gen VALUES (?, ?, ?, 'm', '', ?, 0, 0, 0, 0, 0, 0, 0, 0, 0, NULL)",
                    [
                        ("conv-ca", 0, 150, "IDE"),
                        ("conv-ca", 1, 250, "IDE"),
                        ("conv-ca", 2, 450, "IDE"),
                        ("conv-ide-short", 0, 200, "IDE"),
                        ("conv-ide-short", 1, 600, "IDE"),
                        ("conv-ide-long", 0, 200, "IDE"),
                        ("conv-ide-long", 1, 23000, "IDE"),
                        ("conv-cli", 0, 200, "CLI"),
                        ("conv-ide-fallback", 0, 60, "IDE"),
                    ],
                )
            with c:
                storage_mod._rebind_accounts(c)
            got = {
                (r[0], r[1]): r[2]
                for r in c.execute("SELECT conv, idx, acct FROM gen")
            }
        finally:
            c.close()

        self.assertEqual(got[("conv-ca", 0)], "ca1@x.com")
        self.assertEqual(got[("conv-ca", 1)], "ca1@x.com")
        self.assertEqual(got[("conv-ca", 2)], "ca2@x.com")
        self.assertEqual(got[("conv-ide-short", 0)], "ide2@x.com")
        self.assertEqual(got[("conv-ide-short", 1)], "ide2@x.com")
        self.assertEqual(got[("conv-ide-long", 0)], "ide1@x.com")
        self.assertEqual(got[("conv-ide-long", 1)], "ide2@x.com")
        self.assertEqual(got[("conv-cli", 0)], "cli1@x.com")
        self.assertEqual(got[("conv-ide-fallback", 0)], "cli1@x.com")

        scanner = LogScanner(db, self.logger)
        with mock.patch.object(storage_mod, "_rebind_accounts", wraps=storage_mod._rebind_accounts) as spy:
            scanner.scan_once()
            self.assertEqual(spy.call_count, 0)
            with open(log_path, "a", encoding="utf-8") as f:
                f.write("I0101 00:02:00.000000 1 s.go:1] another noise line\n")
            scanner.scan_once()
            self.assertEqual(spy.call_count, 0)
            with open(log_path, "a", encoding="utf-8") as f:
                f.write("I0101 00:02:10.000000 1 s.go:1] Created conversation 11111111-1111-1111-1111-111111111111\n")
                f.write("I0101 00:02:11.000000 1 s.go:1] applyAuthResult: email=new@x.com,\n")
            scanner.scan_once()
            self.assertEqual(spy.call_count, 1)

    def test_init_schema_creates_file_indexes_on_existing_db(self):
        import sqlite3
        from core.config import SCHEMA_VERSION

        os.makedirs(os.path.dirname(self.cfg.db_path), exist_ok=True)
        c = sqlite3.connect(self.cfg.db_path)
        try:
            c.executescript(
                "CREATE TABLE files(path TEXT PRIMARY KEY, mtime REAL, size INT);"
                "CREATE TABLE gen(conv TEXT, idx INT, ts INT, model TEXT, effort TEXT DEFAULT '', source TEXT,"
                " inp INT, out INT, cw INT, cr INT, ctx INT, ctxmax INT,"
                " ttft_ms INT DEFAULT 0, gen_ms INT DEFAULT 0, think INT DEFAULT 0, acct TEXT, PRIMARY KEY(conv, idx)) WITHOUT ROWID;"
                "CREATE TABLE auth(ts INT, email TEXT, src TEXT, file TEXT);"
                "CREATE TABLE convacct(conv TEXT, ts INT, email TEXT, file TEXT);"
                "CREATE TABLE exhaust(ts INT, email TEXT, reset INT, file TEXT);"
            )
            c.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
            c.commit()
        finally:
            c.close()

        db = UsageDatabase(self.cfg.db_path, self.tmp, os.path.join(self.tmp, "missing.json"))
        db.init_schema()
        c = db.connect()
        try:
            names = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='index'")}
        finally:
            c.close()
        self.assertTrue({"auth_file", "convacct_file", "exhaust_file"}.issubset(names))

    def test_parse_conv_file_incremental_and_fallback(self):
        import sqlite3
        from core.storage import parse_conv_file

        conv_dir = os.path.join(self.tmp, "antigravity", "conversations")
        os.makedirs(conv_dir, exist_ok=True)
        dbp = os.path.join(conv_dir, "inc-conv.db")
        sc = sqlite3.connect(dbp)
        sc.execute("CREATE TABLE steps (idx INT, metadata BLOB)")
        sc.execute("CREATE TABLE gen_metadata (idx INT, data BLOB)")
        sc.executemany("INSERT INTO gen_metadata VALUES (?, X'')", [(0,), (1,)])
        sc.commit()
        sc.close()

        rows, is_inc = parse_conv_file(dbp, "antigravity")
        self.assertFalse(is_inc)
        self.assertEqual([r[1] for r in rows], [0, 1])

        # Không thêm dòng mới -> skip hoàn toàn
        rows, is_inc = parse_conv_file(dbp, "antigravity", prev_count=2, after_idx=1)
        self.assertTrue(is_inc)
        self.assertEqual(rows, [])

        # Thêm dòng idx=2 -> đọc tăng dần đúng 1 dòng
        sc = sqlite3.connect(dbp)
        sc.execute("INSERT INTO gen_metadata VALUES (2, X'')")
        sc.commit()
        sc.close()
        rows, is_inc = parse_conv_file(dbp, "antigravity", prev_count=2, after_idx=1)
        self.assertTrue(is_inc)
        self.assertEqual([r[1] for r in rows], [2])

        # File bị reset/giảm dòng -> fallback full parse
        sc = sqlite3.connect(dbp)
        sc.execute("DELETE FROM gen_metadata WHERE idx >= 1")
        sc.commit()
        sc.close()
        rows, is_inc = parse_conv_file(dbp, "antigravity", prev_count=3, after_idx=2)
        self.assertFalse(is_inc)
        self.assertEqual([r[1] for r in rows], [0])

    def test_metrics_cache_and_trim_cooldown(self):
        m = SystemMetrics(self.cfg.db_path)
        if not m._win_ready:
            self.skipTest("Windows only")
        with mock.patch.object(m, "_process_tree_pids", wraps=m._process_tree_pids) as spy:
            first = m.collect()
            second = m.collect()
            self.assertEqual(first, second)
            self.assertEqual(spy.call_count, 1)
            m._cache_ts -= m.METRICS_CACHE_TTL_SEC + 1
            m.collect()
            self.assertEqual(spy.call_count, 2)

        with mock.patch("core.desktop.gc.collect") as gc_spy, \
             mock.patch.object(m._ps, "EmptyWorkingSet"):
            m.trim_memory()
            m.trim_memory()
            self.assertEqual(gc_spy.call_count, 1)
            m.trim_memory(force=True)
            self.assertEqual(gc_spy.call_count, 2)

    def test_update_sse_payload_validation_and_cooldown(self):
        from core.updater import UpdateService
        upd = UpdateService(self.cfg, SettingsStore(self.cfg.settings_path, self.logger), self.logger)
        self.assertFalse(upd._handle_sse_payload("not-json"))
        self.assertFalse(upd._handle_sse_payload(json.dumps({"event": "keepalive"})))
        self.assertFalse(upd._handle_sse_payload(json.dumps({"event": "message", "message": "https://evil.com"})))
        self.assertFalse(upd._handle_sse_payload(json.dumps({"event": "message", "message": f"v{self.cfg.app_version}"})))
        self.assertFalse(upd.wake_event.is_set())

        self.assertTrue(upd._handle_sse_payload(json.dumps({"event": "message", "message": "v99.0.0"})))
        self.assertTrue(upd.wake_event.is_set())
        upd.wake_event.clear()

        # Trong thời gian cooldown phải bỏ qua ping trùng
        self.assertFalse(upd._handle_sse_payload(json.dumps({"event": "message", "message": "v99.0.1"})))
        self.assertFalse(upd.wake_event.is_set())

    def test_update_check_uses_etag_and_handles_304(self):
        import io
        import urllib.error
        from core.updater import UpdateService

        upd = UpdateService(self.cfg, SettingsStore(self.cfg.settings_path, self.logger), self.logger)

        class _Resp:
            headers = {"ETag": '"abc123"'}
            def read(self):
                return json.dumps({"tag_name": f"v{upd.config.app_version}", "assets": []}).encode()
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False

        seen_headers = []

        def _fake_urlopen(req, timeout=10):
            seen_headers.append(dict(req.header_items()))
            if len(seen_headers) == 1:
                return _Resp()
            raise urllib.error.HTTPError(req.full_url, 304, "Not Modified", {}, io.BytesIO(b""))

        with mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            st1 = upd.check(manual=False)
            st2 = upd.check(manual=False)

        self.assertEqual(st1["state"], "up_to_date")
        self.assertEqual(st2["state"], "up_to_date")
        self.assertEqual(seen_headers[1].get("If-none-match"), '"abc123"')


class TestQuotaHttpServer(unittest.TestCase):
    def setUp(self):
        from types import SimpleNamespace
        from core.server import QuotaHttpServer, QuotaRequestHandler

        self.tmp = tempfile.mkdtemp()
        self.logged = []
        self.refreshed = 0
        self.fail_accounts = False

        def _accounts(*_a):
            if self.fail_accounts:
                raise RuntimeError("secret internal path C:\\Users\\leak")
            return []

        app_stub = SimpleNamespace(
            port=0,
            api_token="tok-secret-123",
            last_ping=0.0,
            config=SimpleNamespace(
                base_dir=os.path.join(ROOT, "app"),
                app_icon_path=os.path.join(self.tmp, "app.ico"),
                app_version=A.APP_VERSION,
                data_dir=self.tmp,
            ),
            logger=SimpleNamespace(write=lambda msg, exc=None: self.logged.append(msg)),
            scanner=SimpleNamespace(get_status=lambda: {"scanning": False, "done": 0, "total": 0, "last_scan": 1, "errors": 0}),
            settings=SimpleNamespace(
                refresh_minutes=lambda: 5,
                app_prefs=lambda: {},
                hidden_accounts=lambda: [],
                load=lambda: {"accounts": {}},
            ),
            quota=SimpleNamespace(
                clock={"last": 1, "next": None, "fetching": False, "done": 0, "total": 0},
                quota={},
                shared={"email": None},
            ),
            metrics=SimpleNamespace(collect=lambda: None),
            agy=SimpleNamespace(find_agy=lambda: None),
            updater=SimpleNamespace(get_status=lambda: {"state": "idle"}),
            db=SimpleNamespace(accounts=_accounts),
            trigger_refresh=lambda: setattr(self, "refreshed", self.refreshed + 1),
        )
        self.srv = QuotaHttpServer(("127.0.0.1", 0), QuotaRequestHandler, app_stub)
        app_stub.port = self.srv.server_address[1]
        self.port = app_stub.port
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _raw_req(self, method, path, headers=None, body=b""):
        import http.client
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        conn.request(method, path, body=body, headers=headers or {})
        resp = conn.getresponse()
        data = resp.read()
        conn.close()
        return resp.status, data

    def test_get_injects_api_token_and_validates_host(self):
        code, html = self._raw_req("GET", "/")
        self.assertEqual(code, 200)
        self.assertIn(b'<meta name="agy-token" content="tok-secret-123">', html)
        self.assertIn(b'<meta name="agy-dev" content="">', html)
        with mock.patch.dict(os.environ, {"AGYQUOTA_DEV": "1"}):
            dev_code, dev_html = self._raw_req("GET", "/")
        self.assertEqual(dev_code, 200)
        self.assertIn(b'<meta name="agy-dev" content="1">', dev_html)
        bad_code, _ = self._raw_req("GET", "/api/ping", headers={"Host": "evil.com:80"})
        self.assertEqual(bad_code, 403)

    def test_serves_web_assets_and_blocks_traversal(self):
        c1, css = self._raw_req("GET", "/styles/tokens.css")
        self.assertEqual(c1, 200)
        self.assertIn(b"--accent:", css)
        c2, js = self._raw_req("GET", "/js/main.js")
        self.assertEqual(c2, 200)
        self.assertIn(b"loadAccountList", js)
        for bad_path in (
            "/js/../../app/agyquota.py",
            "/styles/%2e%2e/index.html",
            "/js/nonexistent.js",
            "/styles/tokens.txt",
        ):
            code, _ = self._raw_req("GET", bad_path)
            self.assertEqual(code, 404, bad_path)

    def test_post_requires_token_and_validates_content_length(self):
        c1, _ = self._raw_req("POST", "/api/rescan", headers={"Content-Type": "application/json"}, body=b"{}")
        self.assertEqual(c1, 403)
        c2, _ = self._raw_req("POST", "/api/rescan", headers={"Content-Type": "application/json", "X-Agy-Token": "wrong"}, body=b"{}")
        self.assertEqual(c2, 403)
        c3, _ = self._raw_req("POST", "/api/rescan", headers={"Content-Type": "application/json", "X-Agy-Token": "tok-secret-123"}, body=b"{}")
        self.assertEqual(c3, 200)
        self.assertEqual(self.refreshed, 1)
        c4, _ = self._raw_req("POST", "/api/rescan", headers={"Content-Type": "application/json", "X-Agy-Token": "tok-secret-123", "Content-Length": "-1"})
        self.assertEqual(c4, 413)
        import http.client, time
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        try:
            conn.putrequest("POST", "/api/rescan")
            conn.putheader("Content-Type", "application/json")
            conn.putheader("Content-Length", "2")
            conn.endheaders()
            time.sleep(0.002)
            conn.send(b"{}")
            resp = conn.getresponse()
            resp.read()
            self.assertEqual(resp.status, 403)
        finally:
            conn.close()

    def test_500_hides_internal_exception_details(self):
        self.fail_accounts = True
        code, data = self._raw_req("GET", "/api/accounts?tz=0")
        self.assertEqual(code, 500)
        self.assertNotIn(b"secret internal path", data)
        self.assertIn("Lỗi máy chủ nội bộ".encode("utf-8"), data)
        self.assertTrue(any("secret internal path" in m for m in self.logged))

    def test_dev_mode_skips_exe_lock(self):
        from types import SimpleNamespace
        from core.desktop import WindowManager
        wm = WindowManager(
            SimpleNamespace(root_dir=self.tmp, base_dir=os.path.join(self.tmp, "app"), data_dir=self.tmp),
            SimpleNamespace(),
            SimpleNamespace(write=lambda *a, **kw: None),
        )
        os.makedirs(os.path.join(self.tmp, "app", "webview2"), exist_ok=True)
        with open(os.path.join(self.tmp, "AgyQuota.exe"), "wb") as f:
            f.write(b"MZ")
        with open(os.path.join(self.tmp, "app", "webview2", "WebView2Loader.dll"), "wb") as f:
            f.write(b"MZ")
        with mock.patch.dict(os.environ, {"AGYQUOTA_DEV": "1"}), \
             mock.patch.object(WindowManager, "has_webview2", return_value=True), \
             mock.patch.object(WindowManager, "_apply_icon_soon"), \
             mock.patch("subprocess.Popen") as p_open, \
             mock.patch("webbrowser.open") as wb_open:
            wm.open("http://127.0.0.1:8765")
        for call in p_open.call_args_list:
            self.assertNotIn("--view", call.args[0])
        self.assertTrue(p_open.called or wb_open.called)

    def test_git_hook_commit_message_validation(self):
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import git_hook_check

        for valid in (
            "feat(ui): thêm hiệu ứng mượt",
            "fix: sửa lỗi switch",
            "chore(agents)!: cập nhật rules",
            "Merge branch 'main'",
            "Release v1.8.1",
        ):
            ok, _ = git_hook_check.validate_commit_message(valid)
            self.assertTrue(ok, valid)

        for invalid in ("", "# comment only\n", "update code", "Feat(ui): viết hoa"):
            ok, _ = git_hook_check.validate_commit_message(invalid)
            self.assertFalse(ok, invalid)


if __name__ == "__main__":
    unittest.main()
