"""What Sayso puts on the screen itself: notes, timers, stopwatches, counters and drawings. The model changes them by name."""
from __future__ import annotations

import re
import threading
import time
from typing import Callable

NOTES, SHAPES = ("note", "timer", "stopwatch", "counter"), ("box", "circle", "arrow", "line")  # NOTES are on paper
# A running timer has "until", a running stopwatch "since" (both clock times). "held" is the seconds of a paused one.
_TIMES = ("until", "since", "held", "total", "value")  # what belongs to one kind only
KEPT = ("name", "kind", "text", "x", "y", "size", "color", "ink", "font", *_TIMES)  # after a restart
MOST = 30
_SIZES = {"small": (16, 3), "medium": (22, 5), "big": (40, 9), "large": (40, 9), "huge": (80, 16)}  # letters, lines
_COLORS = {  # behind a note, as a line
    "yellow": ("#FFE58A", "#FFC400"), "orange": ("#FFD0A0", "#FF8A2B"), "red": ("#FFB3AB", "#F0402F"),
    "pink": ("#FFCFDE", "#FF5C93"), "purple": ("#E0D2FF", "#8F5BFF"), "blue": ("#C8E0FF", "#2F7BF0"),
    "green": ("#CDF2C8", "#27A844"), "white": ("#FFFFFF", "#FFFFFF"), "gray": ("#DDE3EC", "#8B97A8"),
    "grey": ("#DDE3EC", "#8B97A8"), "black": ("#1B2230", "#1B2230"), "none": ("none", "#FFC400")}
_FONTS = ("plain", "serif", "hand", "mono")


def _color(name: str, line: bool) -> str:
    name = name.lower()
    if name in _COLORS:
        return _COLORS[name][line]
    if re.fullmatch(r"#[0-9a-f]{6}", name):
        return name
    raise ValueError(f"unknown color {name!r}: use {', '.join(_COLORS)} or #RRGGBB")


def readable_on(color: str) -> str:
    """Dark or white letters, whichever can be read on this color."""
    if color == "none":
        return "#FFFFFF"
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    return "#1B2230" if 0.299 * r + 0.587 * g + 0.114 * b > 140 else "#FFFFFF"


def _options(options: dict[str, str], line: bool) -> dict:
    new: dict = {}
    for key, value in options.items():
        if key == "size":
            size = _SIZES[value.lower()][line] if value.lower() in _SIZES else int(value) if value.isdigit() else 0
            if not size:
                raise ValueError("size is small, medium, big, huge or a number")
            new["size"] = min(max(size, 1 if line else 10), 40 if line else 200)
        elif key in ("color", "ink"):
            new[key] = _color(value, line or key == "ink")
        elif key == "font":
            if value.lower() not in _FONTS:
                raise ValueError(f"font is {', '.join(_FONTS)}")
            new["font"] = value.lower()
        elif key == "seconds":
            if not value.isdigit() or not 0 < int(value) <= 86400:
                raise ValueError("seconds is a number from 1 to 86400")
            new["until"], new["total"] = time.time() + int(value), int(value)
        elif key == "value":
            if not value.isdigit() or int(value) > 999999:
                raise ValueError("value is a number from 0 to 999999")
            new["value"] = int(value)
        else:
            raise ValueError(f"unknown option {key!r}")
    return new


def _left(item: dict) -> float:
    """Seconds left on a timer, or seconds counted by a stopwatch."""
    if "held" in item:
        return item["held"]
    return max(0, item["until"] - time.time() if "until" in item else time.time() - item["since"])


def _complete(item: dict) -> None:
    """Fills in what a kind counts with."""
    kind = item["kind"]
    if kind == "timer":
        item.setdefault("total", max(1, round(_left(item))))
    elif kind == "stopwatch" and "held" not in item:
        item.setdefault("since", time.time())
    elif kind == "counter":
        item.setdefault("value", 0)


