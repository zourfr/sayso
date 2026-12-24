"""Clicks that need no AI: a number on every control ("show numbers", then "14"), and "this" for what the mouse points at."""
from __future__ import annotations

import re

_SMALL = ("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen").split()
_TENS = ("twenty thirty forty fifty sixty seventy eighty ninety").split()
_SHOW = re.compile(r"(?:show|put|give)(?: me)?(?: the| some)? numbers(?: on (?:the )?(?:screen|buttons|everything))?|number (?:the buttons|everything)")
_HIDE = re.compile(r"(?:hide|remove|clear|close)(?: the)? numbers|no numbers")
_HOW = r"(?:(double|right)[ -])?(?:click|press|tap|choose|open)(?: on)? "
_THIS = re.compile(_HOW + r"(?:this|that|it|here)(?: (?:one|button|link|icon|thing))?")
_ABOUT = re.compile(r"\b(?:this|that|these|those|here|(?:under|at) (?:my|the) (?:mouse|cursor|pointer))\b", re.I)
MOST = 150  # more than this hides what is under them


def plain(words: str) -> str:
    return re.sub(r"^(?:please|sayso)[, ]+|,? please$", "", " ".join(words.casefold().split()).strip(" .!?"))


def wants(words: str) -> str:
    """"show", "hide" or ""."""
    t = plain(words)
    return "show" if _SHOW.fullmatch(t) else "hide" if _HIDE.fullmatch(t) else ""


def _worth(word: str) -> int:
    if word.isdigit():
        return int(word)
    first, _, last = word.replace("-", " ").partition(" ")
    if not last and first in _SMALL:
        return _SMALL.index(first) + 1
    if first in _TENS and (not last or last in _SMALL[:9]):
        return (_TENS.index(first) + 2) * 10 + (_SMALL.index(last) + 1 if last else 0)
    return 0


def number(words: str) -> tuple[int, str]:
    """"14", "click fourteen" or "double click number 14": which one, and how."""
    m = re.fullmatch(rf"(?:{_HOW})?(?:number |on )?(\d{{1,3}}|[a-z]+(?:[- ][a-z]+)?)", plain(words))
    return (_worth(m[2]), _way(m[1])) if m else (0, "")


def _way(said: str | None) -> str:
    return f" {said}" if said else ""


def this(words: str) -> str | None:
    """How to click what the mouse points at, or None when it is about something else."""
    m = _THIS.fullmatch(plain(words))
    return _way(m[1]) if m else None


def about(words: str) -> bool:
    return bool(_ABOUT.search(words))


def numbered(items: list[dict], screen: tuple[int, int, int, int]) -> list[dict]:
    """What gets a number: what can be used and is on this display, from top to bottom."""
    left, top, right, bottom = screen
    on = [e for e in items if e["w"] > 5 and e["h"] > 5 and left <= e["x"] < right and top <= e["y"] < bottom and (e["name"] or e["role"] in ("Edit", "ComboBox"))
          and e["role"] not in ("Text", "Image", "Document")]
    return sorted(on, key=lambda e: (e["y"] // 12, e["x"]))[:MOST]


def again(item: dict, items: list[dict]) -> int:
    """The same control in a new look, counted from 1. 0 when it is gone, so that nothing else is clicked."""
    for n, e in enumerate(items, 1):
        if (e["name"], e["role"]) == (item["name"], item["role"]) and abs(e["x"] - item["x"]) < 9 and abs(e["y"] - item["y"]) < 9:
            return n
    return 0
