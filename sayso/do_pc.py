"""More of the PC itself: Bluetooth, Wi-Fi and microphone, screens, virtual desktops and the Recycle Bin, and what instant.py answers from Windows.

As in do_windows.py, everything that changes the PC is a small function of its own, so that tests can put a fake in its place.
"""
from __future__ import annotations

import contextlib
import ctypes
import os
import platform
import socket
import sys
import time
import winreg
from ctypes import wintypes
from datetime import datetime, timezone

from . import undo
from .do_windows import _com, _guid, _set_audio, _audio, _windows, adv, k32, shell, u32
from .extras import ALLOW, ASK, Action

# ---- Windows Runtime, for the radios and the name of the network ----------------
_RADIOS = "Windows.Devices.Radios.Radio", "5FB6A12E-67CB-46AE-AAE9-65919F86EFF4"
_NETWORK = "Windows.Networking.Connectivity.NetworkInformation", "5074F851-950D-4165-9C15-365619481EEA"
_KINDS = {"wifi": 1, "bluetooth": 3}


def _release(obj) -> None:
    if obj:
        table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)(table[2])(obj)


def _object(obj, index: int, *args):
    """The object that method number `index` gives back."""
    out = ctypes.c_void_p()
    _com(obj, index, *[type(a) for a in args], ctypes.c_void_p)(*args, ctypes.byref(out))
    return out


def _factory(name: str, iid: str):
    rt = ctypes.WinDLL("combase")
    rt.RoInitialize(1)  # fails when this thread already chose the other kind, which is fine
    text, out = ctypes.c_void_p(), ctypes.c_void_p()
    rt.WindowsCreateString.argtypes = [wintypes.LPCWSTR, wintypes.UINT, ctypes.c_void_p]
    rt.WindowsDeleteString.argtypes = [ctypes.c_void_p]
    rt.RoGetActivationFactory.argtypes = [ctypes.c_void_p] * 3
    rt.WindowsCreateString(name, len(name), ctypes.byref(text))
    failed = rt.RoGetActivationFactory(text, _guid(iid), ctypes.byref(out))
    rt.WindowsDeleteString(text)
    if failed:
        raise OSError(f"{name} is missing")
    return out


def _wait(operation) -> None:
    """Until an asynchronous call is done, at most 6 seconds."""
    info = ctypes.c_void_p()
    _com(operation, 0, ctypes.c_void_p, ctypes.c_void_p)(_guid("00000036-0000-0000-C000-000000000046"), ctypes.byref(info))
    try:
        state, end = ctypes.c_int(), time.monotonic() + 6
        while _com(info, 7, ctypes.c_void_p)(ctypes.byref(state)) == 0 and state.value == 0 and time.monotonic() < end:
            time.sleep(0.02)
        if state.value != 1:
            raise OSError("Windows did not answer")
    finally:
        _release(info)


@contextlib.contextmanager
def _radio(what: str):
    """The Bluetooth or Wi-Fi radio of this PC. ValueError when it has none."""
    made = [_factory(*_RADIOS)]
    try:
        made.append(_object(made[0], 6))  # GetRadiosAsync
        _wait(made[-1])
        made.append(radios := _object(made[-1], 8))
        count, kind = ctypes.c_uint(), ctypes.c_int()
        _com(radios, 7, ctypes.c_void_p)(ctypes.byref(count))
        for i in range(count.value):
            made.append(one := _object(radios, 6, ctypes.c_uint(i)))
            _com(one, 11, ctypes.c_void_p)(ctypes.byref(kind))
            if kind.value == _KINDS[what]:
                yield one
                return
        raise ValueError(f"this PC has no {_NAMES[what]}")
    finally:
        for obj in reversed(made):
            _release(obj)


def _radio_on(what: str) -> bool:
    state = ctypes.c_int()
    with _radio(what) as radio:
        _com(radio, 9, ctypes.c_void_p)(ctypes.byref(state))
    return state.value == 1


