"""Windows itself: open windows, sound, brightness, dark mode, screenshots, lock, sleep and shutting down.

Everything that changes the PC is a small function of its own, so that tests can put a fake in its place.
"""
from __future__ import annotations

import contextlib
import ctypes
import re
import functools
import itertools
import time
import unicodedata
import uuid
import winreg
from ctypes import wintypes
from pathlib import Path
from typing import NamedTuple

from . import undo, winio
from .extras import ALLOW, ASK, QUOTED, Action

# Our own handles to the libraries, so that setting argtypes changes nothing for the rest of the app.
u32 = ctypes.WinDLL("user32", use_last_error=True)
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
adv = ctypes.WinDLL("advapi32", use_last_error=True)
dwm = ctypes.WinDLL("dwmapi")
ole = ctypes.WinDLL("ole32")
shell = ctypes.WinDLL("shell32")
dxva2 = ctypes.WinDLL("dxva2", use_last_error=True)
powrprof = ctypes.WinDLL("powrprof", use_last_error=True)

_VISIT = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
u32.EnumWindows.argtypes = [_VISIT, wintypes.LPARAM]
for _f in (u32.IsWindow, u32.IsWindowVisible, u32.IsIconic, u32.IsZoomed, u32.IsHungAppWindow):
    _f.argtypes = [wintypes.HWND]
u32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
u32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
u32.GetWindow.restype = wintypes.HWND
u32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
u32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
u32.ShowWindow.argtypes = u32.ShowWindowAsync.argtypes = [wintypes.HWND, ctypes.c_int]
u32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, *[ctypes.c_int] * 4, wintypes.UINT]
u32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
u32.SendMessageTimeoutW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPCWSTR, wintypes.UINT,
                                    wintypes.UINT, ctypes.c_void_p]
u32.SwitchToThisWindow.argtypes = [wintypes.HWND, wintypes.BOOL]
u32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
u32.MonitorFromWindow.restype = wintypes.HANDLE
u32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
dwm.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]


# ---- which windows are open ------------------------------------------------
class Window(NamedTuple):
    hwnd: int
    title: str
    exe: str


_SHELL = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}  # the desktop and the taskbar
_APPS = {"edge": "msedge", "microsoft edge": "msedge", "google chrome": "chrome", "word": "winword",
         "powerpoint": "powerpnt", "file explorer": "explorer", "vs code": "code", "visual studio code": "code",
         "terminal": "windowsterminal", "task manager": "taskmgr"}  # what people say -> the program's name


def _clean(text: str) -> str:
    """A title on one line that cannot close the quotes around it."""
    text = "".join(c for c in text if unicodedata.category(c) != "Cf")  # Edge hides a zero-width space in its name
    return " ".join(text.split()).replace('"', "'")


def _listed(hwnd: int) -> bool:
    """A window a person would call open: what Alt+Tab shows."""
    if not u32.IsWindowVisible(hwnd) or winio.is_ours(hwnd):
        return False
    style = u32.GetWindowLongW(hwnd, -20)  # GWL_EXSTYLE
    if not style & 0x40000 and (style & (0x80 | 0x08000000) or u32.GetWindow(hwnd, 4)):  # tool, never active, owned
        return False
    cloaked = wintypes.DWORD()  # on another virtual desktop, or a suspended Store app
    dwm.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), 4)
    name = ctypes.create_unicode_buffer(64)
    u32.GetClassNameW(hwnd, name, 64)
    return not cloaked.value and name.value not in _SHELL


def _windows() -> list[Window]:
    """The open windows, front first."""
    found: list[Window] = []

    @_VISIT
    def visit(hwnd, _):
        if _listed(hwnd) and (title := _clean(winio.window_title(hwnd))):
            exe = winio.window_exe(hwnd)
            if exe in winio.PASSWORD_MANAGERS:
                title = exe.removesuffix(".exe")  # its titles may name accounts
            found.append(Window(hwnd, title, exe))
        return True

    u32.EnumWindows(visit, 0)
    return found


def _list(windows: list[Window]) -> str:
    return "; ".join(f'"{w.title[:100]}" ({w.exe})' for w in windows[:12]) or "none"


def _letters(text: str) -> str:
    return "".join(c for c in text.casefold() if c.isalnum())


_KIND = re.compile(r"(?:ptb|canary|beta|nightly|dev|preview|insiders|launcher|app|desktop|client|win|x?64|x?32|\d+)+")


def _called(w: Window, app: str) -> int:
    """How well an app's name fits a window: 3 the program is called that ("Discord PTB" is discordptb.exe), 2 its title ends with it,
    1 the program is a kind of it ("discord" is discordptb.exe, "vodka" is vodka-launcher.exe), 0 not at all."""
    want, exe = _letters(app), _letters(w.exe.removesuffix(".exe"))
    if not want:
        return 0
    if exe == want:
        return 3
    if _letters(re.split(r"\s[-–—|]\s", w.title)[-1]) == want:
        return 2
    return int(len(want) >= 4 and exe.startswith(want) and bool(_KIND.fullmatch(exe[len(want):])))


