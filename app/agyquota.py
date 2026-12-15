#!/usr/bin/env python3
"""AgyQuota - quan ly muc dung Google Antigravity theo tai khoan, tu log local (chi dung stdlib).

Nguon du lieu (chi doc):
  ~/.gemini/*/conversations/*.db  -> tung luot goi model (token, model, thoi gian)
  ~/.gemini/*/log/*.log           -> tai khoan dang nhap (applyAuthResult), hoi thoai cua phien,
                                     su kien het quota that (RESOURCE_EXHAUSTED ... Resets in ...)
  %APPDATA%/Antigravity/app_storage.json -> tai khoan IDE hien tai
Quota that: chay CLI chinh thuc `agy usage --json`. Moi tai khoan dang nhap qua app co ho so CLI rieng
(data/profiles/<email>, USERPROFILE/HOME + AGY_CLI_FORCE_FILE_TOKEN_STORAGE) nen khong dung phien cua IDE.
Gom vao data/usage.db, phuc vu UI o http://127.0.0.1:<port>, mo bang cua so Edge/Chrome dang app.
"""
import ctypes, gc, glob, io, json, os, re, shutil, sqlite3, struct, subprocess, sys, tempfile, threading, time, traceback, zlib
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
DATA = os.path.join(ROOT, "data")
DB = os.path.join(DATA, "usage.db")
SETTINGS = os.path.join(DATA, "settings.json")
GEMINI = os.path.join(os.path.expanduser("~"), ".gemini")
APP_STORAGE = os.path.join(os.environ.get("APPDATA", ""), "Antigravity", "app_storage.json")
PORT = 8765
SCHEMA_VERSION = 3
SOURCE_LABEL = {"antigravity": "IDE", "antigravity-cli": "CLI"}
DEFAULT_ACCOUNT = {"alias": "", "hidden": False}
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
APP_VERSION = "1.2.0"
APP_AUMID = "AgyQuota.App"
PROFILES = os.path.join(DATA, "profiles")
QUOTA_CACHE = os.path.join(DATA, "quota_cache.json")
APP_ICON = os.path.join(DATA, "app.ico")
LOG_DIR = os.path.join(ROOT, "log")
APP_LOG = os.path.join(LOG_DIR, "error.txt")
_log_lock = threading.Lock()
START_TIME = time.time()
WARN_CHOICES = (0, 10, 15, 20)
UI_VIEWS = ("classic", "focus")
AUTOSTART_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
AUTOSTART_NAME = "AgyQuota"
AGY_DEFAULT = os.path.join(os.environ.get("LOCALAPPDATA", ""), "agy", "bin", "agy.exe")
AGY_INSTALL_CMD = "irm https://antigravity.google/cli/install.ps1 | iex"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
REFRESH_CHOICES = (0, 1, 2, 5, 10, 15, 30, 60)  # phut giua 2 lan hoi quota tu server, 0 = tat
REFRESH_DEFAULT = 5


def _hidden_startupinfo():
    if sys.platform != "win32":
        return None
    si = subprocess.STARTUPINFO()
    si.dwFlags |= getattr(subprocess, "STARTF_USESHOWWINDOW", 1)
    si.wShowWindow = getattr(subprocess, "SW_HIDE", 0)
    return si


def find_agy():
    return shutil.which("agy") or (AGY_DEFAULT if os.path.exists(AGY_DEFAULT) else None)


AGY = find_agy() or AGY_DEFAULT

# ---------------------------------------------------------------- protobuf thô
def _varint(b, i):
    r = s = 0
    while True:
        x = b[i]; i += 1
        r |= (x & 0x7F) << s; s += 7
        if x < 0x80:
            return r, i


def fields(b):
    """Cac truong cap tren cung cua protobuf: {so: [gia tri]} (varint->int, con lai->bytes)."""
    out, i, n = {}, 0, len(b)
    try:
        while i < n:
            k, i = _varint(b, i)
            f, w = k >> 3, k & 7
            if w == 0:
                v, i = _varint(b, i)
            elif w == 2:
                l, i = _varint(b, i); v = b[i:i + l]; i += l
            elif w == 1:
                v = b[i:i + 8]; i += 8
            elif w == 5:
                v = b[i:i + 4]; i += 4
            else:
                break
            out.setdefault(f, []).append(v)
    except IndexError:
        pass
    return out


def first(d, f, default=None):
    v = d.get(f)
    return v[0] if v else default


# ---------------------------------------------------------------- CSDL
SCHEMA = """
CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY, mtime REAL, size INT);
CREATE TABLE IF NOT EXISTS gen(conv TEXT, idx INT, ts INT, model TEXT, source TEXT,
  inp INT, out INT, cw INT, cr INT, ctx INT, ctxmax INT, acct TEXT, PRIMARY KEY(conv, idx)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS gen_ts ON gen(ts);
CREATE INDEX IF NOT EXISTS gen_acct ON gen(acct, ts);
CREATE TABLE IF NOT EXISTS auth(ts INT, email TEXT, src TEXT, file TEXT);
CREATE INDEX IF NOT EXISTS auth_ts ON auth(src, ts);
CREATE TABLE IF NOT EXISTS convacct(conv TEXT, ts INT, email TEXT, file TEXT);
CREATE INDEX IF NOT EXISTS convacct_i ON convacct(conv, ts);
CREATE TABLE IF NOT EXISTS exhaust(ts INT, email TEXT, reset INT, file TEXT);
"""
# Gan tai khoan cho 1 luot goi: hoi thoai co trong log phien CLI -> chinh xac;
# khong thi lay tai khoan dang nhap gan nhat truoc thoi diem do (uu tien cung nguon IDE).
ACCT_EXPR = """COALESCE(
  (SELECT email FROM convacct a WHERE a.conv=gen.conv AND a.ts<=gen.ts ORDER BY a.ts DESC LIMIT 1),
  (SELECT email FROM convacct a WHERE a.conv=gen.conv ORDER BY a.ts LIMIT 1),
  (SELECT email FROM auth WHERE gen.source='IDE' AND src='ide' AND ts<=gen.ts ORDER BY ts DESC LIMIT 1),
  (SELECT email FROM auth WHERE src='cli' AND ts<=gen.ts ORDER BY ts DESC LIMIT 1), '')"""

status = {"scanning": False, "done": 0, "total": 0, "last_scan": 0, "errors": 0}
status_lock = threading.Lock()
rescan = threading.Event()  # nut "Lam moi" -> quet ngay, khong cho het 20s


def db():
    c = sqlite3.connect(DB, timeout=30)
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA cache_size=-512")
    return c


def init_db():
    c = db()
    if c.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
        for t in ("files", "gen", "auth", "convacct", "exhaust"):  # chi la cache -> quet lai
            c.execute("DROP TABLE IF EXISTS " + t)
        c.executescript(SCHEMA)
        c.execute("PRAGMA user_version=%d" % SCHEMA_VERSION)
        c.commit()
    c.close()


# ---------------------------------------------------------------- quet hoi thoai
def parse_conv(path, source):
    conv = os.path.basename(path)[:-3]
    fallback = int(os.path.getmtime(path))
    c = sqlite3.connect(Path(path).as_uri() + "?mode=ro", uri=True, timeout=3)
    c.execute("PRAGMA cache_size=-256")
    try:
        # Moi luot goi model = 1 hang gen_metadata, tuong ung 1 step co truong 9 (usage) theo thu tu.
        stamps = []
        for (md,) in c.execute("SELECT metadata FROM steps WHERE metadata IS NOT NULL ORDER BY idx"):
            f = fields(md)
            if 9 in f:
                stamps.append(first(fields(first(f, 1, b"")), 1, 0) or fallback)
        rows = []
        nrows = c.execute("SELECT COUNT(*) FROM gen_metadata").fetchone()[0]
        for k, (idx, data) in enumerate(c.execute("SELECT idx, data FROM gen_metadata ORDER BY idx")):
            m = fields(first(fields(data), 1, b""))
            u = fields(first(m, 4, b""))
            cx = fields(first(fields(first(m, 9, b"")), 10, b""))
            name = (first(m, 21, b"") or first(m, 19, b"")).decode("utf-8", "replace")
            name = re.sub(r"\s*\(.*?\)\s*$", "", name) or "model-%s" % first(u, 1, "?")
            # so luong lech 1-2 hang la binh thuong: khi do anh xa theo ty le thay vi theo chi so
            ts = stamps[round(k * (len(stamps) - 1) / max(1, nrows - 1))] if stamps else fallback
            # field 4 = ModelUsageStats: 2 input, 3 output, 4 cache-write, 5 cache-read
            rows.append((conv, idx, ts, name, SOURCE_LABEL.get(source, source),
                         first(u, 2, 0), first(u, 3, 0), first(u, 4, 0), first(u, 5, 0),
                         first(cx, 1, 0), first(cx, 4, 0)))
        return rows
    finally:
        c.close()


