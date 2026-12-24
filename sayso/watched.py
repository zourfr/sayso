"""Learn by watching: the user does a task once and gets it back as plain sentences for a routine.

No keyboard or mouse hook and no key logging: one thread, only while watching, asks whether the left button is down,
reads what is under the mouse, and reads the value of a text field that was clicked. Nothing is saved here.
"""
from __future__ import annotations

import ctypes
import re
import threading
import time

from . import extras, safety, winio  # noqa: F401 (extras first: do_text cannot be imported before it)
from . import do_text

MOST_STEPS, LONGEST, PACE = 40, 600.0, 1 / 30
_SHELL = {"searchhost.exe", "searchapp.exe", "startmenuexperiencehost.exe", "shellexperiencehost.exe"}
_APPS = {"msedge": "Edge", "winword": "Word", "powerpnt": "PowerPoint", "explorer": "File Explorer", "code": "VS Code",
         "windowsterminal": "Terminal", "calculatorapp": "Calculator", "olk": "Outlook", "mspaint": "Paint"}
_START = r"(watch (me( do (this|that|it))?|and learn)|(watch and )?learn (this|that|it )?by watching( me)?|learn (this|that) by watching me)"
_STOP = r"((i'?m |i am |we'?re )?done|stop (watching|learning)|that'?s (it|all)|finished?)"
_CANCEL = r"(forget (it|that)|cancel( that| watching)?|never ?mind|discard( it)?)"


def asked(words: str, watching: bool = False) -> str:
    """"start", "stop", "cancel" or ""; the last two only while watching."""
    said = " ".join(words.replace("’", "'").casefold().split()).strip(" .!?,")
    said = re.sub(r"^((hey |ok(ay)? )?sayso,? |ok(ay)?,? |please,? |now,? |can you |could you )+|,? (please|now|sayso)$", "", said)
    for kind, words_for in (("stop", _STOP), ("cancel", _CANCEL)) if watching else (("start", _START),):
        if re.fullmatch(words_for, said):
            return kind
    return ""


def _down() -> bool:
    swapped = ctypes.windll.user32.GetSystemMetrics(23)  # then the main button is the right one
    return bool(winio.u32.GetAsyncKeyState(2 if swapped else 1) & 0x8000)


def _window(hwnd: int) -> tuple[str, str, bool]:
    return winio.window_exe(hwnd), winio.window_title(hwnd), winio.is_ours(hwnd)


def _plain(text: str) -> str:
    """One line, with nothing that would read as a blank or close the quotes."""
    return " ".join(text.split()).translate(str.maketrans('{}“”"', "()'''"))


def _app(exe: str, title: str) -> str:
    stem = exe.removesuffix(".exe")
    if stem == "applicationframehost":  # store apps: only the title says which
        return _plain(title.split(" - ")[-1])[:40] or "the app"
    return _APPS.get(stem, stem[:1].upper() + stem[1:]) or "the app"


def _shell(exe: str, title: str) -> bool:
    """The taskbar, desktop, Start and search: only the way to an app."""
    return exe in _SHELL or exe == "explorer.exe" and title in ("", "Program Manager", "Task Switching", "Search")