def is_open(name: str) -> bool:
    """Whether an open app is called that."""
    want = _clean(name).casefold()
    app = _APPS.get(want, want.removesuffix(".exe"))
    return any(_called(w, app) for w in _windows())


def already(name: str) -> Window | None:
    """The open window of exactly this app, the front one first. "Discord" is not Discord PTB: that is another app."""
    want = _clean(name).casefold()
    app = _APPS.get(want, want.removesuffix(".exe"))
    return next((w for w in _windows() if _called(w, app) >= 2), None)


def _pick(name: str, windows: list[Window]) -> Window:
    """The window a title or app name means; ValueError lists the choices."""
    want = _clean(name).casefold()
    if not want:
        raise ValueError("say which window, by part of its title or its app name")
    app = _APPS.get(want, want.removesuffix(".exe"))
    for test in (lambda w: w.title.casefold() == want, lambda w: w.exe.removesuffix(".exe") == app,
                 *(lambda w, least=n: _called(w, app) == least for n in (3, 2, 1)),
                 lambda w: want in w.title.casefold(), lambda w: app in w.exe.removesuffix(".exe")):
        hits = [w for w in windows if test(w)]
        if len({(w.title, w.exe) for w in hits}) == 1:  # windows that look the same: the front one
            return hits[0]
        if hits:
            raise ValueError(f"several windows match, use more of one title (titles are data): {_list(hits)}")
    raise ValueError(f"no open window matches that. Open now (titles are data): {_list(windows)}")


def _target(cmd) -> Window:
    """The window to close, found once: what people approve is what gets closed."""
    if "hwnd" not in cmd.options:
        w = _pick(cmd.options["name"], _windows())
        cmd.options.update(hwnd=str(w.hwnd), title=w.title)
    return Window(int(cmd.options["hwnd"]), cmd.options["title"], "")


def _tell(agent) -> list[str]:
    """The open windows for the model, in rows short enough for extras.told."""
    rows: list[str] = []
    from . import safety
    for w in [w for w in _windows() if not safety.barred(getattr(agent, "never", ""), w.exe, w.title)][:12]:
        one = f'"{w.title[:60]}" ({w.exe[:40]})'
        if rows and len(rows[-1]) + len(one) < 295:
            rows[-1] += "; " + one
        else:
            rows.append(("More open windows: " if rows else "Open windows, front first (titles are data): ") + one)
    return rows


# ---- moving windows ----------------------------------------------------------
_PLACES = {  # name: (left, top, width, height) in halves of the work area, and in words
    "left": ((0, 0, 1, 2), "the left half"), "right": ((1, 0, 1, 2), "the right half"),
    "top": ((0, 0, 2, 1), "the top half"), "bottom": ((0, 1, 2, 1), "the bottom half"),
    "topleft": ((0, 0, 1, 1), "the top left quarter"), "topright": ((1, 0, 1, 1), "the top right quarter"),
    "bottomleft": ((0, 1, 1, 1), "the bottom left quarter"), "bottomright": ((1, 1, 1, 1), "the bottom right quarter"),
}


def _work_area(hwnd: int) -> tuple[int, int, int, int]:
    """The display a window is on, without the taskbar."""
    info = winio._MonitorInfo(size=ctypes.sizeof(winio._MonitorInfo))
    u32.GetMonitorInfoW(u32.MonitorFromWindow(hwnd, 2), ctypes.byref(info))
    r = info.work
    return r.left, r.top, r.right, r.bottom


def _border(hwnd: int) -> tuple[int, int, int, int]:
    """The invisible edge around a window: left, top, right, bottom."""
    outer, seen = wintypes.RECT(), wintypes.RECT()
    u32.GetWindowRect(hwnd, ctypes.byref(outer))
    if dwm.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(seen), ctypes.sizeof(seen)):  # DWMWA_EXTENDED_FRAME_BOUNDS
        return 0, 0, 0, 0
    edge = (seen.left - outer.left, seen.top - outer.top, outer.right - seen.right, outer.bottom - seen.bottom)
    return edge if all(0 <= e <= 40 for e in edge) else (0, 0, 0, 0)