def _set_radio(what: str, on: bool) -> bool:
    """Whether Windows allowed it."""
    answer = ctypes.c_int()
    with _radio(what) as radio:
        asked = _object(radio, 6, ctypes.c_int(1 if on else 2))
        try:
            _wait(asked)
            _com(asked, 8, ctypes.c_void_p)(ctypes.byref(answer))
        finally:
            _release(asked)
    return answer.value == 1


# ---- things to switch on and off -------------------------------------------------
_NAMES = {"wifi": "Wi-Fi", "bluetooth": "Bluetooth", "mic": "the microphone"}


def _switch(what: str, on: bool) -> str:
    name, word = _NAMES[what], "on" if on else "off"
    if what == "mic":
        try:
            was = _audio(1)[1]
            _set_audio(mute=not on, flow=1)
        except OSError as exc:
            raise ValueError("I can't reach a microphone; is one connected?") from exc
        undo.keep("mic", f"the microphone is {'muted' if was else 'on'} again", lambda: _set_audio(mute=was, flow=1), lambda: _audio(1)[1] == (not on))
        return "The microphone is on." if on else "The microphone is muted, for me as well. Type “unmute the microphone” to turn it on again."
    was = _radio_on(what)
    if was == on:
        return f"{name} is {word} already."
    if not _set_radio(what, on):
        return f"Windows did not let me turn {name} {word}. You can do it in the quick settings, Windows + A."
    undo.keep(what, f"{name} is {'on' if was else 'off'} again", lambda: _set_radio(what, was), lambda: _radio_on(what) == on)
    return f"{name} is {word}."


# ---- screens ---------------------------------------------------------------------
_SCREENS = {"extend": (4, "Extend the desktop to the second screen", "The desktop goes on on the second screen."),  # SDC_TOPOLOGY_...
            "duplicate": (2, "Show the same on both screens", "Both screens show the same."),
            "firstscreen": (1, "Use only this PC's own screen", "Only the PC's own screen is on."),
            "secondscreen": (8, "Use only the second screen", "Only the second screen is on.")}


def _set_screens(topology: int) -> bool:
    return u32.SetDisplayConfig(0, None, 0, None, 0x80 | topology) == 0  # SDC_APPLY


def _screens() -> int:
    return u32.GetSystemMetrics(80)


# ---- shortcuts of Windows itself: keys, in words, and what is said afterwards ---------
_KEYS = {"taskview": ("win+tab", "Show all windows and desktops", "Here are your windows."),
         "newdesktop": ("win+ctrl+d", "Make a new desktop", "You are on a new desktop."),
         "nextdesktop": ("win+ctrl+right", "Go to the next desktop", "You are one desktop further."),
         "previousdesktop": ("win+ctrl+left", "Go to the previous desktop", "You are one desktop back."),
         "closedesktop": ("win+ctrl+f4", "Close this desktop and keep its windows", "The desktop is closed. Its windows moved to the one beside it."),
         "otherscreen": ("win+shift+right", "Move this window to the other screen", "The window is on the other screen."),
         "cliphistory": ("win+v", "Show what you copied before", "Here is what you copied."),
         "emoji": ("win+.", "Show the emoji", "Pick an emoji."),
         "snip": ("win+shift+s", "Cut out a part of the screen", "Mark the part you want."),
         "quicksettings": ("win+a", "Show the quick settings", "Here are the quick settings."),
         "calendar": ("win+n", "Show the notifications and the calendar", "Here are your notifications.")}


# ---- the Recycle Bin ---------------------------------------------------------------
class _Bin(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("bytes", ctypes.c_longlong), ("items", ctypes.c_longlong)]


def _in_bin() -> int:
    state = _Bin(size=ctypes.sizeof(_Bin))
    return 0 if shell.SHQueryRecycleBinW(None, ctypes.byref(state)) else state.items


