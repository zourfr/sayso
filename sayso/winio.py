"""Everything that touches Windows: screen, controls, mouse, keyboard.

SendInput structures and the typing pace are adapted from Freefall (MIT, see
THIRD_PARTY.md).
"""
from __future__ import annotations

import ctypes
import json
import os
import queue
import subprocess
import sys
import threading
import time
import webbrowser
import winreg
from ctypes import wintypes
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageGrab, ImageStat

u32 = ctypes.WinDLL("user32", use_last_error=True)
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
u32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
u32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # real pixels everywhere
u32.GetForegroundWindow.restype = wintypes.HWND
u32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
u32.MonitorFromWindow.restype = wintypes.HANDLE
u32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
u32.WindowFromPoint.argtypes = [wintypes.POINT]
u32.WindowFromPoint.restype = wintypes.HWND
u32.GetAncestor.argtypes, u32.GetAncestor.restype = [wintypes.HWND, wintypes.UINT], wintypes.HWND
u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
u32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
u32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
u32.IsWindowVisible.argtypes = u32.IsIconic.argtypes = u32.SetForegroundWindow.argtypes = [wintypes.HWND]
u32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
k32.OpenProcess.restype = wintypes.HANDLE
k32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
k32.CloseHandle.argtypes = [wintypes.HANDLE]
k32.GetCurrentProcess.restype = wintypes.HANDLE
adv = ctypes.WinDLL("advapi32", use_last_error=True)
adv.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
adv.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                    ctypes.POINTER(wintypes.DWORD)]

PASSWORD_MANAGERS = {"1password.exe", "bitwarden.exe", "keepassxc.exe", "keepass.exe", "dashlane.exe",
                     "lastpass.exe", "protonpass.exe", "proton pass.exe", "nordpass.exe"}


# ---- windows -------------------------------------------------------------
def foreground() -> int:
    return u32.GetForegroundWindow() or 0


def window_pid(hwnd: int) -> int:
    pid = wintypes.DWORD()
    u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


OURS = {os.getpid()}  # the interface adds its own process


def is_ours(hwnd: int) -> bool:
    return window_pid(hwnd) in OURS and window_title(hwnd) != "Sayso practice"  # that one is there to be worked in


def window_title(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(300)
    u32.GetWindowTextW(hwnd, buf, 300)
    return buf.value


def window_exe(hwnd: int) -> str:
    handle = k32.OpenProcess(0x1000, False, window_pid(hwnd))
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(1024)
        buf = ctypes.create_unicode_buffer(size.value)
        ok = k32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size))
        return Path(buf.value).name.lower() if ok else ""
    finally:
        k32.CloseHandle(handle)


def _token_elevated(process: int) -> bool:
    """Whether a process runs as administrator. One that may not be looked at counts as such."""
    token = wintypes.HANDLE()
    if not adv.OpenProcessToken(process, 0x8, ctypes.byref(token)):  # TOKEN_QUERY
        return ctypes.get_last_error() == 5  # access denied
    try:
        value, size = wintypes.DWORD(), wintypes.DWORD()
        if not adv.GetTokenInformation(token, 20, ctypes.byref(value), 4, ctypes.byref(size)):  # TokenElevation
            return ctypes.get_last_error() == 5
        return bool(value.value)
    finally:
        k32.CloseHandle(token)


def is_elevated(hwnd: int) -> bool:
    """Whether Windows would silently drop input for this window: it runs as administrator and Sayso does not."""
    if not hwnd or _token_elevated(k32.GetCurrentProcess()):
        return False
    handle = k32.OpenProcess(0x1000, False, window_pid(hwnd))
    if not handle:
        return ctypes.get_last_error() == 5
    try:
        return _token_elevated(handle)
    finally:
        k32.CloseHandle(handle)


def window_at(x: int, y: int) -> int:
    return u32.WindowFromPoint(wintypes.POINT(x, y)) or 0


def root_at(x: int, y: int) -> int:
    """The whole window at a place, not the part of it."""
    return u32.GetAncestor(window_at(x, y), 2) or 0


def activate(hwnd: int) -> None:
    u32.SetForegroundWindow(hwnd)


def hide_from_capture(hwnd: int) -> None:
    u32.SetWindowDisplayAffinity(hwnd, 0x11)  # WDA_EXCLUDEFROMCAPTURE


hide = lambda exe, title: False  # more windows to black out: the agent sets the user's never-touch list here