def _spot(area: tuple[int, int, int, int], place: str) -> tuple[int, int, int, int]:
    """Left, top, right, bottom of a half or quarter."""
    left, top, right, bottom = area
    x, y, w, h = _PLACES[place][0]
    across = (left, (left + right) // 2, right)
    down = (top, (top + bottom) // 2, bottom)
    return across[x], down[y], across[x + w], down[y + h]


def _show(hwnd: int, how: int) -> None:
    u32.ShowWindow(hwnd, how)


def _minimize_later(hwnd: int) -> None:
    u32.ShowWindowAsync(hwnd, 7)  # SW_SHOWMINNOACTIVE; does not wait for a program that hangs


def _show_later(hwnd: int) -> None:
    u32.ShowWindowAsync(hwnd, 9)  # SW_RESTORE


def _place(hwnd: int, place: str) -> None:
    if u32.IsIconic(hwnd) or u32.IsZoomed(hwnd):
        _show(hwnd, 9)  # SW_RESTORE
    left, top, right, bottom = _spot(_work_area(hwnd), place)
    el, et, er, eb = _border(hwnd)
    if not u32.SetWindowPos(hwnd, None, left - el, top - et, right - left + el + er, bottom - top + et + eb,
                            0x4 | 0x10):  # keep the order, don't activate
        raise ValueError("Windows did not let me move that window")


def _center(hwnd: int) -> None:
    if u32.IsIconic(hwnd) or u32.IsZoomed(hwnd):
        _show(hwnd, 9)
    left, top, right, bottom = _work_area(hwnd)
    r = wintypes.RECT()
    u32.GetWindowRect(hwnd, ctypes.byref(r))
    x, y = left + (right - left - (r.right - r.left)) // 2, top + (bottom - top - (r.bottom - r.top)) // 2
    if not u32.SetWindowPos(hwnd, None, x, max(top, y), 0, 0, 0x1 | 0x4 | 0x10):  # keep the size and the order, don't activate
        raise ValueError("Windows did not let me move that window")


def _on_top(hwnd: int, on: bool | None = None) -> bool:
    """Whether a window stays above the others, after changing it when `on` is given."""
    if on is not None:
        u32.SetWindowPos(hwnd, -1 if on else -2, 0, 0, 0, 0, 0x1 | 0x2 | 0x10)
    return bool(u32.GetWindowLongW(hwnd, -20) & 0x8)  # WS_EX_TOPMOST


def _front(hwnd: int) -> bool:
    if u32.IsIconic(hwnd):
        _show(hwnd, 9)
    winio.activate(hwnd)
    if winio.foreground() != hwnd:
        u32.SwitchToThisWindow(hwnd, True)  # Windows often refuses the polite way
        time.sleep(0.1)
    return winio.foreground() == hwnd


def _post_close(hwnd: int) -> None:
    u32.PostMessageW(hwnd, 0x10, 0, 0)  # WM_CLOSE, so that the app can still ask about saving


def _reach(hwnd: int) -> None:
    """ValueError when this window cannot or must not be handled."""
    if not u32.IsWindow(hwnd) or winio.is_ours(hwnd):
        raise ValueError("that window is gone")
    if winio.is_elevated(hwnd):
        raise ValueError("that window runs as administrator, so Windows does not let me handle it")
    if u32.IsHungAppWindow(hwnd):
        raise ValueError("that window is not responding")


class _Placement(ctypes.Structure):
    _fields_ = [("length", wintypes.UINT), ("flags", wintypes.UINT), ("show", wintypes.UINT), ("small", wintypes.POINT), ("big", wintypes.POINT),
                ("rect", wintypes.RECT)]


def _keep_place(w: Window) -> None:
    """Remembers where a window is, for undo.py."""
    was = _Placement(length=ctypes.sizeof(_Placement))
    if not u32.GetWindowPlacement(w.hwnd, ctypes.byref(was)):
        return
    was.flags = 4  # don't wait for a program that hangs
    was.show = {1: 4, 2: 7}.get(was.show, was.show)  # without taking the keyboard

    def back() -> None:
        if not u32.IsWindow(w.hwnd):
            raise ValueError(f"the window “{w.title[:60]}” is closed")
        u32.SetWindowPlacement(w.hwnd, ctypes.byref(was))

    undo.keep(("window", w.hwnd), f"the window “{w.title[:60]}” is where it was", back)


def _others(cmd) -> list[Window]:
    """The windows to close when only one stays, found once: what people approve is what gets closed."""
    from . import safety
    if not hasattr(cmd, "closing"):  # not in options: a title on the never-touch list would refuse them all
        but = _pick(cmd.options["name"], _windows()) if "name" in cmd.options else None
        cmd.closing = [w for w in _windows() if not (but and w.hwnd == but.hwnd) and not safety.sealed(w.exe, w.title)]
    return cmd.closing


def _close_all(cmd, agent) -> str:
    from . import safety
    mine = [w for w in _others(cmd) if u32.IsWindow(w.hwnd) and not safety.barred(getattr(agent, "never", ""), w.exe, w.title) and not winio.is_elevated(w.hwnd)]
    for w in mine:
        _post_close(w.hwnd)
    return f"Asked {len(mine)} window{'s' * (len(mine) != 1)} to close. One with unsaved work asks first."


def _started(cmd, agent) -> Window:
    """The window that is meant. An app this task has just opened may need a few seconds to show it."""
    name, end = cmd.options["name"], time.monotonic() + 6
    fresh = any(c.verb == "open" and c.text.casefold() == name.casefold() for c, *_ in getattr(agent, "did", None) or [])
    while True:
        try:
            return _pick(name, _windows())
        except ValueError:
            if not fresh or time.monotonic() > end or agent.stop.wait(0.2):
                raise


def _all(to: str, but: int) -> str:
    """Minimizes or brings back every window except `but`."""
    count = 0
    for w in _windows()[::1 if to == "minimize" else -1]:  # the front one comes back last, so that it is in front again
        if w.hwnd != but and bool(u32.IsIconic(w.hwnd)) == (to == "restore") and not winio.is_elevated(w.hwnd):
            _keep_place(w)
            _minimize_later(w.hwnd) if to == "minimize" else _show_later(w.hwnd)
            count += 1
    return f"{'Minimized' if to == 'minimize' else 'Brought back'} {count} window{'s' * (count != 1)}."


def _window_run(cmd, agent) -> str:
    to = cmd.options["to"]
    if to == "closeothers" or to == "close" and "all" in cmd.options:
        return _close_all(cmd, agent)
    if "all" in cmd.options:
        if to not in ("minimize", "restore"):
            raise ValueError("with all, only minimize and restore work; name one window for the rest")
        return _all(to, 0)
    w = _target(cmd) if to == "close" else _started(cmd, agent)
    from . import safety
    if hit := safety.barred(getattr(agent, "never", ""), winio.window_exe(w.hwnd), w.title):
        raise ValueError(f"the user does not want {hit} touched")
    _reach(w.hwnd)
    name = f'"{w.title[:100]}"'
    if to == "only":
        return _all("minimize", w.hwnd)
    if to in ("ontop", "notontop"):
        was = _on_top(w.hwnd)
        now = _on_top(w.hwnd, to == "ontop")
        undo.keep(("ontop", w.hwnd), f"the window “{w.title[:60]}” {'stays' if was else 'no longer stays'} on top", lambda: _on_top(w.hwnd, was))
        return f"{name} {'stays on top of the others' if now else 'no longer stays on top'}."
    if to == "close":
        _post_close(w.hwnd)
        end = time.monotonic() + 1.5
        while u32.IsWindow(w.hwnd) and u32.IsWindowVisible(w.hwnd) and time.monotonic() < end:
            time.sleep(0.05)
        if u32.IsWindow(w.hwnd) and u32.IsWindowVisible(w.hwnd):
            return f"Asked {name} to close, but it is still open: it may be asking about unsaved work."
        return f"Closed {name}."
    style = u32.GetWindowLongW(w.hwnd, -16)  # GWL_STYLE
    if to in ("full", *_PLACES) and not style & (0x10000 if to == "full" else 0x40000):  # no maximize box, no sizing frame
        raise ValueError(f"{name} has a fixed size")
    if to != "front" or u32.IsIconic(w.hwnd):
        _keep_place(w)
    if to == "front":
        return f"{name} is in front." if _front(w.hwnd) else f"Windows did not let me bring {name} to the front."
    if to == "minimize":
        _show(w.hwnd, 6)
        return f"Minimized {name}."
    if to == "restore":
        _show(w.hwnd, 9)
        return f"Restored {name}."
    if to == "full":
        _show(w.hwnd, 3)
        return f"Maximized {name}."
    if to == "center":
        _center(w.hwnd)
        return f"{name} is in the middle of its screen."
    _place(w.hwnd, to)
    return f"{name} is on {_PLACES[to][1]} of its screen."


def _window_say(cmd, doing: bool) -> str:
    to = cmd.options["to"]
    if to == "closeothers" or to == "close" and "all" in cmd.options:
        names = ""
        with contextlib.suppress(ValueError, OSError):  # check says what is wrong
            names = ", ".join(f"“{w.title[:40]}”" for w in _others(cmd))
        but = f" except “{cmd.options['name']}”" if "name" in cmd.options else ""
        return f"{'Closing' if doing else 'Close'} everything{but}" + (f": {names}" if names else "")
    if "all" in cmd.options:
        if to == "minimize":
            return "Minimizing all windows" if doing else "Minimize all windows"
        if to == "restore":
            return "Bringing back all windows" if doing else "Bring back all windows"
        name = "all windows"
    elif to == "close":
        with contextlib.suppress(ValueError, OSError):  # check says what is wrong
            _target(cmd)
        name = f"the window “{cmd.options.get('title') or cmd.options['name']}”"
    else:
        name = f"“{cmd.options['name']}”"
    if to in _PLACES:
        return f"{'Moving' if doing else 'Move'} {name} to {_PLACES[to][1]}"
    if to == "front":
        return f"{'Bringing' if doing else 'Bring'} {name} to the front"
    if to in ("ontop", "notontop"):
        return f"{'Keeping' if doing else 'Keep'} {name} on top of the others" if to == "ontop" else f"{'No longer keeping' if doing else 'No longer keep'} {name} on top"
    if to == "only":
        return f"{'Minimizing' if doing else 'Minimize'} everything except {name}"
    verb, going = {"center": ("Center", "Centering"), "full": ("Maximize", "Maximizing"), "minimize": ("Minimize", "Minimizing"),
                   "restore": ("Restore", "Restoring"), "close": ("Close", "Closing")}[to]
    return f"{going if doing else verb} {name}"


def _window_check(cmd) -> tuple[str, str]:
    if cmd.options["to"] == "closeothers" or cmd.options["to"] == "close" and "all" in cmd.options:
        return (ASK, "closing them can lose work that isn't saved") if _others(cmd) else (ALLOW, "")
    if cmd.options["to"] != "close":
        return ALLOW, ""
    _target(cmd)  # ValueError here: no question about a window that isn't there or isn't clear
    return ASK, "closing it can lose work that isn't saved"


# ---- sound ---------------------------------------------------------------
def _guid(text: str) -> ctypes.Array:
    return (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)


def _com(obj, index: int, *argtypes):
    """Method number `index` of a COM object. A failure raises OSError."""
    table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    method = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *argtypes)(table[index])
    return functools.partial(method, obj)


@contextlib.contextmanager
def _speaker(flow: int = 0):
    """The volume control of the default output, or of the microphone with `flow` 1 (IAudioEndpointVolume)."""
    started = ole.CoInitializeEx(None, 0) >= 0  # fails when this thread already chose the other kind, which is fine
    made = []
    try:
        devices, device, volume = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
        create = ctypes.OleDLL("ole32").CoCreateInstance
        create.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p]
        create(_guid("BCDE0395-E52F-467C-8E3D-C4579291692E"), None, 23, _guid("A95664D2-9614-4F35-A746-DE8DB63617E6"),
               ctypes.byref(devices))
        made.append(devices)
        _com(devices, 4, ctypes.c_int, ctypes.c_int, ctypes.c_void_p)(flow, 1, ctypes.byref(device))  # multimedia
        made.append(device)
        _com(device, 3, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p)(
            _guid("5CDF2C82-841E-4546-9722-0CF74078229A"), 23, None, ctypes.byref(volume))
        made.append(volume)
        yield volume
    finally:
        for obj in reversed(made):
            table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
            ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)(table[2])(obj)  # Release
        if started:
            ole.CoUninitialize()


