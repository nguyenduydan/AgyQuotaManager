"""Lưu trữ SQLite, phân tích protobuf/log Antigravity và quét nền."""
from bisect import bisect_right
from collections import Counter
import csv
from datetime import datetime, timedelta, timezone
import glob
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import threading
import time
from typing import Any, Callable, Optional

from core.config import DEFAULT_ACCOUNT, EMAIL_RE, ErrorLogger, SCHEMA_VERSION, SOURCE_LABEL

SCHEMA = """
CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY, mtime REAL, size INT);
CREATE TABLE IF NOT EXISTS gen(conv TEXT, idx INT, ts INT, model TEXT, effort TEXT DEFAULT '', source TEXT,
  inp INT, out INT, cw INT, cr INT, ctx INT, ctxmax INT,
  ttft_ms INT DEFAULT 0, gen_ms INT DEFAULT 0, think INT DEFAULT 0, acct TEXT, PRIMARY KEY(conv, idx)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS gen_ts ON gen(ts);
CREATE INDEX IF NOT EXISTS gen_acct ON gen(acct, ts);
CREATE TABLE IF NOT EXISTS auth(ts INT, email TEXT, src TEXT, file TEXT);
CREATE INDEX IF NOT EXISTS auth_ts ON auth(src, ts);
CREATE INDEX IF NOT EXISTS auth_file ON auth(file);
CREATE TABLE IF NOT EXISTS convacct(conv TEXT, ts INT, email TEXT, file TEXT);
CREATE INDEX IF NOT EXISTS convacct_i ON convacct(conv, ts);
CREATE INDEX IF NOT EXISTS convacct_file ON convacct(file);
CREATE TABLE IF NOT EXISTS exhaust(ts INT, email TEXT, reset INT, file TEXT);
CREATE INDEX IF NOT EXISTS exhaust_file ON exhaust(file);
"""

TOTALS_SQL = (
    "SELECT COUNT(*), COALESCE(SUM(inp),0), COALESCE(SUM(out),0), COALESCE(SUM(cw),0), COALESCE(SUM(cr),0), "
    "MAX(ts) FROM gen WHERE acct=? AND ts>=? AND ts<?"
)
TOTAL_KEYS = ("requests", "input", "output", "cache_write", "cache_read", "last")
WIN_5H = 5 * 3600
FIRST_SCAN_BATCH = 40
NEXT_SCAN_BATCH = 120

_LINE_RE = re.compile(r"^[IWEF](\d\d)(\d\d) (\d\d):(\d\d):(\d\d)")
_AUTH_RE = re.compile(r"applyAuthResult: email=([^,\s]+),")
_CONV_RE = re.compile(r"(?:Created conversation|Streaming conversation|found conversation) ([0-9a-f-]{36})")
_EXH_RE = re.compile(r"Individual quota reached.*?Resets in ((?:\d+h)?(?:\d+m)?(?:[\d.]+s)?)\.")


def _varint(b: bytes, i: int) -> tuple[int, int]:
    r = s = 0
    while True:
        x = b[i]
        i += 1
        r |= (x & 0x7F) << s
        s += 7
        if x < 0x80:
            return r, i


def parse_protobuf_fields(b: bytes) -> dict[int, list[Any]]:
    """Giải mã các trường cấp trên cùng của protobuf: {số: [giá trị]}."""
    out: dict[int, list[Any]] = {}
    i, n = 0, len(b)
    try:
        while i < n:
            k, i = _varint(b, i)
            f, w = k >> 3, k & 7
            if w == 0:
                v, i = _varint(b, i)
            elif w == 2:
                length, i = _varint(b, i)
                v = b[i:i + length]
                i += length
            elif w == 1:
                v = b[i:i + 8]
                i += 8
            elif w == 5:
                v = b[i:i + 4]
                i += 4
            else:
                break
            out.setdefault(f, []).append(v)
    except IndexError:
        pass
    return out


def first_field(d: dict[int, list[Any]], f: int, default: Any = None) -> Any:
    """Lấy phần tử đầu tiên của trường protobuf f."""
    v = d.get(f)
    return v[0] if v else default


def parse_duration(s: str) -> int:
    """Chuyển chuỗi thời lượng dạng '2h33m19s' thành số giây nguyên."""
    m = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m)?(?:([\d.]+)s)?", s)
    return int((m and (int(m[1] or 0) * 3600 + int(m[2] or 0) * 60 + float(m[3] or 0))) or 0)


def parse_duration_ms(raw: bytes) -> int:
    """Giải mã protobuf google.protobuf.Duration thành mili-giây nguyên."""
    if not raw:
        return 0
    f = parse_protobuf_fields(raw)
    sec = first_field(f, 1, 0) or 0
    nanos = first_field(f, 2, 0) or 0
    if sec < 0 or nanos < 0:
        return 0
    return int(round(sec * 1000 + nanos / 1_000_000))


