"""Programs as a whole: what makes the PC slow, and closing one completely, also when it only sits beside the clock."""
from __future__ import annotations

import ctypes
import os
import re
import time
from ctypes import wintypes

from . import winio
from .extras import ALLOW, ASK, QUOTED, Action

_OURS = {"sayso.exe"}
# Without these Windows itself stops, logs out or loses its desktop.
_WINDOWS = {"explorer.exe", "csrss.exe", "lsass.exe", "services.exe", "smss.exe", "wininit.exe", "winlogon.exe", "svchost.exe", "dwm.exe", "fontdrvhost.exe", "sihost.exe", "taskhostw.exe", "ctfmon.exe",
            "runtimebroker.exe", "shellexperiencehost.exe", "startmenuexperiencehost.exe", "searchhost.exe", "conhost.exe", "applicationframehost.exe", "textinputhost.exe", "system", "registry",
            "memory compression", "securityhealthsystray.exe", "securityhealthservice.exe", "msmpeng.exe", "audiodg.exe", "spoolsv.exe", "secure system"}

_WORDS = set("window windows page file folder document note notes timer program task game video music everything all tabs this that search start settings".split())


class _Entry(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("pid", wintypes.DWORD), ("heap", ctypes.c_size_t), ("module", wintypes.DWORD), ("threads", wintypes.DWORD),
                ("parent", wintypes.DWORD), ("priority", ctypes.c_long), ("flags", wintypes.DWORD), ("exe", wintypes.WCHAR * 260)]


class _Counters(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("faults", wintypes.DWORD)] + [(n, ctypes.c_size_t) for n in ("peak", "working", "a", "b", "c", "d", "pagefile", "peakpage", "private")]


_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.CreateToolhelp32Snapshot.restype = _k32.OpenProcess.restype = wintypes.HANDLE
_k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_k32.Process32FirstW.argtypes = _k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
_k32.CloseHandle.argtypes = [wintypes.HANDLE]
_k32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
_k32.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
_k32.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.c_void_p] * 4
_k32.ProcessIdToSessionId.argtypes = [wintypes.DWORD, ctypes.c_void_p]


def _session(pid: int) -> int:
    n = wintypes.DWORD()
    return n.value if _k32.ProcessIdToSessionId(pid, ctypes.byref(n)) else -1


def running() -> list[tuple[int, str]]:
    """The programs of the person at this PC: number and file name."""
    snap, one, found, mine = _k32.CreateToolhelp32Snapshot(2, 0), _Entry(size=ctypes.sizeof(_Entry)), [], _session(os.getpid())
    try:
        more = _k32.Process32FirstW(snap, ctypes.byref(one))
        while more:
            if one.pid > 4 and _session(one.pid) == mine:
                found.append((one.pid, one.exe))
            more = _k32.Process32NextW(snap, ctypes.byref(one))
    finally:
        _k32.CloseHandle(snap)
    return found


def _use(pid: int) -> tuple[int, int]:
    """Memory in bytes and processor time so far in 100 ns."""
    h = _k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return 0, 0
    try:
        c, t = _Counters(size=ctypes.sizeof(_Counters)), (ctypes.c_ulonglong * 4)()
        _k32.K32GetProcessMemoryInfo(h, ctypes.byref(c), c.size)
        _k32.GetProcessTimes(h, *(ctypes.byref(t, 8 * i) for i in range(4)))
        return c.private, t[2] + t[3]
    finally:
        _k32.CloseHandle(h)


def _name(exe: str) -> str:
    return re.sub(r"\.exe$", "", exe, flags=re.I)


def heavy(wait: float = 0.6) -> tuple[list[tuple[str, int]], list[tuple[str, float]]]:
    """The programs that use most memory, and most of the processor right now. One with many processes counts once."""
    before = {pid: (exe, *_use(pid)) for pid, exe in running()}
    began = time.perf_counter()
    time.sleep(wait)
    took = (time.perf_counter() - began) * 1e7 * (os.cpu_count() or 1)
    memory, busy = {}, {}
    for pid, (exe, used, cpu) in before.items():
        memory[exe] = memory.get(exe, 0) + used
        busy[exe] = busy.get(exe, 0) + max(0, (_use(pid)[1] or cpu) - cpu) / took * 100
    most = lambda d: sorted(d.items(), key=lambda kv: -kv[1])
    return most(memory), most(busy)