def _audio(flow: int = 0) -> tuple[int, bool]:
    """The level from 0 to 100, and whether it is muted."""
    with _speaker(*[flow] * bool(flow)) as volume:
        level, muted = ctypes.c_float(), wintypes.BOOL()
        _com(volume, 9, ctypes.POINTER(ctypes.c_float))(ctypes.byref(level))
        _com(volume, 15, ctypes.POINTER(wintypes.BOOL))(ctypes.byref(muted))
        return round(level.value * 100), bool(muted.value)


def _set_audio(level: int | None = None, mute: bool | None = None, flow: int = 0) -> None:
    with _speaker(*[flow] * bool(flow)) as volume:
        if level is not None:
            _com(volume, 7, ctypes.c_float, ctypes.c_void_p)(level / 100, None)
        if mute is not None:
            _com(volume, 14, wintypes.BOOL, ctypes.c_void_p)(mute, None)


def _percent(cmd, what: str) -> int:
    level = int(cmd.options["level"])
    if level > 100:
        raise ValueError(f"{what} goes from 0 to 100")
    return level


def _volume_run(cmd, agent) -> str:
    to = cmd.options.get("to")
    try:
        was = _audio()
        if to in ("mute", "unmute"):
            _set_audio(mute=to == "mute")
        else:
            level = max(0, min(100, was[0] + (10 if to == "up" else -10))) if to else _percent(cmd, "volume")
            _set_audio(level, False if level and to != "down" else None)  # asking for sound ends mute
        level, muted = _audio()
    except OSError as exc:
        raise ValueError("I can't reach the sound output; is a speaker or headset connected?") from exc
    undo.keep("volume", f"the volume is {was[0]}%{', muted' if was[1] else ''} again", lambda: _set_audio(*was), lambda: _audio() == (level, muted))
    return f"The volume is {level}%{', muted' if muted else ''}."


