"""Takes back what a task changed: files, open windows, sound, brightness, dark mode and reminders.

It asks no AI. What happened inside other apps can't be taken back from here, and the answer says so.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Callable

from . import extras  # first: it loads the do_ files
from . import do_files

SOON = 600  # seconds in which a bare "undo" still means Sayso's work and not something in the user's own app
MOST = 10  # tasks that are remembered. Only in memory: a restart forgets them
LAST = "Undo the last task"  # what the button says
_IN_APPS = {"click", "type", "press", "drag"}
_ASKED = re.compile(r"(?:undo|revert)(?: (?:that|it|this|everything|(?:the |my |your )?last (?:task|thing|one|change)|what you (?:just )?did))?"
                    r"|(?:take|put|change) (?:that|it|this|them|everything) back(?: (?:where|how|the way) (?:it|they) (?:was|were))?", re.I)
_POLITE = re.compile(r"^(?:please |can you |could you |hey sayso,? |oh |no,? |wait,? )+|(?: please| now| again)+$", re.I)


@dataclass
class Setting:
    says: str  # what is true again afterwards
    back: Callable[[], object]
    same: Callable[[], bool] | None  # False when the user changed it themself since


@dataclass
class Task:
    before: list = field(default_factory=list)  # the file changes from earlier tasks
    settings: dict = field(default_factory=dict)
    files: list = field(default_factory=list)
    in_apps: bool = False
    ended: float = 0.0


_now: Task | None = None
_done: list[Task] = []
_clear = False  # the newest thing Sayso did is on top of _done, and not something inside an app


def begin() -> None:
    global _now
    _now = Task(before=list(do_files.JOURNAL))


def keep(key, says: str, back: Callable[[], object], same: Callable[[], bool] | None = None) -> None:
    """Called after a change. How it was before the task is what counts, however often the task changes it."""
    if _now is None:
        return
    old = _now.settings.pop(key, None)
    _now.settings[key] = Setting(old.says if old else says, old.back if old else back, same)


def end(verbs: list[str]) -> bool:
    """Whether the task that ends here can be taken back."""
    global _now, _clear
    task, _now = _now, None
    if task is None:
        return False
    task.files = [e for e in do_files.JOURNAL if not any(e is b for b in task.before)]
    task.before, task.in_apps, task.ended = [], bool(_IN_APPS & set(verbs)), time.monotonic()
    if task.files or task.settings:
        _done.append(task)
        del _done[:-MOST]
        _clear = True
        return True
    if task.in_apps:
        _clear = False
    return False


def asked(words: str) -> bool:
    """Whether these words mean the last task. "Undo" after typing in an app means that app, so the model gets it."""
    words = " ".join(words.split()).strip(" .!")
    if words == LAST:
        return bool(_done)
    return bool(_done and _clear and time.monotonic() - _done[-1].ended < SOON and _ASKED.fullmatch(_POLITE.sub("", words)))


def about() -> str:
    """What taking it back would do, for the question in "Always ask"."""
    task = _done[-1]
    n = len(task.files)
    return " and ".join(p for p in (f"{n} change{'s' * (n != 1)} to files" if n else "",
                                    f"{len(task.settings)} other change{'s' * (len(task.settings) != 1)}" if task.settings else "") if p)


def take_back() -> str:
    if not _done:
        return "There is nothing left to take back."
    task = _done.pop()
    good, stays = [], []
    for entry in reversed(task.files):
        if not any(entry is e for e in do_files.JOURNAL):
            continue  # the model took this one back already
        try:
            good.append(do_files.put_back(entry))
        except (ValueError, OSError) as exc:
            stays.append((getattr(exc, "strerror", None) or str(exc)).split(": choose")[0])
    for s in reversed(task.settings.values()):
        try:
            if s.same and not s.same():
                stays.append("you changed it since: " + s.says.replace(" again", " before"))
            else:
                s.back()
                good.append(s.says)
        except (ValueError, OSError) as exc:
            stays.append(str(exc))
    text = _listed("Taken back:", good) if good else "I couldn't take that back."
    if stays:
        text += "\n\n" + _listed("This stays as it is:", stays)
    if task.in_apps:
        text += "\n\nWhat I clicked or typed inside apps stays."
    return text


def _listed(title: str, lines: list[str]) -> str:
    more = len(lines) - 6
    lines = [x[:1].upper() + x[1:] for x in (lines if more <= 1 else lines[:6])]
    return "\n".join([title, *lines, *([f"and {more} more"] if more > 1 else [])])
