"""The microphone, through Windows' waveIn, and cutting speech into phrases at the pauses."""
from __future__ import annotations

import array
import ctypes
import io
import re
import time
import wave
from ctypes import wintypes

RATE = 16000
SILENT = 8  # loudness below this is no sound at all: a muted or idle microphone, not a quiet room
# These are made by programs, and send pure silence while their program is not running.
_MADE_UP = re.compile(r"voicemod|voicemeeter|virtual|vb-audio|\bcable\b|krisp|droidcam|steam streaming", re.I)
_mm = ctypes.WinDLL("winmm")


class _Format(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("tag", wintypes.WORD), ("channels", wintypes.WORD), ("rate", wintypes.DWORD),
                ("bytes_per_second", wintypes.DWORD), ("align", wintypes.WORD), ("bits", wintypes.WORD),
                ("extra", wintypes.WORD)]


class _Header(ctypes.Structure):
    _fields_ = [("data", ctypes.c_void_p), ("size", wintypes.DWORD), ("recorded", wintypes.DWORD),
                ("user", ctypes.c_void_p), ("flags", wintypes.DWORD), ("loops", wintypes.DWORD),
                ("next", ctypes.c_void_p), ("reserved", ctypes.c_void_p)]


_mm.waveInOpen.argtypes = [ctypes.POINTER(wintypes.HANDLE), wintypes.UINT, ctypes.POINTER(_Format), ctypes.c_void_p,
                           ctypes.c_void_p, wintypes.DWORD]
for _name in ("waveInStart", "waveInStop", "waveInReset", "waveInClose"):
    getattr(_mm, _name).argtypes = [wintypes.HANDLE]
for _name in ("waveInPrepareHeader", "waveInUnprepareHeader", "waveInAddBuffer"):
    getattr(_mm, _name).argtypes = [wintypes.HANDLE, ctypes.POINTER(_Header), wintypes.UINT]


class _Caps(ctypes.Structure):
    _fields_ = [("maker", wintypes.WORD), ("product", wintypes.WORD), ("version", wintypes.UINT),
                ("name", wintypes.WCHAR * 32), ("formats", wintypes.DWORD), ("channels", wintypes.WORD),
                ("reserved", wintypes.WORD)]


_mm.waveInGetDevCapsW.argtypes = [ctypes.c_size_t, ctypes.POINTER(_Caps), wintypes.UINT]
_mm.waveInMessage.argtypes = [ctypes.c_void_p, wintypes.UINT, ctypes.c_void_p, ctypes.c_void_p]


def microphones() -> list[str]:
    """Their names, the one Windows uses by default first. Windows cuts them off after 31 letters."""
    names = []
    for i in range(_mm.waveInGetNumDevs()):
        caps = _Caps()
        names.append("" if _mm.waveInGetDevCapsW(i, ctypes.byref(caps), ctypes.sizeof(caps)) else caps.name)
    first, flags = wintypes.DWORD(), wintypes.DWORD()
    asked = _mm.waveInMessage(ctypes.c_void_p(-1), 0x2015, ctypes.byref(first), ctypes.byref(flags))
    if not asked and first.value < len(names):
        names.insert(0, names.pop(first.value))
    return [n for n in names if n]


def _number(name: str) -> int:
    for i in range(_mm.waveInGetNumDevs()):
        caps = _Caps()
        if not _mm.waveInGetDevCapsW(i, ctypes.byref(caps), ctypes.sizeof(caps)) and caps.name == name:
            return i
    return 0xFFFFFFFF  # whatever Windows uses


def _check(code: int) -> None:
    if code:
        buf = ctypes.create_unicode_buffer(256)
        _mm.waveInGetErrorTextW(code, buf, 256)
        raise OSError(buf.value or "The microphone is not available.")


