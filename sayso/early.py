"""What Sayso can do without asking a model: open an app that was named exactly, also while the user is still speaking."""
from __future__ import annotations

import re

_POLITE = r"\W*(?:(?:hey|hi|yo|bro|dude|ok|okay|alright|so|um|uh|please|pls|plz|(?:can|could|would|will) (?:you|u|ya)|i want you to|i need you to|go ahead and|sayso|now|just)\b\W*)*"
_OPEN = re.compile(_POLITE + r"(?:open|start|launch|mở)\s+(?:up\s+)?(?:the\s+)?(?P<rest>.+)", re.I | re.S)
_THEN = re.compile(r"\s*[,;]\s*|\s+(?:and|then|to|so|và|rồi|để)(?:\s+|$)", re.I)  # what follows is another part of the task


def _named(words: str) -> tuple[str, bool]:
    m = _OPEN.match(words)
    if not m:
        return "", False
    first, *more = _THEN.split(m["rest"], maxsplit=1)
    name = re.sub(r"\s+(?:app|please|for me)$", "", first.strip(" .!?…\"“”'"), flags=re.I)
    return name.casefold(), bool(more)


def app_to_open(words: str, apps: list) -> tuple[str, str] | None:
    """The app the sentence so far surely starts with. "Visual Studio" may still become "Visual Studio Code"."""
    name, goes_on = _named(words)
    hit = next((a for a in apps if a[0].casefold() == name), None) if name else None
    if hit and not goes_on and any(a[0].casefold().startswith(name + " ") for a in apps):
        return None
    return hit


def only_opens(task: str, apps: list) -> tuple[str, str] | None:
    """The app, when opening it is the whole task. Said in English, because the answer is not written by a model."""
    name, goes_on = _named(task)
    if not name or goes_on or re.match(_POLITE + "mở", task, re.I):
        return None
    return next((a for a in apps if a[0].casefold() == name), None)