def parse_conv_file(
    path: str,
    source: str,
    prev_count: int = 0,
    after_idx: int = -1,
) -> tuple[list[tuple[Any, ...]], bool]:
    """Đọc lượt gọi model từ SQLite hội thoại; trả (rows, is_incremental)."""
    conv = os.path.basename(path)[:-3]
    fallback = int(os.path.getmtime(path))
    src_label = SOURCE_LABEL.get(source, source)
    c = sqlite3.connect(Path(path).as_uri() + "?mode=ro", uri=True, timeout=3)
    c.execute("PRAGMA cache_size=-256")
    try:
        nrows = c.execute("SELECT COUNT(*) FROM gen_metadata").fetchone()[0]
        is_inc = False
        start_k = 0
        raw_items: Optional[list[tuple[int, bytes]]] = None
        if after_idx >= 0 and prev_count >= 0:
            if nrows == prev_count:
                max_idx = c.execute("SELECT COALESCE(MAX(idx), -1) FROM gen_metadata").fetchone()[0]
                if max_idx == after_idx:
                    return [], True
            elif nrows > prev_count:
                cand = c.execute("SELECT idx, data FROM gen_metadata WHERE idx > ? ORDER BY idx", (after_idx,)).fetchall()
                if len(cand) == nrows - prev_count:
                    raw_items = cand
                    start_k = prev_count
                    is_inc = True
        if raw_items is None:
            raw_items = c.execute("SELECT idx, data FROM gen_metadata ORDER BY idx").fetchall()
            is_inc = False
            start_k = 0
        if not raw_items:
            return [], is_inc

        stamps = []
        for (md,) in c.execute("SELECT metadata FROM steps WHERE metadata IS NOT NULL ORDER BY idx"):
            f = parse_protobuf_fields(md)
            if 9 in f:
                stamps.append(first_field(parse_protobuf_fields(first_field(f, 1, b"")), 1, 0) or fallback)
        rows = []
        for offset, (idx, data) in enumerate(raw_items):
            k = start_k + offset
            m = parse_protobuf_fields(first_field(parse_protobuf_fields(data), 1, b""))
            u = parse_protobuf_fields(first_field(m, 4, b""))
            cx = parse_protobuf_fields(first_field(parse_protobuf_fields(first_field(m, 9, b"")), 10, b""))
            raw_name = (first_field(m, 21, b"") or first_field(m, 19, b"")).decode("utf-8", "replace").strip()
            effort_match = re.search(r"\s*\(([^()]*)\)\s*$", raw_name)
            effort = effort_match.group(1).strip() if effort_match else ""
            name = re.sub(r"\s*\([^()]*\)\s*$", "", raw_name).strip() or "model-%s" % first_field(u, 1, "?")
            ts = stamps[round(k * (len(stamps) - 1) / max(1, nrows - 1))] if stamps else fallback
            rows.append((
                conv, idx, ts, name, effort, src_label,
                first_field(u, 2, 0), first_field(u, 3, 0), first_field(u, 4, 0), first_field(u, 5, 0),
                first_field(cx, 1, 0), first_field(cx, 4, 0),
                parse_duration_ms(first_field(m, 11, b"")),
                parse_duration_ms(first_field(m, 12, b"")),
                first_field(u, 9, 0) or 0,
            ))
        return rows, is_inc
    finally:
        c.close()


def parse_log_file(path: str) -> tuple[list[tuple[Any, ...]], list[tuple[Any, ...]], list[tuple[Any, ...]]]:
    """Trích xuất (auth, convacct, exhaust) từ một file log phiên."""
    fm = re.search(r"(\d{4})(\d\d)\d\d_", os.path.basename(path))
    year, fmonth = (int(fm[1]), int(fm[2])) if fm else (datetime.fromtimestamp(os.path.getmtime(path)).year, 1)
    src = "ide" if os.path.basename(path).startswith("acp-") else "cli"
    auth, convs, exh, cur, pending = [], [], [], None, []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            lm = _LINE_RE.match(line)
            if not lm:
                continue
            mo, d, hh, mi, ss = map(int, lm.groups())
            try:
                ts = int(datetime(year + (mo < fmonth), mo, d, hh, mi, ss).timestamp())
            except ValueError:
                continue
            if (a := _AUTH_RE.search(line)):
                candidate = a[1].strip().lower()
                if not EMAIL_RE.fullmatch(candidate):
                    continue
                cur = candidate
                auth.append((ts, cur, src, path))
                convs += [(cv, t, cur, path) for cv, t in pending]
                pending = []
            elif (cm := _CONV_RE.search(line)):
                (convs.append((cm[1], ts, cur, path)) if cur else pending.append((cm[1], ts)))
            elif cur and (em := _EXH_RE.search(line)):
                exh.append((ts, cur, ts + parse_duration(em[1]), path))
    return auth, convs, exh