# ---------------------------------------------------------------- quet log tai khoan
LINE = re.compile(r"^[IWEF](\d\d)(\d\d) (\d\d):(\d\d):(\d\d)")
AUTH = re.compile(r"applyAuthResult: email=([^,\s]+)")
CONV = re.compile(r"(?:Created conversation|Streaming conversation|found conversation) ([0-9a-f-]{36})")
EXH = re.compile(r"Individual quota reached.*?Resets in ((?:\d+h)?(?:\d+m)?(?:[\d.]+s)?)\.")


def parse_duration(s):
    m = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m)?(?:([\d.]+)s)?", s)
    return int((m and (int(m[1] or 0) * 3600 + int(m[2] or 0) * 60 + float(m[3] or 0))) or 0)


def parse_log(path):
    """-> (auth, convacct, exhaust) tu 1 file log phien. Gio trong log la gio dia phuong, khong co nam."""
    fm = re.search(r"(\d{4})(\d\d)\d\d_", os.path.basename(path))
    year, fmonth = (int(fm[1]), int(fm[2])) if fm else (datetime.fromtimestamp(os.path.getmtime(path)).year, 1)
    src = "ide" if os.path.basename(path).startswith("acp-") else "cli"  # acp-* = dang nhap tu IDE
    auth, convs, exh, cur, pending = [], [], [], None, []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            lm = LINE.match(line)
            if not lm:
                continue
            mo, d, hh, mi, ss = map(int, lm.groups())
            try:
                ts = int(datetime(year + (mo < fmonth), mo, d, hh, mi, ss).timestamp())  # qua nam moi
            except ValueError:
                continue
            if (a := AUTH.search(line)):
                cur = a[1].lower()
                auth.append((ts, cur, src, path))
                convs += [(cv, t, cur, path) for cv, t in pending]
                pending = []
            elif (cm := CONV.search(line)):
                (convs.append((cm[1], ts, cur, path)) if cur else pending.append((cm[1], ts)))
            elif cur and (em := EXH.search(line)):
                exh.append((ts, cur, ts + parse_duration(em[1]), path))
    return auth, convs, exh


def ide_account():
    try:
        with open(APP_STORAGE, encoding="utf-8") as f:
            v = json.load(f).get("agy.onboarding.lastLoginUsername", "")
        return v.lower() if "@" in v else None
    except (OSError, ValueError):
        return None


def scan_once():
    conn = db()
    known = {p: (m, s) for p, m, s in conn.execute("SELECT path, mtime, size FROM files")}

    def changed(pattern):
        out = []
        for p in glob.glob(pattern):
            try:
                st = os.stat(p)
            except OSError:
                continue
            if known.get(p) != (st.st_mtime, st.st_size):
                out.append((st.st_mtime, st.st_size, p))
        return sorted(out, reverse=True)

    logs = changed(os.path.join(GEMINI, "*", "log", "*.log"))
    convs = changed(os.path.join(GEMINI, "*", "conversations", "*.db"))
    with status_lock:
        status.update(scanning=True, done=0, total=len(logs) + len(convs))
    n = 0
    for mt, sz, p in logs:
        try:
            a, cv, ex = parse_log(p)
            with conn:
                for t in ("auth", "convacct", "exhaust"):
                    conn.execute(f"DELETE FROM {t} WHERE file=?", (p,))
                conn.executemany("INSERT INTO auth VALUES(?,?,?,?)", a)
                conn.executemany("INSERT INTO convacct VALUES(?,?,?,?)", cv)
                conn.executemany("INSERT INTO exhaust VALUES(?,?,?,?)", ex)
                conn.execute("INSERT OR REPLACE INTO files VALUES(?,?,?)", (p, mt, sz))
        except Exception:
            with status_lock:
                status["errors"] += 1
        n += 1
        with status_lock:
            status["done"] = n
    # Tai khoan IDE: ghi lai moi khi doi, de cac luot goi IDE sau nay duoc gan dung
    ide = ide_account()
    last = conn.execute("SELECT email FROM auth WHERE src='ide' ORDER BY ts DESC LIMIT 1").fetchone()
    ide_changed = bool(ide and (not last or last[0] != ide))
    if ide_changed:
        with conn:
            conn.execute("INSERT INTO auth VALUES(?,?,'ide','')", (int(time.time()), ide))
    for mt, sz, p in convs:
        try:
            rows = parse_conv(p, p.split(os.sep)[-3])
            conv = os.path.basename(p)[:-3]
            with conn:
                conn.execute("DELETE FROM gen WHERE conv=?", (conv,))
                conn.executemany("INSERT OR REPLACE INTO gen VALUES(?,?,?,?,?,?,?,?,?,?,?,NULL)", rows)
                conn.execute("INSERT OR REPLACE INTO files VALUES(?,?,?)", (p, mt, sz))
        except Exception:  # DB dang bi ghi/khoa: bo qua, vong sau thu lai
            with status_lock:
                status["errors"] += 1
        n += 1
        with status_lock:
            status["done"] = n
    with conn:  # log/tai khoan doi -> gan lai toan bo; khong thi chi gan hang moi
        conn.execute(f"UPDATE gen SET acct={ACCT_EXPR}" + ("" if logs or ide_changed else " WHERE acct IS NULL"))
    conn.close()
    should_trim = bool(logs or convs or not status["last_scan"])
    with status_lock:
        status.update(scanning=False, last_scan=int(time.time()))
    if should_trim:
        trim_memory()


def _write_log_file(path, entry):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.exists(path) and os.path.getsize(path) > 524288:
        with open(path, "rb") as f:
            f.seek(-262144, os.SEEK_END)
            tail = f.read().decode("utf-8", "replace").splitlines(True)[1:]
        with open(path, "w", encoding="utf-8") as f:
            f.writelines(tail)
    with open(path, "a", encoding="utf-8") as f:
        f.write(entry)


def log_error(msg, exc=None):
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
    entry = f"[{ts}] [app] {msg}{detail}\n"
    fallback = os.path.join(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir(), "AgyQuota", "log", "error.txt")
    with _log_lock:
        for path in (APP_LOG, fallback):
            try:
                _write_log_file(path, entry)
                return path
            except OSError:
                continue
    return None


_orig_sys_excepthook = sys.excepthook
_orig_threading_excepthook = getattr(threading, "excepthook", None)


def _sys_excepthook(exc_type, exc_value, exc_tb):
    if not issubclass(exc_type, KeyboardInterrupt):
        log_error(f"Uncaught exception: {exc_value}", exc=exc_value)
    _orig_sys_excepthook(exc_type, exc_value, exc_tb)


def _threading_excepthook(args):
    if not issubclass(args.exc_type, SystemExit):
        tname = getattr(args.thread, "name", "thread")
        log_error(f"Uncaught thread exception ({tname}): {args.exc_value}", exc=args.exc_value)
    if _orig_threading_excepthook:
        _orig_threading_excepthook(args)


sys.excepthook = _sys_excepthook
if _orig_threading_excepthook is not None:
    threading.excepthook = _threading_excepthook


def scanner_loop():
    while True:
        try:
            scan_once()
        except Exception as e:
            log_error(f"scanner_loop: {e}")
            with status_lock:
                status["scanning"] = False
                status["errors"] += 1
                if not status["last_scan"]:
                    status["last_scan"] = int(time.time())
        rescan.wait(20)
        rescan.clear()


# ---------------------------------------------------------------- cai dat theo tai khoan
def load_settings():
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            s = json.load(f)
        return s if isinstance(s.get("accounts"), dict) else {"accounts": {}}
    except (OSError, ValueError):
        return {"accounts": {}}


settings_lock = threading.Lock()


def _write_settings(s):
    tmp = SETTINGS + ".tmp"  # ghi nguyen tu de khong hong file khi crash
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=2)
    os.replace(tmp, SETTINGS)


def update_account(email, **fields):
    """Doc-sua-ghi settings cho 1 tai khoan."""
    with settings_lock:
        s = load_settings()
        cur = {**DEFAULT_ACCOUNT, **s["accounts"].get(email, {}), **fields}
        s["accounts"][email] = cur
        _write_settings(s)
        return cur


def refresh_minutes():
    v = load_settings().get("refresh_minutes", REFRESH_DEFAULT)
    return v if v in REFRESH_CHOICES else REFRESH_DEFAULT


