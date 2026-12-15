import json, os, re, shutil, subprocess, sys, tempfile, time, unittest, zipfile
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import agyquota as A
import build_release
import bump_version

LOG = """\
I1231 23:59:00.000000 1 server.go:1432] Created conversation 11111111-1111-1111-1111-111111111111 (backend=X)
I1231 23:59:01.000000 1 server_oauth.go:314] applyAuthResult: email=A@X.com, authMethod=consumer, quotaProject=
I0101 00:00:05.000000 1 server.go:1811] Streaming conversation 22222222-2222-2222-2222-222222222222
E0101 00:01:00.000000 1 errorreport.go:282] agent executor error: Individual quota reached. Please upgrade. Resets in 2h33m19s.: RESOURCE_EXHAUSTED
"""


class ParseLog(unittest.TestCase):
    def parse(self, name):
        d = tempfile.mkdtemp()
        p = os.path.join(d, name)
        with open(p, "w", encoding="utf-8") as f:
            f.write(LOG)
        return p, A.parse_log(p)

    def test_cli_log(self):
        p, (auth, convs, exh) = self.parse("cli-20261231_235800.log")
        t_auth = int(datetime(2026, 12, 31, 23, 59, 1).timestamp())
        self.assertEqual(auth, [(t_auth, "a@x.com", "cli", p)])
        # hoi thoai truoc dong dang nhap van duoc gan cho tai khoan cua phien
        self.assertEqual([(c, e) for c, _, e, _ in convs],
                         [("11111111-1111-1111-1111-111111111111", "a@x.com"),
                          ("22222222-2222-2222-2222-222222222222", "a@x.com")])
        # sang nam moi: 01/01 thuoc nam 2027
        t_exh = int(datetime(2027, 1, 1, 0, 1, 0).timestamp())
        self.assertEqual(exh, [(t_exh, "a@x.com", t_exh + 2 * 3600 + 33 * 60 + 19, p)])

    def test_acp_log_is_ide(self):
        _, (auth, _, _) = self.parse("acp-login-20261231_235800-1.log")
        self.assertEqual(auth[0][2], "ide")

    def test_duration(self):
        self.assertEqual(A.parse_duration("61h3m12s"), 61 * 3600 + 192)
        self.assertEqual(A.parse_duration("29m3s"), 29 * 60 + 3)
        self.assertEqual(A.parse_duration("4.5s"), 4)


class ParseUsage(unittest.TestCase):
    def test_groups_and_reset(self):
        text = ('{"status":"SUCCESS","command":{"name":"usage","data":{"groups":[{"name":"Gemini Models","buckets":['
                '{"window":"weekly","remaining_fraction":0.4,"reset_time":"2026-12-19T09:45:09Z"},'
                '{"window":"5h","remaining_fraction":1}]}]}}}')
        self.assertEqual(A.parse_usage(text), [{"name": "Gemini Models", "buckets": [
            {"window": "weekly", "remaining": 0.4, "reset": int(datetime.fromisoformat("2026-12-19T09:45:09+00:00").timestamp())},
            {"window": "5h", "remaining": 1, "reset": None}]}])

    def test_not_json(self):
        self.assertIsNone(A.parse_usage("Error: not signed in"))


class AccountSettings(unittest.TestCase):
    def setUp(self):
        self.orig, A.SETTINGS = A.SETTINGS, os.path.join(tempfile.mkdtemp(), "settings.json")

    def tearDown(self):
        A.SETTINGS = self.orig

    def test_rename_hide_keeps_profile(self):
        A.update_account("new@mail.com", profile="new_mail_com")
        A.save_account_settings({"email": " New@Mail.com ", "alias": "Phụ"})
        A.save_account_settings({"email": "new@mail.com", "hidden": True})
        self.assertEqual(A.load_settings()["accounts"]["new@mail.com"],
                         {"alias": "Phụ", "hidden": True, "profile": "new_mail_com"})

    def test_refresh_minutes(self):
        self.assertEqual(A.refresh_minutes(), A.REFRESH_DEFAULT)  # chua cai dat -> mac dinh
        A.update_account("a@b.com", alias="x")
        A.set_refresh_minutes(15)
        self.assertEqual(A.refresh_minutes(), 15)
        self.assertEqual(A.load_settings()["accounts"]["a@b.com"]["alias"], "x")  # khong mat cai dat tai khoan
        with self.assertRaises(ValueError):
            A.set_refresh_minutes(7)

    def test_rejects_bad_email(self):
        with self.assertRaises(ValueError):
            A.save_account_settings({"email": "khong-phai-email"})