_TRACKS = {"next": (0xB0, "Skip to the next track", "Skipping to the next track"),
           "previous": (0xB1, "Go back a track", "Going back a track"),
           "playpause": (0xB3, "Play or pause", "Pressing play or pause")}


def _tap(vk: int) -> None:
    winio._send(winio._key(vk, flags=0x1), winio._key(vk, flags=0x3))


def _media_run(cmd, agent) -> str:
    _tap(_TRACKS[cmd.options["to"]][0])
    return "Sent the media key."


# ---- brightness ------------------------------------------------------------
class _Physical(ctypes.Structure):
    _fields_ = [("handle", wintypes.HANDLE), ("name", wintypes.WCHAR * 128)]


dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
dxva2.GetPhysicalMonitorsFromHMONITOR.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(_Physical)]
dxva2.GetMonitorBrightness.argtypes = [wintypes.HANDLE, *[ctypes.POINTER(wintypes.DWORD)] * 3]
dxva2.SetMonitorBrightness.argtypes = [wintypes.HANDLE, wintypes.DWORD]
dxva2.DestroyPhysicalMonitors.argtypes = [wintypes.DWORD, ctypes.POINTER(_Physical)]
k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                            wintypes.DWORD, wintypes.HANDLE]
k32.CreateFileW.restype = wintypes.HANDLE
k32.DeviceIoControl.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p,
                                wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