def report() -> str:
    """Why the PC is slow, in plain words."""
    from . import do_facts
    memory, busy = heavy()
    state = do_facts._Memory(size=ctypes.sizeof(do_facts._Memory))
    _k32.GlobalMemoryStatusEx(ctypes.byref(state))
    full = round((state.total - state.free) * 100 / state.total) if state.total else 0
    tops = [f"{_name(n)} {used / 2 ** 30:.1f} GB" for n, used in memory if used > 150 * 2 ** 20][:4]
    hot = [f"{_name(n)} {share:.0f} %" for n, share in busy if share >= 8][:3]
    rows = [f"Memory is {full} % full." + (" That is the likely reason: close what you don't need." if full >= 85 else " That's fine." if full < 70 else ""),
            *([f"Most memory: {', '.join(tops)}."] if tops else []), f"Busy right now: {', '.join(hot)}." if hot else "Nothing keeps the processor busy right now."]
    if low := re.findall(r"(\w:) (\d+(?:\.\d+)?) (GB|MB) free of ([\d.]+) (GB|TB)", do_facts._drives()):
        rows += [f"{d} has only {n} {unit} free." for d, n, unit, *_ in low if unit == "MB" or float(n) < 10]
    if (up := do_facts._uptime()) and (days := re.search(r"(\d+) d", up)) and int(days[1]) >= 7:
        rows.append(f"It has been on for {days[1]} days. A restart often helps.")
    return "\n".join(rows)


def _letters(text: str) -> str:
    return re.sub(r"[\W_]+", "", re.sub(r"\.exe$", "", text.casefold()))


def matching(name: str) -> tuple[str, list[int]]:
    """The one program that is meant and its processes. Windows' own parts and Sayso are never among them."""
    want = _letters(re.sub(r"^(?:the|my)\s+|\s+(?:app|program|task|process|wallpaper|launcher|client|browser|desktop)$", "", name.casefold()))
    if len(want) < 3 or want in _WORDS:
        return "", []
    groups: dict[str, list[int]] = {}
    for pid, exe in running():
        if exe.casefold() not in _WINDOWS | _OURS and pid not in (os.getpid(), os.getppid()):
            groups.setdefault(exe, []).append(pid)
    hits = [e for e in groups if _letters(e) == want] or [e for e in groups if len(want) > 4 and _letters(e).startswith(want)]
    return (hits[0], groups[hits[0]]) if len(hits) == 1 else ("", [])


def _windows(pids: set[int]) -> list[int]:
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        if winio.window_pid(hwnd) in pids and winio.u32.IsWindowVisible(hwnd):
            found.append(hwnd)
        return True
    winio.u32.EnumWindows(visit, 0)
    return found


def _say(cmd, doing=False) -> str:
    return f"{'Closing' if doing else 'Close'} “{cmd.text}” completely"


def _check(cmd) -> tuple[str, str]:
    return ASK, "anything not saved in it is lost"


def _end(cmd, agent) -> str:
    from .safety import barred, sealed
    exe, pids = matching(cmd.text)
    if not pids:
        raise ValueError(f"no program called {cmd.text!r} is running")
    if sealed(exe.casefold(), "") or barred(getattr(agent, "never", []), exe.casefold(), cmd.text):
        raise ValueError("that program is left alone")
    for hwnd in _windows(set(pids)):  # the polite way first, so that it can save its settings
        winio.u32.PostMessageW(hwnd, 0x10, 0, 0)  # WM_CLOSE
    end = time.monotonic() + 1.5
    while time.monotonic() < end and matching(cmd.text)[1]:
        time.sleep(0.1)
    for pid in matching(cmd.text)[1]:
        if h := _k32.OpenProcess(1, False, pid):  # PROCESS_TERMINATE
            _k32.TerminateProcess(h, 1)
            _k32.CloseHandle(h)
    time.sleep(0.2)
    if matching(cmd.text)[1]:
        raise ValueError(f"{_name(exe)} did not let itself be closed. It may run as administrator")
    return f"{_name(exe)} is closed."


ACTIONS = [
    Action("endapp", QUOTED.format("text"), 'endapp "name"                close a program completely, also one that is only in the tray', _say, _check, _end, look=True),
    Action("slow", "", "slow                         which programs use the memory and the processor", lambda c, doing=False: "Looking at what the PC is busy with" if doing else "Look at what the PC is busy with",
           lambda c: (ALLOW, ""), lambda c, a: report(), sure=True),
]
