"""Everyday things that need no model: what was copied, finding a file, window layouts and focus time."""
from __future__ import annotations

import contextlib
import ctypes
import os
import re
import stat
import threading
import time
from collections import deque
from ctypes import wintypes
from datetime import datetime, timedelta

from . import do_files, do_text, do_windows, winio
from .extras import ALLOW, QUOTED, Action

u32, k32 = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
_PROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
u32.DefWindowProcW.argtypes, u32.DefWindowProcW.restype = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM], ctypes.c_ssize_t
u32.CreateWindowExW.restype = wintypes.HWND
u32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HANDLE, wintypes.HANDLE, ctypes.c_void_p]
u32.AddClipboardFormatListener.argtypes = u32.DestroyWindow.argtypes = [wintypes.HWND]
u32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
u32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
u32.MonitorFromPoint.argtypes, u32.MonitorFromPoint.restype = [wintypes.POINT, wintypes.DWORD], wintypes.HANDLE
k32.GetModuleHandleW.argtypes, k32.GetModuleHandleW.restype = [wintypes.LPCWSTR], wintypes.HANDLE
u32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HANDLE]


# ---- what was copied
class _Class(ctypes.Structure):
    _fields_ = [("style", wintypes.UINT), ("proc", _PROC), ("extra", ctypes.c_int), ("wndextra", ctypes.c_int),
                ("instance", wintypes.HANDLE), ("icon", wintypes.HANDLE), ("cursor", wintypes.HANDLE),
                ("brush", wintypes.HANDLE), ("menu", wintypes.LPCWSTR), ("name", wintypes.LPCWSTR)]


# One word that looks like an API key, a token or a password.
_KEYLIKE = re.compile(r"(?=\S*\d)(?=\S*[A-Za-z])(?:[\w.+/=-]{20,}|(?!\S*(?:://|@))(?=\S*[!#$%^&*?~])\S{8,64})")


class Clipboard:
    """The last texts copied, newest first. In memory only, and nothing is noted until start()."""

    def __init__(self) -> None:
        self._items: deque[str] = deque(maxlen=25)
        self._lock = threading.Lock()
        self._thread, self._hwnd, self._ready = None, None, threading.Event()
        self.quiet_until = 0.0  # Sayso's own pasting is not something the user copied

    @property
    def on(self) -> bool:
        return self._thread is not None

    def start(self) -> None:
        if not self._thread:
            self._ready.clear()
            self._thread = threading.Thread(target=self._listen, name="clipboard", daemon=True)
            self._thread.start()
            self._ready.wait(2)

    def stop(self) -> None:
        thread, self._thread = self._thread, None
        if thread and self._hwnd:
            u32.PostMessageW(self._hwnd, 0x10, 0, 0)  # WM_CLOSE
            thread.join(2)
        with self._lock:
            self._items.clear()

    def entries(self) -> list[str]:
        with self._lock:
            return list(self._items)

    def find(self, word: str) -> int:
        """1 for the newest text that holds the word ("link": a web address), 0 for none."""
        hit = re.compile(r"https?://|www\." if word == "link" else re.escape(word), re.I)
        return next((n for n, text in enumerate(self.entries(), 1) if hit.search(text)), 0)

    def add(self, text: str, exe: str = "", title: str = "") -> None:
        from . import safety  # a top import would be a circle

        exe = exe.casefold()
        if not text.strip() or len(text) > do_files.MOST_TEXT or time.monotonic() < self.quiet_until:
            return
        if exe in winio.PASSWORD_MANAGERS or safety.sealed(exe, title) or safety.a_card(text) or safety.secret_name(text) or _KEYLIKE.fullmatch(text.strip()):
            return
        with self._lock:
            if text in self._items:
                self._items.remove(text)
            self._items.appendleft(text)

    def _copied(self) -> None:
        hwnd = winio.foreground()
        with contextlib.suppress(ValueError, OSError):  # marked private, or another program holds the clipboard
            self.add(do_files.clipboard_read(), winio.window_exe(hwnd), winio.window_title(hwnd))

    def _listen(self) -> None:
        def proc(hwnd, message, w, l):
            if message == 0x31D:  # WM_CLIPBOARDUPDATE
                self._copied()
            elif message == 0x10:
                u32.DestroyWindow(hwnd)
                u32.PostQuitMessage(0)
            else:
                return u32.DefWindowProcW(hwnd, message, w, l)
            return 0

        kind = _Class(proc=_PROC(proc), instance=k32.GetModuleHandleW(None), name=f"SaysoClips{id(self)}")
        u32.RegisterClassW(ctypes.byref(kind))
        self._hwnd = u32.CreateWindowExW(0, kind.name, None, 0, 0, 0, 0, 0, wintypes.HWND(-3), None, kind.instance, None)  # message-only
        listening = self._hwnd and u32.AddClipboardFormatListener(self._hwnd)
        self._ready.set()
        message = wintypes.MSG()
        while listening and u32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            u32.DispatchMessageW(ctypes.byref(message))
        u32.UnregisterClassW(kind.name, kind.instance)