def black_out(img: Image.Image, screen: tuple[int, int, int, int], hwnd: int) -> None:
    r = wintypes.RECT()
    u32.GetWindowRect(hwnd, ctypes.byref(r))
    ImageDraw.Draw(img).rectangle((r.left - screen[0], r.top - screen[1], r.right - screen[0], r.bottom - screen[1]), fill="black")


def _password_manager_rects() -> list[tuple[int, int, int, int]]:
    rects = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        if u32.IsWindowVisible(hwnd) and not u32.IsIconic(hwnd) and (
                (exe := window_exe(hwnd)) in PASSWORD_MANAGERS or hide(exe, window_title(hwnd))):
            r = wintypes.RECT()
            u32.GetWindowRect(hwnd, ctypes.byref(r))
            rects.append((r.left, r.top, r.right, r.bottom))
        return True

    u32.EnumWindows(visit, 0)
    return rects


# ---- screen --------------------------------------------------------------
class _MonitorInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD)]


def screen_of(hwnd: int) -> tuple[int, int, int, int]:
    """The display a window is on: left, top, right, bottom. Left of the main display is negative."""
    info = _MonitorInfo(size=ctypes.sizeof(_MonitorInfo))
    u32.GetMonitorInfoW(u32.MonitorFromWindow(hwnd or None, 1 if not hwnd else 2), ctypes.byref(info))
    r = info.monitor
    return r.left, r.top, r.right, r.bottom


def screenshot(screen: tuple[int, int, int, int]) -> Image.Image:
    """One display, with password managers and what the user wants left alone blacked out."""
    before = _password_manager_rects()
    img = ImageGrab.grab(screen, all_screens=True).convert("RGB")
    draw = ImageDraw.Draw(img)
    ox, oy = screen[:2]
    for left, top, right, bottom in before + _password_manager_rects():
        if right > left and bottom > top:
            draw.rectangle((left - ox, top - oy, right - ox, bottom - oy), fill="black")
    return img


def thumbnail(img: Image.Image) -> Image.Image:
    return img.convert("L").resize((96, 60))


def difference(a: Image.Image, b: Image.Image) -> float:
    """How much two thumbnails differ, 0 to 255."""
    return ImageStat.Stat(ImageChops.difference(a, b)).mean[0]


def wait_until_still(stop: threading.Event, limit: float = 2.5) -> None:
    """Return once two looks at the screens match, or after `limit` seconds."""
    end = time.monotonic() + limit
    stop.wait(0.2)
    last = thumbnail(ImageGrab.grab(all_screens=True))
    while time.monotonic() < end and not stop.wait(0.2):
        now = thumbnail(ImageGrab.grab(all_screens=True))
        if difference(last, now) < 0.5:
            return
        last = now


# ---- controls (UI Automation) -------------------------------------------
UI = Path(__file__).with_name("ui")


def helper(role: str) -> list[str]:
    """The command for one of Sayso's own Windows parts, "ui" or "read"."""
    if Path(sys.executable).name.lower() == "sayso.exe":
        return [sys.executable, "--" + role, str(UI)]
    return ["powershell.exe", "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-File", str(UI / "run.ps1"),
            "-Role", role, "-Folder", str(UI)]


IDLE = 300.0  # seconds without a question after which the helper that reads other apps ends