def set_refresh_minutes(v):
    v = int(v)
    if v not in REFRESH_CHOICES:
        raise ValueError("Thời gian làm mới không hợp lệ")
    with settings_lock:
        s = load_settings()
        s["refresh_minutes"] = v
        _write_settings(s)
    if quota_clock["last"]:  # cap nhat lich ngay; vong lap quota se hoi trong <= 30s neu da den han
        quota_clock["next"] = quota_clock["last"] + v * 60 if v else None
    return v


def get_autostart():
    if sys.platform != "win32":
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY, 0, winreg.KEY_READ) as k:
            winreg.QueryValueEx(k, AUTOSTART_NAME)
            return True
    except OSError:
        return False


def _launch_cmd(extra=""):
    exe_app = os.path.join(ROOT, "AgyQuota.exe")
    if os.path.exists(exe_app):
        return f'"{exe_app}"' + (f" {extra}" if extra else "")
    py = sys.executable
    pw = os.path.join(os.path.dirname(py), "pythonw.exe")
    exe = pw if os.path.exists(pw) else py
    return f'"{exe}" "{os.path.abspath(__file__)}"' + (f" {extra}" if extra else "")


def set_autostart(enabled):
    if sys.platform != "win32":
        return False
    import winreg
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY) as k:
            if enabled:
                winreg.SetValueEx(k, AUTOSTART_NAME, 0, winreg.REG_SZ, _launch_cmd("--no-window"))
            else:
                try:
                    winreg.DeleteValue(k, AUTOSTART_NAME)
                except FileNotFoundError:
                    pass
    except OSError as e:
        log_error(f"autostart: {e}")
        raise ValueError("Không thể cập nhật Registry khởi động cùng Windows")
    return bool(enabled)


def app_prefs():
    s = load_settings()
    rm = s.get("refresh_minutes", REFRESH_DEFAULT)
    nt = s.get("notify_threshold", 15)
    uv = s.get("ui_view", "classic")
    return {
        "refresh_minutes": rm if rm in REFRESH_CHOICES else REFRESH_DEFAULT,
        "close_to_tray": bool(s.get("close_to_tray", True)),
        "notify_threshold": nt if nt in WARN_CHOICES else 15,
        "ui_view": uv if uv in UI_VIEWS else "classic",
        "autostart": get_autostart(),
    }


def save_app_settings(raw):
    if not isinstance(raw, dict):
        raise ValueError("Dữ liệu không hợp lệ")
    if "refresh_minutes" in raw:
        set_refresh_minutes(raw["refresh_minutes"])
    with settings_lock:
        s = load_settings()
        if "close_to_tray" in raw:
            s["close_to_tray"] = bool(raw["close_to_tray"])
        if "notify_threshold" in raw:
            nt = int(raw["notify_threshold"])
            if nt not in WARN_CHOICES:
                raise ValueError("Ngưỡng thông báo không hợp lệ")
            s["notify_threshold"] = nt
        if "ui_view" in raw:
            uv = str(raw["ui_view"]).strip().lower()
            if uv not in UI_VIEWS:
                raise ValueError("Chế độ giao diện không hợp lệ")
            s["ui_view"] = uv
        _write_settings(s)
    if "autostart" in raw:
        set_autostart(bool(raw["autostart"]))
    return app_prefs()


def hidden_accounts():
    cfg = load_settings()["accounts"]
    return [{"email": e, "alias": a.get("alias", "")} for e, a in sorted(cfg.items()) if a.get("hidden")]


def save_account_settings(raw):
    """Doi ten hien thi / an / hien tai khoan tu UI."""
    email = str(raw.get("email", "")).strip().lower()[:200]
    if email and not EMAIL.fullmatch(email):
        raise ValueError("Email không hợp lệ")
    fields = {"hidden": bool(raw.get("hidden", False))}  # gui lai khong co hidden = hien lai
    if "alias" in raw:
        fields["alias"] = str(raw["alias"]).strip()[:40]
    return update_account(email, **fields)


# ---------------------------------------------------------------- quota that qua CLI agy
quota = {}            # email -> {"groups": [...], "fetched": ts, "error": str|None}
shared = {"email": None}  # tai khoan dang dang nhap chung cho IDE + CLI tren may
quota_now = threading.Event()
quota_lock = threading.Lock()


def _profile_env(profile=None):
    env = dict(os.environ)
    if profile:  # ho so rieng: co lap USERPROFILE/HOME + luu token dang file, khong dung Credential Manager chung
        env.update(USERPROFILE=profile, HOME=profile, AGY_CLI_FORCE_FILE_TOKEN_STORAGE="1")
    return env


def run_agy(args, profile=None, timeout=60):
    exe = find_agy()
    if not exe:
        raise FileNotFoundError("Chưa cài Antigravity CLI (agy).")
    env = _profile_env(profile)
    log = os.path.join(profile or DATA, "agy.log")  # khong ghi vao ~/.gemini de khong lam nhieu log
    return subprocess.run([exe, "--log-file", log, *args], env=env, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout,
                          creationflags=NO_WINDOW, startupinfo=_hidden_startupinfo())


def signed_in_email(profile=None):
    try:
        m = re.search(r"Signed in as (\S+@[^\s(]+)", run_agy(["login", "--status"], profile, 30).stdout)
    except (OSError, subprocess.SubprocessError):
        return None
    return m[1].lower().rstrip(".") if m else None


def iso_ts(s):
    try:
        return int(datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()) if s else None
    except ValueError:
        return None


def parse_usage(text):
    """JSON cua `agy usage --json` -> [{name, buckets:[{window, remaining(0..1), reset(ts)}]}] hoac None."""
    try:
        groups = json.loads(text)["command"]["data"]["groups"]
    except (ValueError, KeyError, TypeError):
        return None
    return [{"name": g.get("name", ""),
             "buckets": [{"window": b.get("window", ""), "remaining": b.get("remaining_fraction"),
                          "reset": iso_ts(b.get("reset_time"))} for b in g.get("buckets", [])]}
            for g in groups]


def fetch_quota(profile=None):
    try:
        r = run_agy(["usage", "--json"], profile)
    except (OSError, subprocess.SubprocessError) as e:
        return {"groups": None, "fetched": int(time.time()), "error": str(e)}
    groups, err = parse_usage(r.stdout), None
    if groups is None:
        out = r.stdout + r.stderr
        err = "Phiên đăng nhập đã hết hạn" if "not signed in" in out else \
            (out.strip().splitlines() or ["Không lấy được quota"])[-1][:200]
    return {"groups": groups, "fetched": int(time.time()), "error": err}


def profile_of(email):
    p = load_settings()["accounts"].get(email, {}).get("profile")
    return os.path.join(PROFILES, p) if p and os.path.isdir(os.path.join(PROFILES, p)) else None


def load_quota_cache():
    try:
        with open(QUOTA_CACHE, encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d.get("quota"), dict):
            quota.update(d["quota"])
        if d.get("shared"):
            shared["email"] = d["shared"]
    except (OSError, ValueError):
        pass


def save_quota_cache():
    tmp = QUOTA_CACHE + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"shared": shared["email"], "quota": quota}, f, ensure_ascii=False)
        os.replace(tmp, QUOTA_CACHE)
    except OSError:
        pass


def refresh_quotas():
    if not find_agy():
        shared["email"] = None
        quota_clock.update(done=0, total=0)
        update_tray_tip()
        return
    targets = {e: os.path.join(PROFILES, a["profile"]) for e, a in load_settings()["accounts"].items()
               if a.get("profile") and os.path.isdir(os.path.join(PROFILES, a["profile"]))}
    quota_clock.update(done=0, total=len(targets))

    def _fetch(e, prof):
        res = fetch_quota(prof)
        with quota_lock:
            quota[e] = res
            quota_clock["done"] += 1

    def _shared():
        sh = signed_in_email()
        shared["email"] = sh
        if sh and sh not in targets:
            with quota_lock:
                targets[sh] = None
                quota_clock["total"] += 1
            _fetch(sh, None)

    threads = [threading.Thread(target=_shared, daemon=True)] + [
        threading.Thread(target=_fetch, args=(e, prof), daemon=True) for e, prof in list(targets.items())
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    for e in list(quota):  # bo cache cua tai khoan da dang xuat
        if e not in targets:
            del quota[e]
    save_quota_cache()
    _check_quota_alerts()
    update_tray_tip()
    trim_memory()


_sys_prev = {"wall": 0.0, "cpu": 0.0, "pct": 0.0}
if sys.platform == "win32":
    class _PMC(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
                    ("PrivateUsage", ctypes.c_size_t)]

    _k32 = ctypes.windll.kernel32
    _k32.GetCurrentProcess.restype = ctypes.c_void_p
    _ps = ctypes.windll.psapi
    _ps.GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.POINTER(_PMC), ctypes.c_ulong]
    _ps.EmptyWorkingSet.argtypes = [ctypes.c_void_p]
    _FT_P = ctypes.POINTER(ctypes.c_ulonglong)
    _k32.GetProcessTimes.argtypes = [ctypes.c_void_p, _FT_P, _FT_P, _FT_P, _FT_P]


