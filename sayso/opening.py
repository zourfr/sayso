"""Tells the opening animation (ui/opening.cs, a process of its own) how far Sayso is, through named events."""
import ctypes
import sys

_k32 = ctypes.WinDLL("kernel32")
_k32.CreateEventW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_wchar_p]
_k32.CreateEventW.restype = ctypes.c_void_p
_k32.SetEvent.argtypes = [ctypes.c_void_p]
_k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
_open: dict[str, int] = {}  # held until Sayso ends, or an event set too early would be lost


def _event(name: str) -> int:
    if name not in _open:
        _open[name] = _k32.CreateEventW(None, True, False, "Local\\Sayso.Opening." + name)
    return _open[name]


def step(n: int) -> None:
    """1 settings read, 2 windows started, 3 ready, 4 it could not start."""
    if "--opening" in sys.argv:
        _k32.SetEvent(_event(str(n)))


def done() -> None:
    """Lets the animation end, and waits until the bar can take over. At most 2.5 seconds, and not at all when nothing was shown."""
    if "--opening" in sys.argv:
        step(3)
        if _k32.WaitForSingleObject(_event("shown"), 0) == 0:
            _k32.WaitForSingleObject(_event("over"), 2500)