def _empty_bin(asked: bool) -> None:
    """`asked` False: Windows asks itself, as nobody has yet."""
    if failed := shell.SHEmptyRecycleBinW(None, None, 0x1 | 0x4 if asked else 0x4):
        raise ValueError(f"Windows did not empty the Recycle Bin ({failed & 0xFFFFFFFF:#x})")


def _open_bin() -> None:
    os.startfile("shell:RecycleBinFolder")


# ---- the action ------------------------------------------------------------------
def _run(cmd, agent) -> str:
    what, to = cmd.options["what"], cmd.options.get("to")
    if what in _NAMES:
        return _switch(what, to == "on")
    if what in _SCREENS:
        return _SCREENS[what][2] if _set_screens(_SCREENS[what][0]) else "Windows did not do that. Is a second screen connected?"
    if what == "otherscreen" and _screens() < 2:
        return "There is only one screen."
    if what in _KEYS:
        agent.hands.press(_KEYS[what][0].split("+"))
        return _KEYS[what][2]
    if what == "bin":
        _open_bin()
        return "The Recycle Bin is open."
    if not _in_bin():
        return "The Recycle Bin is empty already."
    _empty_bin(getattr(agent, "ask", "auto") != "never")
    return "The Recycle Bin is not empty: some of it is still there." if _in_bin() else "The Recycle Bin is empty."


def _say(cmd, doing: bool) -> str:
    what, to = cmd.options["what"], cmd.options.get("to")
    if what in _NAMES:
        text = f"Turn {to} {_NAMES[what]}"
    elif what == "emptybin":
        text = f"Empty the Recycle Bin ({n} item{'s' * (n != 1)})" if (n := _in_bin()) else "Empty the Recycle Bin"
    else:
        text = "Open the Recycle Bin" if what == "bin" else {**_SCREENS, **_KEYS}[what][1]
    return f"Working on it: {text[0].lower()}{text[1:]}" if doing else text


def _check(cmd) -> tuple[str, str]:
    what, to = cmd.options["what"], cmd.options.get("to")
    if (what in _NAMES) != bool(to):
        raise ValueError("write on or off after bluetooth, wifi and mic, and after nothing else")
    if what == "wifi" and to == "off":
        return ASK, "it cuts my own connection too, so without a cable I can only do what needs no internet"
    if what == "secondscreen":
        return ASK, "this PC's own screen goes dark"
    if what == "emptybin" and _in_bin():
        return ASK, "what is in it is gone for good"
    return ALLOW, ""