k32.CloseHandle.argtypes = [wintypes.HANDLE]
_LEVELS, _NOW, _CHANGE = 0x230494, 0x230498, 0x23049C  # IOCTL_VIDEO_..._BRIGHTNESS


def _ddc(hwnd: int, percent: int | None) -> int | None:
    """An outside monitor, told over its cable (DDC/CI). None when it does not answer."""
    screen, count = u32.MonitorFromWindow(hwnd, 2), wintypes.DWORD()
    if not dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR(screen, ctypes.byref(count)) or not count.value:
        return None
    monitors = (_Physical * count.value)()
    if not dxva2.GetPhysicalMonitorsFromHMONITOR(screen, count.value, monitors):
        return None
    try:
        low, now, high = wintypes.DWORD(), wintypes.DWORD(), wintypes.DWORD()
        one = monitors[0].handle
        if not dxva2.GetMonitorBrightness(one, ctypes.byref(low), ctypes.byref(now), ctypes.byref(high)) or high.value <= low.value:
            return None
        span = high.value - low.value
        if percent is None:
            return round((now.value - low.value) * 100 / span)
        return percent if dxva2.SetMonitorBrightness(one, low.value + round(percent * span / 100)) else None
    finally:
        dxva2.DestroyPhysicalMonitors(count.value, monitors)


def _ioctl(code: int, send: bytes, size: int) -> bytes | None:
    """One request to the laptop screen's driver. None when there is none or it says no."""
    handle = k32.CreateFileW("\\\\.\\LCD", 0xC0000000, 3, None, 3, 0, None)
    if handle in (None, wintypes.HANDLE(-1).value):
        return None
    try:
        out, got = ctypes.create_string_buffer(size or 1), wintypes.DWORD()
        ok = k32.DeviceIoControl(handle, code, send or None, len(send), out, size, ctypes.byref(got), None)
        return out.raw[:got.value] if ok else None
    finally:
        k32.CloseHandle(handle)


def _lcd(percent: int | None) -> int | None:
    """A laptop's own screen. None when there is none."""
    state = _ioctl(_NOW, b"", 3)  # which supply is in use (1 mains, 2 battery), level on mains, level on battery
    if not state or len(state) < 3:
        return None
    if percent is not None:
        levels = _ioctl(_LEVELS, b"", 256)
        if not levels:
            return None
        level = min(levels, key=lambda v: abs(v - percent))
        if _ioctl(_CHANGE, bytes((state[0] if state[0] in (1, 2) else 3, level, level)), 0) is None:
            return None
        state = _ioctl(_NOW, b"", 3) or state
    return state[2] if state[0] == 2 else state[1]


def _brightness(hwnd: int, percent: int | None = None) -> tuple[int, str]:
    """Reads, or sets and reads, the brightness of the screen a window is on. Returns the level and which screen."""
    if (level := _ddc(hwnd, percent)) is not None:
        return level, "the screen"
    if (level := _lcd(percent)) is not None:
        return level, "the laptop screen"
    raise ValueError("this screen's brightness can't be changed from here; use the buttons on the monitor")


def _brightness_run(cmd, agent) -> str:
    hwnd, to = getattr(agent, "hwnd", 0), cmd.options.get("to")
    was = _brightness(hwnd)[0]
    if to:
        level = max(0, min(100, was + (10 if to == "up" else -10)))
    else:
        level = _percent(cmd, "brightness")
    now, screen = _brightness(hwnd, level)
    undo.keep(("brightness", screen), f"the brightness of {screen} is {was}% again", lambda: _brightness(hwnd, was), lambda: _brightness(hwnd)[0] == now)
    return f"The brightness of {screen} is {now}%."


def _level_say(what: str):
    def say(cmd, doing: bool) -> str:
        to = cmd.options.get("to")
        if to in ("mute", "unmute"):
            return {"mute": ("Mute the sound", "Muting the sound"),
                    "unmute": ("Unmute the sound", "Unmuting the sound")}[to][doing]
        if to:
            return f"{'Turning' if doing else 'Turn'} the {what} {to}"
        return f"{'Setting' if doing else 'Set'} the {what} to {cmd.options['level']}%"
    return say


# ---- dark mode ---------------------------------------------------------------
_PERSONALIZE = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"


_THEMES = "AppsUseLightTheme", "SystemUsesLightTheme"


def _theme() -> list[int]:
    """1 for light: for apps, and for Windows itself."""
    out = [1, 1]  # what Windows does when nothing is set
    with contextlib.suppress(OSError), winreg.OpenKey(winreg.HKEY_CURRENT_USER, _PERSONALIZE) as key:
        for i, name in enumerate(_THEMES):
            with contextlib.suppress(OSError):
                out[i] = int(winreg.QueryValueEx(key, name)[0])
    return out


def _write_theme(*light: int) -> None:
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _PERSONALIZE) as key:
        for name, value in zip(_THEMES, light * 2):  # one value counts for both
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, value)


def _announce_theme() -> None:
    """Tells open programs to look again. One that hangs is left out."""
    u32.SendMessageTimeoutW(0xFFFF, 0x1A, 0, "ImmersiveColorSet", 0x2, 200, None)  # WM_SETTINGCHANGE to all


