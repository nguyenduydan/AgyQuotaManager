"""Quản lý cửa sổ WebView2/trình duyệt, khay hệ thống (tray), icon và chỉ số RAM/CPU."""
import ctypes
import gc
import os
import struct
import subprocess
import sys
import threading
import time
from typing import Any, Callable, Optional
import zlib

from core.config import AppConfig, ErrorLogger, NO_WINDOW, SettingsStore


def compress_ntfs_tree(root_dir: str) -> None:
    """Nén dữ liệu bằng NTFS compression (Win32) để giảm dung lượng ổ đĩa."""
    if sys.platform != "win32" or not os.path.isdir(root_dir):
        return
    k32 = ctypes.windll.kernel32
    k32.GetFileAttributesW.argtypes = [ctypes.c_wchar_p]
    k32.GetFileAttributesW.restype = ctypes.c_ulong
    k32.CreateFileW.argtypes = [
        ctypes.c_wchar_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_void_p,
        ctypes.c_ulong, ctypes.c_ulong, ctypes.c_void_p,
    ]
    k32.CreateFileW.restype = ctypes.c_void_p
    k32.DeviceIoControl.argtypes = [
        ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_ulong,
        ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong), ctypes.c_void_p,
    ]
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    fmt = ctypes.c_ushort(1)  # COMPRESSION_FORMAT_DEFAULT
    ret = ctypes.c_ulong()

    def _compress_one(path: str, is_dir: bool) -> None:
        attrs = k32.GetFileAttributesW(path)
        if attrs == 0xFFFFFFFF or (attrs & 0x0800):  # INVALID or already FILE_ATTRIBUTE_COMPRESSED
            return
        flags = 0x02000000 if is_dir else 0x80  # FILE_FLAG_BACKUP_SEMANTICS : FILE_ATTRIBUTE_NORMAL
        h = k32.CreateFileW(path, 0xC0000000, 7, None, 3, flags, None)
        if h and h != ctypes.c_void_p(-1).value:
            try:
                k32.DeviceIoControl(h, 0x0009C040, ctypes.byref(fmt), 2, None, 0, ctypes.byref(ret), None)
            finally:
                k32.CloseHandle(h)

    _compress_one(root_dir, True)
    for cur, dirs, files in os.walk(root_dir):
        for d in dirs:
            _compress_one(os.path.join(cur, d), True)
        for f in files:
            _compress_one(os.path.join(cur, f), False)


def ensure_start_menu_shortcut(
    root_dir: str,
    icon_path: str,
    programs_dir: Optional[str] = None,
) -> bool:
    """Tạo hoặc cập nhật shortcut 'Agy Quota' trong Start Menu để tìm qua Windows Search."""
    if sys.platform != "win32":
        return False
    exe_path = os.path.join(root_dir, "AgyQuota.exe")
    if not os.path.exists(exe_path):
        return False
    target_dir = programs_dir or os.path.join(
        os.environ.get("APPDATA", ""),
        "Microsoft",
        "Windows",
        "Start Menu",
        "Programs",
    )
    if not target_dir:
        return False
    os.makedirs(target_dir, exist_ok=True)
    lnk_path = os.path.join(target_dir, "Agy Quota.lnk")
    ps_script = (
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:AGY_LNK_PATH);"
        "$s.TargetPath = $env:AGY_LNK_TARGET;"
        "$s.WorkingDirectory = $env:AGY_LNK_WORKDIR;"
        "$s.Description = 'Agy Quota - Theo doi quota Google Antigravity';"
        "if ($env:AGY_LNK_ICON -and (Test-Path $env:AGY_LNK_ICON)) { $s.IconLocation = $env:AGY_LNK_ICON + ',0' };"
        "$s.Save()"
    )
    env = os.environ.copy()
    env.update({
        "AGY_LNK_PATH": lnk_path,
        "AGY_LNK_TARGET": exe_path,
        "AGY_LNK_WORKDIR": root_dir,
        "AGY_LNK_ICON": icon_path or "",
    })
    try:
        r = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", ps_script],
            env=env,
            capture_output=True,
            timeout=10,
            creationflags=NO_WINDOW,
        )
        return r.returncode == 0 and os.path.exists(lnk_path)
    except Exception:
        return False


def ensure_icon(path: str) -> str:
    """Tạo file icon PNG-in-ICO chuẩn nếu cần và trả về đường dẫn."""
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
                in_box = dx == 0 or dy == 0 or dx * dx + dy * dy <= r * r
            if in_box:
                raw.extend((56, 189, 248, 255) if y >= 26 else (34, 35, 39, 255))
            else:
                raw.extend((0, 0, 0, 0))

    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
        + chunk(b"IEND", b"")
    )
    ico = struct.pack("<HHHBBBBHHII", 0, 1, 1, w, h, 0, 0, 1, 32, len(png), 22) + png
    with open(path, "wb") as f:
        f.write(ico)
    return path