def trim_memory():
    gc.collect()
    if sys.platform == "win32":
        _ps.EmptyWorkingSet(_k32.GetCurrentProcess())


def app_metrics():
    if sys.platform != "win32":
        return None
    h = _k32.GetCurrentProcess()
    pmc = _PMC()
    pmc.cb = ctypes.sizeof(pmc)
    if not _ps.GetProcessMemoryInfo(h, ctypes.byref(pmc), pmc.cb):
        return None
    c, e, k, u = ctypes.c_ulonglong(), ctypes.c_ulonglong(), ctypes.c_ulonglong(), ctypes.c_ulonglong()
    wall = time.monotonic()
    if _k32.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(e), ctypes.byref(k), ctypes.byref(u)):
        cpu = (k.value + u.value) / 1e7
        dw = wall - _sys_prev["wall"]
        if _sys_prev["wall"] and dw >= 0.4:
            _sys_prev["pct"] = round(min(100.0, max(0.0, (cpu - _sys_prev["cpu"]) / (dw * (os.cpu_count() or 1)) * 100)), 1)
            _sys_prev.update(wall=wall, cpu=cpu)
        elif not _sys_prev["wall"]:
            _sys_prev.update(wall=wall, cpu=cpu)
    try:
        db_mb = round(os.path.getsize(DB) / 1048576, 1)
    except OSError:
        db_mb = 0.0
    return {
        "ram_mb": round(pmc.WorkingSetSize / 1048576, 1),
        "priv_mb": round(pmc.PrivateUsage / 1048576, 1),
        "cpu_pct": _sys_prev["pct"],
        "db_mb": db_mb,
        "pid": os.getpid(),
        "uptime": int(time.time() - START_TIME),
    }


quota_clock = {"last": 0, "next": None, "fetching": False, "done": 0, "total": 0}


def quota_loop():
    while True:
        mins = refresh_minutes()  # doc lai moi vong -> doi cai dat co hieu luc ngay
        due = quota_clock["last"] + mins * 60 if mins else None
        quota_clock["next"] = due
        if not quota_clock["last"] or quota_now.is_set() or (due and time.time() >= due):
            quota_now.clear()
            quota_clock.update(fetching=True, done=0, total=0)
            try:
                refresh_quotas()
            except Exception as e:
                log_error(f"quota_loop: {e}")
            finally:
                quota_clock["fetching"] = False
                quota_clock["last"] = int(time.time())
            continue
        quota_now.wait(30 if due is None else min(30, max(1, due - time.time())))


# ---------------------------------------------------------------- dang nhap (trinh duyet / dan ma)
logins = {}


def safe_rmtree(path):
    if os.path.commonpath([os.path.abspath(path), PROFILES]) == PROFILES and os.path.abspath(path) != PROFILES:
        shutil.rmtree(path, ignore_errors=True)


def start_login(mode):
    exe = find_agy()
    if not exe:
        raise FileNotFoundError("Chưa cài Antigravity CLI (agy).")
    lid = os.urandom(8).hex()
    prof = os.path.join(PROFILES, "pending-" + lid)
    os.makedirs(prof, exist_ok=True)
    env = _profile_env(prof)
    args = [exe, "--log-file", os.path.join(prof, "agy.log"), "login"] + (["--no-browser"] if mode == "code" else [])
    try:
        p = subprocess.Popen(args, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding="utf-8", errors="replace",
                             creationflags=NO_WINDOW, startupinfo=_hidden_startupinfo())
    except OSError:
        safe_rmtree(prof)
        raise
    s = logins[lid] = {"proc": p, "profile": prof, "url": None, "state": "waiting", "email": None,
                       "error": None, "started": time.time()}
    threading.Thread(target=_watch_login, args=(s,), daemon=True).start()
    threading.Timer(600, lambda: p.poll() is None and p.kill()).start()  # bo do qua 10 phut -> huy
    for _ in range(100):  # cho link dang nhap (toi da ~10s)
        if s["url"] or s["state"] != "waiting":
            break
        time.sleep(0.1)
    return {"id": lid, "url": s["url"], "state": s["state"], "error": s["error"]}


def _watch_login(s):
    last = ""
    for line in s["proc"].stdout:
        if (m := re.search(r"https://accounts\.google\.com/\S+", line)) and not s["url"]:
            s["url"] = m[0]
        if line.strip():
            last = line.strip()
    rc = s["proc"].wait()
    email = signed_in_email(s["profile"]) if rc == 0 else None
    if not email:
        s.update(state="error", error=re.sub(r"^Error:\s*", "", last) or "Đăng nhập thất bại")
        return safe_rmtree(s["profile"])
    name = re.sub(r"[^a-z0-9]+", "_", email)[:60]
    final = os.path.join(PROFILES, name)
    safe_rmtree(final)  # dang nhap lai cung tai khoan -> thay ho so cu
    os.replace(s["profile"], final)
    update_account(email, profile=name, hidden=False)
    s.update(state="done", email=email)
    quota_now.set()


def submit_code(lid, code):
    s = logins.get(lid)
    code = str(code).strip()
    if not s or s["state"] != "waiting":
        raise ValueError("Phiên đăng nhập không còn hiệu lực")
    if not code or len(code) > 4096 or "\n" in code:
        raise ValueError("Mã không hợp lệ")
    s["proc"].stdin.write(code + "\n")
    s["proc"].stdin.flush()


def cancel_login(lid):
    s = logins.pop(lid, None)
    if s and s["proc"].poll() is None:
        s["proc"].kill()


def logout(email):
    prof = profile_of(email)
    if prof:
        try:
            run_agy(["logout"], prof, 30)
        except (OSError, subprocess.SubprocessError):
            pass
        safe_rmtree(prof)
    update_account(email, profile=None)
    quota.pop(email, None)


_agy_install_lock = threading.Lock()
agy_install_state = {"state": "idle", "step": "idle", "detail": None, "error": None}


def _run_agy_install():
    p = None
    last_line = ""
    try:
        p = subprocess.Popen(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", AGY_INSTALL_CMD],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            encoding="utf-8", errors="replace", creationflags=NO_WINDOW, startupinfo=_hidden_startupinfo(),
        )
        if p.stdout:
            for raw in p.stdout:
                line = raw.strip()
                if line:
                    last_line = line
                    with _agy_install_lock:
                        agy_install_state["detail"] = line[:160]
        p.wait(timeout=180)
        with _agy_install_lock:
            agy_install_state.update(step="verifying", detail="Đang kiểm tra agy.exe…")
        ok = bool(find_agy())
        with _agy_install_lock:
            if ok:
                agy_install_state.update(state="done", step="done", detail=None, error=None)
            else:
                msg = (last_line or "Cài đặt Antigravity CLI thất bại")[:200]
                agy_install_state.update(state="error", step="error", detail=None, error=msg)
        if ok:
            quota_now.set()
    except subprocess.TimeoutExpired:
        if p:
            p.kill()
        with _agy_install_lock:
            agy_install_state.update(state="error", step="error", detail=None, error="Quá thời gian cài đặt Antigravity CLI (180s).")
    except Exception as e:
        log_error(f"agy install error: {e}", exc=e)
        with _agy_install_lock:
            agy_install_state.update(state="error", step="error", detail=None, error=str(e)[:200])
    finally:
        if p and p.stdout:
            try:
                p.stdout.close()
            except OSError:
                pass


def start_agy_install():
    if find_agy():
        with _agy_install_lock:
            agy_install_state.update(state="done", step="done", detail=None, error=None)
            return {**agy_install_state, "agy_ok": True}
    if sys.platform != "win32":
        return {"state": "error", "step": "error", "detail": None, "error": "Chỉ hỗ trợ cài tự động trên Windows.", "agy_ok": False}
    with _agy_install_lock:
        if agy_install_state["state"] == "running":
            return {**agy_install_state, "agy_ok": False}
        agy_install_state.update(state="running", step="downloading", detail="Đang tải bộ cài Antigravity CLI…", error=None)
    threading.Thread(target=_run_agy_install, daemon=True).start()
    return {"state": "running", "step": "downloading", "detail": "Đang tải bộ cài Antigravity CLI…", "error": None, "agy_ok": False}


