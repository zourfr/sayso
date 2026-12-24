"""Drawing when told: on a see-through sheet over the screen, or with the mouse in Paint. See ui/sketch.cs."""
from __future__ import annotations

import math
import re

from . import winio
from .extras import ALLOW, QUOTED, Action
from .quiet import NeedsMouse

STROKES, POINTS, LETTERS = 60, 600, 8000
COLOURS = {"black": "#1f1f1f", "white": "#ffffff", "red": "#e5484d", "orange": "#f76b15", "yellow": "#ffc53d", "green": "#30a46c",
           "blue": "#2f7ce0", "purple": "#8e4ec6", "pink": "#e93d82", "brown": "#a0704a", "grey": "#8b8d98", "gray": "#8b8d98"}
_TOKEN = re.compile(r"(#[0-9a-fA-F]{6}(?![0-9a-zA-Z])|[A-Za-z]+|-?(?:\d+(?:\.\d*)?|\.\d+))|[\s,:]+|(.)", re.S)
_TAKES = {"M": 2, "L": 2, "Q": 4, "C": 6, "Z": 0, "circle": 3, "ellipse": 4, "line": 4}
_NOT_PAINT = ("Button", "SplitButton", "MenuItem", "TabItem", "ComboBox", "CheckBox", "RadioButton", "ListItem", "Edit")


def _number(token: str) -> int:
    return max(0, min(1000, round(float(token))))


def _round(cx: int, cy: int, rx: int, ry: int) -> list[list]:
    """A circle or ellipse as four curves."""
    k = 0.5523
    at = lambda x, y: [max(0, min(1000, round(cx + x * rx))), max(0, min(1000, round(cy + y * ry)))]
    turns = [((1, k), (k, 1), (0, 1)), ((-k, 1), (-1, k), (-1, 0)), ((-1, -k), (-k, -1), (0, -1)), ((k, -1), (1, -k), (1, 0))]
    return [["M", *at(1, 0)]] + [["C", *at(*a), *at(*b), *at(*c)] for a, b, c in turns]