# ---- facts, for pcinfo -------------------------------------------------------------
def _address() -> str:
    """Of this PC in its own network. Connecting UDP sends nothing."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
        except OSError:
            return "This PC is in no network."
        return f"This PC's address in your network is {s.getsockname()[0]}."


def _connection() -> str:
    made = [_factory(*_NETWORK)]
    text = ctypes.c_void_p()
    try:
        made.append(_object(made[0], 7))  # GetInternetConnectionProfile
        if not made[-1]:
            return "This PC is not connected."
        _com(made[-1], 6, ctypes.c_void_p)(ctypes.byref(text))
        rt = ctypes.WinDLL("combase")
        rt.WindowsGetStringRawBuffer.argtypes, rt.WindowsGetStringRawBuffer.restype = [ctypes.c_void_p] * 2, wintypes.LPCWSTR
        name = rt.WindowsGetStringRawBuffer(text, None)
        rt.WindowsDeleteString.argtypes = [ctypes.c_void_p]
        rt.WindowsDeleteString(text)
        return f"You are connected to “{name}”."
    finally:
        for obj in reversed(made):
            _release(obj)


def _version() -> str:
    build, name = sys.getwindowsversion().build, ""
    with contextlib.suppress(OSError), winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion") as key:
        name = winreg.QueryValueEx(key, "DisplayVersion")[0] + " "
    return f"This is Windows {11 if build >= 22000 else 10} {name}(build {build})."


def _resolution() -> str:
    gdi = ctypes.WinDLL("gdi32")
    u32.GetDC.restype, u32.GetDC.argtypes = wintypes.HDC, [wintypes.HWND]
    u32.ReleaseDC.argtypes, gdi.GetDeviceCaps.argtypes = [wintypes.HWND, wintypes.HDC], [wintypes.HDC, ctypes.c_int]
    dc = u32.GetDC(None)
    try:
        wide, high, rate = (gdi.GetDeviceCaps(dc, n) for n in (118, 117, 116))  # DESKTOPHORZRES, DESKTOPVERTRES, VREFRESH
    finally:
        u32.ReleaseDC(None, dc)
    return f"The main screen has {wide} × {high} pixels" + (f" at {rate} Hz." if rate > 1 else ".")


class _Used(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("faults", wintypes.DWORD), *[(f"n{i}", ctypes.c_size_t) for i in range(8)]]


def _hungry() -> str:
    """The programs that use the most memory, all their processes together."""
    used, k = {}, k32
    k.OpenProcess.restype, k.OpenProcess.argtypes = wintypes.HANDLE, [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
    k.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    ids, got = (wintypes.DWORD * 4096)(), wintypes.DWORD()
    k.K32EnumProcesses(ids, ctypes.sizeof(ids), ctypes.byref(got))
    for pid in ids[:got.value // 4]:
        if not (process := k.OpenProcess(0x1000, False, pid)):  # what only Windows may look at
            continue
        try:
            state, path, size = _Used(size=ctypes.sizeof(_Used)), ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
            if k.K32GetProcessMemoryInfo(process, ctypes.byref(state), state.size) and k.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(size)):
                name = path.value.rsplit("\\", 1)[-1].removesuffix(".exe")
                used[name] = used.get(name, 0) + state.n1  # WorkingSetSize
        finally:
            k.CloseHandle(process)
    top = sorted(used.items(), key=lambda u: -u[1])[:5]
    return "Most memory: " + ", ".join(f"{name} {n / 2**30:.1f} GB" for name, n in top) + "."


def _open_apps() -> str:
    names = list(dict.fromkeys(w.exe.removesuffix(".exe").capitalize() for w in _windows()))
    return f"Open now: {', '.join(names[:20])}." if names else "No window is open."


FACTS = {"ip": _address, "network": _connection, "windows": _version, "screen": _resolution, "apps": _hungry, "open": _open_apps,
         "name": lambda: f"This PC is called {platform.node()}."}

# ---- the time elsewhere, from the time zones that Windows knows -------------------------
_ZONES = {
    "UTC": "utc|gmt", "GMT Standard Time": "london|uk|the uk|england|britain|scotland|edinburgh|dublin|ireland|lisbon|portugal",
    "Romance Standard Time": "paris|france|madrid|spain|barcelona|brussels|belgium|copenhagen|denmark",
    "W. Europe Standard Time": "berlin|germany|munich|hamburg|amsterdam|the netherlands|netherlands|rome|italy|milan|vienna|austria|zurich|switzerland|stockholm|sweden|oslo|norway",
    "Central Europe Standard Time": "prague|budapest|hungary|belgrade|serbia", "Central European Standard Time": "warsaw|poland",
    "GTB Standard Time": "athens|greece|bucharest|romania", "FLE Standard Time": "helsinki|finland|kyiv|kiev|ukraine", "Turkey Standard Time": "istanbul|turkey",
    "Russian Standard Time": "moscow", "Egypt Standard Time": "cairo|egypt", "Israel Standard Time": "tel aviv|jerusalem|israel",
    "Arab Standard Time": "riyadh|saudi arabia|kuwait", "Arabian Standard Time": "dubai|abu dhabi|the uae|uae", "Iran Standard Time": "tehran|iran",
    "South Africa Standard Time": "johannesburg|cape town|south africa", "E. Africa Standard Time": "nairobi|kenya", "W. Central Africa Standard Time": "lagos|nigeria",
    "Pakistan Standard Time": "karachi|lahore|pakistan", "India Standard Time": "india|delhi|new delhi|mumbai|bangalore|chennai|kolkata", "Bangladesh Standard Time": "dhaka|bangladesh",
    "SE Asia Standard Time": "vietnam|viet nam|hanoi|ha noi|ho chi minh city|saigon|bangkok|thailand|jakarta", "Singapore Standard Time": "singapore|kuala lumpur|malaysia|manila|the philippines|philippines",
    "China Standard Time": "china|beijing|shanghai|shenzhen|hong kong", "Taipei Standard Time": "taipei|taiwan", "Korea Standard Time": "seoul|korea|south korea",
    "Tokyo Standard Time": "tokyo|japan|osaka|kyoto", "W. Australia Standard Time": "perth", "E. Australia Standard Time": "brisbane",
    "AUS Eastern Standard Time": "sydney|melbourne|canberra", "New Zealand Standard Time": "auckland|wellington|new zealand", "Hawaiian Standard Time": "hawaii|honolulu",
    "Alaskan Standard Time": "alaska|anchorage", "Pacific Standard Time": "los angeles|la|san francisco|seattle|las vegas|california|san diego|vancouver",
    "US Mountain Standard Time": "phoenix|arizona", "Mountain Standard Time": "denver|colorado", "Central Standard Time": "chicago|houston|dallas|austin|texas",
    "Eastern Standard Time": "new york|new york city|nyc|boston|washington|washington dc|miami|florida|atlanta|toronto|montreal|detroit|philadelphia",
    "Central Standard Time (Mexico)": "mexico city", "SA Pacific Standard Time": "bogota|colombia|lima|peru",
    "E. South America Standard Time": "sao paulo|são paulo|rio de janeiro|rio", "Argentina Standard Time": "buenos aires|argentina"}
_CITIES = {city: zone for zone, cities in _ZONES.items() for city in cities.split("|")}


class _Zone(ctypes.Structure):  # DYNAMIC_TIME_ZONE_INFORMATION
    _fields_ = [("bias", wintypes.LONG), ("name", wintypes.WCHAR * 32), ("from1", wintypes.WORD * 8), ("bias1", wintypes.LONG), ("name2", wintypes.WCHAR * 32),
                ("from2", wintypes.WORD * 8), ("bias2", wintypes.LONG), ("key", wintypes.WCHAR * 128), ("fixed", ctypes.c_ubyte)]


def time_in(place: str, now: datetime) -> datetime | None:
    """What a clock shows there. None for a place that is not on the list."""
    if not (want := _CITIES.get(place)):
        return None
    zone, i = _Zone(), 0
    while not adv.EnumDynamicTimeZoneInformation(i, ctypes.byref(zone)):
        if zone.key == want:
            break
        i += 1
    else:
        return None
    u = now.astimezone(timezone.utc)
    utc, there = (wintypes.WORD * 8)(u.year, u.month, 0, u.day, u.hour, u.minute, u.second, 0), (wintypes.WORD * 8)()
    if not k32.SystemTimeToTzSpecificLocalTimeEx(ctypes.byref(zone), utc, there):
        return None
    return datetime(there[0], there[1], there[3], there[4], there[5], there[6])


_ANY = "|".join(["bluetooth", "wifi", "mic", *_SCREENS, *_KEYS, "bin", "emptybin"])
ACTIONS = [
    Action("pc", rf"(?P<what>{_ANY})(?:\s+(?P<to>on|off))?",
           "pc bluetooth|wifi|mic on|off, pc extend|duplicate|taskview|newdesktop|otherscreen|emptybin   switch these",
           _say, _check, _run, look=True),
]
