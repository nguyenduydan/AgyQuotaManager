"""Giao tiếp với Antigravity CLI (agy): chạy ẩn, đăng nhập và cài đặt tự động."""
import atexit
import ctypes
from datetime import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from typing import Any, Callable, Optional

from core.config import AGY_INSTALL_CMD, AppConfig, ErrorLogger, NO_WINDOW, SettingsStore


def hidden_startupinfo() -> Optional[Any]:
    """Tạo STARTUPINFO ẩn cửa sổ console trên Windows."""
    if sys.platform != "win32":
        return None
    si = subprocess.STARTUPINFO()
    si.dwFlags |= getattr(subprocess, "STARTF_USESHOWWINDOW", 1) | 0x00000080  # STARTF_FORCEOFFFEEDBACK
    si.wShowWindow = getattr(subprocess, "SW_HIDE", 0)
    return si


def safe_rmtree(path: str, profiles_dir: str) -> None:
    """Xóa thư mục profile chỉ khi nằm trong thư mục profiles_dir."""
    abs_prof = os.path.abspath(profiles_dir)
    abs_path = os.path.abspath(path)
    if os.path.commonpath([abs_path, abs_prof]) == abs_prof and abs_path != abs_prof:
        shutil.rmtree(path, ignore_errors=True)


def iso_ts(s: Optional[str]) -> Optional[int]:
    """Chuyển chuỗi thời gian ISO 8601 thành Unix timestamp nguyên."""
    try:
        return int(datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()) if s else None
    except ValueError:
        return None