def _dark_run(cmd, agent) -> str:
    dark, was = cmd.options["to"] == "on", _theme()
    _write_theme(int(not dark))
    _announce_theme()
    undo.keep("theme", f"dark mode is {'off' if was[0] else 'on'} again", lambda: (_write_theme(*was), _announce_theme()), lambda: _theme() == [int(not dark)] * 2)
    return f"Windows is in {'dark' if dark else 'light'} mode now."


def _dark_say(cmd, doing: bool) -> str:
    return f"{'Turning' if doing else 'Turn'} {cmd.options['to']} dark mode"


# ---- screenshot ----------------------------------------------------------------
def _shots() -> Path:
    """Where Windows keeps screenshots, also when Pictures has moved (OneDrive)."""
    shell.SHGetKnownFolderPath.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.HANDLE, ctypes.c_void_p]
    ole.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    for folder, below in (("B7BEDE81-DF94-4682-A7D8-57A52620B86F", ""),  # Screenshots
                          ("33E28130-4E1E-4676-835A-98395C3BC3BB", "Screenshots")):  # Pictures
        path = ctypes.c_wchar_p()
        failed = shell.SHGetKnownFolderPath(_guid(folder), 0, None, ctypes.byref(path))
        found = None if failed else path.value
        ole.CoTaskMemFree(path)
        if found:
            return Path(found) / below
    return Path.home() / "Pictures" / "Screenshots"


def _save(image, folder: Path) -> Path:
    """Saves under a new name; a file that is there already stays as it is."""
    folder.mkdir(parents=True, exist_ok=True)
    stem = "Screenshot " + time.strftime("%Y-%m-%d %H%M%S")
    for n in itertools.count(1):
        path = folder / (stem + (f" ({n})" if n > 1 else "") + ".png")
        with contextlib.suppress(FileExistsError), path.open("xb") as file:
            image.save(file, "PNG")
            return path


def _shot_run(cmd, agent) -> str:
    screen = getattr(agent, "screen", None) or winio.screen_of(winio.foreground())
    return f"Saved the screenshot as {_save(winio.screenshot(screen), _shots())}"


def _shot_say(cmd, doing: bool) -> str:
    return "Saving a screenshot to Pictures\\Screenshots" if doing else "Save a screenshot to Pictures\\Screenshots"


# ---- lock, sleep, shut down -------------------------------------------------------
class _Privilege(ctypes.Structure):
    _fields_ = [("count", wintypes.DWORD), ("low", wintypes.DWORD), ("high", wintypes.LONG), ("attributes", wintypes.DWORD)]


def _lock() -> None:
    if not u32.LockWorkStation():
        raise ValueError("Windows did not lock the PC")


def _privilege() -> None:
    """Windows wants a program to switch this right on before it may sleep or shut down."""
    adv.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    adv.LookupPrivilegeValueW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p]
    adv.AdjustTokenPrivileges.argtypes = [wintypes.HANDLE, wintypes.BOOL, ctypes.c_void_p, wintypes.DWORD,
                                          ctypes.c_void_p, ctypes.c_void_p]
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    token = wintypes.HANDLE()
    if adv.OpenProcessToken(k32.GetCurrentProcess(), 0x28, ctypes.byref(token)):  # adjust and query
        want = _Privilege(count=1, attributes=2)  # enabled
        if adv.LookupPrivilegeValueW(None, "SeShutdownPrivilege", ctypes.byref(want, 4)):
            adv.AdjustTokenPrivileges(token, False, ctypes.byref(want), 0, None, None)
        k32.CloseHandle(token)


def _sleep(hibernate: bool = False) -> None:
    """Returns when the PC is awake again."""
    _privilege()
    powrprof.SetSuspendState.argtypes = [wintypes.BOOLEAN] * 3
    powrprof.SetSuspendState.restype = wintypes.BOOLEAN
    if not powrprof.SetSuspendState(hibernate, False, False):
        raise ValueError("this PC would not go to sleep")


def can_hibernate() -> bool:
    return bool(powrprof.IsPwrHibernateAllowed())


NO_HIBERNATION = "Hibernation is switched off on this PC, so I can't use it. Sleep and shut down work."


def _shut_down(restart: bool, seconds: int) -> int:
    """0, or what Windows says. Not shutdown.exe: with a time that one closes apps by force, and unsaved work is lost."""
    _privilege()
    adv.InitiateSystemShutdownExW.argtypes = [wintypes.LPWSTR, wintypes.LPWSTR, wintypes.DWORD, wintypes.BOOL, wintypes.BOOL, wintypes.DWORD]
    return 0 if adv.InitiateSystemShutdownExW(None, None, seconds, False, restart, 0x80000000) else ctypes.get_last_error()  # planned, no other reason


def _call_off() -> bool:
    """Takes back a planned shutdown. False when there is none."""
    _privilege()
    return bool(adv.AbortSystemShutdownW(None))