class Controls:
    """Reads buttons and fields through one long-lived helper (ui/reader.cs)."""

    def __init__(self) -> None:
        self._proc: subprocess.Popen | None = None
        self._lines: queue.Queue = queue.Queue()
        self._lock = threading.Lock()
        self._apps: list | None = None
        self._idle: threading.Timer | None = None

    def _ask(self, line: str, timeout: float) -> list:
        with self._lock:
            if self._idle:
                self._idle.cancel()
            self._idle = threading.Timer(IDLE, self._sleep)
            self._idle.daemon = True
            self._idle.start()
            if self._proc is None or self._proc.poll() is not None:
                self._proc = subprocess.Popen(
                    helper("read"),
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    encoding="utf-8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW)
                self._lines = queue.Queue()
                threading.Thread(target=self._read, args=(self._proc, self._lines), daemon=True).start()
                timeout += 8  # first start loads .NET
            try:
                self._proc.stdin.write(line + "\n")
                self._proc.stdin.flush()
                return json.loads(self._lines.get(timeout=timeout))
            except (queue.Empty, OSError, ValueError):
                self._proc.kill()  # a late answer must never be read as the next one
                self._proc = None
                return []

    @staticmethod
    def _read(proc, lines) -> None:
        for line in proc.stdout:
            lines.put(line)

    def of(self, hwnd: int) -> list[dict]:
        keys = ("name", "role", "x", "y", "w", "h", "password", "focused", "value", "state")
        return [dict(zip(keys, row)) for row in self._ask(str(int(hwnd)), 4)]

    def at(self, x: int, y: int) -> dict | None:
        """The one control at a place, without a look at the whole window."""
        keys = ("name", "role", "x", "y", "w", "h", "password", "focused", "value", "state")
        return next((dict(zip(keys, row)) for row in self._ask(f"at {int(x)} {int(y)}", 2)), None)

    def held(self) -> str:
        """What the text field found by the last at() holds now; "" when empty, gone or not a field."""
        return "".join(self._ask("held", 2))

    def act(self, hwnd: int, x: int, y: int, what: str, text: str = "") -> bool:
        """Uses a control without the mouse, as the last look at that window found it. False when it has no way for that."""
        return self._ask(f"do {int(hwnd)} {int(x)} {int(y)} {what}" + f" {text}" * bool(text), 4) == ["ok"]

    def page_text(self, hwnd: int, most: int) -> str:
        """The text of the window's document, also what is scrolled away; "" when it can't be read."""
        return "".join(self._ask(f"page {int(hwnd)} {int(most)}", 4))

    def selected_text(self, hwnd: int, most: int) -> str:
        """What is selected in the window, "" when nothing is or the app doesn't say."""
        return "".join(self._ask(f"sel {int(hwnd)} {int(most)}", 4))

    def known_apps(self) -> list:
        """The Start menu as far as it has been read, without waiting for it."""
        return self._apps or []

    def apps(self) -> list:
        if not self._apps:
            self._apps = self._ask("apps", 10)
        return self._apps

    def _sleep(self) -> None:
        """Nobody asked for minutes, so the helper ends and gives its memory back. The next question starts it again."""
        with self._lock:
            if threading.current_thread() is self._idle:
                self.close()

    def close(self) -> None:
        if self._proc:
            self._proc.kill()
            self._proc = None


def find_app(name: str, apps: list) -> tuple[str, str] | None:
    """Exact Start menu name first, then the shortest name containing it."""
    want = name.casefold().strip()
    exact = [a for a in apps if a[0].casefold() == want]
    near = sorted((a for a in apps if want and want in a[0].casefold()), key=lambda a: len(a[0]))
    hit = (exact or near or [None])[0]
    return (hit[0], hit[1]) if hit else None


def launch_app(app_id: str) -> None:
    subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + app_id])


_BROWSERS = {"brave": "brave.exe", "google chrome": "chrome.exe", "chrome": "chrome.exe", "microsoft edge": "msedge.exe", "edge": "msedge.exe", "firefox": "firefox.exe",
             "opera": "opera.exe", "vivaldi": "vivaldi.exe"}


def open_page(address: str, browser: str = "") -> None:
    """A web page, in this browser when it is installed, else in the default one."""
    exe = _BROWSERS.get(browser.casefold())
    if exe and address.lower().startswith(("http://", "https://")):  # never an option for the program
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                path = winreg.QueryValue(root, rf"Software\Microsoft\Windows\CurrentVersion\App Paths\{exe}").strip('"')
                subprocess.Popen([path, address])
                return
            except OSError:
                continue
    webbrowser.open(address)