CLIPS = Clipboard()


def _paste_run(cmd, agent) -> str:
    from . import safety

    items, n = CLIPS.entries(), int(cmd.options["n"])
    if not 1 <= n <= len(items):
        raise ValueError("there is no copied text with that number")
    text = items[n - 1]
    exe = winio.window_exe(do_text._window(agent))  # refuses sealed and private windows
    if safety.terminal(exe) and ("\n" in text or safety.dangerous(text)):
        raise ValueError("pasting that into a terminal could run it")
    try:
        before = do_files.clipboard_read()
    except ValueError:  # private
        before = ""
    if not before and u32.CountClipboardFormats() and "\n" not in text:
        agent.hands.type(text)  # a copied picture or file could not be put back
        return ""
    CLIPS.quiet_until = time.monotonic() + 1.5
    do_files.clipboard_write(text)
    try:
        agent.hands.press(["ctrl", "v"])
        time.sleep(0.3)  # the app reads the clipboard after the keys arrive
    finally:
        if before:
            do_files.clipboard_write(before)
    return ""


# ---- finding a file
KINDS = {
    "pdf": {".pdf"}, "document": {".pdf", ".doc", ".docx", ".odt", ".rtf", ".txt", ".md"}, "word document": {".doc", ".docx"},
    "spreadsheet": {".xls", ".xlsx", ".csv", ".ods"}, "presentation": {".ppt", ".pptx", ".odp"},
    "picture": {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".heic"}, "video": {".mp4", ".mov", ".mkv", ".avi", ".webm"}, "file": set()}
KINDS["photo"] = KINDS["image"] = KINDS["screenshot"] = KINDS["picture"]
_FOLDERS = ("Downloads", "Desktop", "Documents", "Pictures")
_HALF = (".crdownload", ".part", ".partial", ".tmp")  # downloads that are not finished
MOST_SEEN, SECONDS = 20000, 2.0


_last_find: tuple[tuple, float, list[str]] = (), 0.0, []


def find(*what) -> list[str]:
    """As _find. The same question within a few seconds gets the same answer: a sentence is read again and again while it is being said."""
    global _last_find
    if _last_find[0] != what or time.monotonic() - _last_find[1] > 5:
        _last_find = what, time.monotonic(), _find(*what)
    return _last_find[2]


def _find(kind: str = "file", words: str = "", since: datetime | None = None, until: datetime | None = None,
         downloaded: bool = False) -> list[str]:
    """The files that fit, newest first. A name that is exactly the words stands alone."""
    tops = [r[2] for r in do_files.roots() if r[0] in (("Downloads",) if downloaded else _FOLDERS)]
    end, seen, rows, exact = time.monotonic() + SECONDS, 0, [], []
    want, ends = do_files.fold(words).split(), KINDS[kind]
    for top in tops:  # one list per folder, so the looking stays level by level
        todo = [top]
        for folder in todo:
            if seen >= MOST_SEEN or time.monotonic() > end:
                break
            for e, st in do_files._entries(folder):
                seen += 1
                if do_files._is_link(st):
                    continue
                if stat.S_ISDIR(st.st_mode):
                    if not st.st_file_attributes & 0x40000:  # listing that one would ask OneDrive
                        todo.append(e.path)
                    continue
                name = do_files.fold(e.name)
                stem, ext = os.path.splitext(name)
                when = getattr(st, "st_birthtime", st.st_ctime) if downloaded else st.st_mtime  # a download can keep its old change date
                if ext in _HALF or ends and ext not in ends or not all(w in name for w in want):
                    continue
                if since and when < since.timestamp() or until and when >= until.timestamp():
                    continue
                if kind == "screenshot" and not re.search(r"screen ?shot", do_files.fold(e.path)):
                    continue
                rows.append((when, e.path))
                if want and stem == " ".join(want):
                    exact.append((when, e.path))
    return [path for _, path in sorted(exact if len(exact) == 1 else rows, reverse=True)]