class RefreshQuotasProgress(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.orig = (A.SETTINGS, A.PROFILES, A.QUOTA_CACHE, A.signed_in_email, A.fetch_quota, A.find_agy, dict(A.quota_clock), dict(A.quota), dict(A.shared))
        A.SETTINGS = os.path.join(self.tmp, "settings.json")
        A.PROFILES = os.path.join(self.tmp, "profiles")
        A.QUOTA_CACHE = os.path.join(self.tmp, "quota_cache.json")
        os.makedirs(os.path.join(A.PROFILES, "u1_mail_com"), exist_ok=True)
        A.update_account("u1@mail.com", profile="u1_mail_com")
        A.quota.clear()

    def tearDown(self):
        A.SETTINGS, A.PROFILES, A.QUOTA_CACHE, A.signed_in_email, A.fetch_quota, A.find_agy, clk, q, sh = self.orig
        A.quota_clock.clear(); A.quota_clock.update(clk)
        A.quota.clear(); A.quota.update(q)
        A.shared.clear(); A.shared.update(sh)

    def test_updates_done_and_total(self):
        A.find_agy = lambda: "agy"
        A.signed_in_email = lambda: "u2@mail.com"
        A.fetch_quota = lambda prof=None: {"groups": [], "fetched": 1, "error": None}
        A.refresh_quotas()
        self.assertEqual(A.quota_clock["total"], 2)
        self.assertEqual(A.quota_clock["done"], 2)
        self.assertEqual(set(A.quota.keys()), {"u1@mail.com", "u2@mail.com"})
        self.assertTrue(os.path.exists(A.QUOTA_CACHE))

    def test_app_metrics(self):
        m = A.app_metrics()
        if os.name == "nt":
            self.assertIsNotNone(m)
            self.assertGreater(m["ram_mb"], 0)
            self.assertGreaterEqual(m["cpu_pct"], 0)
            self.assertEqual(m["pid"], os.getpid())

    def test_ensure_icon(self):
        p = os.path.join(self.tmp, "app.ico")
        A.ensure_icon(p)
        with open(p, "rb") as f:
            data = f.read()
        self.assertTrue(data.startswith(b"\x00\x00\x01\x00"))
        self.assertIn(b"\x89PNG\r\n\x1a\n", data)

    def test_profile_env_isolation(self):
        env_p = A._profile_env("C:/tmp/prof1")
        self.assertEqual(env_p["USERPROFILE"], "C:/tmp/prof1")
        self.assertEqual(env_p["HOME"], "C:/tmp/prof1")
        self.assertEqual(env_p["AGY_CLI_FORCE_FILE_TOKEN_STORAGE"], "1")
        env_d = A._profile_env(None)
        self.assertEqual(env_d.get("USERPROFILE"), os.environ.get("USERPROFILE"))


class AppSettingsAndRelease(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.orig = (A.SETTINGS, A.DATA)
        A.SETTINGS = os.path.join(self.tmp, "settings.json")
        A.DATA = self.tmp

    def tearDown(self):
        A.SETTINGS, A.DATA = self.orig

    def test_save_app_settings_and_hidden_accounts(self):
        A.update_account("h1@mail.com", alias="An1", hidden=True)
        A.update_account("v1@mail.com", alias="Hien1", hidden=False)
        self.assertEqual(A.hidden_accounts(), [{"email": "h1@mail.com", "alias": "An1"}])
        self.assertEqual(A.app_prefs()["ui_view"], "classic")

        p = A.save_app_settings({"close_to_tray": False, "notify_threshold": 10, "refresh_minutes": 15, "ui_view": "focus"})
        self.assertFalse(p["close_to_tray"])
        self.assertEqual(p["notify_threshold"], 10)
        self.assertEqual(p["refresh_minutes"], 15)
        self.assertEqual(p["ui_view"], "focus")

        with self.assertRaises(ValueError):
            A.save_app_settings({"notify_threshold": 99})
        with self.assertRaises(ValueError):
            A.save_app_settings({"ui_view": "grid"})

    def test_build_release_zip_excludes_data(self):
        zp = build_release.build_zip(self.tmp)
        self.assertTrue(os.path.exists(zp))
        with zipfile.ZipFile(zp) as zf:
            names = set(zf.namelist())
            exe_hdr = zf.read("AgyQuota.exe")[:2]
        self.assertEqual(names, {
            "AgyQuota.exe", "README.md", "app/agyquota.py", "app/web/index.html",
            "app/webview2/Microsoft.Web.WebView2.Core.dll",
            "app/webview2/Microsoft.Web.WebView2.WinForms.dll",
            "app/webview2/WebView2Loader.dll",
        })
        self.assertEqual(exe_hdr, b"MZ")
        self.assertFalse(any(n.startswith(("data/", "log/")) for n in names))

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
        exe_out = build_release.build_exe(os.path.join(self.tmp, "AgyQuota_test.exe"))
        self.assertTrue(os.path.exists(exe_out))

    def test_launcher_loads_webview2_with_motw(self):
        if os.name != "nt":
            self.skipTest("Windows only")
        tmp = tempfile.mkdtemp()
        proc = None
        try:
            exe = build_release.build_exe(os.path.join(tmp, "AgyQuota.exe"))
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
        self.assertEqual(bump_version.infer_part(["fix: a", "feat(ui): b"]), "minor")
        self.assertEqual(bump_version.infer_part(["feat!: breaking"]), "major")
        cl = bump_version.insert_changelog("# Changelog\n\n## [1.0.0] - 2026-12-15\n- Init\n", "1.0.1", "2026-12-16", ["fix: bug"])
        self.assertLess(cl.index("## [1.0.1] - 2026-12-16"), cl.index("## [1.0.0] - 2026-12-15"))
        self.assertIn("AgyQuota-v1.0.1-win.zip", cl)


class ErrorLogging(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.orig = (A.LOG_DIR, A.APP_LOG)
        A.LOG_DIR = os.path.join(self.tmp, "log")
        A.APP_LOG = os.path.join(A.LOG_DIR, "error.txt")

    def tearDown(self):
        A.LOG_DIR, A.APP_LOG = self.orig

    def test_log_path_and_traceback(self):
        self.assertEqual(os.path.basename(self.orig[0]), "log")
        self.assertEqual(os.path.basename(self.orig[1]), "error.txt")
        try:
            1 / 0
        except ZeroDivisionError as e:
            written = A.log_error("chia cho 0", exc=e)
        self.assertEqual(written, A.APP_LOG)
        with open(A.APP_LOG, encoding="utf-8") as f:
            txt = f.read()
        self.assertRegex(txt, r"^\[\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\] \[app\] chia cho 0\n")
        self.assertIn("ZeroDivisionError: division by zero", txt)

    def test_log_rotation(self):
        os.makedirs(A.LOG_DIR, exist_ok=True)
        with open(A.APP_LOG, "w", encoding="utf-8") as f:
            f.write(("x" * 99 + "\n") * 5500)
        self.assertGreater(os.path.getsize(A.APP_LOG), 524288)
        A.log_error("sau xoay vong")
        self.assertLessEqual(os.path.getsize(A.APP_LOG), 300000)
        with open(A.APP_LOG, encoding="utf-8") as f:
            self.assertIn("sau xoay vong", f.read())


class TokenModeAndUnassigned(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.orig = (A.DB, A.SETTINGS, A.PROFILES, A.find_agy, dict(A.quota))
        A.DB = os.path.join(self.tmp, "usage.db")
        A.SETTINGS = os.path.join(self.tmp, "settings.json")
        A.PROFILES = os.path.join(self.tmp, "profiles")
        os.makedirs(A.PROFILES, exist_ok=True)
        A.quota.clear()

    def tearDown(self):
        A.DB, A.SETTINGS, A.PROFILES, A.find_agy, q = self.orig
        A.quota.clear()
        A.quota.update(q)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_accounts_excludes_empty_email_and_includes_week(self):
        now = int(time.time())
        c = A.db()
        try:
            c.executescript(A.SCHEMA)
            c.execute("INSERT INTO gen(conv,idx,ts,source,model,inp,out,cw,cr,acct) VALUES(?,?,?,?,?,?,?,?,?,?)",
                      ("c1", 0, now, "antigravity", "m1", 10, 20, 5, 15, ""))
            c.execute("INSERT INTO gen(conv,idx,ts,source,model,inp,out,cw,cr,acct) VALUES(?,?,?,?,?,?,?,?,?,?)",
                      ("c2", 0, now - 86400 * 2, "antigravity", "m1", 100, 200, 50, 150, "u@x.com"))
            c.commit()
        finally:
            c.close()

        res = A.accounts(0)
        self.assertEqual([a["email"] for a in res], ["u@x.com"])
        self.assertEqual(res[0]["today"]["requests"], 0)
        self.assertEqual(res[0]["week"]["requests"], 1)
        self.assertEqual(res[0]["week"]["input"], 100)
        self.assertEqual(res[0]["week"]["output"], 200)

    def test_start_login_without_agy_raises_and_cleans_up(self):
        A.find_agy = lambda: None
        with self.assertRaises(FileNotFoundError):
            A.start_login("browser")
        self.assertEqual(os.listdir(A.PROFILES), [])

    def test_estimate_5h_modes(self):
        now = int(time.time())
        c = A.db()
        try:
            c.executescript(A.SCHEMA)
            # 1) idle 5h (no recent gen, no exhaust) -> remain 100, calibrated False
            est_idle = A.estimate_5h(c, "idle@x.com", now, None)
            self.assertEqual(est_idle["remain"], 100)
            self.assertFalse(est_idle["calibrated"])
            self.assertEqual(est_idle["tokens"], 0)

            # 2) active 5h uncalibrated -> remain None, tokens > 0
            c.execute("INSERT INTO gen(conv,idx,ts,source,model,inp,out,cw,cr,acct) VALUES(?,?,?,?,?,?,?,?,?,?)",
                      ("c1", 0, now - 600, "antigravity", "m1", 100, 150, 0, 50, "uncal@x.com"))
            est_uncal = A.estimate_5h(c, "uncal@x.com", now, None)
            self.assertIsNone(est_uncal["remain"])
            self.assertEqual(est_uncal["tokens"], 300)
            self.assertEqual(est_uncal["requests"], 1)
            self.assertFalse(est_uncal["calibrated"])

            # 3) calibrated from past exhaust (1000 tokens before past exhaust, 400 tokens in current 5h -> remain 60)
            past_ex = now - 10 * 3600
            c.execute("INSERT INTO exhaust(ts,email,reset,file) VALUES(?,?,?,?)",
                      (past_ex, "cal@x.com", past_ex + 3600, "f1.log"))
            c.execute("INSERT INTO gen(conv,idx,ts,source,model,inp,out,cw,cr,acct) VALUES(?,?,?,?,?,?,?,?,?,?)",
                      ("c2", 0, past_ex - 1000, "antigravity", "m1", 500, 500, 0, 0, "cal@x.com"))
            c.execute("INSERT INTO gen(conv,idx,ts,source,model,inp,out,cw,cr,acct) VALUES(?,?,?,?,?,?,?,?,?,?)",
                      ("c3", 0, now - 300, "antigravity", "m1", 200, 200, 0, 0, "cal@x.com"))
            c.commit()

            est_cal = A.estimate_5h(c, "cal@x.com", now, None)
            self.assertTrue(est_cal["calibrated"])
            self.assertEqual(est_cal["cap"], 1000)
            self.assertEqual(est_cal["remain"], 60)

            # 4) active exhausted_until > now -> remain 0
            est_ex = A.estimate_5h(c, "cal@x.com", now, now + 1800)
            self.assertEqual(est_ex["remain"], 0)
            self.assertEqual(est_ex["reset"], now + 1800)
        finally:
            c.close()

    def test_refresh_quotas_without_agy_skips_fetch(self):
        orig_fetch, orig_shared = A.fetch_quota, A.shared.get("email")
        try:
            A.find_agy = lambda: None
            A.shared["email"] = "old@x.com"
            A.fetch_quota = lambda prof=None: (_ for _ in ()).throw(AssertionError("fetch_quota should not be called"))
            A.refresh_quotas()
            self.assertIsNone(A.shared["email"])
            self.assertEqual(A.quota_clock["total"], 0)
            self.assertEqual(A.quota_clock["done"], 0)
        finally:
            A.fetch_quota = orig_fetch
            A.shared["email"] = orig_shared

    def test_get_agy_install_reflects_find_agy(self):
        A.find_agy = lambda: None
        st = A.get_agy_install()
        self.assertFalse(st["agy_ok"])
        self.assertIn("step", st)
        self.assertIn("detail", st)
        A.find_agy = lambda: "C:/agy/agy.exe"
        self.assertTrue(A.get_agy_install()["agy_ok"])

    def test_estimate_5h_model_group_and_median_cap(self):
        now = int(time.time())
        c = A.db()
        try:
            c.executescript(A.SCHEMA)
            # 3 past exhausts for Gemini with 5h totals 500, 1000, 9000 -> median = 1000
            for i, tot in enumerate((500, 1000, 9000)):
                ex_ts = now - (10 + i * 10) * 3600
                c.execute("INSERT INTO exhaust(ts,email,reset,file) VALUES(?,?,?,?)",
                          (ex_ts, "med@x.com", ex_ts + 3600, f"f{i}.log"))
                c.execute("INSERT INTO gen(conv,idx,ts,source,model,inp,out,cw,cr,acct) VALUES(?,?,?,?,?,?,?,?,?,?)",
                          (f"cg{i}", 0, ex_ts - 600, "antigravity", "gemini-4-neon", tot, 0, 0, 0, "med@x.com"))
                # non-Gemini noise in the same window should be ignored
                c.execute("INSERT INTO gen(conv,idx,ts,source,model,inp,out,cw,cr,acct) VALUES(?,?,?,?,?,?,?,?,?,?)",
                          (f"cc{i}", 0, ex_ts - 500, "antigravity", "claude-sonnet", 4000, 0, 0, 0, "med@x.com"))
            # current 5h: 300 Gemini + 5000 Claude -> Gemini group uses 300/1000 => 70%
            c.execute("INSERT INTO gen(conv,idx,ts,source,model,inp,out,cw,cr,acct) VALUES(?,?,?,?,?,?,?,?,?,?)",
                      ("now_g", 0, now - 300, "antigravity", "gemini-4-neon", 300, 0, 0, 0, "med@x.com"))
            c.execute("INSERT INTO gen(conv,idx,ts,source,model,inp,out,cw,cr,acct) VALUES(?,?,?,?,?,?,?,?,?,?)",
                      ("now_c", 0, now - 200, "antigravity", "claude-sonnet", 5000, 0, 0, 0, "med@x.com"))
            # non-Gemini-only account falls back to group "all"
            c.execute("INSERT INTO gen(conv,idx,ts,source,model,inp,out,cw,cr,acct) VALUES(?,?,?,?,?,?,?,?,?,?)",
                      ("only_c", 0, now - 200, "antigravity", "claude-sonnet", 250, 0, 0, 0, "claudeonly@x.com"))
            c.commit()

            est_gem = A.estimate_5h(c, "med@x.com", now, None)
            self.assertEqual(est_gem["group"], "gemini")
            self.assertEqual(est_gem["cap"], 1000)
            self.assertEqual(est_gem["tokens"], 300)
            self.assertEqual(est_gem["remain"], 70)

            est_all = A.estimate_5h(c, "claudeonly@x.com", now, None)
            self.assertEqual(est_all["group"], "all")
            self.assertEqual(est_all["tokens"], 250)
            self.assertIsNone(est_all["remain"])
        finally:
            c.close()


    def test_close_windows_closes_hwnd_and_terminates_view_proc(self):
        class DummyProc:
            def __init__(self):
                self.terminated = False

            def poll(self):
                return None

            def wait(self, timeout=None):
                raise A.subprocess.TimeoutExpired("dummy", timeout)

            def terminate(self):
                self.terminated = True

        orig_proc = A.state.get("view_proc")
        orig_find = A._find_windows
        proc = DummyProc()
        try:
            A.state["view_proc"] = proc
            A._find_windows = lambda: []
            A.close_windows()
            self.assertTrue(proc.terminated)
            self.assertIsNone(A.state["view_proc"])
        finally:
            A.state["view_proc"] = orig_proc
            A._find_windows = orig_find


    def test_hidden_startupinfo(self):
        si = A._hidden_startupinfo()
        if os.name == "nt":
            self.assertIsNotNone(si)
            self.assertTrue(si.dwFlags & getattr(A.subprocess, "STARTF_USESHOWWINDOW", 1))
            self.assertEqual(si.wShowWindow, 0)
        else:
            self.assertIsNone(si)


if __name__ == "__main__":
    unittest.main()
