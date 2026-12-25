"""The voice check: the user reads ten sentences, and Sayso learns the names it hears wrong. What was read is known, so nothing is guessed."""
from __future__ import annotations

from . import names

_SPARE = ["Notepad", "Calculator", "Paint", "Clock", "Settings"]


def sentences(apps: list[str], people: list[str]) -> list[tuple[str, list[str]]]:
    """What to read, each with the names in it that are worth learning. `apps`: the ones in use first."""
    a, b, c, d, e = (list(dict.fromkeys([n for n in apps if len(n) <= 24] + _SPARE)))[:5]
    one, two = (people + ["Sam", "Anna"] if len(people) < 2 else people)[:2]
    lines = [(f"Open {a}", [a]), (f"Minimize {b}", [b]), ("Remind me to call mom at six", []), (f"Close {c} and open {d}", [c, d]), (f"Message {one} on Discord", [one]),
             ("Set a timer for five minutes", []), (f"Maximize {e}", [e]), ("Write a note to buy milk", []), (f"Message {two} on Discord", [two]), ("Turn the volume up", [])]
    return [(line, [n for n in own if n in apps or n in people]) for line, own in lines]


def judge(want: str, own: list[str], got: str, doubt: tuple[str, str] | None) -> tuple[str, list[tuple[str, str]]]:
    """"right", "names" when only names were wrong, "wrong" or "nothing", and what to learn from it."""
    if not got:
        return "nothing", []
    if names._alike(names.key(want), names.key(got)) < 0.45:
        return "wrong", []  # something else was said
    lessons = [doubt] if doubt and doubt[1] in own else []
    lessons += [(heard, n) for heard, meant in names.swapped(got, want) for n in own if names.key(meant) == names.key(n)]
    rest = [heard for heard, meant in names.swapped(got, want) if names.key(meant) not in map(names.key, own) and names.key(heard) != names.key(meant)]
    if lessons:
        return "names", lessons
    return ("wrong" if rest or names._alike(names.key(want), names.key(got)) < 0.8 else "right"), []