# ---- window layouts
_NAMES = {"msedge": "Microsoft Edge", "chrome": "Google Chrome", "winword": "Word", "excel": "Excel", "powerpnt": "PowerPoint",
          "code": "Visual Studio Code", "explorer": "File Explorer", "windowsterminal": "Terminal"}


def _app_of(exe: str, apps: list) -> str:
    """The name in the Start menu, or the program's own."""
    stem = exe.casefold().removesuffix(".exe")
    names = [a[0] for a in apps]
    hits = [n for n in names if n.casefold() in (stem, _NAMES.get(stem, "").casefold())] or [n for n in names if n.casefold().endswith(" " + stem)]
    return hits[0] if hits else _NAMES.get(stem, stem)


def _monitor(point) -> tuple[int, int, int, int]:
    """The free area of the display at a point, or of the nearest one."""
    info = winio._MonitorInfo(size=ctypes.sizeof(winio._MonitorInfo))
    u32.GetMonitorInfoW(u32.MonitorFromPoint(wintypes.POINT(*point), 2), ctypes.byref(info))
    r = info.work
    return r.left, r.top, r.right, r.bottom


def _rect(hwnd: int) -> tuple[int, int, int, int]:
    """What is seen of a window: without the invisible edge."""
    r = wintypes.RECT()
    u32.GetWindowRect(hwnd, ctypes.byref(r))
    left, top, right, bottom = do_windows._border(hwnd)
    return r.left + left, r.top + top, r.right - right, r.bottom - bottom


def _visible(agent) -> list:
    """Windows that are open, not minimized, and that Sayso may move."""
    from . import safety

    never = getattr(agent, "never", "")
    return [w for w in do_windows._windows() if not u32.IsIconic(w.hwnd) and w.exe.casefold() != "applicationframehost.exe"
            and not safety.sealed(w.exe, w.title) and not safety.barred(never, w.exe, w.title)]


def _saved(agent):
    store = getattr(agent, "saved", None) or getattr(getattr(agent, "reminders", None), "saved", None)
    if store is None:
        raise ValueError("layouts can't be saved here")
    return store


def _capture(agent) -> list[dict]:
    apps, found = agent.controls.apps(), []
    for w in _visible(agent):
        left, top, right, bottom = do_windows._work_area(w.hwnd)
        x, y, x2, y2 = _rect(w.hwnd)
        wide, high = right - left, bottom - top
        found.append({"app": _app_of(w.exe, apps), "exe": w.exe.casefold(), "screen": [left + 1, top + 1], "full": bool(u32.IsZoomed(w.hwnd)),
                      "at": [round((x - left) / wide, 4), round((y - top) / high, 4), round((x2 - x) / wide, 4), round((y2 - y) / high, 4)]})
    return found


def _move(hwnd: int, spot: dict) -> bool:
    if u32.IsZoomed(hwnd) or u32.IsIconic(hwnd):
        do_windows._show(hwnd, 4)  # SW_SHOWNOACTIVATE: restores without taking the keyboard
    left, top, right, bottom = _monitor(spot["screen"])
    wide, high = right - left, bottom - top
    x, y, w, h = spot["at"]
    el, et, er, eb = do_windows._border(hwnd)
    ok = u32.SetWindowPos(hwnd, None, left + round(x * wide) - el, top + round(y * high) - et,
                          round(w * wide) + el + er, round(h * high) + et + eb, 0x4 | 0x10)  # keep the order, don't activate
    if ok and spot.get("full"):
        do_windows._show(hwnd, 3)  # SW_MAXIMIZE
    return bool(ok)