def get_agy_install():
    with _agy_install_lock:
        return {**agy_install_state, "agy_ok": bool(find_agy())}


# ---------------------------------------------------------------- truy van
_titles = {"t": 0, "v": {}}


def titles():
    if time.time() - _titles["t"] > 60:
        v = {}
        for p in glob.glob(os.path.join(GEMINI, "*", "conversation_summaries.db")):
            try:
                c = sqlite3.connect(Path(p).as_uri() + "?mode=ro", uri=True, timeout=3)
                v.update({k: t for k, t in c.execute("SELECT conversation_id, title FROM conversation_summaries")})
                c.close()
            except sqlite3.Error:
                pass
        _titles.update(t=time.time(), v=v)
    return _titles["v"]


def range_bounds(rng, tz, now):
    midnight = ((now + tz * 60) // 86400) * 86400 - tz * 60
    return {"today": midnight, "7d": now - 7 * 86400, "30d": now - 30 * 86400}.get(rng, 0), now + 1


TOTALS = ("SELECT COUNT(*), COALESCE(SUM(inp),0), COALESCE(SUM(out),0), COALESCE(SUM(cw),0), COALESCE(SUM(cr),0), "
          "MAX(ts) FROM gen WHERE acct=? AND ts>=? AND ts<?")
TOTAL_KEYS = ("requests", "input", "output", "cache_write", "cache_read", "last")
WIN_5H = 5 * 3600


def _median_cap(values):
    valid = sorted(v for v in values if v > 0)
    if not valid:
        return None
    n = len(valid)
    return valid[n // 2] if n % 2 else (valid[n // 2 - 1] + valid[n // 2]) // 2


def estimate_5h(conn, email, now, exhausted_until):
    gem_sql = " AND LOWER(model) LIKE '%gemini%'"
    reqs, tokens, oldest = conn.execute(
        f"SELECT COUNT(*), COALESCE(SUM(inp+out+cw+cr),0), MIN(ts) FROM gen WHERE acct=? AND ts>=? AND ts<?{gem_sql}",
        (email, now - WIN_5H, now + 1),
    ).fetchone()
    grp = "gemini"
    if reqs == 0:
        all_reqs, all_tokens, all_oldest = conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(inp+out+cw+cr),0), MIN(ts) FROM gen WHERE acct=? AND ts>=? AND ts<?",
            (email, now - WIN_5H, now + 1),
        ).fetchone()
        if all_reqs > 0:
            reqs, tokens, oldest, grp = all_reqs, all_tokens, all_oldest, "all"

    ex_rows = [r[0] for r in conn.execute("SELECT ts FROM exhaust WHERE email=? ORDER BY ts DESC LIMIT 5", (email,))]
    caps = [
        conn.execute(
            f"SELECT COALESCE(SUM(inp+out+cw+cr),0) FROM gen WHERE acct=? AND ts>=? AND ts<=?{gem_sql if grp == 'gemini' else ''}",
            (email, ex_ts - WIN_5H, ex_ts),
        ).fetchone()[0]
        for ex_ts in ex_rows
    ]
    cap = _median_cap(caps)
    if cap is None and grp == "gemini" and ex_rows:
        cap = _median_cap([
            conn.execute(
                "SELECT COALESCE(SUM(inp+out+cw+cr),0) FROM gen WHERE acct=? AND ts>=? AND ts<=?",
                (email, ex_ts - WIN_5H, ex_ts),
            ).fetchone()[0]
            for ex_ts in ex_rows
        ])
    active_ex = exhausted_until if exhausted_until and exhausted_until > now else None
    if active_ex:
        remain = 0
    elif cap:
        remain = max(1, min(100, round((1 - tokens / cap) * 100)))
    elif tokens == 0:
        remain = 100
    else:
        remain = None
    return {
        "remain": remain,
        "tokens": tokens,
        "requests": reqs,
        "cap": cap,
        "calibrated": bool(cap),
        "group": grp,
        "reset": active_ex or (oldest + WIN_5H if oldest else None),
    }


def accounts(tz):
    now = int(time.time())
    today, _ = range_bounds("today", tz, now)
    week_start, _ = range_bounds("7d", tz, now)
    cfg = load_settings()["accounts"]
    c = db()
    try:
        emails = {r[0] for r in c.execute("SELECT acct FROM gen GROUP BY acct UNION SELECT email FROM auth")}
        emails |= set(cfg) | set(quota)
        emails = [e for e in emails if e and not cfg.get(e, {}).get("hidden")]
        cur = {s: (c.execute("SELECT email FROM auth WHERE src=? ORDER BY ts DESC LIMIT 1", (s,)).fetchone() or [None])[0]
               for s in ("ide", "cli")}
        res = []
        for e in emails:
            s = {**DEFAULT_ACCOUNT, **cfg.get(e, {})}
            t = dict(zip(TOTAL_KEYS, c.execute(TOTALS, (e, today, now + 1)).fetchone()))
            w = dict(zip(TOTAL_KEYS, c.execute(TOTALS, (e, week_start, now + 1)).fetchone()))
            last = c.execute("SELECT MAX(ts) FROM gen WHERE acct=?", (e,)).fetchone()[0]
            ex = c.execute("SELECT ts, reset FROM exhaust WHERE email=? ORDER BY ts DESC LIMIT 1", (e,)).fetchone()
            ex_until = ex[1] if ex and ex[1] > now else None
            spark = [0] * 24
            for h, n in c.execute("SELECT (?-ts)/3600, COUNT(*) FROM gen WHERE acct=? AND ts>? GROUP BY 1",
                                  (now, e, now - 86400)):
                spark[23 - min(23, h)] = n
            res.append({
                "email": e, "alias": s["alias"], "current": [k.upper() for k, v in cur.items() if v == e],
                "today": t, "week": w, "last_active": last, "quota": quota.get(e),
                "est": estimate_5h(c, e, now, ex_until),
                "logged_in": bool(s.get("profile")), "shared": shared["email"] == e,
                "exhausted_until": ex_until,
                "last_exhausted": ex[0] if ex else None, "spark": spark,
            })
        res.sort(key=lambda a: (not a["current"], -(a["last_active"] or 0)))
        return res
    finally:
        c.close()


def account_detail(email, rng, tz):
    now = int(time.time())
    a, b = range_bounds(rng, tz, now)
    c = db()
    try:
        out = {"totals": dict(zip(TOTAL_KEYS, c.execute(TOTALS, (email, a, b)).fetchone()))}
        first_ts = c.execute("SELECT COALESCE(MIN(ts), ?) FROM gen WHERE acct=? AND ts>=?", (now, email, a)).fetchone()[0]
        step = 3600 if rng == "today" else 86400 if rng != "all" or now - first_ts < 120 * 86400 else 7 * 86400
        lo = a if rng != "all" else first_ts
        buckets = {bk * step - tz * 60: [n, tok] for bk, n, tok in c.execute(
            "SELECT (ts+?)/? AS bk, COUNT(*), SUM(inp+out+cr+cw) FROM gen WHERE acct=? AND ts>=? AND ts<? GROUP BY bk",
            (tz * 60, step, email, a, b))}
        series, t = [], ((lo + tz * 60) // step) * step - tz * 60
        while t < b:
            series.append([t] + buckets.get(t, [0, 0]))
            t += step
        out["series"], out["step"] = series, step
        out["models"] = [dict(zip(("model", "requests", "input", "output", "cache_write", "cache_read", "last"), r))
                         for r in c.execute("SELECT model, COUNT(*), SUM(inp), SUM(out), SUM(cw), SUM(cr), MAX(ts) "
                                            "FROM gen WHERE acct=? AND ts>=? AND ts<? GROUP BY model "
                                            "ORDER BY COUNT(*) DESC", (email, a, b))]
        return out
    finally:
        c.close()


def account_logs(email, rng, tz, page, size):
    a, b = range_bounds(rng, tz, int(time.time()))
    c = db()
    try:
        total = c.execute("SELECT COUNT(*) FROM gen WHERE acct=? AND ts>=? AND ts<?", (email, a, b)).fetchone()[0]
        tt = titles()
        rows = [{"ts": r[0], "source": r[1], "model": r[2], "conv": tt.get(r[3]) or "(không tên)",
                 "input": r[4], "output": r[5], "cache_write": r[6], "cache_read": r[7]}
                for r in c.execute("SELECT ts, source, model, conv, inp, out, cw, cr FROM gen "
                                   "WHERE acct=? AND ts>=? AND ts<? ORDER BY ts DESC, idx DESC LIMIT ? OFFSET ?",
                                   (email, a, b, size, page * size))]
        return {"total": total, "rows": rows}
    finally:
        c.close()


def export_csv(email, rng, tz):
    import csv
    a, b = range_bounds(rng, tz, int(time.time()))
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["time", "source", "conversation", "model", "input", "output", "cache_write", "cache_read"])
    c = db()
    try:
        for r in c.execute("SELECT ts, source, conv, model, inp, out, cw, cr FROM gen "
                           "WHERE acct=? AND ts>=? AND ts<? ORDER BY ts", (email, a, b)):
            w.writerow([datetime.fromtimestamp(r[0]).isoformat(sep=" ")] + list(r[1:]))
    finally:
        c.close()
    return buf.getvalue().encode("utf-8-sig")