def loudness(pcm: bytes) -> float:
    """Average level of 16-bit sound, 0 to 32767."""
    samples = array.array("h", pcm[:len(pcm) // 2 * 2])
    return (sum(s * s for s in samples) / len(samples)) ** 0.5 if samples else 0.0


def to_wav(pcm: bytes) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm)
    return out.getvalue()


class _Input:
    """One microphone."""

    def __init__(self, name: str = "") -> None:
        self.name = name

    def start(self) -> None:
        self._handle = wintypes.HANDLE()
        fmt = _Format(1, 1, RATE, RATE * 2, 2, 16, 0)
        _check(_mm.waveInOpen(ctypes.byref(self._handle), _number(self.name), ctypes.byref(fmt), None, None, 0))
        self._space = [ctypes.create_string_buffer(RATE // 5) for _ in range(20)]  # 20 pieces of 0.1 s
        self._headers = [_Header(data=ctypes.addressof(b), size=len(b)) for b in self._space]
        self._turn = 0
        try:
            for h in self._headers:
                _check(_mm.waveInPrepareHeader(self._handle, ctypes.byref(h), ctypes.sizeof(h)))
                _check(_mm.waveInAddBuffer(self._handle, ctypes.byref(h), ctypes.sizeof(h)))
            _check(_mm.waveInStart(self._handle))
        except OSError:
            self._close()
            raise

    def read(self, again: bool = True) -> bytes:
        """The sound that arrived since the last read."""
        got = b""
        for _ in self._headers:
            h = self._headers[self._turn]
            if not h.flags & 1:
                break
            got += self._space[self._turn].raw[:h.recorded]
            h.flags &= ~1
            h.recorded = 0
            if again:
                _check(_mm.waveInAddBuffer(self._handle, ctypes.byref(h), ctypes.sizeof(h)))
            self._turn = (self._turn + 1) % len(self._headers)
        return got

    def stop(self) -> bytes:
        _mm.waveInReset(self._handle)  # hands back the piece that was still filling
        rest = self.read(again=False)
        self._close()
        return rest

    def _close(self) -> None:
        _mm.waveInReset(self._handle)
        for h in self._headers:
            _mm.waveInUnprepareHeader(self._handle, ctypes.byref(h), ctypes.sizeof(h))
        _mm.waveInClose(self._handle)


class Microphone:
    """The chosen microphone, or else the first one that sends any sound, starting with the one Windows uses.

    Sound stays in memory. Use from one thread: start, read often, stop.
    """

    def __init__(self, chosen: str = "") -> None:
        self.chosen = chosen
        self.awake = False  # sound is arriving, even if it is only silence
        self.name = ""  # the one in use

    def start(self) -> None:
        names = microphones() or [""]
        if self.chosen in names:
            names = [self.chosen]
        first, *others = names
        others.sort(key=lambda n: (bool(_MADE_UP.search(n)), "headset" in n.casefold()))
        self._waiting = [first, *others]
        self._open: list[tuple[_Input, bytearray]] = []
        self._used: _Input | None = None
        self._out = bytearray()
        self._add()
        # Opened together, so that the first words are not lost when the made-up one turns out to be silent.
        if _MADE_UP.search(self.name) and others:
            self._add()
        self._began = self._added = time.monotonic()

    def _take_over(self, one: _Input, sound: bytearray) -> None:
        self._waiting, self._open, self._used, self._out = [], [(one, sound)], one, sound
        self.name, self.awake, self._began = one.name, True, time.monotonic()

    def _add(self) -> None:
        """Opens the next microphone that can be opened. An error only when there is none at all."""
        while self._waiting:
            one = _Input(self._waiting.pop(0))
            try:
                one.start()
            except OSError:
                if not self._waiting and not self._open:
                    raise
                continue
            self._open.append((one, bytearray()))
            self.name = self._open[0][0].name
            return

    def _use(self, one: _Input, sound: bytearray) -> None:
        self._used, self.name, self._out = one, one.name, sound
        for other, _ in self._open:
            if other is not one:
                other.stop()
        self._open = [(one, sound)]

    def read(self) -> bytes:
        """The next piece of sound. Nothing while no microphone has sent any."""
        now = time.monotonic()
        for n, (one, sound) in enumerate(list(self._open)):
            new = one.read()
            self.awake = self.awake or bool(new)
            sound += new
            # The first one gets half a second to wake up before another one counts.
            if not self._used and loudness(new) > SILENT and (n == 0 or now - self._began > 0.5):
                self._use(one, sound)
                break
        if not self._used:
            if self._waiting and now - self._added > 0.5:
                self._added = now
                self._add()
            return b""
        piece = bytes(self._out[:RATE * 2 // 5])  # 0.2 s at most, so that pauses in what waited are still noticed
        del self._out[:len(piece)]
        return piece

    def stop(self) -> bytes:
        rest = b""
        for one, sound in self._open:
            sound += one.stop()
            if one is self._used or not self._used and not rest and loudness(sound) > SILENT:
                rest = bytes(sound)
        self._open = []
        return rest


class Ready:
    """Keeps the microphone on with the last half second of sound, so that no first word is lost. Only when the user chose that.

    The sound is in memory and is thrown away again and again. Use from the thread that records.
    """
    KEEP = RATE  # half a second, in bytes

    def __init__(self) -> None:
        self._one: _Input | None = None
        self._again = self._heard = 0.0

    def keep(self, on: bool, chosen: str = "") -> None:
        """Called again and again: turns it on or off, follows another choice of microphone, and starts anew after an error."""
        now = time.monotonic()
        if self._one and (not on or chosen != self._chosen or now - self._heard > 3):  # nothing for 3 s: it was unplugged, or the PC slept
            self.close()
        if not on or now < self._again:
            return
        try:
            if not self._one:
                names = microphones()
                one = _Input(chosen if chosen in names else names[0] if names else "")
                one.start()
                self._one, self._chosen, self._sound, self._heard, self._loud = one, chosen, bytearray(), now, False
            new = self._one.read()
        except OSError:
            self.close()
            self._again = now + 10
            return
        if new:
            self._heard, self._loud = now, self._loud or loudness(new) > SILENT
            self._sound += new
            del self._sound[:-self.KEEP]

    def take(self) -> Microphone | None:
        """The microphone that is on already, with what it heard just now. None when it is off, or has never sent any sound."""
        if not self._one or not self._loud:
            self.close()
            return None
        mic, one, self._one = Microphone(self._chosen), self._one, None
        mic._take_over(one, self._sound)
        return mic

    def close(self) -> None:
        one, self._one = self._one, None
        if one:
            try:
                one.stop()
            except OSError:
                pass


def clearness(pcm: bytes) -> float:
    """How far the voice stands out from the room: its loud moments against the quiet ones. 0 when nobody can be heard."""
    level = sorted(v for i in range(0, len(pcm), RATE // 5) if (v := loudness(pcm[i:i + RATE // 5])) > 0)
    return level[len(level) * 9 // 10] / max(level[len(level) // 10], 15.0) if level and level[len(level) * 9 // 10] > 220 else 0.0


class Others:
    """The other real microphones, listening to the same sentence, to see which one hears the user best."""

    def __init__(self, besides: str) -> None:
        self._open: list[tuple[_Input, bytearray]] = []
        for name in [n for n in microphones() if n != besides and not _MADE_UP.search(n)][:3]:
            one = _Input(name)
            try:
                one.start()
            except OSError:
                continue
            self._open.append((one, bytearray()))

    def read(self) -> None:
        for one, sound in self._open:
            sound += one.read()

    def stop(self) -> dict[str, float]:
        """How clear the voice was in each."""
        for one, sound in self._open:
            sound += one.stop()
        heard, self._open = {one.name: clearness(bytes(sound)) for one, sound in self._open}, []
        return heard


class Phrases:
    """Gives back each phrase when the speaker pauses, so words can appear while they still talk."""

    def __init__(self, pause: float = 0.7, shortest: float = 0.6) -> None:
        self.pause, self.shortest = pause, shortest
        self.level = self._peak = self._last = 0.0
        self._floor = 32767.0  # the room's steady noise: the quietest moment so far
        self._sound, self._quiet, self._spoken = b"", 0.0, 0.0
        self.silence = 0.0  # seconds since the last word. It stays 0 until somebody has spoken
        self._begun = False

    def feed(self, pcm: bytes) -> bytes:
        if not pcm:
            return b""
        self.level = loudness(pcm)
        seconds = len(pcm) / 2 / RATE
        # A click or a bump is one loud piece. It must not set the bar for the words after it.
        self._peak = max(self._peak * 0.995, min(self.level, self._last))
        self._last = self.level
        if self.level > 10:  # exact silence is a microphone starting up, not the room
            self._floor = min(self._floor, self.level)
        # Above the room's noise, so a noisy room still has pauses, but never above half the voice.
        speaking = self.level > max(220.0, self._peak * 0.12, min(self._floor * 2, self._peak * 0.5))
        self._quiet = 0.0 if speaking else self._quiet + seconds
        self._spoken += seconds if speaking else 0
        self._begun = self._begun or self._spoken >= 0.2  # not for a click
        self.silence = self.silence + seconds if self._begun and not speaking else 0.0
        self._sound += pcm
        if not self._spoken:
            self._sound = self._sound[-RATE:]  # keep half a second before the first word, not the silence
        if self._spoken >= self.shortest and self._quiet >= self.pause:
            return self.rest()
        return b""

    def rest(self) -> bytes:
        """What is left, or nothing if nobody spoke."""
        sound = self._sound if self._spoken >= 0.15 else b""
        self._sound, self._quiet, self._spoken = b"", 0.0, 0.0
        return sound