if sys.platform == "win32":
    import ctypes.wintypes as _w
    import msvcrt as _msvcrt

    class _SA(ctypes.Structure):
        _fields_ = [("nLength", _w.DWORD), ("lpSecurityDescriptor", _w.LPVOID), ("bInheritHandle", _w.BOOL)]

    class _SI(ctypes.Structure):
        _fields_ = [
            ("cb", _w.DWORD), ("lpReserved", _w.LPWSTR), ("lpDesktop", _w.LPWSTR), ("lpTitle", _w.LPWSTR),
            ("dwX", _w.DWORD), ("dwY", _w.DWORD), ("dwXSize", _w.DWORD), ("dwYSize", _w.DWORD),
            ("dwXCountChars", _w.DWORD), ("dwYCountChars", _w.DWORD), ("dwFillAttribute", _w.DWORD),
            ("dwFlags", _w.DWORD), ("wShowWindow", _w.WORD), ("cbReserved2", _w.WORD),
            ("lpReserved2", ctypes.POINTER(_w.BYTE)), ("hStdInput", _w.HANDLE),
            ("hStdOutput", _w.HANDLE), ("hStdError", _w.HANDLE),
        ]

    class _PI(ctypes.Structure):
        _fields_ = [("hProcess", _w.HANDLE), ("hThread", _w.HANDLE), ("dwProcessId", _w.DWORD), ("dwThreadId", _w.DWORD)]

    class _PE32(ctypes.Structure):
        _fields_ = [
            ("dwSize", _w.DWORD), ("cntUsage", _w.DWORD), ("th32ProcessID", _w.DWORD),
            ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)), ("th32ModuleID", _w.DWORD),
            ("cntThreads", _w.DWORD), ("th32ParentProcessID", _w.DWORD), ("pcPriClassBase", _w.LONG),
            ("dwFlags", _w.DWORD), ("szExeFile", _w.WCHAR * 260),
        ]

    _WNDENUMPROC = ctypes.WINFUNCTYPE(_w.BOOL, _w.HWND, _w.LPARAM)

    _u32 = ctypes.windll.user32
    _u32.CreateDesktopW.argtypes = [_w.LPCWSTR, _w.LPCWSTR, _w.LPVOID, _w.DWORD, _w.DWORD, _w.LPVOID]
    _u32.CreateDesktopW.restype = _w.HANDLE
    _u32.CloseDesktop.argtypes = [_w.HANDLE]
    _u32.CloseDesktop.restype = _w.BOOL
    _u32.EnumWindows.argtypes = [_WNDENUMPROC, _w.LPARAM]
    _u32.EnumWindows.restype = _w.BOOL
    _u32.GetWindowThreadProcessId.argtypes = [_w.HWND, ctypes.POINTER(_w.DWORD)]
    _u32.GetWindowThreadProcessId.restype = _w.DWORD
    _u32.IsWindowVisible.argtypes = [_w.HWND]
    _u32.IsWindowVisible.restype = _w.BOOL

    _k32 = ctypes.windll.kernel32
    _k32.CreateToolhelp32Snapshot.argtypes = [_w.DWORD, _w.DWORD]
    _k32.CreateToolhelp32Snapshot.restype = _w.HANDLE
    _k32.Process32FirstW.argtypes = [_w.HANDLE, ctypes.POINTER(_PE32)]
    _k32.Process32FirstW.restype = _w.BOOL
    _k32.Process32NextW.argtypes = [_w.HANDLE, ctypes.POINTER(_PE32)]
    _k32.Process32NextW.restype = _w.BOOL
    _k32.CreatePipe.argtypes = [ctypes.POINTER(_w.HANDLE), ctypes.POINTER(_w.HANDLE), ctypes.POINTER(_SA), _w.DWORD]
    _k32.CreatePipe.restype = _w.BOOL
    _k32.SetHandleInformation.argtypes = [_w.HANDLE, _w.DWORD, _w.DWORD]
    _k32.SetHandleInformation.restype = _w.BOOL
    _k32.CreateProcessW.argtypes = [
        _w.LPCWSTR, _w.LPWSTR, _w.LPVOID, _w.LPVOID, _w.BOOL, _w.DWORD,
        _w.LPVOID, _w.LPCWSTR, ctypes.POINTER(_SI), ctypes.POINTER(_PI),
    ]
    class _IO_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("ReadOperationCount", ctypes.c_uint64), ("WriteOperationCount", ctypes.c_uint64),
            ("OtherOperationCount", ctypes.c_uint64), ("ReadTransferCount", ctypes.c_uint64),
            ("WriteTransferCount", ctypes.c_uint64), ("OtherTransferCount", ctypes.c_uint64),
        ]

    class _JOB_BASIC(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", _w.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", _w.DWORD),
            ("Affinity", ctypes.c_size_t), ("PriorityClass", _w.DWORD), ("SchedulingClass", _w.DWORD),
        ]

    class _JOB_EXT(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", _JOB_BASIC), ("IoInfo", _IO_COUNTERS),
            ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    _k32.CreateProcessW.restype = _w.BOOL
    _k32.WaitForSingleObject.argtypes = [_w.HANDLE, _w.DWORD]
    _k32.WaitForSingleObject.restype = _w.DWORD
    _k32.TerminateProcess.argtypes = [_w.HANDLE, _w.UINT]
    _k32.TerminateProcess.restype = _w.BOOL
    _k32.GetExitCodeProcess.argtypes = [_w.HANDLE, ctypes.POINTER(_w.DWORD)]
    _k32.GetExitCodeProcess.restype = _w.BOOL
    _k32.CloseHandle.argtypes = [_w.HANDLE]
    _k32.CloseHandle.restype = _w.BOOL
    _k32.CreateJobObjectW.argtypes = [_w.LPVOID, _w.LPCWSTR]
    _k32.CreateJobObjectW.restype = _w.HANDLE
    _k32.SetInformationJobObject.argtypes = [_w.HANDLE, ctypes.c_int, _w.LPVOID, _w.DWORD]
    _k32.SetInformationJobObject.restype = _w.BOOL
    _k32.AssignProcessToJobObject.argtypes = [_w.HANDLE, _w.HANDLE]
    _k32.AssignProcessToJobObject.restype = _w.BOOL
    _k32.ResumeThread.argtypes = [_w.HANDLE]
    _k32.ResumeThread.restype = _w.DWORD


def _create_kill_on_close_job() -> Optional[Any]:
    """Tạo Win32 Job Object tự động hủy toàn bộ cây tiến trình con khi đóng handle hoặc app thoát."""
    if sys.platform != "win32":
        return None
    h = _k32.CreateJobObjectW(None, None)
    if not h:
        return None
    info = _JOB_EXT()
    info.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not _k32.SetInformationJobObject(h, 9, ctypes.byref(info), ctypes.sizeof(info)):
        _k32.CloseHandle(h)
        return None
    return h


_CONSOLE_WATCH_EXES = frozenset({"cmd.exe", "powershell.exe", "pwsh.exe", "windowsterminal.exe", "openconsole.exe"})


def _inspect_console_children(root_pid: int) -> list[str]:
    """Kiểm tra tiến trình con/cháu của root_pid có bật cmd/terminal hay cửa sổ hiển thị không."""
    if sys.platform != "win32" or not root_pid:
        return []
    snap = _k32.CreateToolhelp32Snapshot(0x00000002, 0)
    if not snap or snap == _w.HANDLE(-1).value:
        return []
    children_of: dict[int, list[tuple[int, str]]] = {}
    try:
        pe = _PE32()
        pe.dwSize = ctypes.sizeof(pe)
        if _k32.Process32FirstW(snap, ctypes.byref(pe)):
            while True:
                children_of.setdefault(pe.th32ParentProcessID, []).append((pe.th32ProcessID, pe.szExeFile))
                if not _k32.Process32NextW(snap, ctypes.byref(pe)):
                    break
    finally:
        _k32.CloseHandle(snap)

    descendants: dict[int, str] = {}
    stack = [root_pid]
    while stack:
        cur = stack.pop()
        for c_pid, exe in children_of.get(cur, ()):
            if c_pid not in descendants:
                descendants[c_pid] = exe
                stack.append(c_pid)

    hits: list[str] = [
        f"{exe}(PID {pid})" for pid, exe in descendants.items() if exe.lower() in _CONSOLE_WATCH_EXES
    ]
    watch_pids = set(descendants) | {root_pid}
    vis_pids: set[int] = set()

    def _on_wnd(hwnd: Any, _lp: Any) -> bool:
        if _u32.IsWindowVisible(hwnd):
            wpid = _w.DWORD()
            _u32.GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
            if wpid.value in watch_pids:
                vis_pids.add(wpid.value)
        return True

    _u32.EnumWindows(_WNDENUMPROC(_on_wnd), 0)
    for pid in sorted(vis_pids):
        hits.append(f"visible_window(PID {pid}, {descendants.get(pid, 'root')})")
    return hits


class HiddenProcessRunner:
    """Chạy tiến trình con trên desktop Windows ẩn để không bật CMD phụ."""

    def __init__(self, logger: Optional[ErrorLogger] = None) -> None:
        self.logger = logger
        self._spawn_lock = threading.Lock()
        self._hidden_desk: dict[str, Any] = {"name": None, "handle": None}

    def close_desktop(self) -> None:
        """Đóng handle desktop ẩn khi ứng dụng thoát."""
        h = self._hidden_desk.get("handle")
        if h:
            self._hidden_desk["handle"] = None
            self._hidden_desk["name"] = None
            try:
                _u32.CloseDesktop(h)
            except Exception:
                pass

    def get_desktop(self) -> Optional[str]:
        """Khởi tạo lười một Windows desktop ẩn dùng chung cho các lệnh nền."""
        if sys.platform != "win32":
            return None
        if self._hidden_desk["name"] is not None:
            return self._hidden_desk["name"] or None
        with self._spawn_lock:
            if self._hidden_desk["name"] is not None:
                return self._hidden_desk["name"] or None
            try:
                name = f"AgyQuotaBg_{os.getpid()}"
                h = _u32.CreateDesktopW(name, None, None, 0, 0x000F01FF, None)
                if h:
                    desk_path = f"WinSta0\\{name}"
                    self._hidden_desk.update(name=desk_path, handle=h)
                    atexit.register(self.close_desktop)
                    return desk_path
            except Exception:
                pass
            self._hidden_desk["name"] = ""
            return None

    def run(
        self,
        cmd: list[str],
        env: Optional[dict[str, str]] = None,
        cwd: Optional[str] = None,
        timeout: Optional[float] = 60,
    ) -> subprocess.CompletedProcess:
        """Chạy lệnh hoàn toàn ẩn, hỗ trợ timeout và thu thập stdout/stderr."""
        desk = self.get_desktop()
        if sys.platform != "win32" or not desk:
            return subprocess.run(
                cmd, env=env, cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=timeout,
                creationflags=NO_WINDOW, startupinfo=hidden_startupinfo(),
            )

        with self._spawn_lock:
            sa = _SA(ctypes.sizeof(_SA), None, True)
            r_out, w_out = _w.HANDLE(), _w.HANDLE()
            r_err, w_err = _w.HANDLE(), _w.HANDLE()
            if not _k32.CreatePipe(ctypes.byref(r_out), ctypes.byref(w_out), ctypes.byref(sa), 0):
                raise ctypes.WinError()
            if not _k32.CreatePipe(ctypes.byref(r_err), ctypes.byref(w_err), ctypes.byref(sa), 0):
                _k32.CloseHandle(r_out)
                _k32.CloseHandle(w_out)
                raise ctypes.WinError()
            nul_fd = os.open(os.devnull, os.O_RDONLY)
            pi = _PI()
            ok = False
            err = 0
            try:
                _k32.SetHandleInformation(r_out, 1, 0)
                _k32.SetHandleInformation(r_err, 1, 0)
                nul_h = _msvcrt.get_osfhandle(nul_fd)
                _k32.SetHandleInformation(nul_h, 1, 1)

                si = _SI()
                si.cb = ctypes.sizeof(si)
                si.lpDesktop = desk
                si.dwFlags = 0x00000100 | 0x00000080 | 0x00000001  # STARTF_USESTDHANDLES | STARTF_FORCEOFFFEEDBACK | STARTF_USESHOWWINDOW
                si.wShowWindow = 0
                si.hStdInput = nul_h
                si.hStdOutput = w_out
                si.hStdError = w_err

                env_buf = None
                # CREATE_NEW_CONSOLE | CREATE_SUSPENDED trên desktop ẩn: gán vào Job Object trước khi chạy để tự dọn cả cây tiến trình con
                flags = 0x00000010 | 0x00000004
                if env is not None:
                    env_str = "\0".join(f"{k}={v}" for k, v in env.items() if "\0" not in k and "\0" not in v) + "\0\0"
                    env_buf = ctypes.create_unicode_buffer(env_str)
                    flags |= 0x00000400
                cmdline = ctypes.create_unicode_buffer(subprocess.list2cmdline(cmd))
                job = _create_kill_on_close_job()
                ok = bool(_k32.CreateProcessW(
                    None, cmdline, None, None, True, flags, env_buf, cwd, ctypes.byref(si), ctypes.byref(pi)
                ))
                if ok:
                    if job:
                        _k32.AssignProcessToJobObject(job, pi.hProcess)
                    _k32.ResumeThread(pi.hThread)
                else:
                    err = ctypes.GetLastError()
                    if job:
                        _k32.CloseHandle(job)
                        job = None
            finally:
                _k32.CloseHandle(w_out)
                _k32.CloseHandle(w_err)
                os.close(nul_fd)
            if not ok:
                _k32.CloseHandle(r_out)
                _k32.CloseHandle(r_err)
                raise OSError(err, "CreateProcessW failed")

        out_chunks: list[bytes] = []
        err_chunks: list[bytes] = []

        def _drain(handle: Any, dst: list[bytes]) -> None:
            fd = _msvcrt.open_osfhandle(handle.value, os.O_RDONLY)
            with os.fdopen(fd, "rb", closefd=True) as f:
                while True:
                    chunk = f.read(4096)
                    if not chunk:
                        break
                    dst.append(chunk)

        t1 = threading.Thread(target=_drain, args=(r_out, out_chunks), daemon=True)
        t2 = threading.Thread(target=_drain, args=(r_err, err_chunks), daemon=True)
        t1.start()
        t2.start()
        try:
            deadline = None if timeout is None else (time.monotonic() + max(0.0, timeout))
            cmd_logged = False
            wait_res = 0x00000102
            while True:
                slice_ms = 500 if deadline is None else max(0, min(500, int((deadline - time.monotonic()) * 1000)))
                wait_res = _k32.WaitForSingleObject(pi.hProcess, slice_ms)
                if not cmd_logged and self.logger:
                    hits = _inspect_console_children(pi.dwProcessId)
                    if hits:
                        cmd_logged = True
                        self.logger.write(
                            f"Phát hiện tiến trình/cửa sổ console khi chạy {os.path.basename(cmd[0])}: {', '.join(hits)}",
                            level="WARN",
                            tag="cmd-watch",
                        )
                if wait_res != 0x00000102:
                    break
                if deadline is not None and time.monotonic() >= deadline:
                    break
            if wait_res == 0x00000102:
                _k32.TerminateProcess(pi.hProcess, 1)
                _k32.CloseHandle(pi.hThread)
                _k32.CloseHandle(pi.hProcess)
                t1.join(0.5)
                t2.join(0.5)
                raise subprocess.TimeoutExpired(
                    cmd, timeout or 0,
                    output=b"".join(out_chunks).decode("utf-8", "replace"),
                    stderr=b"".join(err_chunks).decode("utf-8", "replace"),
                )
            rc = _w.DWORD()
            _k32.GetExitCodeProcess(pi.hProcess, ctypes.byref(rc))
            _k32.CloseHandle(pi.hThread)
            _k32.CloseHandle(pi.hProcess)
            t1.join(0.5)
            t2.join(0.5)
            return subprocess.CompletedProcess(
                cmd, rc.value,
                b"".join(out_chunks).decode("utf-8", "replace"),
                b"".join(err_chunks).decode("utf-8", "replace"),
            )
        finally:
            if job:
                _k32.CloseHandle(job)


class AgyClient:
    """Wrapper gọi lệnh agy CLI với cô lập profile theo từng tài khoản."""

    def __init__(self, config: AppConfig, runner: HiddenProcessRunner) -> None:
        self.config = config
        self.runner = runner

    def find_agy(self) -> Optional[str]:
        """Tìm đường dẫn thực thi agy.exe."""
        return shutil.which("agy") or (self.config.agy_default if os.path.exists(self.config.agy_default) else None)

    @staticmethod
    def profile_env(profile: Optional[str] = None) -> dict[str, str]:
        """Tạo biến môi trường cô lập USERPROFILE/HOME cho profile riêng."""
        env = dict(os.environ)
        if profile:
            env.update(USERPROFILE=profile, HOME=profile, AGY_CLI_FORCE_FILE_TOKEN_STORAGE="1")
        return env

    def run(self, args: list[str], profile: Optional[str] = None, timeout: int = 60) -> subprocess.CompletedProcess:
        """Thực thi một lệnh agy không tương tác trong môi trường ẩn."""
        exe = self.find_agy()
        if not exe:
            raise FileNotFoundError("Chưa cài Antigravity CLI (agy).")
        env = self.profile_env(profile)
        work_dir = profile or self.config.data_dir
        os.makedirs(work_dir, exist_ok=True)
        ts_base = profile or os.path.expanduser("~")
        ts_dir = os.path.join(ts_base, ".gemini", "antigravity-cli")
        if profile or os.path.isdir(ts_dir):
            ts_file = os.path.join(ts_dir, "last_check.timestamp")
            try:
                os.makedirs(ts_dir, exist_ok=True)
                with open(ts_file, "a", encoding="utf-8"):
                    pass
                os.utime(ts_file, None)
            except OSError:
                pass
        log = os.path.join(work_dir, "agy.log")
        return self.runner.run([exe, "--log-file", log, *args], env=env, cwd=work_dir, timeout=timeout)

    def signed_in_email(self, profile: Optional[str] = None) -> Optional[str]:
        """Lấy email đang đăng nhập của profile (hoặc của máy nếu profile=None)."""
        try:
            m = re.search(r"Signed in as (\S+@[^\s(]+)", self.run(["login", "--status"], profile, 30).stdout)
        except (OSError, subprocess.SubprocessError):
            return None
        return m[1].lower().rstrip(".") if m else None

    @staticmethod
    def parse_usage(text: str) -> Optional[list[dict[str, Any]]]:
        """Phân tích JSON từ `agy usage --json`."""
        try:
            groups = json.loads(text)["command"]["data"]["groups"]
        except (ValueError, KeyError, TypeError):
            return None
        return [
            {
                "name": g.get("name", ""),
                "buckets": [
                    {
                        "window": b.get("window", ""),
                        "remaining": b.get("remaining_fraction"),
                        "reset": iso_ts(b.get("reset_time")),
                    }
                    for b in g.get("buckets", [])
                ],
            }
            for g in groups
        ]

    def fetch_quota(self, profile: Optional[str] = None) -> dict[str, Any]:
        """Hỏi quota thật từ server qua `agy usage --json`."""
        try:
            r = self.run(["usage", "--json"], profile)
        except (OSError, subprocess.SubprocessError) as e:
            return {"groups": None, "fetched": int(time.time()), "error": str(e)}
        groups, err = self.parse_usage(r.stdout), None
        if groups is None:
            out = r.stdout + r.stderr
            err = (
                "Phiên đăng nhập đã hết hạn"
                if "not signed in" in out
                else (out.strip().splitlines() or ["Không lấy được quota"])[-1][:200]
            )
        return {"groups": groups, "fetched": int(time.time()), "error": err}

    def profile_of(self, email: str, settings: SettingsStore) -> Optional[str]:
        """Trả về đường dẫn thư mục profile của email nếu tồn tại."""
        p = settings.load()["accounts"].get(email, {}).get("profile")
        if not p:
            return None
        full = os.path.join(self.config.profiles_dir, p)
        return full if os.path.isdir(full) else None

    def logout(self, email: str, settings: SettingsStore, quota_map: dict[str, Any]) -> None:
        """Đăng xuất và xóa profile cô lập của email."""
        prof = self.profile_of(email, settings)
        if prof:
            try:
                self.run(["logout"], prof, 30)
            except (OSError, subprocess.SubprocessError):
                pass
            safe_rmtree(prof, self.config.profiles_dir)
        settings.update_account(email, profile=None)
        quota_map.pop(email, None)


class LoginManager:
    """Quản lý các phiên đăng nhập OAuth (`agy login`) cho tài khoản mới."""

    def __init__(
        self,
        config: AppConfig,
        agy: AgyClient,
        settings: SettingsStore,
        on_login_done: Optional[Callable[[], None]] = None,
    ) -> None:
        self.config = config
        self.agy = agy
        self.settings = settings
        self.on_login_done = on_login_done
        self.sessions: dict[str, dict[str, Any]] = {}

    def cleanup_pending(self) -> None:
        """Dọn các thư mục pending-* còn sót lại từ lần chạy trước."""
        import glob
        os.makedirs(self.config.profiles_dir, exist_ok=True)
        for p in glob.glob(os.path.join(self.config.profiles_dir, "pending-*")):
            safe_rmtree(p, self.config.profiles_dir)

    def start(self, mode: str) -> dict[str, Any]:
        """Bắt đầu một phiên `agy login` mới."""
        exe = self.agy.find_agy()
        if not exe:
            raise FileNotFoundError("Chưa cài Antigravity CLI (agy).")
        lid = os.urandom(8).hex()
        prof = os.path.join(self.config.profiles_dir, "pending-" + lid)
        os.makedirs(prof, exist_ok=True)
        env = self.agy.profile_env(prof)
        args = [exe, "--log-file", os.path.join(prof, "agy.log"), "login"] + (["--no-browser"] if mode == "code" else [])
        try:
            p = subprocess.Popen(
                args, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace",
                creationflags=NO_WINDOW, startupinfo=hidden_startupinfo(),
            )
        except OSError:
            safe_rmtree(prof, self.config.profiles_dir)
            raise
        s: dict[str, Any] = {
            "proc": p, "profile": prof, "url": None, "state": "waiting", "email": None,
            "error": None, "started": time.time(),
        }
        self.sessions[lid] = s
        threading.Thread(target=self._watch, args=(s,), daemon=True).start()
        threading.Timer(600, lambda: p.poll() is None and p.kill()).start()
        for _ in range(100):
            if s["url"] or s["state"] != "waiting":
                break
            time.sleep(0.1)
        return {"id": lid, "url": s["url"], "state": s["state"], "error": s["error"]}

    def _watch(self, s: dict[str, Any]) -> None:
        last = ""
        for line in s["proc"].stdout:
            if (m := re.search(r"https://accounts\.google\.com/\S+", line)) and not s["url"]:
                s["url"] = m[0]
            if line.strip():
                last = line.strip()
        rc = s["proc"].wait()
        email = self.agy.signed_in_email(s["profile"]) if rc == 0 else None
        if not email:
            s.update(state="error", error=re.sub(r"^Error:\s*", "", last) or "Đăng nhập thất bại")
            safe_rmtree(s["profile"], self.config.profiles_dir)
            return
        name = re.sub(r"[^a-z0-9]+", "_", email)[:60]
        final = os.path.join(self.config.profiles_dir, name)
        old = final + ".old"
        safe_rmtree(old, self.config.profiles_dir)
        try:
            if os.path.exists(final):
                os.replace(final, old)  # giữ profile cũ tới khi thay thành công
            os.replace(s["profile"], final)
        except OSError as e:
            if os.path.exists(old) and not os.path.exists(final):
                try:
                    os.replace(old, final)
                except OSError:
                    pass
            s.update(state="error", error=f"Không lưu được profile đăng nhập: {e}")
            safe_rmtree(s["profile"], self.config.profiles_dir)
            return
        safe_rmtree(old, self.config.profiles_dir)
        self.settings.update_account(email, profile=name, hidden=False)
        s.update(state="done", email=email)
        if self.on_login_done:
            self.on_login_done()

    def get_status(self, lid: str) -> Optional[dict[str, Any]]:
        """Lấy trạng thái phiên đăng nhập và tự xóa nếu đã kết thúc."""
        s = self.sessions.get(lid)
        if not s:
            return None
        if s["state"] != "waiting":
            self.sessions.pop(lid, None)
        return {k: s[k] for k in ("state", "email", "error", "url")}

    def submit_code(self, lid: str, code: str) -> None:
        """Gửi mã xác thực thủ công vào stdin của phiên đăng nhập."""
        s = self.sessions.get(lid)
        code = str(code).strip()
        if not s or s["state"] != "waiting":
            raise ValueError("Phiên đăng nhập không còn hiệu lực")
        if not code or len(code) > 4096 or "\n" in code:
            raise ValueError("Mã không hợp lệ")
        s["proc"].stdin.write(code + "\n")
        s["proc"].stdin.flush()

    def cancel(self, lid: str) -> None:
        """Hủy phiên đăng nhập đang chờ."""
        s = self.sessions.pop(lid, None)
        if s and s["proc"].poll() is None:
            s["proc"].kill()


class AgyInstaller:
    """Cài đặt tự động Antigravity CLI (agy) trên Windows."""

    def __init__(
        self,
        agy: AgyClient,
        logger: ErrorLogger,
        on_installed: Optional[Callable[[], None]] = None,
    ) -> None:
        self.agy = agy
        self.logger = logger
        self.on_installed = on_installed
        self._lock = threading.Lock()
        self.state: dict[str, Any] = {"state": "idle", "step": "idle", "detail": None, "error": None}

    def _run(self) -> None:
        p = None
        last_line = ""
        try:
            p = subprocess.Popen(
                ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-ExecutionPolicy", "Bypass", "-Command", AGY_INSTALL_CMD],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                encoding="utf-8", errors="replace", creationflags=NO_WINDOW, startupinfo=hidden_startupinfo(),
            )
            # đọc stdout block tới khi PowerShell đóng pipe, nên timeout phải do watchdog kill process
            watchdog = threading.Timer(180, p.kill)
            watchdog.start()
            if p.stdout:
                for raw in p.stdout:
                    line = raw.strip()
                    if line:
                        last_line = line
                        with self._lock:
                            self.state["detail"] = line[:160]
            timed_out = watchdog.finished.is_set()
            watchdog.cancel()
            if timed_out:
                raise subprocess.TimeoutExpired(p.args, 180)
            p.wait(timeout=180)
            with self._lock:
                self.state.update(step="verifying", detail="Đang kiểm tra agy.exe…")
            ok = bool(self.agy.find_agy())
            with self._lock:
                if ok:
                    self.state.update(state="done", step="done", detail=None, error=None)
                else:
                    msg = (last_line or "Cài đặt Antigravity CLI thất bại")[:200]
                    self.state.update(state="error", step="error", detail=None, error=msg)
            if ok and self.on_installed:
                self.on_installed()
        except subprocess.TimeoutExpired:
            if p:
                p.kill()
            with self._lock:
                self.state.update(state="error", step="error", detail=None, error="Quá thời gian cài đặt Antigravity CLI (180s).")
        except Exception as e:
            self.logger.write(f"agy install error: {e}", exc=e)
            with self._lock:
                self.state.update(state="error", step="error", detail=None, error=str(e)[:200])
        finally:
            if p and p.stdout:
                try:
                    p.stdout.close()
                except OSError:
                    pass

    def start(self) -> dict[str, Any]:
        """Bắt đầu cài đặt agy CLI nếu chưa có."""
        if self.agy.find_agy():
            with self._lock:
                self.state.update(state="done", step="done", detail=None, error=None)
                return {**self.state, "agy_ok": True}
        if sys.platform != "win32":
            return {"state": "error", "step": "error", "detail": None, "error": "Chỉ hỗ trợ cài tự động trên Windows.", "agy_ok": False}
        with self._lock:
            if self.state["state"] == "running":
                return {**self.state, "agy_ok": False}
            self.state.update(state="running", step="downloading", detail="Đang tải bộ cài Antigravity CLI…", error=None)
        threading.Thread(target=self._run, daemon=True).start()
        return {"state": "running", "step": "downloading", "detail": "Đang tải bộ cài Antigravity CLI…", "error": None, "agy_ok": False}

    def get_status(self) -> dict[str, Any]:
        """Trả về trạng thái cài đặt hiện tại."""
        with self._lock:
            return {**self.state, "agy_ok": bool(self.agy.find_agy())}