# ---- mouse and keyboard --------------------------------------------------
class _Mouse(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("data", wintypes.DWORD),
                ("flags", wintypes.DWORD), ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


class _Key(ctypes.Structure):
    _fields_ = [("vk", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


class _Union(ctypes.Union):
    _fields_ = [("mi", _Mouse), ("ki", _Key)]


class _Input(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _Union)]


KEYS = {c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"}
KEYS |= {f"f{n}": 0x6F + n for n in range(1, 13)}
KEYS |= {"enter": 0x0D, "return": 0x0D, "tab": 0x09, "space": 0x20, "backspace": 0x08, "esc": 0x1B, "escape": 0x1B,
         "delete": 0x2E, "del": 0x2E, "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22, "left": 0x25,
         "up": 0x26, "right": 0x27, "down": 0x28, "ctrl": 0xA2, "control": 0xA2, "shift": 0xA0, "alt": 0xA4,
         "win": 0x5B, "rightctrl": 0xA3, "=": 0xBB, "plus": 0xBB, "-": 0xBD, ",": 0xBC, ".": 0xBE, "/": 0xBF,
         "volumeup": 0xAF, "volumedown": 0xAE, "mute": 0xAD, "playpause": 0xB3}
_EXTENDED = {0x2E, 0x24, 0x23, 0x21, 0x22, 0x25, 0x26, 0x27, 0x28, 0x5B}
_BUTTONS = {"left": (0x2, 0x4), "right": (0x8, 0x10)}


class Blocked(OSError):
    """Windows did not take the input. The text is meant for the user."""


def _send(*inputs: _Input) -> None:
    arr = (_Input * len(inputs))(*inputs)
    if u32.SendInput(len(arr), arr, ctypes.sizeof(_Input)) != len(arr):
        raise Blocked("Windows blocked that click or key press. Unlock your PC or close the permission prompt, "
                      "then try again.")


def _mouse(flags: int, data: int = 0) -> _Input:
    return _Input(type=0, mi=_Mouse(0, 0, data & 0xFFFFFFFF, flags, 0, 0))


def _key(vk: int = 0, scan: int = 0, flags: int = 0) -> _Input:
    return _Input(type=1, ki=_Key(vk, scan, flags, 0, 0))


class Hands:
    """Real input. Remembers what it did so user input can be told apart."""

    def __init__(self, stop: threading.Event) -> None:
        self.stop = stop
        self.pressing_esc = False
        self.rebase()

    @staticmethod
    def cursor() -> tuple[int, int]:
        p = wintypes.POINT()
        u32.GetCursorPos(ctypes.byref(p))
        return p.x, p.y

    def rebase(self) -> None:
        self.left_at = self.cursor()

    def user_moved(self) -> bool:
        x, y = self.cursor()
        return abs(x - self.left_at[0]) + abs(y - self.left_at[1]) > 60

    def move(self, x: int, y: int) -> None:
        u32.SetCursorPos(int(x), int(y))
        self.rebase()
        time.sleep(0.03)

    def click(self, x: int, y: int, button: str = "left", times: int = 1) -> None:
        self.move(x, y)
        down, up = _BUTTONS[button]
        for _ in range(times):
            _send(_mouse(down), _mouse(up))
            time.sleep(0.04)

    def drag(self, x1: int, y1: int, x2: int, y2: int) -> None:
        self.move(x1, y1)
        _send(_mouse(0x2))
        try:
            for i in range(1, 16):
                self.move(x1 + (x2 - x1) * i // 15, y1 + (y2 - y1) * i // 15)
        finally:
            _send(_mouse(0x4))

    def scroll(self, x: int, y: int, notches: int) -> None:
        self.move(x, y)
        _send(_mouse(0x800, -120 * notches))

    def press(self, names: list[str]) -> None:
        vks = [KEYS[n] for n in names]
        self.pressing_esc = 0x1B in vks
        ext = [0x1 if vk in _EXTENDED else 0 for vk in vks]
        try:
            _send(*[_key(vk, flags=e) for vk, e in zip(vks, ext)])
            time.sleep(0.03)
        finally:
            _send(*[_key(vk, flags=e | 0x2) for vk, e in reversed(list(zip(vks, ext)))])
            if self.pressing_esc:
                time.sleep(0.08)  # let the stop watcher see the key come up
                self.pressing_esc = False

    def type(self, text: str) -> None:
        for ch in text:
            if self.stop.is_set() or self.user_moved():  # they took over: no keys into whatever they click
                return
            if ch in "\n\t":
                self.press(["enter" if ch == "\n" else "tab"])
            else:
                raw = ch.encode("utf-16-le")
                units = [int.from_bytes(raw[i:i + 2], "little") for i in range(0, len(raw), 2)]
                _send(*[_key(scan=u, flags=f) for u in units for f in (0x4, 0x6)])
            time.sleep(0.015)  # faster bursts drop letters in Windows 11 Notepad


def key_down(name: str) -> bool:
    return bool(u32.GetAsyncKeyState(KEYS[name]) & 0x8000)


def any_key_down() -> bool:
    return any(u32.GetAsyncKeyState(vk) & 0x8000 for vk in range(0x08, 0xE0))


def pressed() -> bool:
    """Whether a key or a mouse button is down, or was pressed since the last call."""
    return any([u32.GetAsyncKeyState(vk) & 0x8001 for vk in range(1, 0xFF)])  # a list: each one is asked, so the next call starts anew


def mouse_down() -> bool:
    return bool(u32.GetAsyncKeyState(1) & 0x8000)