class Watched:
    def __init__(self, controls, down=_down, cursor=winio.Hands.cursor, at=winio.root_at, front=winio.foreground,
                 window=_window, clock=time.monotonic) -> None:
        self.controls, self.down, self.cursor, self.at, self.front = controls, down, cursor, at, front
        self.window, self.clock = window, clock
        self.active, self.left_out, self._thread, self._done = False, 0, None, threading.Event()
        self._reset()

    def _reset(self) -> None:
        self._steps: list[list] = []  # [sentence, way there only, what was clicked]
        self._field: dict | None = None
        self._app, self._seen, self._new, self._same, self._blanks = "", set(), None, 0, 0
        self._was, self._last_click, self._read_at, self.left_out = True, ("", -9.0), 0.0, 0
        self._began = self.clock()
        self._first = self.front()

    def start(self, ready=None) -> None:
        """ready() is called once the screen reader has started and clicks count."""
        if self.active:
            return
        self.active = True
        self._done = threading.Event()
        self._reset()
        self._thread = threading.Thread(target=self._run, args=(self._done, ready), daemon=True)
        self._thread.start()

    def stop(self) -> list[str]:
        self._done.set()
        if self._thread:
            self._thread.join(10)
        if not (self._thread and self._thread.is_alive()):
            self._flush()
        self.active = False
        return [s[0] for s in self._steps[:MOST_STEPS]]

    def cancel(self) -> None:
        self.stop()
        self._reset()

    def _run(self, done: threading.Event, ready) -> None:
        try:
            self.controls.at(-1, -1)  # the first question loads the reader, which takes seconds
            self._began, self._first = self.clock(), self.front()
            if ready and not done.is_set():
                ready()
            while not done.is_set() and self.clock() - self._began < LONGEST and len(self._steps) < MOST_STEPS:
                self._tick()
                done.wait(PACE)
        finally:
            self._flush()

    def _tick(self) -> None:
        down = self.down()
        if down and not self._was:
            self._press(*self.cursor())
        self._was = down
        hwnd = self.front()
        if hwnd and hwnd != self._first:  # the app in front changed, by mouse or keyboard
            self._same = self._same + 1 if hwnd == self._new else 1
            self._new = hwnd
            if self._same == 5:
                exe, title, ours = self.window(hwnd)
                if not (ours or _shell(exe, title) or safety.sealed(exe, title)):
                    self._go(exe, title)
                    self._first = hwnd
        if self._field and self.clock() - self._read_at >= 0.4:
            self._look()

    def _go(self, exe: str, title: str) -> None:
        name = _app(exe, title)
        if name == self._app:
            return
        self._flush()
        while self._steps and self._steps[-1][1]:  # how one got there does not matter
            self._steps.pop()
        self._steps.append([f"{'Switch to' if name in self._seen else 'Open'} {name}.", False, ""])
        self._app = name
        self._seen.add(name)

    def _press(self, x: int, y: int) -> None:
        hwnd = self.at(x, y)
        if not hwnd:
            return
        exe, title, ours = self.window(hwnd)
        if ours or exe in winio.PASSWORD_MANAGERS or safety.sealed(exe, title):
            return  # not even read
        self._look()  # what the field holds before this click changes anything
        e = self.controls.at(x, y) or {}
        field, place = self._field, (e.get("x"), e.get("y"), e.get("role"))
        if field and field["place"] == place and field["hwnd"] == hwnd:
            return
        self._flush()
        shell, name = _shell(exe, title), _plain(e.get("name", ""))[:60]
        if not shell:
            self._go(exe, title)
            self._first = hwnd
        app = _app(exe, title)
        typing = safety.is_field(e, exe)
        if name and (do_text._secret("", name) or safety.orders(name)):
            name = ""
        where = f"“{name}”" if name else "the text box" if typing or e.get("password") else ""
        if not where:
            self.left_out += 1
            return
        now = self.clock()
        double = self._last_click[0] == (app, where) and now - self._last_click[1] < 0.6 and self._steps
        self._last_click = (app, where), now
        if double:
            self._steps[-1][0] = f"In {app}, double-click {where}."
        elif not self._steps or self._steps[-1][2] != where or self._steps[-1][0] != f"In {app}, click {where}.":
            self._steps.append([f"In {app}, click {where}.", shell, where])
        if e.get("password"):
            self._steps.append([f"In {app}, let me type the password myself in {where}.", shell, ""])
        elif typing:
            value = e.get("value", "")
            self._field = {"place": place, "hwnd": hwnd, "app": app, "where": where, "shell": shell, "name": name,
                           "old": value, "new": value, "document": e.get("role") == "Document",
                           "money": bool(safety.money(exe, title))}
            self._read_at = now

    def _look(self) -> None:
        if not self._field:
            return
        self._read_at = self.clock()
        value = self.controls.held()
        if value:  # an empty field may just have been sent: keep what was there
            self._field["new"] = value

    def _flush(self) -> None:
        """Notes what was typed into the last clicked field, and lets go of it."""
        self._look()
        f, self._field = self._field, None
        if not f:
            return
        old, new = f["old"], f["new"]
        if new == old or old.startswith(new):
            return
        added = new[len(old):] if new.startswith(old) else new
        hidden = (f["money"] or len(added) > 200 or f["document"] and not new.startswith(old)
                  or re.fullmatch(r"[\d \-]{6,}", added.strip())
                  or do_text._secret(f["name"], added.strip()) or do_text._secret("", new.strip()))
        if hidden:
            self._blanks += 1
            text = "{your text%s}" % (f" {self._blanks}" if self._blanks > 1 else "")
        else:
            text = _plain(added)
        if not text:
            return
        step = [f"In {f['app']}, type “{text}” in {f['where']}.", f["shell"], ""]
        if self._steps and self._steps[-1][0] == f"In {f['app']}, click {f['where']}.":
            self._steps[-1] = step  # typing there says the click too
        else:
            self._steps.append(step)


def split_name(words: str) -> tuple[str, str]:
    """"I'm done, call it morning setup" -> ("I'm done", "morning setup")."""
    m = re.match(r"(.*?)[,.]?\s+(?:and )?(?:call|name|save) (?:it|this)(?: as)? (.+?)[ .!]*$", words, re.I)
    return (m[1], m[2]) if m else (words, "")


def name_of(steps: list[str], taken: list[str]) -> str:
    """A short name from the apps used, never one that would replace a routine already there."""
    apps = [m[1] for s in steps if (m := re.match(r"(?:Open|Switch to) (.+)\.$", s))]
    base = name = f"My {' and '.join(list(dict.fromkeys(apps))[:2]) or 'watched'} routine"[:55]
    used, n = {t.casefold() for t in taken}, 1
    while name.casefold() in used:
        n += 1
        name = f"{base} {n}"
    return name


def as_task(steps: list[str]) -> str:
    """The steps as one routine task of at most 2000 letters, cut only between steps."""
    task = "Do these steps in order:"
    for n, step in enumerate(steps, 1):
        line = f"\n{n}. {step}"
        if len(task) + len(line) > 2000:
            break
        task += line
    return task if steps else ""