# ---------------------------------------------------------------- HTTP
state = {"last_ping": 0.0, "port": PORT, "window_seen": False}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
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

    def _host_ok(self):  # chan DNS-rebinding: chi nhan Host la loopback cua chinh app
        return self.headers.get("Host") in ("127.0.0.1:%d" % state["port"], "localhost:%d" % state["port"])

    def do_GET(self):
        if not self._host_ok():
            return self._send(403, {"error": "forbidden"})
        u = urlparse(self.path)
        qs = {k: v[0] for k, v in parse_qs(u.query, keep_blank_values=True).items()}
        try:
            tz = int(qs.get("tz", 0))
            rng = qs.get("range") if qs.get("range") in ("today", "7d", "30d", "all") else "today"
            email = qs.get("email", "")
            if u.path in ("/", "/index.html"):
                with open(os.path.join(BASE, "web", "index.html"), "rb") as f:
                    return self._send(200, f.read(), "text/html; charset=utf-8")
            if u.path == "/favicon.ico":
                with open(ensure_icon(), "rb") as f:
                    return self._send(200, f.read(), "image/x-icon")
            if u.path == "/api/ping":
                state["last_ping"] = time.time()
                return self._send(200, {"app": "agyquota"})
            if u.path == "/api/accounts":
                with status_lock:
                    st = dict(status)
                st.update(refresh_minutes=refresh_minutes(), quota_last=quota_clock["last"], quota_next=quota_clock["next"],
                          quota_fetching=quota_clock["fetching"], quota_done=quota_clock["done"], quota_total=quota_clock["total"],
                          sys=app_metrics(), version=APP_VERSION, agy_ok=bool(find_agy()),
                          prefs=app_prefs(), hidden_accounts=hidden_accounts(), data_dir=DATA)
                return self._send(200, {"accounts": accounts(tz), "status": st})
            if u.path == "/api/account":
                return self._send(200, account_detail(email, rng, tz))
            if u.path == "/api/logs":
                size = max(1, min(100, int(qs.get("size", 10))))
                return self._send(200, account_logs(email, rng, tz, max(0, int(qs.get("page", 0))), size))
            if u.path == "/api/login/status":
                s = logins.get(qs.get("id", ""))
                if not s:
                    return self._send(404, {"error": "Phiên đăng nhập không tồn tại"})
                if s["state"] != "waiting":
                    logins.pop(qs["id"], None)
                return self._send(200, {k: s[k] for k in ("state", "email", "error", "url")})
            if u.path == "/api/agy/install":
                return self._send(200, get_agy_install())
            if u.path == "/api/export.csv":
                return self._send(200, export_csv(email, rng, tz), "text/csv; charset=utf-8",
                                  {"Content-Disposition": 'attachment; filename="agyquota-%s.csv"' % rng})
            return self._send(404, {"error": "not found"})
        except Exception as e:
            log_error(f"GET {self.path}: {e}", exc=e)
            return self._send(500, {"error": str(e)})

    def do_POST(self):
        origin = self.headers.get("Origin")
        if (not self._host_ok() or origin not in (None, "http://127.0.0.1:%d" % state["port"])
                or "application/json" not in (self.headers.get("Content-Type") or "")):
            return self._send(403, {"error": "forbidden"})
        try:
            path = urlparse(self.path).path
            n = int(self.headers.get("Content-Length", 0))
            if n > 10_000:
                return self._send(413, {"error": "too large"})
            body = json.loads(self.rfile.read(n) or b"{}")
            if path == "/api/rescan":  # quet lai log + hoi lai quota ngay
                rescan.set()
                quota_now.set()
                return self._send(200, {"ok": True})
            if path == "/api/account-settings":
                return self._send(200, save_account_settings(body))
            if path == "/api/settings":
                return self._send(200, save_app_settings(body))
            if path == "/api/open-data":
                if sys.platform == "win32":
                    os.startfile(DATA)
                return self._send(200, {"ok": True})
            if path == "/api/login/start":
                return self._send(200, start_login("code" if body.get("mode") == "code" else "browser"))
            if path == "/api/agy/install":
                return self._send(200, start_agy_install())
            if path == "/api/login/code":
                submit_code(str(body.get("id", "")), body.get("code", ""))
                return self._send(200, {"ok": True})
            if path == "/api/login/cancel":
                cancel_login(str(body.get("id", "")))
                return self._send(200, {"ok": True})
            if path == "/api/logout":
                logout(str(body.get("email", "")).lower())
                return self._send(200, {"ok": True})
            return self._send(404, {"error": "not found"})
        except (ValueError, TypeError, AttributeError, OSError) as e:
            return self._send(400, {"error": str(e)})
        except Exception as e:
            log_error(f"POST {self.path}: {e}", exc=e)
            return self._send(500, {"error": str(e)})


class Server(ThreadingHTTPServer):
    allow_reuse_address = False  # tren Windows SO_REUSEADDR cho phep bind chong len cong dang dung
    daemon_threads = True


# ---------------------------------------------------------------- khoi chay
_win_icons = []


def _find_windows():
    if sys.platform != "win32":
        return []
    u32 = ctypes.windll.user32
    u32.IsWindowVisible.argtypes = [ctypes.c_void_p]
    u32.GetWindowTextLengthW.argtypes = [ctypes.c_void_p]
    u32.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
    found = []
    enum_cb = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_ssize_t)
    u32.EnumWindows.argtypes = [enum_cb, ctypes.c_ssize_t]

    def _cb(hwnd, _):
        if u32.IsWindowVisible(hwnd):
            n = u32.GetWindowTextLengthW(hwnd)
            if n > 0:
                buf = ctypes.create_unicode_buffer(n + 1)
                u32.GetWindowTextW(hwnd, buf, n + 1)
                if buf.value.startswith("Agy Quota"):
                    found.append(hwnd)
        return 1

    u32.EnumWindows(enum_cb(_cb), 0)
    return found


def _find_window():
    wins = _find_windows()
    return wins[0] if wins else None


def _set_window_aumid(hwnd, ico_path):
    if sys.platform != "win32" or not hwnd:
        return
    try:
        class _GUID(ctypes.Structure):
            _fields_ = [("Data1", ctypes.c_ulong), ("Data2", ctypes.c_ushort),
                        ("Data3", ctypes.c_ushort), ("Data4", ctypes.c_ubyte * 8)]

        class _PKEY(ctypes.Structure):
            _fields_ = [("fmtid", _GUID), ("pid", ctypes.c_ulong)]

        class _PV(ctypes.Structure):
            _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort),
                        ("r3", ctypes.c_ushort), ("pwsz", ctypes.c_wchar_p), ("pad", ctypes.c_size_t)]

        s32 = ctypes.windll.shell32
        s32.SHGetPropertyStoreForWindow.argtypes = [ctypes.c_void_p, ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p)]
        s32.SHGetPropertyStoreForWindow.restype = ctypes.c_long
        iid = _GUID(0x886D8EEB, 0x8CF2, 0x4446, (ctypes.c_ubyte * 8)(0x8D, 0x02, 0xCD, 0xBA, 0x1D, 0xBD, 0xCF, 0x99))
        fmtid = _GUID(0x9F4C2855, 0x9F79, 0x4B39, (ctypes.c_ubyte * 8)(0xA8, 0xD0, 0xE1, 0xD4, 0x2D, 0xE1, 0xD5, 0xF3))
        ps = ctypes.c_void_p()
        if s32.SHGetPropertyStoreForWindow(hwnd, ctypes.byref(iid), ctypes.byref(ps)) != 0 or not ps.value:
            return
        vtbl = ctypes.cast(ctypes.cast(ps, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
        set_val = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(_PKEY), ctypes.POINTER(_PV))(vtbl[6])
        commit = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)(vtbl[7])
        release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtbl[2])
        try:
            for pid, val in ((5, APP_AUMID),
                             (3, f"{ico_path},0"),
                             (4, "Agy Quota"),
                             (2, _launch_cmd())):
                pk = _PKEY(fmtid, pid)
                pv = _PV(vt=31, pwsz=val)  # VT_LPWSTR
                set_val(ps, ctypes.byref(pk), ctypes.byref(pv))
            commit(ps)
        finally:
            release(ps)
    except Exception:
        pass


