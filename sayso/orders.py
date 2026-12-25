"""What was heard, read as an order to the PC: a first word that lost its beginning, and an app that was taken for an ordinary word."""
from __future__ import annotations

import re

from . import do_windows, names

# The start of a sentence is lost when somebody speaks before the microphone is on. Only what can hardly mean anything else is completed.
_STARTS = [(re.compile(rf"(?:{a})\b(?=\s+\w)", re.I), b) for a, b in (
    (r"(?:re)?(?:mind|ind|nd)?\s*me\s+to", "remind me to"), (r"(?:i?ni|mi|i)?mi[sz]e", "minimize"), (r"(?:a?xi|a)mi[sz]e", "maximize"), (r"e?ssage", "message"),
    (r"(?:ear|ar)ch", "search"), (r"aunch", "launch"), (r"(?:a\s+)?timer\s+for", "set a timer for"), (r"(?:n|an)\s+you", "can you"),
    (r"you(?=\s+(?:please\s+)?(?:open|close|launch|minimi[sz]e|maximi[sz]e|search|remind|message|write|set|play|check)\b)", "can you"))]
_BEFORE_APP = [(re.compile(rf"(?:{a})\s+(?:the\s+)?(?=\w)", re.I), b) for a, b in ((r"p?en|ope", "open "), (r"lose|los|ose|oze", "close "))]
_END = r"(?=\s*(?:$|[.,!?;]|and\b|then\b|now\b|please\b|for me\b))"
_OPEN = r"open|launch|start|run|ask"
_ORDER = re.compile(rf"\b({_OPEN}|close|quit|exit|kill|minimi[sz]e|maximi[sz]e|restore|hide|focus|switch to)\s+(?:up\s+)?(?:the\s+)?([^\W\d_]{{3,}}){_END}", re.I)
# These are things on a PC themselves, so they are never a badly heard app.
_THINGS = set("""note notes tab tabs window windows mail mails email emails file files folder folders timer timers reminder reminders alarm music camera door
    settings everything all this that these those them it one browser app apps page site link chat door light lights drive screen screenshot calendar map maps
    news video videos photo photos picture pictures game games store menu list plan plans recording download downloads document documents sheet desktop
    computer laptop task tasks process program first last next me him her""".split())


def begun(text: str, apps: list[str]) -> str:
    """The sentence with its first word whole again: "me to call mom" was "remind me to call mom"."""
    for cut, whole in _STARTS:
        if m := cut.match(text):
            return text if m[0].casefold() == whole else whole.capitalize() + text[m.end():]
    for cut, whole in _BEFORE_APP:
        if m := cut.match(text):
            rest = names.key(text[m.end():])
            if any(len(k) >= 4 and rest.startswith(k) for k in map(names.key, apps)):
                return whole.capitalize() + text[m.end():]
    return text


def _bones(word: str) -> str:
    """The consonants, with the ones that are easily mixed up as one: "glow" and "claw" both begin as "Claude" does."""
    return re.sub("[aeiou]", "", names.sound(re.sub("w$", "", names.key(word)).replace("th", "t")).translate(str.maketrans("gdbvz", "ktpfs")))


def _like(word: str, app: str) -> tuple[float, bool]:
    """How much a word sounds like an app, and whether it is certainly meant."""
    a, b = _bones(word), _bones(app)
    if a[:2] != b[:2] or len(a) < 2 or abs(len(a) - len(b)) > 1:
        return 0, False
    here, there = names.sound(word), names.sound(app)
    r = names._alike(here, there)
    return r, here[0] == there[0] and (r >= 0.7 or a == b and r >= 0.55)


def open_names(apps: list[str]) -> list[str]:
    """What the open windows are called, as the Start menu writes it where it can."""
    found = {}
    for w in do_windows._windows():
        called = max(((do_windows._called(w, a), -len(a), a) for a in apps), default=(0, 0, ""))
        stem = w.exe.removesuffix(".exe")
        found.setdefault(called[2] if called[0] else stem[:1].upper() + stem[1:], None)
    return [n for n in found if n]


def apps_meant(text: str, apps: list[str], running: list[str]) -> tuple[str, tuple[str, str] | None]:
    """The text with misheard apps put right, and (what was heard, the app) when that one is only a guess to ask about."""
    k, doubt = names.known(), None
    installed, open_ = {names.key(a) for a in (*apps, *running)}, {names.key(a) for a in running}

    def right(m: re.Match) -> str:
        nonlocal doubt
        verb, word = m[1], m[2]
        here, brand = names.key(word), names.known().brands.get(names.key(word), ("", 0))
        starts = re.fullmatch(_OPEN, verb, re.I)
        have = installed if starts else open_  # what is not open cannot be closed, so there "Clock" may still be Claude
        if word.casefold() in _THINGS or any(h.startswith(here) or h.endswith(here) for h in have) or brand[1] >= 25 and not k.plain(word):
            return m[0]
        choice = sorted(((*_like(word, a), a in running, a) for a in dict.fromkeys([*running, *(apps if starts else ())]) if " " not in a), key=lambda c: (-c[0], not c[2]))
        choice = [c for c in choice if c[0] >= (0.4 if c[2] else 0.7)]
        if not choice:
            return m[0]
        r, sure, _, name = choice[0]
        if not sure or here in installed or len(choice) > 1 and r - choice[1][0] < 0.08:
            if doubt:
                return m[0]  # one question at a time
            doubt = word, name
        return verb + " " + name

    return _ORDER.sub(right, text), doubt
