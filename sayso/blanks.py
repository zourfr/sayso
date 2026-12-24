"""Routines with blanks, such as "Email {name} that I'm running {minutes} late".

One routine then serves many requests, filled from the words said, with no AI. It only answers to words that clearly
mean it: an ordinary request must never start a routine by accident.
"""
from __future__ import annotations

import re
import unicodedata

_BLANK = re.compile(r"\{((?:[^\W_]| ){1,30})\}")  # letters, digits and spaces; other braces are ordinary text
_NEXT = re.compile(r"(?:,(?!\d)|(?<!\d),)(?:\s*and(?!\S))?|(?<!\S)and(?!\S)", re.I)  # between values, not in 10,000
# Words that say too little to tell a routine from any other request.
_SMALL = set("a an the is are am be it its i m s to of in on at for and or my me you your this that there do please "
             "what how is là và cho của tôi".split())
LONGEST = 1000  # letters of a value


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)  # Vietnamese letters may arrive in pieces


def _one_line(text: str) -> str:
    return " ".join(_nfc(text).split())


def _low(text: str) -> str:
    return "".join(c.lower() if len(c.lower()) == 1 else c for c in text)  # keeps every place where it was


def names(text: str) -> list[str]:
    """The blanks in order, each once."""
    return list(dict.fromkeys(n for n in _BLANK.findall(_nfc(text)) if n.strip()))


def fill(text: str, values: dict) -> str:
    """One pass, so a value that holds {x} stays as it is."""
    return _BLANK.sub(lambda m: _one_line(str(values[m[1]]))[:LONGEST] if m[1] in values else m[0], _nfc(text))


def _fit(template: str, said: str) -> dict | None:
    """The values when the words are the template with its blanks filled, the first ones as short as can be."""
    parts = _BLANK.split(_one_line(template).rstrip(" ."))  # text, blank, text, blank, text
    texts, blanks = [_low(p) for p in parts[::2]], parts[1::2]
    if not blanks or not all(b.strip() for b in blanks) or len(set(re.findall(r"\w+", " ".join(texts))) - _SMALL) < 2:
        return None
    low = _low(said)
    at, end = len(texts[0]), len(said) - len(texts[-1])
    if not (low.startswith(texts[0]) and low.endswith(texts[-1])):
        return None
    values: dict = {}
    for n, blank in enumerate(blanks):
        # the first place the next text appears, after at least one letter: never backtracks, so never slow
        stop = end if n == len(blanks) - 1 else low.find(texts[n + 1], at + 1, end)
        value = said[at:stop].strip() if at < stop else ""
        if not value or len(value) > LONGEST or _low(values.setdefault(blank, value)) != _low(value):
            return None
        at = stop + len(texts[n + 1])
    return values


def find(routines: list, said: str) -> tuple[dict, dict, list[str]] | None:
    """(routine, values, blanks still missing) for what was said, or None."""
    said = _one_line(said)
    want = said.strip(" .!?").casefold()
    every = [(r, _one_line(r["name"]).strip(" .!?"), names(r["name"] + "\n" + r["task"])) for r in routines]
    for routine, name, blanks in every:  # the exact name beats everything
        if name.casefold() == want:
            return routine, {}, blanks
    said = said.rstrip(" .")
    for routine, name, blanks in sorted(every, key=lambda e: -len(e[1])):  # "running late: Anna, 10 minutes"
        head = blanks and name and re.match(re.escape(name) + r"\s*[:,]", said, re.I)
        if head:
            given = [v.strip() for v in _NEXT.split(said[head.end():]) if v.strip()]
            if len(given) <= len(blanks):
                return routine, dict(zip(blanks, given)), blanks[len(given):]
    hits = []
    for routine, _, blanks in every:
        for template in (routine["task"], routine["name"]):
            if (values := _fit(template, said)) is not None:
                weight = len(_BLANK.sub("", template))  # the pattern that explains most of the words wins
                hits.append((weight, routine, values, [b for b in blanks if b not in values]))
                break
    return max(hits, key=lambda h: h[0])[1:] if hits else None