def apply_window_icon(hwnd):
    if sys.platform != "win32" or not hwnd:
        return
    p = ensure_icon()
    _set_window_aumid(hwnd, p)
    u32 = ctypes.windll.user32
    u32.LoadImageW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
    u32.LoadImageW.restype = ctypes.c_void_p
    u32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_void_p]
    if not _win_icons:
        _win_icons[:] = [u32.LoadImageW(None, p, 1, 32, 32, 0x0010),
                         u32.LoadImageW(None, p, 1, 16, 16, 0x0010)]
    h_big, h_sm = _win_icons
    if h_big:
        u32.SendMessageW(hwnd, 0x0080, 1, h_big)  # ICON_BIG
    if h_sm:
        u32.SendMessageW(hwnd, 0x0080, 0, h_sm)   # ICON_SMALL


def _apply_icon_soon():
    for _ in range(24):
        hwnd = _find_window()
        if hwnd:
            state["window_seen"] = True
            apply_window_icon(hwnd)
            time.sleep(1.2)
            apply_window_icon(_find_window() or hwnd)
            return
        time.sleep(0.25)


def _has_webview2():
    if sys.platform != "win32":
        return False
    import winreg
    guid = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for sub in (rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{guid}",
                    rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{guid}"):
            try:
                with winreg.OpenKey(root, sub) as k:
                    pv, _ = winreg.QueryValueEx(k, "pv")
                    if pv:
                        return True
            except OSError:
                pass
    return False


def open_window(url):
    exe_app = os.path.join(ROOT, "AgyQuota.exe")
    wv2_dll = os.path.join(BASE, "webview2", "WebView2Loader.dll")
    if sys.platform == "win32" and os.path.exists(exe_app) and os.path.exists(wv2_dll) and _has_webview2():
        try:
            state["view_proc"] = subprocess.Popen([exe_app, "--view", url])
            return
        except OSError as e:
            log_error(f"open_window ({exe_app}): {e}", exc=e)
    pf, pf86, local = (os.environ.get(k, "") for k in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"))
    for exe in (pf86 + r"\Microsoft\Edge\Application\msedge.exe", pf + r"\Microsoft\Edge\Application\msedge.exe",
                pf + r"\Google\Chrome\Application\chrome.exe", local + r"\Google\Chrome\Application\chrome.exe"):
        if os.path.exists(exe):
            try:
                state["view_proc"] = subprocess.Popen([
                    exe, "--app=" + url, "--window-size=1280,860", "--no-first-run",
                    "--no-default-browser-check", "--disable-background-mode",
                    "--disable-extensions", "--disable-sync",
                    "--user-data-dir=" + os.path.join(DATA, "profile"),
                ])
                threading.Thread(target=_apply_icon_soon, daemon=True).start()
                return
            except OSError as e:
                log_error(f"open_window ({exe}): {e}", exc=e)
    import webbrowser
    try:
        webbrowser.open(url)
    except Exception as e:
        log_error(f"open_window (webbrowser): {e}", exc=e)


def focus_or_open(url):
    hwnd = _find_window()
    if hwnd and sys.platform == "win32":
        u32 = ctypes.windll.user32
        u32.IsIconic.argtypes = [ctypes.c_void_p]
        u32.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
        u32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
        if u32.IsIconic(hwnd):
            u32.ShowWindow(hwnd, 9)  # SW_RESTORE
        u32.SetForegroundWindow(hwnd)
        apply_window_icon(hwnd)
        return
    open_window(url)


def close_windows():
    if sys.platform == "win32":
        try:
            u32 = ctypes.windll.user32
            u32.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
            for hwnd in _find_windows():
                try:
                    u32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
                except Exception:
                    pass
        except Exception:
            pass
    proc = state.get("view_proc")
    state["view_proc"] = None
    if proc is not None:
        try:
            if proc.poll() is None:
                try:
                    proc.wait(timeout=0.5)
                except subprocess.TimeoutExpired:
                    proc.terminate()
        except Exception:
            pass


def ensure_icon(path=APP_ICON):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    w = h = 64
    x1, y1, x2, y2, r = 12, 6, 51, 57, 14
    raw = bytearray()
    for y in range(h):
        raw.append(0)
        for x in range(w):
            in_box = x1 <= x <= x2 and y1 <= y <= y2
            if in_box:
                dx = max(0, x1 + r - x, x - (x2 - r))
                dy = max(0, y1 + r - y, y - (y2 - r))
                in_box = (dx == 0 or dy == 0 or dx * dx + dy * dy <= r * r)
            if in_box:
                raw.extend((56, 189, 248, 255) if y >= 26 else (34, 35, 39, 255))
            else:
                raw.extend((0, 0, 0, 0))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    ico = struct.pack("<HHHBBBBHHII", 0, 1, 1, w, h, 0, 0, 1, 32, len(png), 22) + png
    with open(path, "wb") as f:
        f.write(ico)
    return path


_tray = {"hwnd": None, "nid": None, "s32": None}
_alert_state = {}


def remove_tray():
    nid, s32 = _tray.get("nid"), _tray.get("s32")
    if nid and s32:
        try:
            s32.Shell_NotifyIconW(2, ctypes.byref(nid))  # NIM_DELETE
        except Exception:
            pass
    _tray["nid"] = None


def _tray_summary_tip():
    cfg = load_settings()["accounts"]
    parts = []
    for e, qd in quota.items():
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


def update_tray_tip():
    nid, s32 = _tray.get("nid"), _tray.get("s32")
    if not nid or not s32:
        return
    try:
        nid.uFlags = 0x0004  # NIF_TIP
        nid.szTip = _tray_summary_tip()
        s32.Shell_NotifyIconW(1, ctypes.byref(nid))  # NIM_MODIFY
    except Exception:
        pass


def _register_app_identity():
    if sys.platform != "win32":
        return
    ico = ensure_icon()
    try:
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\AppUserModelId\{APP_AUMID}") as k:
            winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, "Agy Quota")
            winreg.SetValueEx(k, "IconUri", 0, winreg.REG_SZ, ico)
            winreg.SetValueEx(k, "IconBackgroundColor", 0, winreg.REG_SZ, "FF1F2024")
    except OSError:
        pass
    try:
        s32 = ctypes.windll.shell32
        s32.SetCurrentProcessExplicitAppUserModelID.argtypes = [ctypes.c_wchar_p]
        s32.SetCurrentProcessExplicitAppUserModelID.restype = ctypes.c_long
        s32.SetCurrentProcessExplicitAppUserModelID(APP_AUMID)
    except Exception:
        pass


def tray_notify(title, body):
    nid, s32 = _tray.get("nid"), _tray.get("s32")
    if not nid or not s32:
        return
    try:
        nid.uFlags = 0x0010  # NIF_INFO
        nid.szInfoTitle = str(title)[:63]
        nid.szInfo = str(body)[:255]
        nid.hBalloonIcon = nid.hIcon
        nid.dwInfoFlags = 0x0024  # NIIF_USER | NIIF_LARGE_ICON
        s32.Shell_NotifyIconW(1, ctypes.byref(nid))  # NIM_MODIFY
    except Exception:
        pass


def _check_quota_alerts():
    thr = app_prefs()["notify_threshold"]
    if not thr:
        return
    cfg = load_settings()["accounts"]
    for e, qd in list(quota.items()):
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
        prev = _alert_state.get(e)
        reset_key = low.get("reset")
        if pct <= 0:
            if prev != ("zero", reset_key):
                _alert_state[e] = ("zero", reset_key)
                tray_notify("Hết quota", f"{name} đã hết quota (0%).")
        elif pct <= thr:
            if prev not in (("low", reset_key), ("zero", reset_key)):
                _alert_state[e] = ("low", reset_key)
                tray_notify("Quota thấp", f"{name} chỉ còn {pct}%.")
        else:
            if prev and prev[0] in ("zero", "low"):
                tray_notify("Đã hồi quota", f"{name} đã hồi lại {pct}%.")
            _alert_state[e] = ("ok", reset_key)


def tray_loop(url):
    if sys.platform != "win32":
        return
    u32 = ctypes.windll.user32
    s32 = ctypes.windll.shell32
    k32 = ctypes.windll.kernel32
    WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t)

    class WNDCLASSEXW(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("style", ctypes.c_uint), ("lpfnWndProc", WNDPROC),
                    ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int), ("hInstance", ctypes.c_void_p),
                    ("hIcon", ctypes.c_void_p), ("hCursor", ctypes.c_void_p), ("hbrBackground", ctypes.c_void_p),
                    ("lpszMenuName", ctypes.c_wchar_p), ("lpszClassName", ctypes.c_wchar_p), ("hIconSm", ctypes.c_void_p)]

    class POINT(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

    class MSG(ctypes.Structure):
        _fields_ = [("hwnd", ctypes.c_void_p), ("message", ctypes.c_uint), ("wParam", ctypes.c_size_t),
                    ("lParam", ctypes.c_ssize_t), ("time", ctypes.c_ulong), ("pt", POINT), ("lPrivate", ctypes.c_ulong)]

    class NOTIFYICONDATAW(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_ulong), ("hWnd", ctypes.c_void_p), ("uID", ctypes.c_uint),
                    ("uFlags", ctypes.c_uint), ("uCallbackMessage", ctypes.c_uint), ("hIcon", ctypes.c_void_p),
                    ("szTip", ctypes.c_wchar * 128), ("dwState", ctypes.c_ulong), ("dwStateMask", ctypes.c_ulong),
                    ("szInfo", ctypes.c_wchar * 256), ("uVersion", ctypes.c_uint), ("szInfoTitle", ctypes.c_wchar * 64),
                    ("dwInfoFlags", ctypes.c_ulong), ("guidItem", ctypes.c_byte * 16), ("hBalloonIcon", ctypes.c_void_p)]

    k32.GetModuleHandleW.argtypes = [ctypes.c_wchar_p]
    k32.GetModuleHandleW.restype = ctypes.c_void_p
    u32.DefWindowProcW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
    u32.DefWindowProcW.restype = ctypes.c_ssize_t
    u32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
    u32.CreateWindowExW.argtypes = [ctypes.c_ulong, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_ulong,
                                    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    u32.CreateWindowExW.restype = ctypes.c_void_p
    u32.LoadImageW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
    u32.LoadImageW.restype = ctypes.c_void_p
    u32.CreatePopupMenu.restype = ctypes.c_void_p
    u32.AppendMenuW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_wchar_p]
    u32.SetMenuDefaultItem.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint]
    u32.TrackPopupMenu.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p]
    u32.DestroyMenu.argtypes = [ctypes.c_void_p]
    u32.GetCursorPos.argtypes = [ctypes.POINTER(POINT)]
    u32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
    u32.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
    u32.RegisterWindowMessageW.argtypes = [ctypes.c_wchar_p]
    u32.GetMessageW.argtypes = [ctypes.POINTER(MSG), ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint]
    u32.TranslateMessage.argtypes = [ctypes.POINTER(MSG)]
    u32.DispatchMessageW.argtypes = [ctypes.POINTER(MSG)]
    s32.Shell_NotifyIconW.argtypes = [ctypes.c_ulong, ctypes.POINTER(NOTIFYICONDATAW)]

    WM_TRAY = 0x8000 + 1
    WM_TASKBAR = u32.RegisterWindowMessageW("TaskbarCreated")
    hinst = k32.GetModuleHandleW(None)
    hicon = u32.LoadImageW(None, ensure_icon(), 1, 32, 32, 0x0010)
    nid = NOTIFYICONDATAW()

    def _add_tray(hwnd):
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = hwnd
        nid.uID = 1
        nid.uFlags = 0x0007  # NIF_MESSAGE | NIF_ICON | NIF_TIP
        nid.uCallbackMessage = WM_TRAY
        nid.hIcon = hicon
        nid.szTip = _tray_summary_tip()
        s32.Shell_NotifyIconW(0, ctypes.byref(nid))  # NIM_ADD
        _tray.update(hwnd=hwnd, nid=nid, s32=s32)

    def _wndproc(hwnd, msg, wp, lp):
        if msg == WM_TRAY:
            ev = lp & 0xFFFF
            if ev == 0x0202:  # WM_LBUTTONUP
                threading.Thread(target=focus_or_open, args=(url,), daemon=True).start()
            elif ev == 0x0205:  # WM_RBUTTONUP
                pt = POINT()
                u32.GetCursorPos(ctypes.byref(pt))
                hm = u32.CreatePopupMenu()
                u32.AppendMenuW(hm, 0x0000, 1001, "Mở Agy Quota")
                u32.AppendMenuW(hm, 0x0000, 1002, "Làm mới ngay")
                u32.AppendMenuW(hm, 0x0800, 0, None)
                u32.AppendMenuW(hm, 0x0000, 1003, "Thoát Agy Quota")
                u32.SetMenuDefaultItem(hm, 1001, 0)
                u32.SetForegroundWindow(hwnd)
                cmd = u32.TrackPopupMenu(hm, 0x0182, pt.x, pt.y, 0, hwnd, None)  # TPM_RIGHTBUTTON | TPM_NONOTIFY | TPM_RETURNCMD
                u32.DestroyMenu(hm)
                u32.PostMessageW(hwnd, 0, 0, 0)
                if cmd == 1001:
                    threading.Thread(target=focus_or_open, args=(url,), daemon=True).start()
                elif cmd == 1002:
                    rescan.set()
                    quota_now.set()
                elif cmd == 1003:
                    close_windows()
                    remove_tray()
                    os._exit(0)
            return 0
        if WM_TASKBAR and msg == WM_TASKBAR:
            _add_tray(hwnd)
            return 0
        return u32.DefWindowProcW(hwnd, msg, wp, lp)

    cb = WNDPROC(_wndproc)
    wc = WNDCLASSEXW(cbSize=ctypes.sizeof(WNDCLASSEXW), lpfnWndProc=cb, hInstance=hinst, lpszClassName="AgyQuotaTrayWnd")
    u32.RegisterClassExW(ctypes.byref(wc))
    hwnd = u32.CreateWindowExW(0, "AgyQuotaTrayWnd", "AgyQuotaTray", 0, 0, 0, 0, 0, None, None, hinst, None)
    _add_tray(hwnd)
    m = MSG()
    while u32.GetMessageW(ctypes.byref(m), None, 0, 0) > 0:
        u32.TranslateMessage(ctypes.byref(m))
        u32.DispatchMessageW(ctypes.byref(m))


