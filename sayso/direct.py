"""What the user names outright is done without a model: "click Mira", "type "hello" and send it"."""
from __future__ import annotations

import re
from difflib import SequenceMatcher

from . import early, winio

_CLICK = re.compile(early._POLITE + r"(?:(?P<how>double|right)[ -]?)?(?:(?:click|tap)(?:\s+on)?|(?:press|hit|push)(?=.*\bbutton$))\s+(?P<what>.+?)(?:\s+(?:for me|now|please))?[ .!?]*", re.I)
_KINDS = {"button": ("Button", "SplitButton"), "link": ("Hyperlink",), "tab": ("TabItem",), "checkbox": ("CheckBox",), "menu": ("MenuItem",), "option": ("RadioButton", "MenuItem", "ListItem"),
          "field": ("Edit", "ComboBox"), "box": ("Edit", "ComboBox", "CheckBox")}
_KIND = re.compile(r"\s+(icon|dms?|chat|conversation|channel|server|message|" + "|".join(_KINDS) + ")$")
# Which one is meant depends on what the screen looks like, so a name has to fit from its first word.
_PLACE = re.compile(r"\b(?:first|second|third|last|top|bottom|left|right|next|upper|lower|biggest|newest|latest|this|that|it|here|there|one|with|under|below|above|beside|near|of|any|all|every|each|random)\b")
_GOES_ON = re.compile(r"[,;]|\b(?:and|then|until|if|when|\d+ times|twice)\b", re.I)
_TYPE = re.compile(early._POLITE + r"(?:(?:type|write|enter)(?:\s+in)?\s+[\"“](?P<quoted>[^\"”]{1,300})[\"”]|type\s+(?P<bare>(?!in\b|out\b|(?:him|her|them|it|this|that|what|in|into|to|a|an|the|my|me|something|on)\b)[^\"“”,;]{1,120}?))"
                   r"(?P<send>\s*,?\s*(?:and\s+|then\s+)+(?:send(?:\s+it)?|(?:press|hit)\s+enter))?[ .!?]*", re.I)
AGAIN = re.compile(r"\b(?:twice|again|double|times|\d+x|keep|until|every|each|all|both|more|plus|minus|spam|repeatedly)\b", re.I)


def click(task: str) -> tuple[str, str] | None:
    """What to click and how, when that is the whole request."""
    m = _CLICK.fullmatch(" ".join(task.split()))
    if not m or _GOES_ON.search(m["what"]):
        return None
    return re.sub(r"^(?:on|the|my|to)\s+", "", m["what"].strip(" \"'“”"), flags=re.I), f" {m['how'].lower()}" if m["how"] else ""


_ROWS = ("ListItem", "TabItem", "TreeItem")  # a click on one only shows it
_NOT = {"don", "dont", "without", "not", "no", "never", "cancel", "undo", "un"}  # "Don't save" is no answer to "save"


def _letters(text: str) -> list[str]:
    return re.findall(r"\w+", text.casefold())


def _score(want: list[str], name: list[str]) -> float:
    n = len(want)
    if name == want:
        return 4
    if _NOT & set(name) - set(want):
        return 0
    if name[:n] == want:
        return 3
    if any(name[i:i + n] == want for i in range(1, min(len(name) - n, 8) + 1)):
        return 2
    said = "".join(want)
    if len(said) < 5:
        return 0
    near = max((SequenceMatcher(None, said, "".join(name[:k])).ratio() for k in range(1, n + 2)), default=0)  # heard wrong: "not tivox"
    return near if near >= 0.84 else 0


def find(what: str, items: list[dict], screen: tuple[int, int, int, int]) -> tuple[int, bool]:
    """The one control with that name, counted from 1, and whether the name leaves no doubt. 0 when there is none, or when it could be another."""
    text = " ".join(what.casefold().split())
    kind = m[1] if (m := _KIND.search(text)) else ""
    left, top, right, bottom = screen
    here = [(n, e) for n, e in enumerate(items, 1) if e["name"] and e["w"] > 3 and e["h"] > 3 and left <= e["x"] + e["w"] // 2 < right and top <= e["y"] + e["h"] // 2 < bottom
            and e["role"] not in ("Document", "Window", "Pane", "TitleBar", "ScrollBar")]
    for words in (_letters(text), _letters(_KIND.sub("", text)) if kind else []):  # "New tab" is a name too
        if not words:
            continue
        found = [(s, n, e) for n, e in here if (s := _score(words, _letters(e["name"]))) >= 3 or s and e["role"] in (*_ROWS, "Hyperlink", "Text")]  # "Sam" is not "Start a call with Sam"
        if _PLACE.search(" ".join(words)):
            found = [f for f in found if f[0] >= 3]
        if not found:
            continue
        best = max(f[0] for f in found)
        found = [f for f in found if f[0] == best]
        if kind in _KINDS and (fits := [f for f in found if f[2]["role"] in _KINDS[kind]]):
            found = fits
        usable = [f for f in found if f[2]["role"] not in ("Text", "Image", "Group")]
        found = usable or found
        found.sort(key=lambda f: f[2]["w"] * f[2]["h"])
        x, y = (found[0][2][a] + found[0][2][b] // 2 for a, b in (("x", "w"), ("y", "h")))
        sure = best == 4 or best == 3 and found[0][2]["role"] in _ROWS
        return (found[0][1], sure) if all(e["x"] <= x < e["x"] + e["w"] and e["y"] <= y < e["y"] + e["h"] for _, _, e in found) else (0, False)  # a row and the text in it are one
    return 0, False


def typed(task: str) -> tuple[str, bool] | None:
    """The text to type where the cursor is, and whether to send it."""
    m = _TYPE.fullmatch(" ".join(task.split()))
    if not m or m["bare"] and re.search(r"\b(?:and|then|in|into|to|on|about)\b|\w+\+\w+", m["bare"], re.I) or m["bare"] and m["bare"].casefold() in winio.KEYS:
        return None
    return m["quoted"] or m["bare"], bool(m["send"])