class Board:
    """The list is here, the windows are in board.cs. Both sides can change an item, so each change is told to the other."""

    def __init__(self, send: Callable, saved) -> None:
        self.send, self.saved, self.lock = send, saved, threading.RLock()
        self.items: dict[str, dict] = {}
        for i in saved["board"]:
            # a timer that ran out while Sayso was closed stays gone
            if i.get("kind") in NOTES and (i["kind"] != "timer" or "held" in i or i.get("until", 0) > time.time()):
                item = self.items[i["name"]] = {k: i[k] for k in KEPT if k in i}
                _complete(item)

    def restore(self) -> None:
        with self.lock:
            for item in self.items.values():
                self._show(item)

    def _show(self, item: dict) -> None:
        more = {k: v for k, v in item.items() if k not in ("until", "since", "held", "w", "h")}
        left = round(_left(item), 2) if item["kind"] in ("timer", "stopwatch") else 0
        self.send("board", **more, left=left, paused="held" in item)

    def _save(self) -> None:
        self.saved.set("board", [{k: i[k] for k in KEPT if k in i} for i in self.items.values() if i["kind"] in NOTES])

    def draw(self, name: str, kind: str, text: str, options: dict[str, str], points: list[tuple[int, int]],
             screen: tuple[int, int, int, int]) -> None:
        """Puts something new on the screen, or changes the one with this name. What is not given stays as it is."""
        with self.lock:
            name = name.casefold()
            old = self.items.get(name)
            kind = kind or (old["kind"] if old else "note")
            line = kind in SHAPES
            if old and (old["kind"] in SHAPES) != line:
                old = None  # a note cannot turn into an arrow, so this one takes its place
            if not old and len(self.items) >= MOST:
                raise ValueError("the screen is full: erase something first")
            item = dict(old or {"size": 5 if line else 22, "color": _color("orange" if line else "yellow", line), "font": "plain"})
            if "seconds" in options and kind != "timer":
                raise ValueError("only a timer has seconds")
            if "value" in options and kind != "counter":
                raise ValueError("only a counter has a value")
            if old and old["kind"] != kind:
                for key in _TIMES:
                    item.pop(key, None)
            item.update(_options(options, line), name=name, kind=kind)
            if "seconds" in options:
                item.pop("held", None)  # new seconds start it
            if text:
                item["text"] = text
            item.setdefault("text", "")
            if "ink" not in options and ("color" in options or "ink" not in item):
                item["ink"] = readable_on(item["color"])
            if points:
                item["x"], item["y"] = points[0]
            if line:
                if points and len(points) < 2 and not old:
                    raise ValueError(f"a new {kind} needs two points: X1 Y1 X2 Y2")
                if len(points) == 2:
                    item["x2"], item["y2"] = points[1]
                elif points:  # moved as it is
                    item["x2"], item["y2"] = old["x2"] + item["x"] - old["x"], old["y2"] + item["y"] - old["y"]
                elif not old:
                    raise ValueError(f"a new {kind} needs two points: X1 Y1 X2 Y2")
            elif kind == "timer" and "until" not in item and "held" not in item:
                raise ValueError("a new timer needs seconds=N")
            elif kind == "note" and not item["text"]:
                raise ValueError(f"nothing called {name!r} is on the screen. A new note needs a \"text\"")
            _complete(item)
            item["screen"] = list(screen)
            self.items[name] = item
            self._show(item)
            self._save()

    def erase(self, name: str) -> None:
        with self.lock:
            name = name.casefold()
            if name != "all" and name not in self.items:
                raise ValueError(f"nothing called {name!r} is on the screen")
            for n in list(self.items) if name == "all" else [name]:
                del self.items[n]
                self.send("unboard", name=n)
            self._save()

    def on(self, m: dict) -> None:
        """The user moved, resized, ticked or closed something, or pressed one of its buttons."""
        with self.lock:
            if m.get("gone"):
                if not m["name"]:
                    self.erase("all")
                elif self.items.pop(m["name"], None):
                    self._save()
                return
            item = self.items.get(m["name"])
            if item and m.get("do"):
                self._press(item, m["do"])
                self._show(item)
                self._save()
            elif item:
                item.update({k: m[k] for k in ("x", "y", "w", "h", "size", "text") if k in m})
                self._save()

    def _press(self, item: dict, button: str) -> None:
        kind, now = item["kind"], time.time()
        if kind == "counter" and button in ("less", "plus"):
            item["value"] = min(max(item["value"] + (1 if button == "plus" else -1), 0), 999999)
        elif kind == "stopwatch" and button == "zero":
            item["held" if "held" in item else "since"] = 0 if "held" in item else now
        elif kind == "timer" and button == "more":
            if "held" in item:
                item["held"] += 60
                item["total"] += 60
            elif item["until"] > now:
                item["until"] += 60
                item["total"] += 60
            else:  # it has rung: one more minute from now
                item["until"], item["total"] = now + 60, 60
        elif kind in ("timer", "stopwatch") and button == "pause":
            if "held" in item:
                held = item.pop("held")
                item["until" if kind == "timer" else "since"] = now + held if kind == "timer" else now - held
            elif kind == "stopwatch" or item["until"] > now:  # a timer that has rung has nothing to pause
                item["held"] = _left(item)
                item.pop("until" if kind == "timer" else "since")

    def told(self, screen: tuple[int, int, int, int]) -> list[str]:
        """A line for each item, for the model."""
        left, top, right, bottom = screen
        with self.lock:
            rows = []
            for i in self.items.values():
                keys = [("x", "y"), ("x2", "y2")] if i["kind"] in SHAPES else [("x", "y")]
                spots = [f"{(i[a] - left) * 1000 // (right - left)} {(i[b] - top) * 1000 // (bottom - top)}" for a, b in keys if a in i]
                if any(int(n) < 0 or int(n) > 1000 for s in spots for n in s.split()):
                    spots = ["(on another display)"]
                size = f" ({i['w'] * 1000 // (right - left)} wide, {i['h'] * 1000 // (bottom - top)} high)" if "w" in i else ""
                state = f" value={i['value']}" if i["kind"] == "counter" else ""
                if i["kind"] in ("timer", "stopwatch"):
                    state = f" {'seconds' if i['kind'] == 'timer' else 'elapsed'}={round(_left(i))}" + (" paused" if "held" in i else "")
                text = i["text"][:400].replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
                rows.append(f"{i['name']} {i['kind']} {' '.join(spots)}{size} size={i['size']} color={i['color']}"
                            f" ink={i['ink']} font={i['font']}{state} \"{text}\"")
            return rows