def watchdog(use_tray=False):
    """Thoat khi cua so da dong (khi tat close_to_tray, hoac khi chay khong Tray)."""
    last = time.time()
    while True:
        time.sleep(2 if use_tray else 5)
        now = time.time()
        if use_tray:
            if _find_window():
                state["window_seen"] = True
            elif state["window_seen"] and not app_prefs()["close_to_tray"]:
                remove_tray()
                os._exit(0)
            continue
        if now - last > 20:  # vong lap bi treo => may vua ngu day, cho ping moi
            state["last_ping"] = now
        last = now
        if state["last_ping"] and now - state["last_ping"] > 45:
            os._exit(0)


def main():
    os.makedirs(DATA, exist_ok=True)
    _register_app_identity()
    init_db()
    load_quota_cache()
    try:
        srv = Server(("127.0.0.1", PORT), Handler)
    except OSError:
        try:  # da co ban khac dang chay -> dua cua so len hoac mo moi
            import urllib.request
            with urllib.request.urlopen("http://127.0.0.1:%d/api/ping" % PORT, timeout=2) as r:
                if json.load(r).get("app") == "agyquota":
                    return focus_or_open("http://127.0.0.1:%d" % PORT)
        except Exception:
            pass
        srv = Server(("127.0.0.1", 0), Handler)
    state["port"] = srv.server_address[1]
    url = "http://127.0.0.1:%d" % state["port"]
    os.makedirs(PROFILES, exist_ok=True)
    for p in glob.glob(os.path.join(PROFILES, "pending-*")):  # dang nhap do dang tu lan chay truoc
        safe_rmtree(p)
    threading.Thread(target=scanner_loop, daemon=True).start()
    threading.Thread(target=quota_loop, daemon=True).start()
    use_tray = sys.platform == "win32" and "--no-tray" not in sys.argv
    if use_tray:
        threading.Thread(target=tray_loop, args=(url,), daemon=True).start()
    threading.Thread(target=watchdog, args=(use_tray,), daemon=True).start()
    if "--no-window" not in sys.argv:
        open_window(url)
    srv.serve_forever()


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        log_error("main crash", exc=e)
        raise