def range_bounds(rng: str, tz: int, now: int) -> tuple[int, int]:
    """Tính mốc thời gian [start, end) theo khoảng lọc và múi giờ (phút)."""
    midnight = ((now + tz * 60) // 86400) * 86400 - tz * 60
    return {"today": midnight, "7d": now - 7 * 86400, "30d": now - 30 * 86400}.get(rng, 0), now + 1


def median_cap(values: list[int]) -> Optional[int]:
    """Trung vị các ngưỡng token dương (đã bỏ 0/None)."""
    valid = sorted(v for v in values if v > 0)
    if not valid:
        return None
    n = len(valid)
    return valid[n // 2] if n % 2 else (valid[n // 2 - 1] + valid[n // 2]) // 2


def _rebind_accounts(
    conn: sqlite3.Connection,
    only_unbound: bool = False,
    convs: Optional[set[str]] = None,
) -> int:
    """Gán lại gen.acct theo đúng 4 tầng ưu tiên bằng bisect_right và chỉ ghi dòng thay đổi."""
    if convs is not None and not convs:
        return 0
    use_filter = convs is not None and len(convs) <= 500
    conv_params = tuple(convs) if use_filter else ()
    if only_unbound:
        rows = conn.execute("SELECT conv, idx, ts, source, acct FROM gen WHERE acct IS NULL").fetchall()
    elif use_filter:
        ph = ",".join("?" * len(conv_params))
        rows = conn.execute(f"SELECT conv, idx, ts, source, acct FROM gen WHERE conv IN ({ph})", conv_params).fetchall()
    else:
        rows = conn.execute("SELECT conv, idx, ts, source, acct FROM gen").fetchall()
    if not rows:
        return 0

    if only_unbound:
        target_convs = {r[0] for r in rows}
        use_filter = len(target_convs) <= 500
        conv_params = tuple(target_convs) if use_filter else ()

    ide_ts: list[int] = []
    ide_emails: list[str] = []
    cli_ts: list[int] = []
    cli_emails: list[str] = []
    for ts, email, src in conn.execute("SELECT ts, email, src FROM auth ORDER BY ts ASC, rowid ASC"):
        if src == "ide":
            ide_ts.append(ts)
            ide_emails.append(email)
        elif src == "cli":
            cli_ts.append(ts)
            cli_emails.append(email)

    conv_map: dict[str, tuple[list[int], list[str]]] = {}
    if use_filter:
        ph = ",".join("?" * len(conv_params))
        ca_iter = conn.execute(
            f"SELECT conv, ts, email FROM convacct WHERE conv IN ({ph}) ORDER BY conv ASC, ts ASC, rowid ASC",
            conv_params,
        )
    else:
        ca_iter = conn.execute("SELECT conv, ts, email FROM convacct ORDER BY conv ASC, ts ASC, rowid ASC")
    for conv, ts, email in ca_iter:
        pair = conv_map.get(conv)
        if pair is None:
            conv_map[conv] = ([ts], [email])
        else:
            pair[0].append(ts)
            pair[1].append(email)

    conv_span: dict[str, tuple[int, int]] = {}
    if ide_ts and any(r[3] == "IDE" and r[0] not in conv_map for r in rows):
        if use_filter:
            ph = ",".join("?" * len(conv_params))
            sp_iter = conn.execute(f"SELECT conv, MIN(ts), MAX(ts) FROM gen WHERE conv IN ({ph}) GROUP BY conv", conv_params)
        else:
            sp_iter = conn.execute("SELECT conv, MIN(ts), MAX(ts) FROM gen GROUP BY conv")
        for conv, lo, hi in sp_iter:
            conv_span[conv] = (lo, hi)

    updates: list[tuple[str, str, int]] = []
    for conv, idx, ts, source, old_acct in rows:
        new_acct = ""
        pair = conv_map.get(conv)
        if pair is not None:
            ct_list, ce_list = pair
            pos = bisect_right(ct_list, ts) - 1
            new_acct = ce_list[pos] if pos >= 0 else ce_list[0]
        else:
            if source == "IDE" and ide_ts:
                lo, hi = conv_span[conv]
                target = hi if (hi - lo) <= 21600 else ts
                pos = bisect_right(ide_ts, target) - 1
                if pos >= 0:
                    new_acct = ide_emails[pos]
            if not new_acct and cli_ts:
                pos = bisect_right(cli_ts, ts) - 1
                if pos >= 0:
                    new_acct = cli_emails[pos]
        if new_acct != old_acct:
            updates.append((new_acct, conv, idx))

    if updates:
        conn.executemany("UPDATE gen SET acct=? WHERE conv=? AND idx=?", updates)
    return len(updates)


class UsageDatabase:
    """Quản lý CSDL usage.db, ước lượng bể 5h và truy vấn thống kê."""

    def __init__(self, db_path: str, gemini_dir: str, app_storage_path: str) -> None:
        self.db_path = db_path
        self.gemini_dir = gemini_dir
        self.app_storage_path = app_storage_path
        self._titles: dict[str, Any] = {"t": 0.0, "v": {}}

    def connect(self) -> sqlite3.Connection:
        """Mở kết nối SQLite với cấu hình tối ưu tốc độ và bộ nhớ."""
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        c = sqlite3.connect(self.db_path, timeout=30)
        c.execute("PRAGMA cache_size=-512")
        c.execute("PRAGMA synchronous=NORMAL")
        c.execute("PRAGMA temp_store=MEMORY")
        return c

    def init_schema(self) -> None:
        """Khởi tạo hoặc nâng cấp schema khi SCHEMA_VERSION thay đổi."""
        c = self.connect()
        try:
            c.execute("PRAGMA journal_mode=WAL")
            if c.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
                c.execute("PRAGMA auto_vacuum=INCREMENTAL")
                for t in ("files", "gen", "auth", "convacct", "exhaust"):
                    c.execute("DROP TABLE IF EXISTS " + t)
                c.executescript(SCHEMA)
                c.execute("PRAGMA user_version=%d" % SCHEMA_VERSION)
                c.commit()
            else:
                c.execute("CREATE INDEX IF NOT EXISTS auth_file ON auth(file)")
                c.execute("CREATE INDEX IF NOT EXISTS convacct_file ON convacct(file)")
                c.execute("CREATE INDEX IF NOT EXISTS exhaust_file ON exhaust(file)")
                if c.execute("PRAGMA freelist_count").fetchone()[0] > 256:
                    c.execute("VACUUM")
                    c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                else:
                    c.commit()
        finally:
            c.close()

    def clear(self) -> None:
        """Xóa toàn bộ dữ liệu cache trong CSDL và tiêu đề hội thoại."""
        c = self.connect()
        try:
            with c:
                for t in ("files", "gen", "auth", "convacct", "exhaust"):
                    c.execute("DELETE FROM " + t)
            c.execute("VACUUM")
            c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            c.close()
        self._titles.update(t=0.0, v={})

    def titles(self) -> dict[str, str]:
        """Đọc cache tiêu đề hội thoại từ conversation_summaries.db (TTL 60s)."""
        if time.time() - self._titles["t"] > 60:
            v: dict[str, str] = {}
            for p in glob.glob(os.path.join(self.gemini_dir, "*", "conversation_summaries.db")):
                try:
                    c = sqlite3.connect(Path(p).as_uri() + "?mode=ro", uri=True, timeout=3)
                    v.update({k: t for k, t in c.execute("SELECT conversation_id, title FROM conversation_summaries")})
                    c.close()
                except sqlite3.Error:
                    pass
            self._titles.update(t=time.time(), v=v)
        return self._titles["v"]

    def ide_account(self) -> Optional[str]:
        """Đọc email tài khoản đang đăng nhập trong Antigravity IDE."""
        try:
            with open(self.app_storage_path, encoding="utf-8") as f:
                v = json.load(f).get("agy.onboarding.lastLoginUsername", "")
            email = v.strip().lower() if isinstance(v, str) else ""
            return email if EMAIL_RE.fullmatch(email) else None
        except (OSError, ValueError):
            return None

    def estimate_5h(
        self,
        conn: sqlite3.Connection,
        email: str,
        now: int,
        exhausted_until: Optional[int],
        ex_rows: Optional[list[int]] = None,
    ) -> dict[str, Any]:
        """Ước lượng phần trăm còn lại của bể 5h dựa trên lịch sử tiêu thụ và mốc exhaust."""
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

        if ex_rows is None:
            ex_rows = [r[0] for r in conn.execute("SELECT ts FROM exhaust WHERE email=? ORDER BY ts DESC LIMIT 5", (email,))]
        caps = [
            conn.execute(
                f"SELECT COALESCE(SUM(inp+out+cw+cr),0) FROM gen WHERE acct=? AND ts>=? AND ts<=?{gem_sql if grp == 'gemini' else ''}",
                (email, ex_ts - WIN_5H, ex_ts),
            ).fetchone()[0]
            for ex_ts in ex_rows
        ]
        cap = median_cap(caps)
        if cap is None and grp == "gemini" and ex_rows:
            cap = median_cap([
                conn.execute(
                    "SELECT COALESCE(SUM(inp+out+cw+cr),0) FROM gen WHERE acct=? AND ts>=? AND ts<=?",
                    (email, ex_ts - WIN_5H, ex_ts),
                ).fetchone()[0]
                for ex_ts in ex_rows
            ])
        active_ex = exhausted_until if exhausted_until and exhausted_until > now else None
        if active_ex:
            remain: Optional[int] = 0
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

    def accounts(
        self,
        tz: int,
        settings_accounts: dict[str, Any],
        quota_map: dict[str, Any],
        shared_email: Optional[str],
    ) -> list[dict[str, Any]]:
        """Tổng hợp danh sách tài khoản, mức dùng hôm nay/tuần, quota và ước lượng 5h."""
        now = int(time.time())
        today, _ = range_bounds("today", tz, now)
        week_start, _ = range_bounds("7d", tz, now)
        c = self.connect()
        try:
            empty_totals = dict.fromkeys(TOTAL_KEYS, 0)
            empty_totals["last"] = None
            last_map: dict[str, Optional[int]] = {}
            for acct, max_ts in c.execute("SELECT acct, MAX(ts) FROM gen GROUP BY acct"):
                last_map[acct] = max_ts
            today_map: dict[str, dict[str, Any]] = {}
            for r in c.execute(
                "SELECT acct, COUNT(*), COALESCE(SUM(inp),0), COALESCE(SUM(out),0), "
                "COALESCE(SUM(cw),0), COALESCE(SUM(cr),0), MAX(ts) "
                "FROM gen WHERE ts>=? AND ts<? GROUP BY acct",
                (today, now + 1),
            ):
                today_map[r[0]] = dict(zip(TOTAL_KEYS, r[1:]))
            week_map: dict[str, dict[str, Any]] = {}
            for r in c.execute(
                "SELECT acct, COUNT(*), COALESCE(SUM(inp),0), COALESCE(SUM(out),0), "
                "COALESCE(SUM(cw),0), COALESCE(SUM(cr),0), MAX(ts) "
                "FROM gen WHERE ts>=? AND ts<? GROUP BY acct",
                (week_start, now + 1),
            ):
                week_map[r[0]] = dict(zip(TOTAL_KEYS, r[1:]))
            spark_map: dict[str, list[int]] = {}
            for acct, h, n in c.execute(
                "SELECT acct, (?-ts)/3600, COUNT(*) FROM gen WHERE ts>? GROUP BY acct, 2",
                (now, now - 86400),
            ):
                arr = spark_map.get(acct)
                if arr is None:
                    arr = [0] * 24
                    spark_map[acct] = arr
                arr[23 - min(23, h)] = n
            ex_latest: dict[str, tuple[int, int]] = {}
            ex_top5: dict[str, list[int]] = {}
            for ex_email, ex_ts, ex_reset in c.execute("SELECT email, ts, reset FROM exhaust ORDER BY ts DESC"):
                if ex_email not in ex_latest:
                    ex_latest[ex_email] = (ex_ts, ex_reset)
                lst = ex_top5.get(ex_email)
                if lst is None:
                    ex_top5[ex_email] = [ex_ts]
                elif len(lst) < 5:
                    lst.append(ex_ts)

            emails = set(last_map) | {r[0] for r in c.execute("SELECT email FROM auth")}
            emails |= set(settings_accounts) | set(quota_map)
            active_emails = [e for e in emails if e and not settings_accounts.get(e, {}).get("hidden")]
            cur = {
                s: (c.execute("SELECT email FROM auth WHERE src=? ORDER BY ts DESC LIMIT 1", (s,)).fetchone() or [None])[0]
                for s in ("ide", "cli")
            }
            res = []
            for e in active_emails:
                s = {**DEFAULT_ACCOUNT, **settings_accounts.get(e, {})}
                ex = ex_latest.get(e)
                ex_until = ex[1] if ex and ex[1] > now else None
                res.append({
                    "email": e,
                    "alias": s["alias"],
                    "current": [k.upper() for k, v in cur.items() if v == e],
                    "today": today_map.get(e) or dict(empty_totals),
                    "week": week_map.get(e) or dict(empty_totals),
                    "last_active": last_map.get(e),
                    "quota": quota_map.get(e),
                    "est": self.estimate_5h(c, e, now, ex_until, ex_rows=ex_top5.get(e, [])),
                    "logged_in": bool(s.get("profile")),
                    "shared": shared_email == e,
                    "exhausted_until": ex_until,
                    "last_exhausted": ex[0] if ex else None,
                    "spark": spark_map.get(e) or [0] * 24,
                })
            res.sort(key=lambda a: (not a["current"], -(a["last_active"] or 0)))
            return res
        finally:
            c.close()

    @staticmethod
    def _available_years(conn: sqlite3.Connection, where_sql: str, params: list[Any], tz: int, now: int) -> list[int]:
        """Lấy danh sách các năm có dữ liệu (giảm dần, luôn có năm hiện tại)."""
        current_year = datetime.fromtimestamp(now + tz * 60, tz=timezone.utc).year
        years: set[int] = {current_year}
        for (yr,) in conn.execute(
            f"SELECT DISTINCT CAST(strftime('%Y', ts + ?, 'unixepoch') AS INT) FROM gen WHERE {where_sql} AND ts > 0",
            (tz * 60, *params),
        ):
            if yr and 1970 <= yr <= 9999:
                years.add(int(yr))
        return sorted(years, reverse=True)

    @staticmethod
    def _build_series(
        conn: sqlite3.Connection,
        where_sql: str,
        params: list[Any],
        rng: str,
        tz: int,
        now: int,
        a: int,
        b: int,
        year: Optional[int] = None,
    ) -> tuple[list[list[Any]], int]:
        """Xây dựng chuỗi bucket [ts, requests, tokens, hit_rate_pct, speed_tps] và bước step."""
        step = 3600 if rng == "today" else 86400
        if rng == "all":
            tz_obj = timezone(timedelta(minutes=tz))
            selected_year = year or datetime.fromtimestamp(now + tz * 60, tz=timezone.utc).year
            lo = int(datetime(selected_year, 1, 1, tzinfo=tz_obj).timestamp())
            hi = int(datetime(selected_year + 1, 1, 1, tzinfo=tz_obj).timestamp())
        else:
            lo, hi = a, b
        buckets: dict[int, list[Any]] = {}
        for bk, n, tok, inp_b, cw_b, cr_b, spd_out, spd_ms in conn.execute(
            f"SELECT (ts+?)/? AS bk, COUNT(*), COALESCE(SUM(inp+out+cr+cw),0), "
            f"COALESCE(SUM(inp),0), COALESCE(SUM(cw),0), COALESCE(SUM(cr),0), "
            f"COALESCE(SUM(CASE WHEN ttft_ms + gen_ms > 0 THEN out ELSE 0 END), 0), "
            f"COALESCE(SUM(CASE WHEN ttft_ms + gen_ms > 0 THEN ttft_ms + gen_ms ELSE 0 END), 0) "
            f"FROM gen WHERE {where_sql} AND ts>=? AND ts<? GROUP BY bk",
            (tz * 60, step, *params, lo, hi),
        ):
            denom = inp_b + cw_b + cr_b
            hit_pct = round((cr_b / denom) * 100.0, 1) if denom > 0 else 0.0
            spd_tps = round(spd_out / (spd_ms / 1000.0), 1) if spd_ms > 0 else 0.0
            buckets[bk * step - tz * 60] = [n, tok, hit_pct, spd_tps]
        series, t = [], ((lo + tz * 60) // step) * step - tz * 60
        while t < hi:
            series.append([t] + buckets.get(t, [0, 0, 0.0, 0.0]))
            t += step
        return series, step

    def accounts_summary(
        self,
        rng: str,
        tz: int,
        settings_accounts: dict[str, Any],
        year: Optional[int] = None,
    ) -> dict[str, Any]:
        """Tổng hợp chỉ số theo từng tài khoản trong khoảng thời gian rng."""
        now = int(time.time())
        a, b = range_bounds(rng, tz, now)
        c = self.connect()
        try:
            rows: list[dict[str, Any]] = []
            sum_reqs = sum_inp = sum_out = sum_cw = sum_cr = sum_think = 0
            sum_speed_out = sum_speed_ms = sum_ttft_ms = sum_ttft_n = 0
            max_last = 0

            sql = (
                "SELECT acct, COUNT(*), COALESCE(SUM(inp),0), COALESCE(SUM(out),0), "
                "COALESCE(SUM(cw),0), COALESCE(SUM(cr),0), COALESCE(SUM(think),0), MAX(ts), "
                "COALESCE(SUM(CASE WHEN ttft_ms + gen_ms > 0 THEN out ELSE 0 END), 0), "
                "COALESCE(SUM(CASE WHEN ttft_ms + gen_ms > 0 THEN ttft_ms + gen_ms ELSE 0 END), 0), "
                "COALESCE(SUM(CASE WHEN ttft_ms > 0 THEN ttft_ms ELSE 0 END), 0), "
                "COALESCE(SUM(CASE WHEN ttft_ms > 0 THEN 1 ELSE 0 END), 0) "
                "FROM gen WHERE ts>=? AND ts<? GROUP BY acct"
            )
            for r in c.execute(sql, (a, b)):
                email = r[0] or ""
                if not email or settings_accounts.get(email, {}).get("hidden"):
                    continue
                s = {**DEFAULT_ACCOUNT, **settings_accounts.get(email, {})}
                inp, out_tok, cw, cr, think = r[2], r[3], r[4], r[5], r[6]
                total_tok = inp + out_tok + cw + cr
                speed_out, speed_ms = r[8], r[9]
                ttft_sum, ttft_n = r[10], r[11]
                last = r[7] or 0

                rows.append({
                    "email": email,
                    "alias": s["alias"],
                    "requests": r[1],
                    "input": inp,
                    "output": out_tok,
                    "cache_write": cw,
                    "cache_read": cr,
                    "think": think,
                    "total_tokens": total_tok,
                    "speed_tps": round(speed_out / (speed_ms / 1000.0), 1) if speed_ms > 0 else None,
                    "ttft_avg_ms": round(ttft_sum / ttft_n) if ttft_n > 0 else 0,
                    "last": last,
                })

                sum_reqs += r[1]
                sum_inp += inp
                sum_out += out_tok
                sum_cw += cw
                sum_cr += cr
                sum_think += think
                sum_speed_out += speed_out
                sum_speed_ms += speed_ms
                sum_ttft_ms += ttft_sum
                sum_ttft_n += ttft_n
                if last > max_last:
                    max_last = last

            rows.sort(key=lambda item: (-item["total_tokens"], -item["requests"], item["email"]))

            hidden_emails = sorted(e for e, cfg in settings_accounts.items() if e and cfg.get("hidden"))
            acct_filter = "acct != ''"
            filter_params: list[Any] = []
            if hidden_emails:
                placeholders = ",".join("?" * len(hidden_emails))
                acct_filter += f" AND acct NOT IN ({placeholders})"
                filter_params.extend(hidden_emails)

            years = self._available_years(c, acct_filter, filter_params, tz, now)
            selected_year = year if (year and year in years) else years[0]
            series, step = self._build_series(c, acct_filter, filter_params, rng, tz, now, a, b, selected_year)

            models: list[dict[str, Any]] = []
            for r in c.execute(
                f"SELECT model, effort, COUNT(*), SUM(inp), SUM(out), SUM(cw), SUM(cr), "
                f"ROUND(AVG(ctx)), MAX(ctx), MAX(ts), SUM(think), "
                f"SUM(CASE WHEN ttft_ms + gen_ms > 0 THEN out ELSE 0 END), "
                f"SUM(CASE WHEN ttft_ms + gen_ms > 0 THEN ttft_ms + gen_ms ELSE 0 END), "
                f"ROUND(AVG(CASE WHEN ttft_ms > 0 THEN ttft_ms END)) "
                f"FROM gen WHERE {acct_filter} AND ts>=? AND ts<? GROUP BY model, effort ORDER BY COUNT(*) DESC",
                (*filter_params, a, b),
            ):
                speed_out, speed_ms = r[11] or 0, r[12] or 0
                models.append({
                    "model": r[0],
                    "effort": r[1],
                    "requests": r[2],
                    "input": r[3],
                    "output": r[4],
                    "cache_write": r[5],
                    "cache_read": r[6],
                    "ctx_avg": r[7],
                    "ctx_max": r[8],
                    "last": r[9],
                    "think": r[10] or 0,
                    "speed_tps": round(speed_out / (speed_ms / 1000.0), 1) if speed_ms > 0 else None,
                    "ttft_avg_ms": int(r[13]) if r[13] else 0,
                })

            return {
                "totals": {
                    "requests": sum_reqs,
                    "input": sum_inp,
                    "output": sum_out,
                    "cache_write": sum_cw,
                    "cache_read": sum_cr,
                    "think": sum_think,
                    "total_tokens": sum_inp + sum_out + sum_cw + sum_cr,
                    "speed_tps": round(sum_speed_out / (sum_speed_ms / 1000.0), 1) if sum_speed_ms > 0 else None,
                    "ttft_avg_ms": round(sum_ttft_ms / sum_ttft_n) if sum_ttft_n > 0 else 0,
                    "last": max_last or None,
                },
                "series": series,
                "step": step,
                "years": years,
                "year": selected_year,
                "models": models,
                "rows": rows,
            }
        finally:
            c.close()

    def account_detail(self, email: str, rng: str, tz: int, year: Optional[int] = None) -> dict[str, Any]:
        """Chi tiết chuỗi thời gian và phân bố theo model của một tài khoản."""
        now = int(time.time())
        a, b = range_bounds(rng, tz, now)
        c = self.connect()
        try:
            totals = dict(zip(TOTAL_KEYS, c.execute(TOTALS_SQL, (email, a, b)).fetchone()))
            totals["total_tokens"] = totals["input"] + totals["output"] + totals["cache_write"] + totals["cache_read"]
            spd_out, spd_ms = c.execute(
                "SELECT COALESCE(SUM(CASE WHEN ttft_ms + gen_ms > 0 THEN out ELSE 0 END), 0), "
                "COALESCE(SUM(CASE WHEN ttft_ms + gen_ms > 0 THEN ttft_ms + gen_ms ELSE 0 END), 0) "
                "FROM gen WHERE acct=? AND ts>=? AND ts<?",
                (email, a, b),
            ).fetchone()
            totals["speed_tps"] = round(spd_out / (spd_ms / 1000.0), 1) if spd_ms > 0 else None
            years = self._available_years(c, "acct=?", [email], tz, now)
            selected_year = year if (year and year in years) else years[0]
            out: dict[str, Any] = {"totals": totals, "years": years, "year": selected_year}
            out["series"], out["step"] = self._build_series(c, "acct=?", [email], rng, tz, now, a, b, selected_year)
            out["models"] = []
            for r in c.execute(
                "SELECT model, effort, COUNT(*), SUM(inp), SUM(out), SUM(cw), SUM(cr), "
                "ROUND(AVG(ctx)), MAX(ctx), MAX(ts), SUM(think), "
                "SUM(CASE WHEN ttft_ms + gen_ms > 0 THEN out ELSE 0 END), "
                "SUM(CASE WHEN ttft_ms + gen_ms > 0 THEN ttft_ms + gen_ms ELSE 0 END), "
                "ROUND(AVG(CASE WHEN ttft_ms > 0 THEN ttft_ms END)) "
                "FROM gen WHERE acct=? AND ts>=? AND ts<? GROUP BY model, effort ORDER BY COUNT(*) DESC",
                (email, a, b),
            ):
                speed_out, speed_ms = r[11] or 0, r[12] or 0
                out["models"].append({
                    "model": r[0],
                    "effort": r[1],
                    "requests": r[2],
                    "input": r[3],
                    "output": r[4],
                    "cache_write": r[5],
                    "cache_read": r[6],
                    "ctx_avg": r[7],
                    "ctx_max": r[8],
                    "last": r[9],
                    "think": r[10] or 0,
                    "speed_tps": round(speed_out / (speed_ms / 1000.0), 1) if speed_ms > 0 else None,
                    "ttft_avg_ms": int(r[13]) if r[13] else 0,
                })
            return out
        finally:
            c.close()

    def account_logs(self, email: str, rng: str, tz: int, page: int, size: int) -> dict[str, Any]:
        """Danh sách các lượt gọi model phân trang của một tài khoản."""
        a, b = range_bounds(rng, tz, int(time.time()))
        c = self.connect()
        try:
            total = c.execute("SELECT COUNT(*) FROM gen WHERE acct=? AND ts>=? AND ts<?", (email, a, b)).fetchone()[0]
            tt = self.titles()
            rows = [
                {
                    "ts": r[0], "source": r[1], "model": r[2], "effort": r[3] or "", "conv": tt.get(r[4]) or "(không tên)",
                    "input": r[5], "output": r[6], "cache_write": r[7], "cache_read": r[8],
                    "idx": r[9], "ctx": r[10] or 0, "ctxmax": r[11] or 0,
                    "ttft_ms": r[12] or 0, "gen_ms": r[13] or 0, "think": r[14] or 0,
                }
                for r in c.execute(
                    "SELECT ts, source, model, effort, conv, inp, out, cw, cr, idx, ctx, ctxmax, ttft_ms, gen_ms, think FROM gen "
                    "WHERE acct=? AND ts>=? AND ts<? ORDER BY ts DESC, idx DESC LIMIT ? OFFSET ?",
                    (email, a, b, size, page * size),
                )
            ]
            return {"total": total, "rows": rows}
        finally:
            c.close()

    def export_csv(self, email: str, rng: str, tz: int) -> bytes:
        """Xuất lịch sử lượt gọi model ra CSV UTF-8 BOM."""
        a, b = range_bounds(rng, tz, int(time.time()))
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["time", "source", "conversation", "step", "model", "effort", "input", "output", "think", "cache_write", "cache_read", "ctx", "ctxmax", "ttft_ms", "gen_ms"])
        c = self.connect()
        try:
            for r in c.execute(
                "SELECT ts, source, conv, idx, model, effort, inp, out, think, cw, cr, ctx, ctxmax, ttft_ms, gen_ms FROM gen "
                "WHERE acct=? AND ts>=? AND ts<? ORDER BY ts",
                (email, a, b),
            ):
                w.writerow([datetime.fromtimestamp(r[0]).isoformat(sep=" ")] + list(r[1:]))
        finally:
            c.close()
        return buf.getvalue().encode("utf-8-sig")


class LogScanner:
    """Quét định kỳ log phiên và DB hội thoại để cập nhật usage.db."""

    def __init__(self, db: UsageDatabase, logger: ErrorLogger, on_trim: Optional[Callable[[], None]] = None) -> None:
        self.db = db
        self.logger = logger
        self.on_trim = on_trim
        self.status: dict[str, Any] = {"scanning": False, "done": 0, "total": 0, "last_scan": 0, "errors": 0}
        self._lock = threading.Lock()
        self.rescan_event = threading.Event()
        self._known: Optional[dict[str, tuple[float, int]]] = None
        self._last_ide: Optional[str] = None
        self._logged_keys: set[str] = set()

    def _log_once(self, key: str, msg: str, level: str = "WARN", exc: Any = None) -> None:
        if key in self._logged_keys:
            return
        self._logged_keys.add(key)
        self.logger.write(msg, exc=exc, level=level, tag="scanner")

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            return dict(self.status)

    def reset_status(self) -> None:
        with self._lock:
            self.status.update(last_scan=0, errors=0)
            self._known = None
            self._last_ide = None
            self._logged_keys.clear()

    def trigger(self) -> None:
        self.rescan_event.set()

    def _scan_dir(
        self,
        gemini_dir: str,
        sub: str,
        ext: str,
        known: dict[str, tuple[float, int]],
    ) -> list[tuple[float, int, str]]:
        """Quét nhanh thư mục con bằng os.scandir để tránh syscall os.stat dư thừa."""
        out: list[tuple[float, int, str]] = []
        try:
            top_entries = list(os.scandir(gemini_dir))
        except OSError as e:
            self._log_once(f"scandir:{gemini_dir}:{e.errno}", f"Không quét được thư mục nguồn ({gemini_dir}): {e}", level="WARN")
            return out
        for acct_dir in top_entries:
            if not acct_dir.is_dir(follow_symlinks=False):
                continue
            target = os.path.join(acct_dir.path, sub)
            try:
                with os.scandir(target) as it:
                    for entry in it:
                        if not entry.name.endswith(ext) or not entry.is_file(follow_symlinks=False):
                            continue
                        try:
                            st = entry.stat(follow_symlinks=False)
                        except OSError as e:
                            self._log_once(f"stat:{entry.path}:{e.errno}", f"Không đọc được metadata file ({entry.path}): {e}", level="WARN")
                            continue
                        if known.get(entry.path) != (st.st_mtime, st.st_size):
                            out.append((st.st_mtime, st.st_size, entry.path))
            except OSError:
                continue
        return sorted(out, reverse=True)

    def scan_once(self) -> None:
        """Quét các file log và hội thoại theo từng lô (mới nhất trước) để UI có dữ liệu ngay."""
        ide = self.db.ide_account()
        if self._known is not None:
            logs = self._scan_dir(self.db.gemini_dir, "log", ".log", self._known)
            convs = self._scan_dir(self.db.gemini_dir, "conversations", ".db", self._known)
            if not logs and not convs and ide == self._last_ide:
                with self._lock:
                    self.status.update(scanning=False, last_scan=int(time.time()))
                return

        conn = self.db.connect()
        try:
            known = {p: (m, s) for p, m, s in conn.execute("SELECT path, mtime, size FROM files")}
            self._known = known
            logs = self._scan_dir(self.db.gemini_dir, "log", ".log", known)
            convs = self._scan_dir(self.db.gemini_dir, "conversations", ".db", known)
            with self._lock:
                self.status.update(scanning=True, done=0, total=len(logs) + len(convs))

            last = conn.execute("SELECT email, ts FROM auth WHERE src='ide' ORDER BY ts DESC LIMIT 1").fetchone()
            self._last_ide = ide or (last[0] if last else None)
            ide_changed = bool(ide and (not last or last[0] != ide))
            ide_auth_ts = int(time.time())
            prev_ide_ts = last[1] if last else 0
            if ide_changed:
                with conn:
                    conn.execute("INSERT INTO auth VALUES(?,?,'ide','')", (ide_auth_ts, ide))

            n = 0
            li = ci = 0
            first_batch = True
            startup = not self.status["last_scan"]
            while li < len(logs) or ci < len(convs):
                bsz = FIRST_SCAN_BATCH if first_batch else NEXT_SCAN_BATCH
                log_chunk = logs[li:li + bsz]
                conv_chunk = convs[ci:ci + bsz]
                li += len(log_chunk)
                ci += len(conv_chunk)

                log_auth_changed = False
                changed_convs: set[str] = set()
                for mt, sz, p in log_chunk:
                    try:
                        a, cv, ex = parse_log_file(p)
                        old_auth = sorted(
                            conn.execute("SELECT ts, email, src FROM auth WHERE file=?", (p,)).fetchall()
                        )
                        old_conv_c = Counter(
                            conn.execute("SELECT conv, ts, email FROM convacct WHERE file=?", (p,)).fetchall()
                        )
                        new_auth = sorted((x[0], x[1], x[2]) for x in a)
                        new_conv_c = Counter((x[0], x[1], x[2]) for x in cv)
                        if new_auth != old_auth:
                            log_auth_changed = True
                        if new_conv_c != old_conv_c:
                            for row in set(old_conv_c) | set(new_conv_c):
                                if old_conv_c[row] != new_conv_c[row]:
                                    changed_convs.add(row[0])
                        with conn:
                            for t in ("auth", "convacct", "exhaust"):
                                conn.execute(f"DELETE FROM {t} WHERE file=?", (p,))
                            conn.executemany("INSERT INTO auth VALUES(?,?,?,?)", a)
                            conn.executemany("INSERT INTO convacct VALUES(?,?,?,?)", cv)
                            conn.executemany("INSERT INTO exhaust VALUES(?,?,?,?)", ex)
                            conn.execute("INSERT OR REPLACE INTO files VALUES(?,?,?)", (p, mt, sz))
                            known[p] = (mt, sz)
                    except Exception as e:
                        with self._lock:
                            self.status["errors"] += 1
                        self._log_once(f"log:{p}:{mt}:{sz}", f"parse_log_file failed ({p}): {e}", level="ERROR", exc=e)
                    n += 1
                    with self._lock:
                        self.status["done"] = n

                new_ide_convs: list[str] = []
                for mt, sz, p in conv_chunk:
                    try:
                        src_dir = p.split(os.sep)[-3]
                        conv = os.path.basename(p)[:-3]
                        prev_count, prev_max_idx = conn.execute(
                            "SELECT COUNT(*), COALESCE(MAX(idx), -1) FROM gen WHERE conv=?",
                            (conv,),
                        ).fetchone()
                        rows, is_inc = parse_conv_file(p, src_dir, prev_count=prev_count, after_idx=prev_max_idx)
                        if rows and SOURCE_LABEL.get(src_dir, src_dir) == "IDE":
                            new_ide_convs.append(conv)
                        with conn:
                            if not is_inc:
                                conn.execute("DELETE FROM gen WHERE conv=?", (conv,))
                            if rows:
                                conn.executemany("INSERT OR REPLACE INTO gen VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,NULL)", rows)
                            conn.execute("INSERT OR REPLACE INTO files VALUES(?,?,?)", (p, mt, sz))
                            known[p] = (mt, sz)
                    except Exception as e:
                        with self._lock:
                            self.status["errors"] += 1
                        self._log_once(f"conv:{p}:{mt}:{sz}", f"parse_conv_file failed ({p}): {e}", level="ERROR", exc=e)
                    n += 1
                    with self._lock:
                        self.status["done"] = n

                if first_batch and startup and ide_changed and prev_ide_ts and new_ide_convs:
                    ph = ",".join("?" * len(new_ide_convs))
                    min_ts = conn.execute(
                        f"SELECT MIN(ts) FROM gen WHERE conv IN ({ph}) AND ts>? AND ts>=?",
                        (*new_ide_convs, prev_ide_ts, ide_auth_ts - 21600),
                    ).fetchone()[0]
                    if min_ts and min_ts < ide_auth_ts:
                        with conn:
                            conn.execute(
                                "UPDATE auth SET ts=? WHERE ts=? AND email=? AND src='ide' AND file=''",
                                (min_ts, ide_auth_ts, ide),
                            )
                        ide_auth_ts = min_ts

                full_rebind = log_auth_changed or (first_batch and ide_changed)
                with conn:
                    if full_rebind:
                        _rebind_accounts(conn)
                    else:
                        if changed_convs:
                            _rebind_accounts(conn, convs=changed_convs)
                        if conv_chunk:
                            _rebind_accounts(conn, only_unbound=True)
                with self._lock:
                    self.status["last_scan"] = int(time.time())
                first_batch = False
                if li < len(logs) or ci < len(convs):
                    time.sleep(0.01)

            if not logs and not convs and ide_changed:
                with conn:
                    _rebind_accounts(conn)

            if not logs and not convs and not known and os.path.isdir(self.db.gemini_dir):
                self._log_once(
                    f"empty:{self.db.gemini_dir}",
                    f"Không tìm thấy file log/*.log hoặc conversations/*.db trong {self.db.gemini_dir}",
                    level="WARN",
                )
            else:
                total_gen = conn.execute("SELECT COUNT(*) FROM gen").fetchone()[0]
                unbound = conn.execute("SELECT COUNT(*) FROM gen WHERE acct IS NULL OR acct=''").fetchone()[0]
                if unbound > 0:
                    auth_rows = conn.execute("SELECT COUNT(*) FROM auth").fetchone()[0]
                    convacct_rows = conn.execute("SELECT COUNT(*) FROM convacct").fetchone()[0]
                    self._log_once(
                        f"unbound:{total_gen}:{unbound}:{auth_rows}:{convacct_rows}:{bool(ide)}",
                        f"Có {unbound}/{total_gen} lượt gọi chưa gán được tài khoản "
                        f"(auth={auth_rows}, convacct={convacct_rows}, ide_storage={bool(ide)})",
                        level="WARN",
                    )

            with self._lock:
                self.status.update(scanning=False, last_scan=int(time.time()))
            if self.on_trim:
                self.on_trim()
        finally:
            conn.close()

    def run_loop(self) -> None:
        """Vòng lặp quét nền mỗi 20 giây hoặc khi có tín hiệu rescan."""
        while True:
            try:
                self.scan_once()
            except Exception as e:
                self.logger.write(f"scanner_loop: {e}")
                with self._lock:
                    self.status["scanning"] = False
                    self.status["errors"] += 1
                    if not self.status["last_scan"]:
                        self.status["last_scan"] = int(time.time())
            self.rescan_event.wait(20)
            self.rescan_event.clear()