def read_strokes(text: str) -> list[dict]:
    """Only known words, colours and numbers get through; each stroke returned is one unbroken line."""
    if len(text) > LETTERS:
        raise ValueError("the drawing is too long")
    strokes: list[dict] = []
    for part in text.split(";"):
        tokens = []
        for good, bad in _TOKEN.findall(part):
            if bad:
                raise ValueError(f"{bad!r} is not part of a drawing")
            if good:
                tokens.append(good)
        if not tokens:
            continue
        colour, width, i = COLOURS["blue"], 6, 0
        if tokens[0].startswith("#") or tokens[0].lower() in COLOURS:
            colour, i = COLOURS.get(tokens[0].lower(), tokens[0].lower()), 1
        if i < len(tokens) and tokens[i][0] in "-.0123456789":
            width, i = max(1, min(30, _number(tokens[i]))), i + 1
        path: list[list] = []
        start = None  # where Z leads back to
        while i < len(tokens):
            word = tokens[i]
            if word not in _TAKES:
                raise ValueError(f"{word!r} is not known; use capital M L Q C Z, or circle, ellipse, line")
            i, n = i + 1, _TAKES[word]
            while True:  # as in SVG, L, Q and C may be followed by several sets of numbers
                args = tokens[i:i + n]
                if len(args) < n or any(a[0] not in "-.0123456789" for a in args):
                    raise ValueError(f"{word} takes {n} numbers")
                v, i = [_number(a) for a in args], i + n
                if word in ("circle", "ellipse", "line", "M"):
                    if path:
                        strokes.append({"c": colour, "w": width, "d": path})
                    if word == "line":
                        path = [["M", v[0], v[1]], ["L", v[2], v[3]]]
                    elif word == "M":
                        path, start = [["M", *v]], v
                    else:
                        path = _round(v[0], v[1], v[2], v[-1])
                    if word != "M":
                        strokes.append({"c": colour, "w": width, "d": path})
                        path, start = [], None
                elif not path:
                    raise ValueError("a stroke begins with M")
                else:
                    path.append(["L", *start] if word == "Z" else [word, *v])
                if not n or i >= len(tokens) or tokens[i] in _TAKES or word not in "LQC":
                    break
        if path:
            strokes.append({"c": colour, "w": width, "d": path})
    strokes = [s for s in strokes if len(s["d"]) > 1]
    if not strokes:
        raise ValueError("there is nothing to draw")
    if len(strokes) > STROKES or sum(len(seg) // 2 for s in strokes for seg in s["d"]) > POINTS:
        raise ValueError(f"at most {STROKES} strokes and {POINTS} points; draw it more simply")
    return strokes


def _box(cmd, agent) -> list[int]:
    """The box of the request in pixels as x, y, width, height; empty when none was given."""
    if not cmd.options.get("x1"):
        return []
    x1, y1, x2, y2 = (int(cmd.options[k]) for k in ("x1", "y1", "x2", "y2"))
    if not (x1 < x2 <= 1000 and y1 < y2 <= 1000):
        raise ValueError("the box is X1 Y1 X2 Y2 from 0 to 1000, top left first")
    (left, top), (right, bottom) = agent.pixel(x1, y1), agent.pixel(x2, y2)
    return [left, top, right - left, bottom - top]


def _ui(agent):
    if getattr(agent, "ui", None) is None:
        raise ValueError("drawing doesn't work here")
    return agent.ui


def _sketch(cmd, agent) -> str:
    strokes = read_strokes(cmd.text)
    screen = getattr(agent, "screen", None)
    _ui(agent).send("sketch", strokes=strokes, box=_box(cmd, agent), on=list(screen) if screen else [])
    return ""


def _unsketch(cmd, agent) -> str:
    _ui(agent).send("unsketch")
    return ""


def flatten(path: list[list], to) -> list[tuple[int, int]]:
    """The places the mouse goes through, curves cut into short pieces. `to` turns canvas numbers into pixels."""
    points = [to(*path[0][1:])]
    for seg in path[1:]:
        ctrl = [points[-1], *(to(*seg[i:i + 2]) for i in range(1, len(seg), 2))]
        n = max(1, min(40, math.ceil(sum(math.dist(a, b) for a, b in zip(ctrl, ctrl[1:])) / 14)))
        for step in range(1, n + 1):
            row, t = ctrl, step / n
            while len(row) > 1:
                row = [(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for a, b in zip(row, row[1:])]
            points.append((round(row[0][0]), round(row[0][1])))
    return points


def _paint(cmd, agent) -> str:
    strokes = read_strokes(cmd.text)
    if getattr(agent, "along", None):
        raise NeedsMouse("drawing needs the mouse")
    hwnd = winio.foreground()
    if winio.window_exe(hwnd).casefold() != "mspaint.exe":
        raise ValueError("Paint is not the window in front; open it first")
    x, y, w, h = _box(cmd, agent)
    lines = [flatten(s["d"], lambda u, v: (x + u * (w - 1) // 1000, y + v * (h - 1) // 1000)) for s in strokes]
    for p in (p for line in lines for p in line):  # a box that reaches the ribbon would click its buttons
        if winio.root_at(*p) != hwnd or (agent.smallest(agent.items, p) or {}).get("role") in _NOT_PAINT:
            raise ValueError("the box is not all on Paint's empty canvas; give the white area only")

    def move(p) -> None:
        agent.guard()  # before the move, which would hide that the user moved the mouse
        if winio.foreground() != hwnd:
            raise ValueError("another window came in front of Paint, so I stopped drawing")
        agent.hands.move(*p)

    for line in lines:
        move(line[0])
        winio._send(winio._mouse(0x2))
        try:
            for a, b in zip(line, line[1:]):
                n = max(1, math.ceil(math.dist(a, b) / 14))
                for i in range(1, n + 1):
                    move((a[0] + (b[0] - a[0]) * i // n, a[1] + (b[1] - a[1]) * i // n))
        finally:
            winio._send(winio._mouse(0x4))
    return "drawn"


_fine = lambda cmd: (ALLOW, "")
_AT = r"(?P<x1>\d+)\s+(?P<y1>\d+)\s+(?P<x2>\d+)\s+(?P<y2>\d+)"
ACTIONS = [
    Action("sketch", rf"{QUOTED.format('title')}(?:\s+in\s+{_AT})?\s+{QUOTED.format('text')}",
           'sketch "title" "strokes"      draw on the screen. Canvas 0-1000; ; between strokes: [color] [width] M x y L x y Q x1 y1 x y C x1 y1 x2 y2 x y Z, or circle cx cy r, ellipse cx cy rx ry, line x1 y1 x2 y2\n'
           'sketch "title" in X1 Y1 X2 Y2 "strokes"      the same into that box of the screenshot; around a thing: a box a bit larger than it',
           lambda cmd, doing: ("Drawing" if doing else "Draw") + f" {cmd.options['title']}", _fine, _sketch, sure=True),
    Action("unsketch", "", "unsketch      erase that drawing", lambda cmd, doing: "Erasing the drawing" if doing else "Erase the drawing",
           _fine, _unsketch, sure=True),
    Action("sketchpaint", rf"{_AT}\s+{QUOTED.format('text')}",
           'sketchpaint X1 Y1 X2 Y2 "strokes"      only if the user asks for Paint: draw with the mouse in that part of its white canvas',
           lambda cmd, doing: ("Drawing" if doing else "Draw") + " in Paint with the mouse", _fine, _paint, look=True),
]
RULES = ["Asked to draw or circle something: sketch (draw NAME is for notes and timers)."]
