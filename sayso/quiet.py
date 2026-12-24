"""Alongside: works in one window while the user is busy in another. The mouse and the keyboard stay theirs.

Buttons and fields are used through Windows' accessibility interface (ui/reader.cs). Not every app takes that, and Windows has no such way
for shortcuts or dragging. Then NeedsMouse is raised, and the agent asks the user.
"""
from __future__ import annotations

import base64
import ctypes
import time
from ctypes import wintypes

from PIL import Image, ImageGrab

from . import winio

u32, gdi = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("gdi32", use_last_error=True)
u32.GetLastActivePopup.argtypes, u32.GetLastActivePopup.restype = [wintypes.HWND], wintypes.HWND
u32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
u32.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
u32.GetWindowDC.argtypes, u32.GetWindowDC.restype = [wintypes.HWND], wintypes.HDC
u32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
gdi.CreateCompatibleDC.argtypes, gdi.CreateCompatibleDC.restype = [wintypes.HDC], wintypes.HDC
gdi.CreateCompatibleBitmap.argtypes, gdi.CreateCompatibleBitmap.restype = [wintypes.HDC, ctypes.c_int, ctypes.c_int], wintypes.HBITMAP
gdi.SelectObject.argtypes, gdi.SelectObject.restype = [wintypes.HDC, wintypes.HGDIOBJ], wintypes.HGDIOBJ
gdi.DeleteObject.argtypes, gdi.DeleteDC.argtypes = [wintypes.HGDIOBJ], [wintypes.HDC]
gdi.GetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT]
_ALONE = {"enter", "return", "tab", "esc", "up", "down", "left", "right", "home", "end", "pageup", "pagedown", "backspace", "delete", "space"}
_CLASSIC = ("Edit", "RichEdit", "SysListView", "SysTreeView", "ListBox", "ComboBox", "Button", "WindowsForms10")  # these take a posted key


class NeedsMouse(Exception):
    """This step has no way without the user's mouse or keyboard."""


class _Thread(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("flags", wintypes.DWORD), *((n, wintypes.HWND) for n in ("active", "focus", "capture", "menu", "move", "caret")),
                ("rect", wintypes.RECT)]


def picture(hwnd: int) -> tuple[Image.Image | None, tuple[int, int, int, int]]:
    """What a window shows, also behind others. None when it won't be drawn."""
    r = wintypes.RECT()
    u32.GetWindowRect(hwnd, ctypes.byref(r))
    box, w, h = (r.left, r.top, r.right, r.bottom), r.right - r.left, r.bottom - r.top
    if w < 8 or h < 8:
        return None, box
    dc = u32.GetWindowDC(hwnd)
    mem = gdi.CreateCompatibleDC(dc)
    bmp = gdi.CreateCompatibleBitmap(dc, w, h)
    was = gdi.SelectObject(mem, bmp)
    try:
        drawn = u32.PrintWindow(hwnd, mem, 2)  # 2: also what the graphics card draws
        gdi.SelectObject(mem, was)
        head = (ctypes.c_uint32 * 10)(40, w, ctypes.c_uint32(-h).value, 1 | 32 << 16)
        raw = ctypes.create_string_buffer(w * h * 4)
        if not drawn or not gdi.GetDIBits(mem, bmp, 0, h, raw, head, 0):
            return None, box
        img = Image.frombuffer("RGB", (w, h), raw, "raw", "BGRX", 0, 1)
        return (None if all(low == high for low, high in img.resize((64, 40)).getextrema()) else img), box  # one flat color: it did not draw
    finally:
        gdi.DeleteObject(bmp)
        gdi.DeleteDC(mem)
        u32.ReleaseDC(hwnd, dc)


class Quiet(winio.Hands):
    def __init__(self, stop, controls, hwnd: int) -> None:
        super().__init__(stop)
        self.controls, self.target = controls, hwnd
        self.place: tuple[int, int] | None = None  # where typing goes
        self.over = False  # Ctrl + A came before, so the next text replaces what is there

    def user_moved(self) -> bool:
        return False  # the mouse is theirs all the time

    def window(self) -> int:
        """The window it works in: a dialog of it first, and another one of the same app when that was closed."""
        if not u32.IsWindow(self.target) or not u32.IsWindowVisible(self.target):
            self.target = winio.foreground()
        if u32.IsIconic(self.target):
            u32.ShowWindow(self.target, 4)  # shown again, without taking the keyboard
        top = u32.GetLastActivePopup(self.target) or self.target
        return top if u32.IsWindowVisible(top) else self.target

    def look(self, hwnd: int) -> tuple[Image.Image, tuple[int, int, int, int]]:
        img, box = picture(hwnd)
        if img is None:
            raise NeedsMouse("I can't see that window while it is behind others")
        return img, box

    def still(self, stop) -> None:
        last, end = None, time.monotonic() + 2.5
        while time.monotonic() < end and not stop.wait(0.2):
            img = picture(self.window())[0]
            now = img and winio.thumbnail(img)
            if last and now and winio.difference(last, now) < 0.5:
                return
            last = now

    def _do(self, what: str, x: int, y: int, text: str = "") -> bool:
        return self.controls.act(self.window(), x, y, what, base64.b64encode(text.encode()).decode())

    def click(self, x: int, y: int, button: str = "left", times: int = 1) -> None:
        if button != "left" or times != 1 or not self._do("click", x, y):
            raise NeedsMouse("this app only takes a real click there")
        self.place, self.over = (x, y), False

    def type(self, text: str) -> None:
        body = text.rstrip("\n")
        if "\t" in body or not self.place or body and not self._do("over" if self.over else "type", *self.place, body):
            raise NeedsMouse("this app only takes typing from the keyboard")
        self.over = False
        if body != text:
            self.press(["enter"])

    def scroll(self, x: int, y: int, notches: int) -> None:
        for _ in range(max(1, min(5, abs(notches) // 3))):
            if not self._do("up" if notches < 0 else "down", x, y):
                raise NeedsMouse("this app only scrolls with the mouse wheel")

    def drag(self, *_) -> None:
        raise NeedsMouse("dragging needs the mouse")

    def press(self, names: list[str]) -> None:
        if any(n.startswith(("volume", "media", "play", "next", "prev", "mute")) for n in names):
            return super().press(names)  # these belong to the PC, not to a window
        if set(names) == {"ctrl", "a"} and self.place:
            self.over = True
            return None
        info, hwnd = _Thread(size=ctypes.sizeof(_Thread)), self.window()
        u32.GetGUIThreadInfo(u32.GetWindowThreadProcessId(hwnd, None), ctypes.byref(info))
        to = info.focus or info.caret
        name = ctypes.create_unicode_buffer(80)
        u32.GetClassNameW(to, name, 80)
        if len(names) != 1 or names[0] not in _ALONE or not to or not name.value.startswith(_CLASSIC):
            raise NeedsMouse("that key needs the window in front")
        vk = winio.KEYS[names[0]]
        u32.PostMessageW(to, 0x100, vk, 1)
        u32.PostMessageW(to, 0x101, vk, 0xC0000001)
        return None
