"""Past tasks, so that "what did it say yesterday?" has an answer.

Kept only on this PC, in history.json, and only while the user wants it. Passwords, codes, card numbers and keys are
never written down.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
import unicodedata
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

from . import safety
from .do_text import _secret

MOST, ANSWER, STEPS, STEP = 300, 2000, 40, 200
LEFT_OUT = "(left out)"
_CODE = re.compile(r"\b(code|mã)\b\D{0,20}\d{3}", re.I)
_TYPES = re.compile(r"\b(type|typing|enter|fill|write|put|use|nhập|gõ|điền)\b|[:=]", re.I)


def _private(text: str) -> bool:
    """do_text's check, and what it misses in a sentence: "type hunter2 into the password box"."""
    text = safety.clean(text)
    if _secret("", text) or _CODE.search(text):
        return True
    if not (safety._SECRET.search(text) or safety._CARD_FIELD.search(text)):
        return False
    return bool(_TYPES.search(text) or re.search(r"\d{3}", text) or any(_secret("", w) for w in text.split()))


def _untyped(step: str) -> str:
    """Without what was typed: it may be anything, also a password that does not look like one."""
    if not step.startswith("Typing “"):
        return step
    where = re.fullmatch(r"Typing “.*”( in “[^“”]*”)", step, re.S)
    return "Typing" + (where[1] if where else "")


def _plain(text: str) -> str:
    """Without case and Vietnamese marks: "Hà Nội" is "ha noi"."""
    text = unicodedata.normalize("NFD", text.casefold()).replace("đ", "d")
    return "".join(c for c in text if not unicodedata.combining(c))


def _ago(when: datetime, now: datetime) -> str:
    minutes = int((now - when).total_seconds() // 60)
    if minutes < 1:
        return "Just now"
    if minutes < 60:
        return f"{minutes} minute{'s' * (minutes > 1)} ago"
    if when.date() == now.date():
        return f"Today {when:%H:%M}"
    if when.date() == now.date() - timedelta(days=1):
        return f"Yesterday {when:%H:%M}"
    return f"{when.day} {when:%B}" + f" {when.year}" * (when.year != now.year)


def _fits(e) -> bool:
    try:
        datetime.fromisoformat(e["when"]).replace(tzinfo=None)
        return (all(isinstance(e[k], str) for k in ("id", "task", "text", "how")) and isinstance(e["ok"], bool)
                and isinstance(e["steps"], list) and all(isinstance(s, str) for s in e["steps"]))
    except (TypeError, KeyError, ValueError):
        return False


class History:
    def __init__(self, folder: Path, on: Callable[[], bool]) -> None:
        self.file, self.on = folder / "history.json", on
        self._entries: list[dict] | None = None  # oldest first; read when first needed
        self._lock = threading.Lock()

    def _read(self) -> list[dict]:
        if self._entries is None:
            saved = []
            try:
                saved = json.loads(self.file.read_text(encoding="utf-8-sig"))
            except FileNotFoundError:
                pass
            except OSError as exc:
                logging.getLogger("sayso").warning("The history could not be read: %s", exc)
                return []  # another program has it open: the next look tries again
            except (ValueError, RecursionError) as exc:
                logging.getLogger("sayso").warning("The history was damaged and starts anew: %s", exc)
            self._entries = [e for e in saved if _fits(e)][-MOST:] if isinstance(saved, list) else []
        return self._entries

    def _save(self) -> None:
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            part = self.file.with_suffix(".new")
            part.write_text(json.dumps(self._entries, ensure_ascii=False), encoding="utf-8", errors="replace")
            for more in range(50, -1, -1):
                try:
                    part.replace(self.file)  # never leaves half a file behind
                    break
                except PermissionError:  # a virus scanner is reading it
                    if not more:
                        raise
                    time.sleep(0.02)
        except (OSError, ValueError) as exc:
            logging.getLogger("sayso").warning("The history could not be saved: %s", exc)

    def add(self, task: str, text: str, steps: list[str], ok: bool, how: str = "") -> None:
        if not self.on() or _private(task):
            return
        keep = lambda s, most: LEFT_OUT if _private(s) else s[:most]
        entry = {"id": uuid.uuid4().hex, "task": task[:2000], "text": keep(text, ANSWER),
                 "steps": [keep(_untyped(s), STEP) for s in steps[:STEPS]], "ok": bool(ok), "how": how[:40],
                 "when": datetime.now().isoformat(timespec="seconds")}
        with self._lock:
            before = self._read()
            if self._entries is not None:  # a file that can't be read right now is not written over
                self._entries = [*before, entry][-MOST:]
                self._save()

    def search(self, words: str = "", most: int = 30) -> list[dict]:
        """Newest first; every word has to be in the task, the answer or a step."""
        want, now, found = _plain(words).split(), datetime.now(), []
        with self._lock:
            entries = list(self._read())
        for e in reversed(entries):
            if len(found) >= most:
                break
            hay = _plain("\n".join([e["task"], e["text"], *e["steps"]])) if want else ""
            if all(w in hay for w in want):
                when = datetime.fromisoformat(e["when"]).replace(tzinfo=None)
                found.append({**e, "steps": list(e["steps"]), "ago": _ago(when, now)})
        return found

    def often(self, most: int = 40) -> list[str]:
        """What worked lately, the most frequent first."""
        if not self.on():
            return []
        with self._lock:
            tasks = [e["task"] for e in self._read()[-200:] if e["ok"]]
        count: dict[str, int] = {}
        for t in tasks:
            count[t] = count.get(t, 0) + 1
        return sorted(count, key=count.get, reverse=True)[:most]

    def habit(self, task: str, now: datetime) -> str:
        """"every weekday at 4 PM" when the user has asked for this around now on several of the last days, else ""."""
        if not self.on():
            return ""
        want, days, minute = _plain(task).strip(" .!?"), {}, now.hour * 60 + now.minute
        with self._lock:
            entries = list(self._read())
        for e in entries:
            when = datetime.fromisoformat(e["when"]).replace(tzinfo=None)
            at = when.hour * 60 + when.minute
            if e["ok"] and (now.date() - when.date()).days < 10 and abs(at - minute) <= 40 and _plain(e["task"]).strip(" .!?") == want:
                days.setdefault(when.date(), at)
        if len(days) < 4:
            return ""
        at = round(sorted(days.values())[len(days) // 2] / 15) * 15 % 1440
        often = "every day" if any(d.weekday() > 4 for d in days) else "every weekday"
        return f"{often} at {at // 60 % 12 or 12}{f':{at % 60:02}' if at % 60 else ''} {'AM' if at < 720 else 'PM'}"

    def remove(self, id: str) -> None:
        with self._lock:
            left = [e for e in self._read() if e["id"] != id]
            if self._entries is not None:
                self._entries = left
                self._save()

    def clear(self) -> None:
        with self._lock:
            self._entries = []
            try:
                for file in (self.file, self.file.with_suffix(".new")):
                    file.unlink(missing_ok=True)
            except OSError as exc:
                logging.getLogger("sayso").warning("The history could not be removed: %s", exc)
                self._save()  # empty it at least