def _restore(spots: list[dict], agent) -> str:
    open_now = _visible(agent)
    there = {w.exe.casefold() for w in open_now}
    opened = list(dict.fromkeys(s["app"] for s in spots if s["exe"] not in there))
    for app in opened:
        from .commands import Command  # here, as commands.py needs this module first
        agent.perform(Command("open", text=app), None)  # the usual opening, with its checks
    end = time.monotonic() + (8 if opened else 0)
    while time.monotonic() < end:
        open_now = _visible(agent)
        if {s["exe"] for s in spots} <= {w.exe.casefold() for w in open_now} or agent.stop.wait(0.3):
            break
    missed, used = [], set()
    for s in spots:
        w = next((w for w in open_now if w.exe.casefold() == s["exe"] and w.hwnd not in used), None)
        if w and _move(w.hwnd, s):
            used.add(w.hwnd)
        else:
            missed.append(s["app"])
    return f"I couldn't place: {', '.join(dict.fromkeys(missed))}" if missed else "layout set up"


def _layout_run(cmd, agent) -> str:
    saved, to = _saved(agent), cmd.options["to"]
    name = " ".join(cmd.text.split()).casefold()
    layouts = dict(saved["layouts"])
    if to == "save":
        if not (spots := _capture(agent)):
            raise ValueError("I see no windows to remember")
        layouts[name] = spots
        saved.set("layouts", layouts)
        return f"saved {len(spots)} windows"
    if name not in layouts:
        raise ValueError(f"there is no layout called {name!r}: {', '.join(layouts) or 'none is saved'}")
    if to == "setup":
        return _restore(layouts[name], agent)
    del layouts[name]
    saved.set("layouts", layouts)
    return "forgotten"


def _layout_say(cmd, doing: bool) -> str:
    do, going = {"save": ("Save", "Saving"), "setup": ("Set up", "Setting up"), "forget": ("Forget", "Forgetting")}[cmd.options["to"]]
    return f"{going if doing else do} the “{cmd.text}” layout"


# ---- focus time
OVER = "Focus time is over."


def _focus_run(cmd, agent) -> str:
    board, reminders = getattr(agent, "board", None), getattr(agent, "reminders", None)
    if reminders:
        reminders.remove(OVER)
    if cmd.options.get("to") == "off":
        if board:
            with contextlib.suppress(ValueError, KeyError):
                board.erase("focus")
        return "focus time stopped"
    minutes = int(cmd.options["minutes"])
    if not 0 < minutes <= 600:
        raise ValueError("focus time is 1 to 600 minutes")
    if board:
        from .commands import parse
        agent.own(parse(f'draw focus timer seconds={minutes * 60} "Focus"'))
    if reminders:
        at = datetime.now() + timedelta(minutes=minutes)
        reminders.add(at + timedelta(minutes=bool(at.second)), OVER)  # the list keeps minutes: rather a moment late
    return "focus time started. Do Not Disturb could not be switched on: Windows lets no app do that"


def _focus_say(cmd, doing: bool) -> str:
    if cmd.options.get("to") == "off":
        return "Stopping focus time" if doing else "Stop focus time"
    return f"{'Starting' if doing else 'Start'} focus time for {cmd.options['minutes']} minutes"


_fine = lambda cmd: (ALLOW, "")
ACTIONS = [
    Action("pasteclip", r"(?P<n>\d{1,2})", "pasteclip N                  paste the Nth newest copied text",
           lambda cmd, doing: f"{'Pasting' if doing else 'Paste'} copied text {cmd.options['n']}", _fine, _paste_run, look=True),
    Action("layout", rf"(?P<to>save|setup|forget)\s+{QUOTED.format('text')}", 'layout save|setup|forget "name"   window positions',
           _layout_say, _fine, _layout_run, look=True),
    Action("focus", r"(?:(?P<minutes>\d{1,3})|(?P<to>off))", "focus MINUTES|off            focus time with a timer",
           _focus_say, _fine, _focus_run, sure=True),
]
