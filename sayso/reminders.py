"""Reminders at a time, and the word when a download is finished. They only ring while Sayso runs; a missed one rings at the next start.

Nothing here does a task by itself: a routine that was planned for a time waits until the user presses Start.
"""
from __future__ import annotations

import secrets
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

EVERY = {"daily": "every day", "weekdays": "every weekday", "weekly": "every week"}
MOST = 50
LATER = timedelta(minutes=10)
PARTS = (".crdownload", ".part", ".partial", ".opdownload", ".download")  # what browsers call a file that is still arriving


def now() -> datetime:
    return datetime.now().replace(microsecond=0)


def in_words(when: datetime, today: datetime) -> str:
    days = (when.date() - today.date()).days
    day = "Today" if days == 0 else "Tomorrow" if days == 1 else f"{when:%A}" if 1 < days < 7 else f"{when.day} {when:%b}"
    return f"{day} {when:%H:%M}"


def _next(when: datetime, every: str, after: datetime) -> datetime:
    """The first time of a repeating one that is still to come."""
    step = timedelta(days=7 if every == "weekly" else 1)
    while when <= after or every == "weekdays" and when.weekday() > 4:
        when += step
    return when


class Reminders:
    def __init__(self, saved, ring: Callable[[dict], None], changed: Callable[[], None] = lambda: None,
                 downloads: Callable[[], Path] = lambda: Path.home() / "Downloads") -> None:
        self.saved, self.ring, self.changed, self.downloads = saved, ring, changed, downloads
        self.lock = threading.RLock()
        self.ringing: dict[str, dict] = {}  # on the screen, waiting for an answer
        self.arriving: tuple[set[str], set[str]] | None = None  # files on their way, and all that were there before

    # -- the list
    def add(self, when: datetime, text: str, every: str = "", routine: str = "") -> dict:
        with self.lock:
            if every:
                when = _next(when, every, now())
            elif when <= now():
                raise ValueError(f"that time has passed: it is {now():%Y-%m-%d %H:%M} now")
            if len(self.saved["reminders"]) >= MOST:
                raise ValueError("there are too many reminders: remove some first")
            item = {"id": secrets.token_hex(4), "when": when.isoformat(timespec="minutes"), "text": text[:300], "every": every, "routine": routine}
            self._keep([*self.saved["reminders"], item])
            return item

    def remove(self, what: str) -> int:
        """By its id, by a part of its text, or "all". Says how many went."""
        with self.lock:
            hit = [r for r in self.saved["reminders"] if what == "all" or r["id"] == what or what.casefold() in (r["text"] + " " + r["routine"]).casefold()]
            if hit:
                self._keep([r for r in self.saved["reminders"] if r not in hit])
            return len(hit)

    def _keep(self, items: list[dict]) -> None:
        self.saved.set("reminders", sorted(items, key=lambda r: r["when"]))
        self.changed()

    def shown(self) -> list[dict]:
        with self.lock:
            return [{"id": r["id"], "text": r["text"] or r["routine"], "when": in_words(datetime.fromisoformat(r["when"]), now())
                     + (f", {EVERY[r['every']]}" if r["every"] else "")} for r in self.saved["reminders"] if r["id"] not in self.ringing]

    # -- when it is time
    def tick(self) -> None:
        """Called every second."""
        with self.lock:
            at = now()
            for r in list(self.saved["reminders"]):
                when = datetime.fromisoformat(r["when"])
                if when > at or r["id"] in self.ringing:
                    continue
                late = at - when > timedelta(minutes=2)
                if r["every"]:  # goes on by itself; what rings now is a copy that can be put off
                    self._keep([{**i, "when": _next(when, i["every"], at).isoformat(timespec="minutes")} if i["id"] == r["id"] else i
                                for i in self.saved["reminders"]])
                    r = {**r, "id": r["id"] + "-now", "every": ""}
                self.ringing[r["id"]] = r
                self.ring({**r, "when": ("Missed: " if late else "") + in_words(when, at)})
        self._look_for_downloads()

    def answer(self, id: str, what: str) -> None:
        """What the user pressed: done, later or start."""
        with self.lock:
            r = self.ringing.pop(id, None)
            if not r:
                return
            rest = [i for i in self.saved["reminders"] if i["id"] != id]
            if what == "later":
                rest.append({**r, "id": secrets.token_hex(4), "when": (now() + LATER).isoformat(timespec="minutes")})
            self._keep(rest)

    # -- downloads
    def _files(self) -> tuple[set[str], set[str]]:
        try:
            names = {p.name for p in self.downloads().iterdir() if p.is_file()}
        except OSError:
            names = set()
        parts = {n for n in names if n.lower().endswith(PARTS)}
        return parts, names - parts

    def watch_downloads(self) -> None:
        parts, others = self._files()
        if not parts:
            raise ValueError("nothing is being downloaded to the Downloads folder right now")
        with self.lock:
            self.arriving = (parts, others)

    def _look_for_downloads(self) -> None:
        if not self.arriving:
            return
        parts, others = self._files()
        if parts & self.arriving[0]:
            return
        new = sorted(others - self.arriving[1])
        self.arriving = None
        text = f"{new[0]} is downloaded." if len(new) == 1 else f"{len(new)} files are downloaded." if new else "The download stopped, and no new file is there."
        r = {"id": secrets.token_hex(4), "text": text, "every": "", "routine": ""}
        self.ringing[r["id"]] = {**r, "when": now().isoformat(timespec="minutes")}
        self.ring({**r, "when": "Download"})
