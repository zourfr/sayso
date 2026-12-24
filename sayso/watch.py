"""Small helpers around a request, without AI of their own: "tell me when this page changes", a list for while the user is away, and studying a page."""
from __future__ import annotations

import re
import time
from typing import Callable

from .plans import _VERBS

EVERY, MOST, HOURS = 15, 3, 12  # seconds between two looks, windows at once, how long
_TELL = r"(?:please )?(?:tell|let|notify|ping|warn|alert) me(?: know)? (?:when|once|as soon as|if) "
_IT = r"(?:this|the|that) (?:page|window|site|website|app|tab|program|chat)|this|it"
_AWAY = (r"(?:(?:while|when|as long as) i(?:'m| am) (?:away|gone|out|afk|at school|at work|asleep)|while i sleep)\s*[,:]?\s*(?P<a>.+)",
         r"(?:please )?(?:finish|do|work through|work on|get) (?:these|this|this list|all this|the following)(?: things| tasks)?(?: done)? while i(?:'m| am) (?:away|gone|out)\s*[,:]?\s*(?P<a>.+)",
         r"(?P<a>.+?)\s*,? while i(?:'m| am) (?:away|gone|out|afk|at school|at work|asleep)")
_STUDY = {
    r"(?:quiz|test) me(?: on (?:this|the)(?: page| text| article| chapter)?| about (?:this|it))?":
        "Read the page in front of the user. Then answer with 5 short, numbered quiz questions about it and nothing else. Leave the answers out; when they reply, tell them kindly which ones were right and why.",
    r"(?:explain|teach me) (?:this|it|this page|this text)(?: to me)? (?:simply|in simple words|in easy words|like i'?m (?:five|5|a (?:kid|child|beginner)))":
        "Read what is selected, or else the page in front of the user. Answer with an explanation in simple words, at most 6 short sentences, with one example from daily life. Click and change nothing.",
    r"(?:make|give me|create)(?: me)? (?:some )?(?:flash ?cards|study notes)(?: (?:from|of|for|on|about) (?:this|it|this page|the page))?":
        "Read the page in front of the user. Answer with up to 8 short study points from it, each as “question: answer”. Click and change nothing."}


def study(words: str) -> str:
    """The full request behind "quiz me on this page". "" for everything else."""
    t = " ".join(words.casefold().replace("’", "'").split()).strip(" .!?")
    return next((full for form, full in _STUDY.items() if re.fullmatch(form, t)), "")


def away(words: str) -> str:
    """The list for while the user is away, "" when it is something else."""
    text = re.sub(r"\s*\n\s*(?:[-*•]|\d+[.)])?\s*", ", ", words.replace("’", "'").strip(" .!?"))
    for form in _AWAY:
        if m := re.fullmatch(form, text, re.I):
            todo = re.sub(r"^(?:please|can you|could you)\s+", "", m["a"].strip(" ,:"), flags=re.I)
            return todo if re.match(_VERBS, todo, re.I) else ""  # a question or a remark is no list
    return ""


def _lines(text: str) -> set[str]:
    """Numbers don't count: a clock or a counter on the page is no news."""
    return {t for line in text.splitlines() if len(t := re.sub(r"[\d\W_]+", " ", line).strip().casefold()) > 2}


class Watch:
    """Looks at a few windows now and then. `read(hwnd)` gives a window's text, None when the window is gone."""

    def __init__(self, read: Callable[[int], str | None], ring: Callable[[str, str], None], downloads: Callable[[], None]) -> None:
        self.read, self.ring, self.downloads = read, ring, downloads
        self.on: list[dict] = []
        self.next = 0.0

    def asked(self, words: str, hwnd: int, name: str) -> str:
        """The answer when these words ask for a watch, "" when they are about something else."""
        t = " ".join(words.replace("’", "'").split()).strip(" .!?")
        if re.fullmatch(r"stop watching(?: (?:this|the|that|it)(?: \w+)?)?", t, re.I):
            n, self.on = len(self.on), []
            return "I've stopped watching." if n else "I'm not watching anything."
        if re.fullmatch(_TELL + r"(?:this|the|my|that) downloads? (?:is |are )?(?:finish(?:es|ed)?|done|complete[ds]?|ready|ends?)", t, re.I):
            try:
                self.downloads()
            except ValueError as exc:
                return str(exc)[:1].upper() + str(exc)[1:] + "."
            return "OK, I'll tell you when the download is finished."
        m = re.fullmatch(_TELL + rf"(?:{_IT}) (?:(?P<change>changes|updates|is updated|has something new)|(?P<close>closes|is closed|quits)|(?:says|shows|has|contains) (?P<say>.+))", t, re.I)
        if not m:
            return ""
        text = self.read(hwnd) if hwnd else None
        if text is None:
            return "I see no window that I may watch. Click it first, then ask again."
        if not text and not m["close"]:
            return "This window doesn't give its text, so I can't watch it."
        if len(self.on) >= MOST:
            return f"I'm watching {MOST} windows already. Say “stop watching” first."
        say = (m["say"] or "").strip(" \"“”'")
        if say and say.casefold() in text.casefold():
            return f"It says “{say}” already."
        self.on.append({"hwnd": hwnd, "name": name, "say": say, "close": bool(m["close"]), "lines": _lines(text), "end": time.monotonic() + HOURS * 3600})
        return (f"OK, I'll tell you when {name} closes." if m["close"] else f"OK, I'll tell you when “{say}” is there." if say else "OK, I'll tell you when something new is on that page.") + " Keep its window open, not minimised."

    def tick(self) -> None:
        if not self.on or time.monotonic() < self.next:
            return
        for w in list(self.on):
            text = self.read(w["hwnd"])
            news = ""
            if text is None:
                news = f"{w['name']} is closed." if w["close"] else f"I stopped watching: {w['name']} is closed."
            elif w["say"]:
                news = f"It's there: “{w['say']}”." if w["say"].casefold() in text.casefold() else ""
            elif not w["close"] and text and (new := _lines(text) - w["lines"]):
                line = next((" ".join(r.split()) for r in text.splitlines() if _lines(r) & new), "")
                news = f"Something changed in {w['name']}: {line[:140]}"
            if not news and time.monotonic() > w["end"]:
                news = f"I stopped watching {w['name']}: nothing happened for {HOURS} hours."
            if news:
                self.on.remove(w)
                self.ring(news, "Watching")
        self.next = time.monotonic() + EVERY