class SystemMetrics:
    """Theo dõi RAM, CPU của cụm tiến trình (Python + WebView2 con) và giải phóng working set."""

    METRICS_CACHE_TTL_SEC = 2.5
    TRIM_COOLDOWN_SEC = 120.0

    def __init__(self, db_path: str, start_time: Optional[float] = None) -> None:
        self.db_path = db_path
        self.start_time = start_time or time.time()
        self._lock = threading.Lock()
        self._prev: dict[str, float] = {"wall": 0.0, "pct": 0.0}
        self._prev_cpu: dict[int, float] = {}
        self._last_trim = 0.0
        self._cache_ts = 0.0
        self._cache_extra: tuple[int, ...] = ()
        self._cache_val: Optional[dict[str, Any]] = None
        self._win_ready = False
        if sys.platform == "win32":
            self._init_win32()

    def _init_win32(self) -> None:
        class _PMC(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong),
                ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
                ("PrivateUsage", ctypes.c_size_t),
            ]

        class _PMC2(ctypes.Structure):
            _fields_ = _PMC._fields_ + [
                ("PrivateWorkingSetSize", ctypes.c_size_t),
                ("SharedCommitUsage", ctypes.c_ulonglong),
            ]

        class _PE32W(ctypes.Structure):
            _fields_ = [
                ("dwSize", ctypes.c_ulong), ("cntUsage", ctypes.c_ulong),
                ("th32ProcessID", ctypes.c_ulong), ("th32DefaultHeapID", ctypes.c_size_t),
                ("th32ModuleID", ctypes.c_ulong), ("cntThreads", ctypes.c_ulong),
                ("th32ParentProcessID", ctypes.c_ulong), ("pcPriClassBase", ctypes.c_long),
                ("dwFlags", ctypes.c_ulong), ("szExeFile", ctypes.c_wchar * 260),
            ]

        self._pmc_cls = _PMC
        self._pmc2_cls = _PMC2
        self._pe32_cls = _PE32W
        self._k32 = ctypes.windll.kernel32
        self._k32.GetCurrentProcess.restype = ctypes.c_void_p
        self._k32.CreateToolhelp32Snapshot.argtypes = [ctypes.c_ulong, ctypes.c_ulong]
        self._k32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
        self._k32.Process32FirstW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        self._k32.Process32FirstW.restype = ctypes.c_int
        self._k32.Process32NextW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        self._k32.Process32NextW.restype = ctypes.c_int
        self._k32.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
        self._k32.OpenProcess.restype = ctypes.c_void_p
        self._k32.CloseHandle.argtypes = [ctypes.c_void_p]
        self._ps = ctypes.windll.psapi
        self._ps.GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong]
        self._ps.EmptyWorkingSet.argtypes = [ctypes.c_void_p]
        ft_p = ctypes.POINTER(ctypes.c_ulonglong)
        self._k32.GetProcessTimes.argtypes = [ctypes.c_void_p, ft_p, ft_p, ft_p, ft_p]
        self._win_ready = True

    def trim_memory(self, force: bool = False) -> None:
        """Thu gom rác Python và cắt working set trên Windows (có cooldown khi gọi tự động)."""
        now = time.monotonic()
        with self._lock:
            if not force and self._last_trim and now - self._last_trim < self.TRIM_COOLDOWN_SEC:
                return
            self._last_trim = now
        gc.collect()
        if self._win_ready:
            self._ps.EmptyWorkingSet(self._k32.GetCurrentProcess())

    def _process_tree_pids(self, extra_pids: Optional[list[int]] = None) -> list[int]:
        """Lấy danh sách PID của tiến trình hiện tại cùng toàn bộ cây tiến trình con (WebView2)."""
        self_pid = os.getpid()
        snap = self._k32.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
        invalid = ctypes.c_void_p(-1).value
        if not snap or snap == invalid:
            return [self_pid]
        children: dict[int, list[int]] = {}
        alive: set[int] = set()
        try:
            pe = self._pe32_cls()
            pe.dwSize = ctypes.sizeof(pe)
            ok = self._k32.Process32FirstW(snap, ctypes.byref(pe))
            while ok:
                pid = int(pe.th32ProcessID)
                ppid = int(pe.th32ParentProcessID)
                alive.add(pid)
                children.setdefault(ppid, []).append(pid)
                ok = self._k32.Process32NextW(snap, ctypes.byref(pe))
        finally:
            self._k32.CloseHandle(snap)
        seen: set[int] = set()
        queue = [self_pid] + [int(p) for p in (extra_pids or ()) if p and int(p) in alive]
        out: list[int] = []
        while queue:
            pid = queue.pop()
            if pid in seen:
                continue
            seen.add(pid)
            out.append(pid)
            for child in children.get(pid, ()):
                if child not in seen:
                    queue.append(child)
        return out

    def _read_proc_mem_cpu(self, handle: int) -> Optional[tuple[int, int, int, Optional[float]]]:
        """Đọc (PrivateWS/WS, WS, PrivateCommit, cpu_sec) cho một handle tiến trình."""
        pmc = self._pmc2_cls()
        pmc.cb = ctypes.sizeof(pmc)
        has_priv_ws = bool(self._ps.GetProcessMemoryInfo(handle, ctypes.byref(pmc), pmc.cb))
        if not has_priv_ws:
            pmc = self._pmc_cls()
            pmc.cb = ctypes.sizeof(pmc)
            if not self._ps.GetProcessMemoryInfo(handle, ctypes.byref(pmc), pmc.cb):
                return None
        c, e, k, u = ctypes.c_ulonglong(), ctypes.c_ulonglong(), ctypes.c_ulonglong(), ctypes.c_ulonglong()
        cpu_sec: Optional[float] = None
        if self._k32.GetProcessTimes(handle, ctypes.byref(c), ctypes.byref(e), ctypes.byref(k), ctypes.byref(u)):
            cpu_sec = (k.value + u.value) / 1e7
        ws_bytes = pmc.WorkingSetSize
        ram_bytes = pmc.PrivateWorkingSetSize if has_priv_ws else ws_bytes
        return (ram_bytes, ws_bytes, pmc.PrivateUsage, cpu_sec)

    def collect(self, extra_pids: Optional[list[int]] = None) -> Optional[dict[str, Any]]:
        """Đọc tổng RAM, CPU% của cụm tiến trình (Python + WebView2), có cache TTL ngắn."""
        if not self._win_ready:
            return None
        extra_key = tuple(sorted(int(p) for p in (extra_pids or ()) if p))
        now = time.monotonic()
        with self._lock:
            if (
                self._cache_val is not None
                and extra_key == self._cache_extra
                and now - self._cache_ts < self.METRICS_CACHE_TTL_SEC
            ):
                return dict(self._cache_val)
            self_pid = os.getpid()
            total_ram = 0
            total_ws = 0
            total_priv = 0
            py_ram = 0
            ui_ram = 0
            proc_count = 0
            curr_cpu: dict[int, float] = {}
            for pid in self._process_tree_pids(extra_pids):
                is_self = pid == self_pid
                handle = self._k32.GetCurrentProcess() if is_self else self._k32.OpenProcess(0x1000, 0, pid)
                if not handle:
                    continue
                try:
                    stats = self._read_proc_mem_cpu(handle)
                finally:
                    if not is_self:
                        self._k32.CloseHandle(handle)
                if stats is None:
                    continue
                ram_bytes, ws_bytes, priv_bytes, cpu_sec = stats
                proc_count += 1
                total_ram += ram_bytes
                total_ws += ws_bytes
                total_priv += priv_bytes
                if is_self:
                    py_ram += ram_bytes
                else:
                    ui_ram += ram_bytes
                if cpu_sec is not None:
                    curr_cpu[pid] = cpu_sec
            if proc_count == 0:
                return None
            wall = time.monotonic()
            dw = wall - self._prev["wall"]
            if self._prev["wall"] and dw >= 1.0:
                delta_cpu = sum(
                    max(0.0, cpu - self._prev_cpu[pid])
                    for pid, cpu in curr_cpu.items()
                    if pid in self._prev_cpu
                )
                self._prev["pct"] = int(round(
                    min(100.0, max(0.0, delta_cpu / (dw * (os.cpu_count() or 1)) * 100.0))
                ))
                self._prev["wall"] = wall
                self._prev_cpu = curr_cpu
            elif not self._prev["wall"]:
                self._prev["wall"] = wall
                self._prev_cpu = curr_cpu
            try:
                db_mb = round(os.path.getsize(self.db_path) / 1048576, 1)
            except OSError:
                db_mb = 0.0
            res = {
                "ram_mb": round(total_ram / 1048576, 1),
                "ws_mb": round(total_ws / 1048576, 1),
                "priv_mb": round(total_priv / 1048576, 1),
                "py_ram_mb": round(py_ram / 1048576, 1),
                "ui_ram_mb": round(ui_ram / 1048576, 1),
                "proc_count": proc_count,
                "cpu_pct": int(self._prev["pct"]),
                "db_mb": db_mb,
                "pid": self_pid,
                "uptime": int(time.time() - self.start_time),
            }
            self._cache_ts = wall
            self._cache_extra = extra_key
            self._cache_val = res
            return dict(res)