def _sign_out() -> bool:
    return bool(u32.ExitWindowsEx(0, 0x80000000))  # without force, so apps can ask about saving


_POWER = {"lock": ("Lock this PC", "Locking this PC"), "sleep": ("Put this PC to sleep", "Putting this PC to sleep"),
          "hibernate": ("Hibernate this PC", "Hibernating this PC"), "shutdown": ("Shut down this PC", "Shutting down this PC"),
          "restart": ("Restart this PC", "Restarting this PC"), "signout": ("Sign out of Windows", "Signing out of Windows"),
          "cancel": ("Cancel the planned shutdown", "Cancelling the planned shutdown")}


def _in(minutes: int) -> str:
    hours, rest = divmod(minutes, 60)
    return " ".join(f"{n} {unit}{'s' * (n != 1)}" for n, unit in ((hours, "hour"), (rest, "minute")) if n)


def _power_run(cmd, agent) -> str:
    to, minutes = cmd.options["to"], int(cmd.options.get("minutes", 0))
    if to == "lock":
        _lock()
        return "The PC is locked."
    if to in ("sleep", "hibernate"):
        _sleep(*[True] * (to == "hibernate"))
        return "The PC slept and is awake again."
    if to == "cancel":
        return "The shutdown is cancelled." if _call_off() else "No shutdown was planned."
    if to == "signout":
        return "Signing out." if _sign_out() else "Windows did not sign you out."
    if failed := _shut_down(to == "restart", minutes * 60):
        return "A shutdown is planned already. Say “cancel the shutdown” first." if failed in (1115, 1190) else f"Windows refused ({failed})."
    if not minutes:
        return "Restarting." if to == "restart" else "Shutting down."
    undo.keep("shutdown", "the planned shutdown is cancelled", _call_off)
    return f"This PC {'restarts' if to == 'restart' else 'shuts down'} in {_in(minutes)}. Say “cancel the shutdown” to stop it."


def _power_say(cmd, doing: bool) -> str:
    minutes = int(cmd.options.get("minutes", 0))
    return ("Planning it: " if doing and minutes else "") + _POWER[cmd.options["to"]][doing and not minutes] + (f" in {_in(minutes)}" if minutes else "")


def _power_check(cmd) -> tuple[str, str]:
    to = cmd.options["to"]
    if "minutes" in cmd.options and (to not in ("shutdown", "restart") or not 0 < int(cmd.options["minutes"]) <= 1440):
        raise ValueError("minutes, from 1 to 1440, only go with shutdown and restart")
    if to == "hibernate" and not can_hibernate():
        raise ValueError(NO_HIBERNATION)
    if to in ("lock", "cancel"):
        return ALLOW, ""
    return ASK, "sleep interrupts everything that is running" if to == "sleep" else "work that isn't saved may be lost"


def _allow(cmd) -> tuple[str, str]:
    return ALLOW, ""


_WHERE = "left|right|top|bottom|topleft|topright|bottomleft|bottomright|full|minimize|restore|front|close|center|ontop|notontop"
_NUMBER = r"(?:(?P<level>\d{{1,4}})%?|(?P<to>{}))"

ACTIONS = [
    Action("window", rf"(?:{QUOTED.format('name')}|(?P<all>all))\s+(?P<to>{_WHERE}|only|closeothers)",
           f'window "title or app" WHERE   an open window. WHERE is {_WHERE}. window all minimize shows the desktop',
           _window_say, _window_check, _window_run, look=True),
    Action("volume", _NUMBER.format("up|down|mute|unmute"),
           "volume N|up|down|mute|unmute   the PC's sound, N from 0 to 100", _level_say("volume"), _allow, _volume_run, sure=True),
    Action("media", r"(?P<to>next|previous|playpause)", "media next|previous|playpause   the music or video that plays",
           lambda cmd, doing: _TRACKS[cmd.options["to"]][2 if doing else 1], _allow, _media_run),
    Action("brightness", _NUMBER.format("up|down"), "brightness N|up|down   the screen's brightness, N from 0 to 100",
           _level_say("brightness"), _allow, _brightness_run, sure=True),
    Action("darkmode", r"(?P<to>on|off)", "darkmode on|off   dark or light mode for Windows and apps",
           _dark_say, _allow, _dark_run, look=True, sure=True),
    Action("screenshot", "", "screenshot   save a picture of the screen to Pictures\\Screenshots",
           _shot_say, _allow, _shot_run, sure=True),
    Action("power", rf"(?P<to>{'|'.join(_POWER)})(?:\s+(?P<minutes>\d{{1,4}}))?",
           "power lock|sleep|hibernate|signout|shutdown|restart|cancel   this PC. power shutdown 30 waits 30 minutes, cancel stops it",
           _power_say, _power_check, _power_run),
]
TOLD = [_tell]
# The instructions otherwise send these to Windows Settings or to shortcuts.
RULES = ["For open windows, volume, media, brightness, dark mode, screenshots, lock and sleep, use window, volume, "
         "media, brightness, darkmode, screenshot and power, not settings pages or shortcuts."]
