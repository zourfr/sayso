"""The small command language the model writes, one command per line."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable, Iterator

from . import extras
from .winio import KEYS

ACTS = {"click", "type", "press", "scroll", "drag", "open"}  # these change something
OWN = {"draw", "erase"}  # these only touch what Sayso itself has put on the screen


_SPLITS = re.compile(r"\r\n|[\n\v\f\r\x1c-\x1e\x85\u2028\u2029]")  # everything a reader may take for a new line


@dataclass
class Command:
    verb: str
    text: str = ""
    element: int | None = None
    points: tuple[int, ...] = ()  # 0-1000 grid
    keys: tuple[str, ...] = ()
    button: str = "left"
    times: int = 1
    amount: int = 0
    name: str = ""  # of something on the screen, with its kind and looks
    kind: str = ""
    options: dict[str, str] = field(default_factory=dict)
    line: str = ""  # an extra action, as the model wrote it

    def __str__(self) -> str:
        if self.line:
            return self.line
        at = f" #{self.element}" if self.element is not None else "".join(f" {p}" for p in self.points)
        if self.verb == "press":
            return "press " + "+".join(self.keys)
        if self.verb == "scroll":
            return f"scroll{at} {'down' if self.amount > 0 else 'up'} {abs(self.amount)}"
        if self.verb in OWN:
            at = "".join(f" {p}" for p in (self.name, self.kind, *self.points, *(f"{k}={v}" for k, v in self.options.items())) if p != "")
        kind = " double" if self.times == 2 else " right" if self.button == "right" else ""
        return self.verb + at + kind + (f' "{_SPLITS.sub(chr(92) * 2 + "n", self.text)}"' if self.text else "") + (
            f" {self.amount}" if self.verb == "wait" else "")


def describe(cmd: Command, name: str = "", doing: bool = False) -> str:
    """The command in plain words: "Click “Send”", or "Clicking “Send”" while it happens.

    Text and keys are always complete, because people approve what this says.
    """
    if cmd.verb in extras.ACTIONS:
        return extras.ACTIONS[cmd.verb].say(cmd, doing)
    if cmd.verb == "erase":
        return "Clearing the screen" if doing else "Take my notes and drawings off the screen" if cmd.name == "all" else f"Take “{cmd.name}” off the screen"
    if cmd.verb == "draw":
        thing = {"arrow": "an arrow", "": f"“{cmd.name}”"}.get(cmd.kind, f"a {cmd.kind}")
        if doing:
            return f"{'Putting' if cmd.kind else 'Changing'} {thing} on the screen"
        return f"{'Put' if cmd.kind else 'Change'} {thing} on the screen" + (f": “{cmd.text}”" if cmd.text else "")
    what = f"“{' '.join(name.split())[:200]}”" if name.strip() else ""
    verb = {"click": "Click", "type": "Type", "press": "Press", "scroll": "Scroll", "drag": "Drag",
            "open": "Open"}[cmd.verb]
    if doing:
        verb = {"Type": "Typing", "Scroll": "Scrolling", "Drag": "Dragging"}.get(verb, verb + "ing")
    if cmd.verb == "click":
        how = "Double-" if cmd.times == 2 else "Right-" if cmd.button == "right" else ""
        return (how + verb.lower() if how else verb) + " " + (what or "the marked spot")
    if cmd.verb == "type":
        return f"{verb} “{cmd.text}”" + (f" in {what}" if what else "")
    if cmd.verb == "press":
        return f"{verb} " + " + ".join(k.capitalize() for k in cmd.keys)
    if cmd.verb == "scroll":
        return f"{verb} {'down' if cmd.amount > 0 else 'up'}"
    if cmd.verb == "drag":
        return f"{verb} " + (what or "from the marked spot")
    return f"{verb} {cmd.text}"


_SPOT = r"(?:#(?P<el>\d+)|(?P<x>\d+)\s+(?P<y>\d+))"
_TEXT = r'"(?P<text>(?:[^"\\]|\\.)*)"'
_FORMS = {
    "click": re.compile(rf"click\s+{_SPOT}(?:\s+(?P<kind>double|right|left))?(?:\s+{_TEXT})?"),
    "type": re.compile(rf"type\s+(?:{_SPOT}\s+)?{_TEXT}"),
    "scroll": re.compile(rf"scroll(?:\s+{_SPOT})?\s+(?P<way>up|down)(?:\s+(?P<n>\d+))?"),
    "drag": re.compile(r"drag\s+(?P<x>\d+)\s+(?P<y>\d+)\s+(?P<x2>\d+)\s+(?P<y2>\d+)"),
    "show": re.compile(rf"show\s+(?:{_SPOT}\s+)?{_TEXT}"),  # teaching only: points, never acts
    "draw": re.compile(rf"draw\s+(?P<name>[\w-]{{1,40}})(?:\s+(?P<shape>note|timer|stopwatch|counter|box|circle|arrow|line))?(?:\s+(?P<x>\d+)\s+(?P<y>\d+))?"
                       rf"(?:\s+(?P<x2>\d+)\s+(?P<y2>\d+))?(?P<how>(?:\s+[a-z]+=[#\w]+)*)(?:\s+{_TEXT})?(?P<how2>(?:\s+[a-z]+=[#\w]+)*)"),
    "erase": re.compile(r'erase\s+"?(?P<name>[\w-]{1,40})"?'),
    "press": re.compile(r"press\s+(?P<keys>[^\s\"']+)"),
    "wait": re.compile(r"wait\s+(?P<n>\d+)"),
    **{v: re.compile(rf"{v}\s+{_TEXT}") for v in ("open", "note", "ask", "done")},
    **extras.FORMS,
}
_ESCAPES = {"n": "\n", "t": "\t", '"': '"', "\\": "\\"}
_TALK = ("done", "ask", "note")  # these touch nothing, so a sloppy quote does not matter
_KEY_NAMES = {"windows": "win", "super": "win", "cmd": "win", "spacebar": "space", "pgdn": "pagedown", "pgup": "pageup",
              "page_down": "pagedown", "page_up": "pageup", "arrowleft": "left", "arrowright": "right", "arrowup": "up",
              "arrowdown": "down", "backspace": "backspace", "play/pause": "playpause", "mediaplaypause": "playpause"}
_PLANS = re.compile(r"(i'?ll|i will|i'?m going to|i am going to|i need to|let'?s|let me|first|next|now|then|opening|"
                    r"clicking|typing|searching|to do this|step|here (is|are))\b", re.I)


def verb_of(line: str) -> str:
    """The command word a line starts with, or "" when it is not written as a command."""
    first = line.split(None, 1)[0].lower() if line.strip() else ""
    return first if first in _FORMS else ""


def tidy(line: str) -> str:
    """The line without the bullet, number or code marks models like to put around a command."""
    line = line.strip()
    if re.fullmatch(r"`{3,}\s*\w*", line):
        return ""
    bare = re.sub(r"^(?:[-*•>]\s+|\d{1,2}[.)]\s+)", "", line)
    if len(bare) > 1 and bare[0] == bare[-1] == "`":
        bare = bare.strip("`").strip()
    if m := re.match(r"(done|ask|note)\s*[:.!]\s+(?=\S)", bare, re.I):
        bare = f"{m[1].lower()} {bare[m.end():]}"
    return bare if verb_of(bare) else line


def _mend(line: str, verb: str) -> str:
    """Other ways to write the same command. Only where there is one possible meaning."""
    rest = line[len(verb):].strip()
    if verb in ("click", "scroll", "drag", "type"):  # click (500, 460)
        rest = re.sub(r"^\(?\s*(\d+)\s*,\s*(\d+)\s*\)?", r"\1 \2", rest)
    if verb == "press":
        rest = re.sub(r"\s*\+\s*", "+", rest.strip('"\''))
    if verb in (*_TALK, "open", "type", "draw") and "“" in rest and '"' not in rest:
        rest = re.sub("[“”]", '"', rest)
    if verb in (*_TALK, "open") and not re.fullmatch(_TEXT, rest):
        inner = rest[1:] if rest[:1] == '"' else rest
        inner = inner[:-1] if inner[-1:] == '"' and rest[:1] == '"' else inner
        if verb == "open" and (rest[:1] == '"' or '"' in rest or len(rest.split()) > 4):
            return line
        if verb == "done":
            inner = inner or "Done."
        if inner:
            rest = '"' + re.sub(r'(?<!\\)"', r'\\"', inner) + '"'
    return f"{verb} {rest}"


def parse(line: str) -> Command:
    """One line to a Command; ValueError says what is wrong, for the model."""
    line = tidy(line)
    verb = verb_of(line)
    form = _FORMS.get(verb)
    m = form.fullmatch(verb + line[len(verb):]) or form.fullmatch(_mend(line, verb)) if form else None
    if not m:
        raise ValueError({"type": 'write it as type "text" or type #N "text", with \\" for a quote inside the text',
                          "click": "write it as click #N or click X Y",
                          "draw": 'write it as draw NAME note X Y size=big color=yellow "text"'}.get(verb, "not a valid command"))
    g = m.groupdict()
    cmd = Command(verb)
    if verb in extras.ACTIONS:
        cmd.line = m.string
        cmd.options = {k: re.sub(r"\\(.)", lambda e: _ESCAPES.get(e[1], e[0]), v) for k, v in g.items() if v is not None}
        cmd.text = cmd.options.pop("text", "")
        return cmd
    if g.get("text") is not None:
        cmd.text = re.sub(r"\\(.)", lambda e: _ESCAPES.get(e[1], e[0]), g["text"])
        if verb != "click" and not cmd.text or len(cmd.text) > 2000:
            raise ValueError("text must be 1 to 2000 characters")
    if g.get("el"):
        cmd.element = int(g["el"])
    cmd.points = tuple(int(g[k]) for k in ("x", "y", "x2", "y2") if g.get(k))
    if any(p > 1000 for p in cmd.points):
        raise ValueError("coordinates go from 0 to 1000")
    if verb in OWN:
        cmd.name, cmd.kind = g["name"], g.get("shape") or ""
        cmd.options = dict(o.split("=", 1) for o in ((g.get("how") or "") + (g.get("how2") or "")).split())
    if verb == "click":
        cmd.times = 2 if g["kind"] == "double" else 1
        cmd.button = "right" if g["kind"] == "right" else "left"
    elif verb == "scroll":
        cmd.amount = min(int(g["n"] or 5), 30) * (1 if g["way"] == "down" else -1)
        if cmd.element is None and not cmd.points:
            cmd.points = (500, 500)
    elif verb == "wait":
        cmd.amount = min(int(g["n"]), 10000)
    elif verb == "press":
        cmd.keys = tuple(_KEY_NAMES.get(k, k) for k in g["keys"].lower().split("+"))
        unknown = [k for k in cmd.keys if k not in KEYS]
        if unknown:
            raise ValueError(f"unknown key {unknown[0]!r}")
    return cmd


def _strict(line: str) -> bool:
    line = line.strip()
    return bool(verb_of(line) and _FORMS[verb_of(line)].fullmatch(line))


def _open_quote(line: str) -> bool:
    """A type line whose text goes on below, because the model wrote real line breaks instead of \\n."""
    line = tidy(line)
    if verb_of(line) not in ("type", "draw", *_TALK, *extras.ACTIONS):
        return False
    return len(re.findall(r'(?<!\\)"', re.sub(r"\\\\", "", line))) % 2 == 1


def whole_lines(pieces: Iterable[str]) -> Iterator[str]:
    """Cuts a reply into command lines the moment each is complete. Text over several lines becomes one command."""
    text, held = "", []
    for piece in pieces:
        text += piece
        while "\n" in text:
            line, text = text.split("\n", 1)
            yield from _take(line.rstrip("\r"), held)
    if text.strip():
        yield from _take(text, held)
    yield from (h.strip() for h in held[:1])  # the text never ended: only its first line counts, and it is refused


def _take(line: str, held: list[str]) -> Iterator[str]:
    if held:
        if _strict(line):  # a command, so the text above was simply never closed
            yield held[0].strip()
            held.clear()
        else:
            held.append(line)
            if re.search(r'(?<!\\)"\s*`*\s*$', line):
                yield "\\n".join(h.strip() if h is held[0] else h.rstrip() for h in held)
                held.clear()
            return
    if _open_quote(line):
        held.append(line)
    elif line.strip():
        yield line.strip()


def answer_in(lines: list[str]) -> str:
    """A reply in plain words instead of commands, when it reads as an answer and not as a plan."""
    said = [t for t in map(tidy, lines) if t]
    text = "\n".join(said).strip()
    if not text or len(text) > 1500 or any(verb_of(t) for t in said) or _PLANS.match(text) or text[0] in "{[<":
        return ""
    return text.replace("**", "")