class WindowManager:
    """Quản lý mở, đưa lên trên, gắn icon/AUMID và đóng cửa sổ UI."""

    def __init__(self, config: AppConfig, settings: SettingsStore, logger: ErrorLogger) -> None:
        self.config = config
        self.settings = settings
        self.logger = logger
        self.view_proc: Optional[Any] = None
        self.window_seen = False
        self._last_hwnd: Optional[int] = None
        self._win_icons: list[Any] = []

    @staticmethod
    def _win_u32() -> Any:
        u32 = ctypes.windll.user32
        if not getattr(u32, "_agy_wm_init", False):
            u32.IsWindowVisible.argtypes = [ctypes.c_void_p]
            u32.GetWindowTextLengthW.argtypes = [ctypes.c_void_p]
            u32.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
            u32._agy_wm_init = True
        return u32

    @staticmethod
    def _is_agy_window(u32: Any, hwnd: int) -> bool:
        if not u32.IsWindowVisible(hwnd):
            return False
        n = u32.GetWindowTextLengthW(hwnd)
        if n <= 0:
            return False
        buf = ctypes.create_unicode_buffer(n + 1)
        u32.GetWindowTextW(hwnd, buf, n + 1)
        return buf.value.startswith("Agy Quota")

    @staticmethod
    def find_windows() -> list[int]:
        """Tìm tất cả HWND cửa sổ có tiêu đề bắt đầu bằng 'Agy Quota'."""
        if sys.platform != "win32":
            return []
        u32 = WindowManager._win_u32()
        found: list[int] = []
        enum_cb = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_ssize_t)
        if not getattr(u32.EnumWindows, "argtypes", None):
            u32.EnumWindows.argtypes = [enum_cb, ctypes.c_ssize_t]

        def _cb(hwnd, _):
            if WindowManager._is_agy_window(u32, hwnd):
                found.append(hwnd)
            return 1

        u32.EnumWindows(enum_cb(_cb), 0)
        return found

    def find_window(self) -> Optional[int]:
        if sys.platform == "win32" and self._last_hwnd:
            if self._is_agy_window(self._win_u32(), self._last_hwnd):
                return self._last_hwnd
            self._last_hwnd = None
        wins = self.find_windows()
        if wins:
            self._last_hwnd = wins[0]
            return wins[0]
        return None

    def set_window_aumid(self, hwnd: int, ico_path: str) -> None:
        """Gắn AppUserModelID và thông tin taskbar cho cửa sổ trình duyệt."""
        if sys.platform != "win32" or not hwnd:
            return
        try:
            class _GUID(ctypes.Structure):
                _fields_ = [
                    ("Data1", ctypes.c_ulong), ("Data2", ctypes.c_ushort),
                    ("Data3", ctypes.c_ushort), ("Data4", ctypes.c_ubyte * 8),
                ]

            class _PKEY(ctypes.Structure):
                _fields_ = [("fmtid", _GUID), ("pid", ctypes.c_ulong)]

            class _PV(ctypes.Structure):
                _fields_ = [
                    ("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort),
                    ("r3", ctypes.c_ushort), ("pwsz", ctypes.c_wchar_p), ("pad", ctypes.c_size_t),
                ]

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
                for pid, val in (
                    (5, self.config.app_aumid),
                    (3, f"{ico_path},0"),
                    (4, "Agy Quota"),
                    (2, self.settings.launch_cmd()),
                ):
                    pk = _PKEY(fmtid, pid)
                    pv = _PV(vt=31, pwsz=val)
                    set_val(ps, ctypes.byref(pk), ctypes.byref(pv))
                commit(ps)
            finally:
                release(ps)
        except Exception:
            pass

    def apply_window_icon(self, hwnd: Optional[int]) -> None:
        """Áp dụng icon lớn/nhỏ cho cửa sổ."""
        if sys.platform != "win32" or not hwnd:
            return
        p = ensure_icon(self.config.app_icon_path)
        self.set_window_aumid(hwnd, p)
        u32 = ctypes.windll.user32
        u32.LoadImageW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
        u32.LoadImageW.restype = ctypes.c_void_p
        u32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_void_p]
        if not self._win_icons:
            self._win_icons[:] = [
                u32.LoadImageW(None, p, 1, 32, 32, 0x0010),
                u32.LoadImageW(None, p, 1, 16, 16, 0x0010),
            ]
        h_big, h_sm = self._win_icons
        if h_big:
            u32.SendMessageW(hwnd, 0x0080, 1, h_big)
        if h_sm:
            u32.SendMessageW(hwnd, 0x0080, 0, h_sm)

    def _apply_icon_soon(self) -> None:
        for _ in range(24):
            hwnd = self.find_window()
            if hwnd:
                self.window_seen = True
                self.apply_window_icon(hwnd)
                time.sleep(1.2)
                self.apply_window_icon(self.find_window() or hwnd)
                return
            time.sleep(0.25)

    @staticmethod
    def has_webview2() -> bool:
        """Kiểm tra máy đã cài WebView2 Runtime chưa."""
        if sys.platform != "win32":
            return False
        import winreg
        guid = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
        for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            for sub in (
                rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{guid}",
                rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{guid}",
            ):
                try:
                    with winreg.OpenKey(root, sub) as k:
                        pv, _ = winreg.QueryValueEx(k, "pv")
                        if pv:
                            return True
                except OSError:
                    pass
        return False

    def open(self, url: str) -> None:
        """Mở cửa sổ UI (ưu tiên WebView2, fallback sang Edge/Chrome app mode)."""
        exe_app = os.path.join(self.config.root_dir, "AgyQuota.exe")
        wv2_dll = os.path.join(self.config.base_dir, "webview2", "WebView2Loader.dll")
        if sys.platform == "win32" and os.environ.get("AGYQUOTA_DEV") != "1" and os.path.exists(exe_app) and os.path.exists(wv2_dll) and self.has_webview2():
            try:
                self.view_proc = subprocess.Popen([exe_app, "--view", url])
                return
            except OSError as e:
                self.logger.write(f"open_window ({exe_app}): {e}", exc=e)
        pf, pf86, local = (os.environ.get(k, "") for k in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"))
        for exe in (
            pf86 + r"\Microsoft\Edge\Application\msedge.exe",
            pf + r"\Microsoft\Edge\Application\msedge.exe",
            pf + r"\Google\Chrome\Application\chrome.exe",
            local + r"\Google\Chrome\Application\chrome.exe",
        ):
            if os.path.exists(exe):
                try:
                    self.view_proc = subprocess.Popen([
                        exe, "--app=" + url, "--window-size=1280,860", "--no-first-run",
                        "--no-default-browser-check", "--disable-background-mode",
                        "--disable-background-networking", "--disable-component-update",
                        "--disable-extensions", "--disable-sync", "--disk-cache-size=10485760",
                        "--disable-features=Translate,OptimizationHints",
                        "--js-flags=--max-old-space-size=64",
                        "--user-data-dir=" + os.path.join(self.config.data_dir, "profile"),
                    ])
                    threading.Thread(target=self._apply_icon_soon, daemon=True).start()
                    return
                except OSError as e:
                    self.logger.write(f"open_window ({exe}): {e}", exc=e)
        import webbrowser
        try:
            webbrowser.open(url)
        except Exception as e:
            self.logger.write(f"open_window (webbrowser): {e}", exc=e)

    def focus_or_open(self, url: str) -> None:
        """Đưa cửa sổ đang mở lên trước hoặc mở cửa sổ mới nếu chưa có."""
        hwnd = self.find_window()
        if hwnd and sys.platform == "win32":
            u32 = ctypes.windll.user32
            u32.IsIconic.argtypes = [ctypes.c_void_p]
            u32.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
            u32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
            if u32.IsIconic(hwnd):
                u32.ShowWindow(hwnd, 9)
            u32.SetForegroundWindow(hwnd)
            self.apply_window_icon(hwnd)
            return
        self.open(url)

    def close_all(self) -> None:
        """Đóng mọi cửa sổ UI và kết thúc tiến trình view_proc (nếu còn chạy)."""
        if sys.platform == "win32":
            try:
                u32 = ctypes.windll.user32
                u32.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
                for hwnd in self.find_windows():
                    try:
                        u32.PostMessageW(hwnd, 0x0010, 0, 0)
                    except Exception:
                        pass
            except Exception:
                pass
        proc = self.view_proc
        self.view_proc = None
        if proc is not None:
            try:
                if proc.poll() is None:
                    try:
                        proc.wait(timeout=0.5)
                    except subprocess.TimeoutExpired:
                        proc.terminate()
            except Exception:
                pass


class TrayManager:
    """Quản lý biểu tượng khay hệ thống (System Tray) và thông báo balloon trên Windows."""

    def __init__(
        self,
        config: AppConfig,
        windows: WindowManager,
        on_rescan: Callable[[], None],
        on_update: Callable[[], None],
        on_get_update: Callable[[], dict[str, Any]],
        on_tip: Callable[[], str],
        on_exit: Callable[[], None],
        on_status: Optional[Callable[[], dict[str, Any]]] = None,
    ) -> None:
        self.config = config
        self.windows = windows
        self.on_rescan = on_rescan
        self.on_update = on_update
        self.on_get_update = on_get_update
        self.on_tip = on_tip
        self.on_exit = on_exit
        self.on_status = on_status or (lambda: {})
        self.hwnd: Optional[int] = None
        self.nid: Optional[Any] = None
        self.s32: Optional[Any] = None

    def register_app_identity(self) -> None:
        """Đăng ký AUMID cho thông báo Windows Toast/Balloon (bỏ qua ghi Registry/shortcut khi dev)."""
        if sys.platform != "win32":
            return
        try:
            s32 = ctypes.windll.shell32
            s32.SetCurrentProcessExplicitAppUserModelID.argtypes = [ctypes.c_wchar_p]
            s32.SetCurrentProcessExplicitAppUserModelID.restype = ctypes.c_long
            s32.SetCurrentProcessExplicitAppUserModelID(self.config.app_aumid)
        except Exception:
            pass
        if os.environ.get("AGYQUOTA_DEV") == "1":
            return
        ico = ensure_icon(self.config.app_icon_path)
        try:
            import winreg
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\AppUserModelId\{self.config.app_aumid}") as k:
                winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, "Agy Quota")
                winreg.SetValueEx(k, "IconUri", 0, winreg.REG_SZ, ico)
                winreg.SetValueEx(k, "IconBackgroundColor", 0, winreg.REG_SZ, "FF1F2024")
        except OSError:
            pass
        threading.Thread(
            target=ensure_start_menu_shortcut,
            args=(self.config.root_dir, ico),
            daemon=True,
        ).start()

    def remove(self) -> None:
        """Gỡ biểu tượng khỏi khay hệ thống."""
        if self.nid and self.s32:
            try:
                self.s32.Shell_NotifyIconW(2, ctypes.byref(self.nid))
            except Exception:
                pass
        self.nid = None

    def update_tip(self) -> None:
        """Cập nhật tooltip tóm tắt quota trên khay hệ thống."""
        if not self.nid or not self.s32:
            return
        try:
            self.nid.uFlags = 0x0004
            self.nid.szTip = self.on_tip()
            self.s32.Shell_NotifyIconW(1, ctypes.byref(self.nid))
        except Exception:
            pass

    def notify(self, title: str, body: str) -> None:
        """Hiển thị thông báo balloon từ khay hệ thống."""
        if not self.nid or not self.s32:
            return
        try:
            self.nid.uFlags = 0x0010
            self.nid.szInfoTitle = str(title)[:63]
            self.nid.szInfo = str(body)[:255]
            self.nid.hBalloonIcon = self.nid.hIcon
            self.nid.dwInfoFlags = 0x0024
            self.s32.Shell_NotifyIconW(1, ctypes.byref(self.nid))
        except Exception:
            pass

    def run_loop(self, url: str) -> None:
        """Khởi tạo cửa sổ ẩn nhận sự kiện khay hệ thống và chạy message pump."""
        if sys.platform != "win32":
            return
        u32 = ctypes.windll.user32
        g32 = ctypes.windll.gdi32
        s32 = ctypes.windll.shell32
        k32 = ctypes.windll.kernel32
        WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t)

        class WNDCLASSEXW(ctypes.Structure):
            _fields_ = [
                ("cbSize", ctypes.c_uint), ("style", ctypes.c_uint), ("lpfnWndProc", WNDPROC),
                ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int), ("hInstance", ctypes.c_void_p),
                ("hIcon", ctypes.c_void_p), ("hCursor", ctypes.c_void_p), ("hbrBackground", ctypes.c_void_p),
                ("lpszMenuName", ctypes.c_wchar_p), ("lpszClassName", ctypes.c_wchar_p), ("hIconSm", ctypes.c_void_p),
            ]

        class POINT(ctypes.Structure):
            _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

        class RECT(ctypes.Structure):
            _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

        class PAINTSTRUCT(ctypes.Structure):
            _fields_ = [
                ("hdc", ctypes.c_void_p), ("fErase", ctypes.c_int), ("rcPaint", RECT),
                ("fRestore", ctypes.c_int), ("fIncUpdate", ctypes.c_int), ("rgbReserved", ctypes.c_byte * 32),
            ]

        class TRACKMOUSEEVENT(ctypes.Structure):
            _fields_ = [
                ("cbSize", ctypes.c_ulong), ("dwFlags", ctypes.c_ulong),
                ("hwndTrack", ctypes.c_void_p), ("dwHoverTime", ctypes.c_ulong),
            ]

        class MSG(ctypes.Structure):
            _fields_ = [
                ("hwnd", ctypes.c_void_p), ("message", ctypes.c_uint), ("wParam", ctypes.c_size_t),
                ("lParam", ctypes.c_ssize_t), ("time", ctypes.c_ulong), ("pt", POINT), ("lPrivate", ctypes.c_ulong),
            ]

        class NOTIFYICONDATAW(ctypes.Structure):
            _fields_ = [
                ("cbSize", ctypes.c_ulong), ("hWnd", ctypes.c_void_p), ("uID", ctypes.c_uint),
                ("uFlags", ctypes.c_uint), ("uCallbackMessage", ctypes.c_uint), ("hIcon", ctypes.c_void_p),
                ("szTip", ctypes.c_wchar * 128), ("dwState", ctypes.c_ulong), ("dwStateMask", ctypes.c_ulong),
                ("szInfo", ctypes.c_wchar * 256), ("uVersion", ctypes.c_uint), ("szInfoTitle", ctypes.c_wchar * 64),
                ("dwInfoFlags", ctypes.c_ulong), ("guidItem", ctypes.c_byte * 16), ("hBalloonIcon", ctypes.c_void_p),
            ]

        k32.GetModuleHandleW.argtypes = [ctypes.c_wchar_p]
        k32.GetModuleHandleW.restype = ctypes.c_void_p
        u32.DefWindowProcW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
        u32.DefWindowProcW.restype = ctypes.c_ssize_t
        u32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
        u32.CreateWindowExW.argtypes = [
            ctypes.c_ulong, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_ulong,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
        ]
        u32.CreateWindowExW.restype = ctypes.c_void_p
        u32.LoadImageW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
        u32.LoadImageW.restype = ctypes.c_void_p
        u32.LoadCursorW.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
        u32.LoadCursorW.restype = ctypes.c_void_p
        u32.GetCursorPos.argtypes = [ctypes.POINTER(POINT)]
        u32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
        u32.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
        u32.DestroyWindow.argtypes = [ctypes.c_void_p]
        u32.InvalidateRect.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int]
        u32.BeginPaint.argtypes = [ctypes.c_void_p, ctypes.POINTER(PAINTSTRUCT)]
        u32.BeginPaint.restype = ctypes.c_void_p
        u32.EndPaint.argtypes = [ctypes.c_void_p, ctypes.POINTER(PAINTSTRUCT)]
        u32.FillRect.argtypes = [ctypes.c_void_p, ctypes.POINTER(RECT), ctypes.c_void_p]
        u32.DrawTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int, ctypes.POINTER(RECT), ctypes.c_uint]
        u32.TrackMouseEvent.argtypes = [ctypes.POINTER(TRACKMOUSEEVENT)]
        u32.SystemParametersInfoW.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint]
        u32.RegisterWindowMessageW.argtypes = [ctypes.c_wchar_p]
        u32.GetMessageW.argtypes = [ctypes.POINTER(MSG), ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint]
        u32.TranslateMessage.argtypes = [ctypes.POINTER(MSG)]
        u32.DispatchMessageW.argtypes = [ctypes.POINTER(MSG)]
        g32.CreateSolidBrush.argtypes = [ctypes.c_ulong]
        g32.CreateSolidBrush.restype = ctypes.c_void_p
        g32.CreatePen.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_ulong]
        g32.CreatePen.restype = ctypes.c_void_p
        g32.CreateFontW.argtypes = [
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong,
            ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_wchar_p,
        ]
        g32.CreateFontW.restype = ctypes.c_void_p
        g32.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        g32.SelectObject.restype = ctypes.c_void_p
        g32.DeleteObject.argtypes = [ctypes.c_void_p]
        g32.SetBkMode.argtypes = [ctypes.c_void_p, ctypes.c_int]
        g32.SetTextColor.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        g32.RoundRect.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int]
        g32.Ellipse.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int]
        s32.Shell_NotifyIconW.argtypes = [ctypes.c_ulong, ctypes.POINTER(NOTIFYICONDATAW)]

        WM_TRAY = 0x8000 + 1
        WM_TASKBAR = u32.RegisterWindowMessageW("TaskbarCreated")
        hinst = k32.GetModuleHandleW(None)
        hicon = u32.LoadImageW(None, ensure_icon(self.config.app_icon_path), 1, 32, 32, 0x0010)
        nid = NOTIFYICONDATAW()

        def _add_tray(hwnd: int) -> None:
            nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
            nid.hWnd = hwnd
            nid.uID = 1
            nid.uFlags = 0x0007
            nid.uCallbackMessage = WM_TRAY
            nid.hIcon = hicon
            nid.szTip = self.on_tip()
            s32.Shell_NotifyIconW(0, ctypes.byref(nid))
            self.hwnd = hwnd
            self.nid = nid
            self.s32 = s32

        menu_state: dict[str, Any] = {"hwnd": None, "rows": [], "hover": -1, "scale": 1.0, "status": {}}

        def _run_cmd(cmd: int) -> None:
            if cmd == 1001:
                threading.Thread(target=self.windows.focus_or_open, args=(url,), daemon=True).start()
            elif cmd == 1002:
                self.on_rescan()
            elif cmd == 1005:
                try:
                    os.makedirs(self.config.data_dir, exist_ok=True)
                    os.startfile(self.config.data_dir)
                except OSError:
                    pass
            elif cmd == 1004:
                try:
                    self.on_update()
                except ValueError:
                    pass
            elif cmd == 1003:
                self.on_exit()
                os._exit(0)

        def _close_menu() -> None:
            mh = menu_state.get("hwnd")
            if mh:
                menu_state["hwnd"] = None
                u32.DestroyWindow(mh)

        def _menu_wndproc(mhwnd, msg, wp, lp):
            sc = menu_state["scale"]
            s = lambda px: max(1, round(px * sc))
            if msg == 0x000F:  # WM_PAINT
                ps = PAINTSTRUCT()
                hdc = u32.BeginPaint(mhwnd, ctypes.byref(ps))
                rc = RECT(0, 0, menu_state["w"], menu_state["h"])
                bg_br = g32.CreateSolidBrush(0x00201A18)  # #181A20
                u32.FillRect(hdc, ctypes.byref(rc), bg_br)
                g32.DeleteObject(bg_br)
                g32.SetBkMode(hdc, 1)
                f_bold = g32.CreateFontW(-s(13), 0, 0, 0, 600, 0, 0, 0, 1, 0, 0, 5, 0, "Segoe UI")
                f_reg = g32.CreateFontW(-s(13), 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 5, 0, "Segoe UI")
                f_sub = g32.CreateFontW(-s(11), 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 5, 0, "Segoe UI")
                st = menu_state["status"]
                if st.get("account"):
                    hdr_br = g32.CreateSolidBrush(0x002A221F)
                    hdr_pen = g32.CreatePen(0, 1, 0x002A221F)
                    op = g32.SelectObject(hdc, hdr_pen)
                    ob = g32.SelectObject(hdc, hdr_br)
                    g32.RoundRect(hdc, s(8), s(8), menu_state["w"] - s(8), s(56), s(8), s(8))
                    g32.SelectObject(hdc, ob)
                    g32.SelectObject(hdc, op)
                    g32.DeleteObject(hdr_br)
                    g32.DeleteObject(hdr_pen)
                    pct = st.get("pct")
                    dot_col = 0x004444EF if pct == 0 else (0x000B9EF5 if pct is not None and pct <= 15 else 0x005EC522)
                    dot_br = g32.CreateSolidBrush(dot_col)
                    dot_pen = g32.CreatePen(0, 1, dot_col)
                    op = g32.SelectObject(hdc, dot_pen)
                    ob = g32.SelectObject(hdc, dot_br)
                    g32.Ellipse(hdc, s(18), s(19), s(26), s(27))
                    g32.SelectObject(hdc, ob)
                    g32.SelectObject(hdc, op)
                    g32.DeleteObject(dot_br)
                    g32.DeleteObject(dot_pen)
                    g32.SelectObject(hdc, f_bold)
                    g32.SetTextColor(hdc, 0x00F9F5F1)
                    tr = RECT(s(32), s(13), menu_state["w"] - s(16), s(33))
                    u32.DrawTextW(hdc, st["account"], -1, ctypes.byref(tr), 0x8024)
                    g32.SelectObject(hdc, f_sub)
                    g32.SetTextColor(hdc, 0x00B8A394)
                    sr = RECT(s(32), s(33), menu_state["w"] - s(16), s(51))
                    u32.DrawTextW(hdc, st.get("quota") or "Đang sử dụng", -1, ctypes.byref(sr), 0x8024)
                for idx, row in enumerate(menu_state["rows"]):
                    y0, y1 = row["y0"], row["y1"]
                    if row["kind"] == "sep":
                        sep_br = g32.CreateSolidBrush(0x00352B27)
                        u32.FillRect(hdc, ctypes.byref(RECT(s(12), y0 + s(4), menu_state["w"] - s(12), y0 + s(5))), sep_br)
                        g32.DeleteObject(sep_br)
                        continue
                    hov = idx == menu_state["hover"]
                    if hov:
                        h_br = g32.CreateSolidBrush(0x00362B26)
                        h_pen = g32.CreatePen(0, 1, 0x00362B26)
                        op = g32.SelectObject(hdc, h_pen)
                        ob = g32.SelectObject(hdc, h_br)
                        g32.RoundRect(hdc, s(6), y0 + s(1), menu_state["w"] - s(6), y1 - s(1), s(6), s(6))
                        g32.SelectObject(hdc, ob)
                        g32.SelectObject(hdc, op)
                        g32.DeleteObject(h_br)
                        g32.DeleteObject(h_pen)
                    g32.SelectObject(hdc, f_bold if row.get("bold") else f_reg)
                    col = row.get("color", 0x00F9F5F1)
                    if row.get("danger") and hov:
                        col = 0x007171F8
                    g32.SetTextColor(hdc, col)
                    ir = RECT(s(14), y0, menu_state["w"] - s(14), y1)
                    u32.DrawTextW(hdc, row["label"], -1, ctypes.byref(ir), 0x8024)
                g32.DeleteObject(f_bold)
                g32.DeleteObject(f_reg)
                g32.DeleteObject(f_sub)
                u32.EndPaint(mhwnd, ctypes.byref(ps))
                return 0
            if msg == 0x0200:  # WM_MOUSEMOVE
                my = ctypes.c_short((lp >> 16) & 0xFFFF).value
                hit = next((i for i, r in enumerate(menu_state["rows"]) if r["kind"] == "item" and r["y0"] <= my < r["y1"]), -1)
                if hit != menu_state["hover"]:
                    menu_state["hover"] = hit
                    u32.InvalidateRect(mhwnd, None, 0)
                tme = TRACKMOUSEEVENT(cbSize=ctypes.sizeof(TRACKMOUSEEVENT), dwFlags=0x0002, hwndTrack=mhwnd, dwHoverTime=0)
                u32.TrackMouseEvent(ctypes.byref(tme))
                return 0
            if msg == 0x02A3:  # WM_MOUSELEAVE
                if menu_state["hover"] != -1:
                    menu_state["hover"] = -1
                    u32.InvalidateRect(mhwnd, None, 0)
                return 0
            if msg == 0x0202:  # WM_LBUTTONUP
                my = ctypes.c_short((lp >> 16) & 0xFFFF).value
                row = next((r for r in menu_state["rows"] if r["kind"] == "item" and r["y0"] <= my < r["y1"]), None)
                _close_menu()
                if row:
                    _run_cmd(row["id"])
                return 0
            if msg == 0x0100:  # WM_KEYDOWN
                if wp == 0x1B:  # VK_ESCAPE
                    _close_menu()
                elif wp in (0x26, 0x28):  # VK_UP / VK_DOWN
                    idxs = [i for i, r in enumerate(menu_state["rows"]) if r["kind"] == "item"]
                    if idxs:
                        cur = menu_state["hover"]
                        pos = idxs.index(cur) if cur in idxs else (-1 if wp == 0x28 else 0)
                        menu_state["hover"] = idxs[(pos + (1 if wp == 0x28 else -1)) % len(idxs)]
                        u32.InvalidateRect(mhwnd, None, 0)
                elif wp == 0x0D and menu_state["hover"] >= 0:  # VK_RETURN
                    row = menu_state["rows"][menu_state["hover"]]
                    _close_menu()
                    if row["kind"] == "item":
                        _run_cmd(row["id"])
                return 0
            if msg == 0x0006 and (wp & 0xFFFF) == 0:  # WM_ACTIVATE -> WA_INACTIVE
                _close_menu()
                return 0
            return u32.DefWindowProcW(mhwnd, msg, wp, lp)

        menu_cb = WNDPROC(_menu_wndproc)
        menu_wc = WNDCLASSEXW(
            cbSize=ctypes.sizeof(WNDCLASSEXW),
            lpfnWndProc=menu_cb,
            hInstance=hinst,
            hCursor=u32.LoadCursorW(None, 32512),
            lpszClassName="AgyQuotaTrayMenuWnd",
        )
        u32.RegisterClassExW(ctypes.byref(menu_wc))

        def _show_menu() -> None:
            _close_menu()
            pt = POINT()
            u32.GetCursorPos(ctypes.byref(pt))
            try:
                u32.GetDpiForWindow.argtypes = [ctypes.c_void_p]
                u32.GetDpiForWindow.restype = ctypes.c_uint
                dpi = u32.GetDpiForWindow(hwnd) or 96
            except Exception:
                dpi = 96
            sc = dpi / 96.0
            s = lambda px: max(1, round(px * sc))
            st = self.on_status() or {}
            upd = self.on_get_update()
            items: list[dict[str, Any]] = [
                {"kind": "item", "id": 1001, "label": "Mở Agy Quota", "bold": True},
                {"kind": "item", "id": 1002, "label": "Làm mới ngay"},
                {"kind": "item", "id": 1005, "label": "Mở thư mục dữ liệu"},
            ]
            if upd.get("available") and upd.get("latest"):
                items.append({"kind": "item", "id": 1004, "label": f"Cập nhật lên v{upd['latest']}", "color": 0x00F8BD38})
            items.append({"kind": "sep"})
            items.append({"kind": "item", "id": 1003, "label": "Thoát Agy Quota", "danger": True})

            y = s(62) if st.get("account") else s(8)
            rows = []
            for it in items:
                h = s(9) if it["kind"] == "sep" else s(32)
                rows.append({**it, "y0": y, "y1": y + h})
                y += h
            w, h = s(238), y + s(8)

            wa = RECT()
            u32.SystemParametersInfoW(0x0030, 0, ctypes.byref(wa), 0)
            mx = max(wa.left + 4, min(pt.x - w // 2, wa.right - w - 4))
            my = pt.y - h - 6 if pt.y - h - 6 >= wa.top + 4 else min(pt.y + 6, wa.bottom - h - 4)

            mh = u32.CreateWindowExW(
                0x00000088,  # WS_EX_TOPMOST | WS_EX_TOOLWINDOW
                "AgyQuotaTrayMenuWnd",
                "",
                0x80000000,  # WS_POPUP
                mx, my, w, h,
                hwnd, None, hinst, None,
            )
            try:
                dwm = ctypes.windll.dwmapi
                dwm.DwmSetWindowAttribute.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint]
                dwm.DwmSetWindowAttribute(mh, 33, ctypes.byref(ctypes.c_int(2)), 4)
                dwm.DwmSetWindowAttribute(mh, 34, ctypes.byref(ctypes.c_int(0x00392E2A)), 4)
            except Exception:
                pass
            menu_state.update(hwnd=mh, rows=rows, hover=-1, scale=sc, status=st, w=w, h=h)
            u32.ShowWindow(mh, 5)
            u32.SetForegroundWindow(mh)

        def _wndproc(hwnd, msg, wp, lp):
            if msg == WM_TRAY:
                ev = lp & 0xFFFF
                if ev == 0x0202:
                    threading.Thread(target=self.windows.focus_or_open, args=(url,), daemon=True).start()
                elif ev == 0x0205:
                    _show_menu()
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
