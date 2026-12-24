"""Things to do later: at a time, on certain days, or when something happens. Made, changed and cancelled in plain words.

Clear sentences are read here, without AI. Looser ones reach the model, which writes a `plan` line (do_plans.py) that ends up here too.
A plan holds steps in the user's own words. They run like any other task, so every permission mode and safety check applies.
"""
from __future__ import annotations

import ctypes
import re
import secrets
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Callable

DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
MOST, LATE, HEADS_UP, TALKING = 50, timedelta(minutes=5), 30, 300
_PARTS = {"morning": (9, 0), "afternoon": (14, 0), "evening": (19, 0), "night": (21, 0)}
_DAY = "|".join(DAYS)
_LIST = rf"(?:{_DAY})s?(?:(?:\s*,\s*|\s+and\s+|\s*,\s*and\s+)(?:{_DAY})s?)*"
_PIECE = "|".join((
    r"(?P<all>every\s?day|daily|each\s+day)", r"(?P<work>(?:every|on)\s+(?:week|work)\s?days?|weekdays)", r"(?P<free>(?:every|on)\s+weekends?|weekends)",
    rf"(?P<days>(?:every|each)\s+{_LIST}|on\s+(?:{_DAY})s(?:(?:\s*,\s*|\s+and\s+)(?:{_DAY})s)*)", rf"(?P<day>today|tonight|tomorrow|(?:on\s+|this\s+)?(?:{_DAY}))\b",
    r"(?P<part>(?:every\s+|this\s+|in\s+the\s+|at\s+)?(?:morning|afternoon|evening|night))\b",
    r"in\s+(?:about\s+)?(?P<n>an?|half\s+an|\d{1,4})\s+(?P<unit>second|sec|minute|min|hour)s?\b(?P<half>\s+and\s+a\s+half)?",
    r"(?:(?:at|by|around)\s+)?(?P<h>\d{1,2})(?:[:.](?P<m>\d\d))?\s*(?P<ap>a\.?m\b\.?|p\.?m\b\.?)", r"(?:at|by|around)\s+(?P<h2>\d{1,2})(?:[:.](?P<m2>\d\d))?(?:\s*o'?clock)?(?![\d%:])",
    r"at\s+(?P<noon>noon|midday|midnight)",
    r"(?P<boot>when(?:ever)?\s+(?:i\s+(?:start|turn\s+on|boot|open)\s+(?:my|the)\s+(?:pc|computer|laptop)|i\s+(?:sign|log)\s+in|(?:my|the)\s+(?:pc|computer|laptop)\s+starts))",
    r"(?P<got>(?:when|once|after)\s+(?:my|the|this)\s+downloads?\s+(?:finish(?:es)?|(?:is|are)\s+(?:finished|done|complete)|completes?|ends?))",
    r"when(?:ever)?\s+i\s+(?:open|start|launch)\s+(?P<app>[\w][\w .+&'-]{0,40}?)(?=\s*,|\s*$|\s+then\b)"))
_WHEN = re.compile(rf"(?:{_PIECE})(?!\w)", re.I)
_LEAD = re.compile(r"^(?:(?:hey|ok|okay|so|sayso|please|and)\b[, ]*|(?:can|could|would|will)\s+you\s+|i(?:'d|\s+would)\s+like\s+you\s+to\s+|i\s+(?:want|need)\s+you\s+to\s+|automatically\s+|please\s+)+", re.I)
_VERBS = (r"(?:automatically\s+)?(?:open|close|quit|launch|start|stop|play|pause|resume|turn|switch|check|put|write|make|create|mute|unmute|set|search|show|tell|remind|lock|shut|restart|take|read|send|"
          r"look|go|minimi[sz]e|maximi[sz]e|empty|save|draw|find|add|copy|click|type|summari[sz]e|give|say|clear|sleep|hibernate|record|move|delete|download|update|change|bring|reply|post|run|do)\b")
_CUT = re.compile(rf"\s*(?:[,;]\s*)?(?:\b(?:and\s+then|and\s+after\s+that|after\s+that|then|finally|and)\b\s*,?\s*|[,;]\s*)(?={_VERBS})", re.I)
_BACK = re.compile(r"\b(?:them|it|those|that|these|the\s+results?)\b", re.I)  # this step needs what the one before it found
# With a time at the end, only orders that cannot hold a time of their own: "text mom I'll be home at 7" is no plan.
_PLAIN = re.compile(r"(?:(?:set\s+(?:the\s+)?)?(?:light|dark)\s+mode|open|close|quit|launch|start|play|pause|turn|switch|mute|unmute|lock|shut|restart|set\s+(?:the\s+)?(?:volume|brightness|sound)|sleep|hibernate|check|empty|minimi[sz]e|maximi[sz]e|remind\s+me|do)\b", re.I)

# Words that can only mean a plan: "the light mode one", "it", "7 PM".
_MEANT = re.compile(r"\b(?:plans?|one)$|^(?:it|that|this)$|\d ?(?:am|pm)$|\d:\d\d$")


@dataclass
class When:
    at: datetime | None = None
    days: list[int] = field(default_factory=list)
    event: str = ""  # startup, download or app:NAME
    ask: str = ""  # the hour that could be morning or evening


def now() -> datetime:
    return datetime.now().replace(microsecond=0)


def clock(at: datetime) -> str:
    return f"{at.hour % 12 or 12}:{at:%M} {'AM' if at.hour < 12 else 'PM'}"


def day_words(at: datetime, today: datetime) -> str:
    n = (at.date() - today.date()).days
    return "today" if n == 0 else "tomorrow" if n == 1 else f"on {at:%A}" if 1 < n < 7 else f"on {at.day} {at:%B}"


def repeat_words(days: list[int]) -> str:
    return ("every day" if len(days) == 7 else "every weekday" if days == [0, 1, 2, 3, 4] else "every weekend" if days == [5, 6]
            else "every " + " and ".join(DAYS[d].capitalize() for d in days))


def following(at: datetime, days: list[int], after: datetime) -> datetime:
    while at <= after or days and at.weekday() not in days:
        at += timedelta(days=1)
    return at


def read_when(text: str, today: datetime) -> When | None:
    """What a time phrase means. None when it names no time or event."""
    got: dict[str, str] = {}
    for m in re.finditer(_PIECE, text, re.I):
        got.update({k: v.casefold() for k, v in m.groupdict().items() if v})
    if "boot" in got or "got" in got or "app" in got:
        return When(event="startup" if "boot" in got else "download" if "got" in got else "app:" + got["app"].strip())
    if "n" in got:
        n = {"a": 1, "an": 1}.get(got["n"], 0.5 if got["n"].startswith("half") else 0) or int(got["n"])
        unit = 3600 if got["unit"][0] == "h" else 60 if got["unit"][0] == "m" else 1
        return When(today + timedelta(seconds=(n + 0.5 * ("half" in got)) * unit))
    days = (list(range(7)) if "all" in got else list(range(5)) if "work" in got else [5, 6] if "free" in got
            else sorted({DAYS.index(d) for d in re.findall(_DAY, got["days"])}) if "days" in got else [])
    part = (re.search(r"morning|afternoon|evening|night", got.get("part", "") + (" night" if got.get("day") == "tonight" else "")) or [""])[0]
    if got.get("part", "").startswith("every") and not days:
        days = list(range(7))
    hour, minute, sure = 0, 0, True
    if "noon" in got:
        hour = 0 if got["noon"] == "midnight" else 12
    elif "h" in got or "h2" in got:
        raw = got.get("h") or got["h2"]
        hour, minute = int(raw), int(got.get("m") or got.get("m2") or 0)
        if hour > 23 or minute > 59 or "ap" in got and not 1 <= hour <= 12:
            return None
        if "ap" in got:
            hour = hour % 12 + 12 * (got["ap"][0] == "p")
        elif 1 <= hour <= 12 and not raw.startswith("0"):
            if part:
                hour = hour % 12 + 12 * (part in ("afternoon", "evening") or part == "night" and 5 <= hour < 12)
            else:
                sure = False
    elif part:
        hour, minute = _PARTS[part]
    else:
        return None  # a day alone is no time
    day = (got.get("day") or "").split()[-1:] or [""]
    if day[0] in ("today", "tonight", ""):
        base, named = today, bool(day[0])
    else:
        base, named = today + timedelta(days=1 if day[0] == "tomorrow" else (DAYS.index(day[0]) - today.weekday()) % 7), True
    at = base.replace(hour=hour % 24, minute=minute, second=0)
    if not sure:
        both = [base.replace(hour=hour % 12 + add, minute=minute, second=0) for add in (0, 12)]
        ahead = [b for b in both if b > today]
        if days or len(ahead) == 2:
            return When(both[0], days, ask=f"{hour}" + f":{minute:02}" * bool(minute))
        at = ahead[0] if ahead else both[0] + timedelta(days=1)
    elif at <= today and not days:
        if named and day[0] not in DAYS:
            return None  # "today at 7" when that is over
        at += timedelta(days=7 if day[0] in DAYS else 1)
    return When(following(at, days, today) if days else at, days)


def steps_of(text: str) -> list[str]:
    steps: list[str] = []
    for part in _CUT.split(text):
        part = re.sub(r"^(?:and|then|automatically)\s+", "", part.strip(" ,;."), flags=re.I)
        if part and steps and _BACK.search(part) and not re.match(r"(?:turn|switch)\b", part, re.I):
            steps[-1] += " and " + part
        elif part:
            steps.append(part)
    return steps[:12]


def split(words: str, today: datetime) -> tuple[When, list[str]] | None:
    """A sentence that clearly plans something, as its time and its steps."""
    text = _LEAD.sub("", " ".join(words.split())).strip(" .!?")
    phrases: list[list[int]] = []  # parts of a time that stand together: "every Sunday" "at 9 PM"
    for m in _WHEN.finditer(text):
        if phrases and not text[phrases[-1][1]:m.start()].strip(" ,"):
            phrases[-1][1] = m.end()
        else:
            phrases.append([m.start(), m.end()])
    phrases = [p for p in phrases if read_when(text[p[0]:p[1]], today)]
    if len(phrases) != 1:
        return None  # none, or two times: that is more than one plan
    begin, end = phrases[0]
    head, tail = text[:begin].strip(" ,"), text[end:].strip(" ,")
    head = re.sub(r"\s+(?:and|then)$", "", head, flags=re.I)
    if re.search(r"\b(?:from|of|about|for|named|called|since|until|before|after)$", head, re.I):
        return None  # "the photos from this morning": the time says which ones
    if head and not _PLAIN.match(head) or not head and not re.match(rf"(?:then\s+|please\s+|(?:can|could)\s+you\s+)*{_VERBS}", tail, re.I):
        return None
    if re.match(r"remind\s+me$", head, re.I):
        rest = f"remind me {tail}"
    else:
        rest = f"{head}, {_LEAD.sub('', tail)}" if head and tail and re.match(rf"(?:and\s+|then\s+)*{_VERBS}", tail, re.I) else head or _LEAD.sub("", tail)
        if head and tail and not re.match(rf"(?:and\s+|then\s+)*{_VERBS}", tail, re.I):
            return None  # words after the time that are no order
    when = read_when(text[begin:end], today)
    steps = steps_of(rest)
    return (when, steps) if when and steps else None


def told(plan: dict, today: datetime) -> str:
    """The time of a plan, as a part of a sentence."""
    if plan["event"]:
        return {"startup": "every time the PC starts", "download": "when the download is finished"}.get(plan["event"], f"every time you open {plan['event'][4:]}")
    at = datetime.fromisoformat(plan["when"])
    return f"{repeat_words(plan['days'])} at {clock(at)}" if plan["days"] else f"{day_words(at, today)} at {clock(at)}"


def brief(plan: dict, today: datetime) -> str:
    """The same for the list, where there is little room."""
    if plan["event"]:
        return {"startup": "PC starts", "download": "After the download"}.get(plan["event"], f"With {plan['event'][4:].title()}")
    at, days = datetime.fromisoformat(plan["when"]), plan["days"]
    if not days:
        t = day_words(at, today).removeprefix("on ")
        return f"{t[:1].upper()}{t[1:]} {clock(at)}"
    day = {7: "Daily", 5: "Weekdays"}.get(len(days)) if days in (list(range(7)), list(range(5))) else "Weekends" if days == [5, 6] else ", ".join(DAYS[d][:3].capitalize() for d in days) if len(days) > 1 else DAYS[days[0]].capitalize() + "s"
    return f"{day} {clock(at)}"


def in_a_row(steps: list[str]) -> str:
    return steps[0] if len(steps) == 1 else ", ".join(steps[:-1]) + ", then " + steps[-1]


def idle_seconds() -> float:
    class Info(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint), ("at", ctypes.c_uint)]
    info = Info(8)
    ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info))
    return ((ctypes.windll.kernel32.GetTickCount() - info.at) & 0xFFFFFFFF) / 1000


class Plans:
    def __init__(self, saved, card: Callable[[dict], None], close: Callable[[str], None], run: Callable[[dict], bool], changed: Callable[[], None], reminders,
                 open_apps: Callable[[], set[str]] = set, idle: Callable[[], float] = idle_seconds) -> None:
        self.saved, self.card, self.close, self.run, self.changed, self.reminders, self.open_apps, self.idle = saved, card, close, run, changed, reminders, open_apps, idle
        self.waiting: dict[str, tuple[dict, float]] = {}  # due: the plan, and when it starts by itself (infinite: only after a yes)
        self.last, self.said_at = "", 0.0  # the plan that was talked about, for "no wait, make it 8"
        self.asked: tuple[When, list[str], str, float] | None = None  # morning or evening?
        self.editing = ""
        self.apps: set[str] | None = None
        self.parts: tuple[set[str], set[str]] | None = None
        self.ticks = 0

    # -- the list
    def all(self) -> list[dict]:
        return self.saved["plans"]

    def _keep(self, plans: list[dict]) -> None:
        new = {p["id"]: p for p in plans}
        for old in self.all():  # one that is cancelled or changed on its last seconds must not start after all
            if new.get(old["id"]) != old:
                for id in (old["id"], old["id"] + "-now"):
                    if self.waiting.pop(id, None):
                        self.close(id)
        self.saved.set("plans", sorted(plans, key=lambda p: p["when"] or "~"))
        self.changed()

    def add(self, when: When, steps: list[str], id: str = "") -> dict:
        if len(self.all()) >= MOST:
            raise ValueError("there are too many plans: cancel some first")
        plan = {"id": id or "plan" + secrets.token_hex(4), "when": when.at.isoformat(timespec="seconds") if when.at else "", "days": when.days, "event": when.event,
                "steps": [s[:300] for s in steps], "paused": False, "skip": ""}
        self._keep([p for p in self.all() if p["id"] != plan["id"]] + [plan])
        self._about(plan["id"])
        return plan

    def _about(self, id: str) -> None:
        self.last, self.said_at = id, time.monotonic()

    def change(self, id: str, **new) -> None:
        self._keep([{**p, **new} if p["id"] == id else p for p in self.all()])

    def remove(self, id: str) -> None:
        self._keep([p for p in self.all() if p["id"] != id])

    def shown(self) -> list[dict]:
        today = now()
        return [{"id": p["id"], "text": in_a_row(p["steps"]), "when": ("Paused: " if p["paused"] else "") + brief(p, today), "plan": True, "paused": p["paused"]}
                for p in self.all()]

    def as_words(self, id: str) -> str:
        """For the box, so that it can be changed there."""
        p = next(p for p in self.all() if p["id"] == id)
        self.editing = id
        when = {"startup": "when I start my PC", "download": "when my download finishes"}.get(p["event"], f"when I open {p['event'][4:]}") if p["event"] else told(p, now())
        return f"{when[:1].upper()}{when[1:]}, {in_a_row(p['steps'])}"

    def confirm(self, plan: dict) -> str:
        """One short sentence: what was understood, and when."""
        t = told(plan, now())
        return f"OK, {t} I'll {in_a_row([re.sub(r'^remind me', 'remind you', s, flags=re.I) for s in plan['steps']])}."

    # -- talking
    def talk(self, words: str, last_task: str = "") -> str:
        """What to answer when these words make, change or ask about a plan. "" when they are about something else."""
        t = " ".join(words.casefold().replace("’", "'").split()).strip(" .!?")
        if self.asked and time.monotonic() - self.asked[3] < TALKING and (m := re.fullmatch(r"(?:in the |at |the )?(am|a\.m|pm|p\.m|morning|evening|afternoon|night)(?: please)?|\d{1,2}(?::\d\d)? ?(am|pm)", t)):
            when, steps, id, _ = self.asked
            self.asked = None
            late = (m[1] or m[2])[0] in "pean" and (m[1] or m[2])[:2] not in ("am", "a.")
            when.at = when.at.replace(hour=when.at.hour % 12 + 12 * late)
            when.at = following(when.at, when.days, now())
            return self._made(when, steps, id)
        return self._manage(t, last_task) or self._new(words)

    def _new(self, words: str) -> str:
        editing, self.editing = self.editing, ""
        got = split(words, now())
        if not got or len(got[1]) == 1 and re.match(r"remind me\b", got[1][0], re.I) and not got[0].event and not editing:
            return ""  # one reminder alone: reminders.py does that
        return self._made(*got, editing)

    def _made(self, when: When, steps: list[str], id: str = "") -> str:
        if when.ask:
            self.asked = When(when.at, when.days, when.event), steps, id, time.monotonic()
            return f"Is that {when.ask} in the morning or in the evening?"
        try:
            return self.confirm(self.add(when, steps, id))
        except ValueError as exc:
            return str(exc)[:1].upper() + str(exc)[1:] + "."

    def _find(self, ref: str) -> list[dict]:
        ref = re.sub(r"^(?:the|my|that|this)\s+|\s+(?:one|plan|task|thing)$|^plan$", "", re.sub(r"^(?:the|my|that|this)\s+(?=\S)", "", ref.strip())).strip()
        if ref in ("", "it", "that", "this", "one", "plan"):
            return [p for p in self.all() if p["id"] == self.last and time.monotonic() - self.said_at < TALKING]
        if m := re.fullmatch(r"(\d{1,2})(?::(\d\d))?\s*(am|pm)?(?:\s*o'?clock)?", ref):
            return [p for p in self.all() if p["when"] and (at := datetime.fromisoformat(p["when"])).hour % 12 == int(m[1]) % 12 and at.minute == int(m[2] or 0)
                    and (not m[3] or (at.hour > 11) == (m[3] == "pm"))]
        want = [w for w in re.findall(r"\w+", ref) if w not in ("the", "a", "my", "and", "at")]
        return [p for p in self.all() if want and all(w in " ".join(p["steps"] + [p["event"], repeat_words(p["days"]) if p["days"] else ""]).casefold() for w in want)]

    def _one(self, ref: str) -> tuple[dict | None, str]:
        hits = self._find(ref)
        if len(hits) == 1:
            self._about(hits[0]["id"])
            return hits[0], ""
        if hits:
            return None, "Which one: " + ", or ".join(f"{in_a_row(p['steps'])[:60]} ({told(p, now())})" for p in hits[:4]) + "?"
        return None, "I have no plan like that." if re.search(r"\b(?:one|plan)$", ref) else ""

    def _manage(self, t: str, last_task: str) -> str:
        if re.fullmatch(r"(?:what(?:'s| is| do you have| have you got)(?: is)? (?:planned|scheduled|coming up)|(?:show(?: me)?|list|read)(?: me)? (?:my|the|your|all) (?:plans|schedule)|(?:my|your) plans|what are (?:my|your) plans)(?: for)?(?: (today|tomorrow))?", t):
            return self._listed("tomorrow" if t.endswith("tomorrow") else "today" if t.endswith("today") else "")
        if re.fullmatch(r"what did i miss|what happened while i was (?:away|gone)|did i miss anything", t):
            return self.missed()
        if m := re.fullmatch(r"(?:(?:no|oh|sorry|actually|wait|hang on)[, ]+)*(?:(?:move|change|push|shift|put|reschedule) (?P<ref>.+?) (?:back |forward )?(?:to|at)|make (?P<it>it|that)(?: at)?) (?P<to>.+)", t):
            return self._moved(m["ref"] or "it", m["to"])
        if m := re.fullmatch(r"skip (?P<ref>.+?)(?: (?P<day>today|tomorrow|this time|next time|tonight))?", t):
            if not _MEANT.search(m["ref"]):
                return ""
            plan, say = self._one(m["ref"])
            if not plan or not plan["when"]:
                return say
            at = datetime.fromisoformat(plan["when"])
            if not plan["days"]:
                self.remove(plan["id"])
                return f"OK, I won't {in_a_row(plan['steps'])}. It was planned only once, so it's gone."
            if m["day"] in ("today", "tomorrow", "tonight"):
                day = now().date() + timedelta(days=m["day"] == "tomorrow")
                while at.date() < day:
                    at = following(at, plan["days"], at)
                if at.date() != day:
                    return f"There's nothing to skip: it's planned {told(plan, now())}."
            self.change(plan["id"], skip=at.date().isoformat())
            return f"OK, I skip it {day_words(at, now())}. After that it goes on {repeat_words(plan['days'])}."
        if m := re.fullmatch(r"(?P<do>cancel|delete|remove|forget|pause|resume|unpause|continue) (?P<ref>all (?:my |the )?plans|.+)", t):
            if m["ref"].startswith("all ") and m["ref"].endswith("plans"):
                n = len(self.all())
                self._keep([] if m["do"] in ("cancel", "delete", "remove", "forget") else [{**p, "paused": m["do"] == "pause"} for p in self.all()])
                return f"OK, that's done for {n} plan{'s' * (n != 1)}." if n else "There are no plans."
            if m["do"] != "cancel" and not _MEANT.search(m["ref"]):
                return ""  # "pause the music", "delete the file"
            plan, say = self._one(m["ref"])
            if not plan:
                return say
            if m["do"] in ("cancel", "delete", "remove", "forget"):
                self.remove(plan["id"])
                return f"OK, cancelled: {in_a_row(plan['steps'])}."
            self.pause(plan["id"], m["do"] == "pause")
            return f"OK, it's paused: {in_a_row(plan['steps'])}." if m["do"] == "pause" else self.confirm(next(p for p in self.all() if p["id"] == plan["id"]))
        if m := re.fullmatch(rf"(?:and |can you |please )*(?:also )?(?:do (?:that|it|this)(?: again)?(?: also| too)? )?(?:also )?(?P<when>(?:on|every|each|daily|tomorrow|in|at|weekdays)\b.+?|every ?day|daily|tomorrow)(?: too| as well| also)?", t):
            return self._again(t, m["when"], last_task)
        return ""

    def pause(self, id: str, on: bool) -> None:
        p = next((p for p in self.all() if p["id"] == id), None)
        if p:
            at = following(datetime.fromisoformat(p["when"]), p["days"], now()).isoformat(timespec="seconds") if p["when"] and not on else p["when"]
            self.change(id, paused=on, when=at)

    def _moved(self, ref: str, to: str) -> str:
        if not re.match(r"(?:\d|noon|midnight|tomorrow|today|tonight|in |every |on |at |next |weekdays|daily|" + _DAY + ")", to):
            return ""
        if _WHEN.sub("", re.sub(r"^(?=\d|noon|midnight)", "at ", to)).replace("next", "").strip(" ,"):
            return ""  # "make it in French"
        plan, say = self._one(ref)
        if not plan or not plan["when"]:
            return say
        was = datetime.fromisoformat(plan["when"])
        to = re.sub(r"^(?=\d|noon|midnight)", "at ", to) if not re.search(r"\bat \d", to) else to
        new = read_when(to, now())
        if not new or not new.at:  # only another day
            day = read_when(f"{to} at {was:%H}:{was:%M}", now())
            if not day or not day.at:
                return ""
            new = day
        elif new.ask or re.search(r"\bat (?:1[0-2]|[1-9])(?::\d\d)?$", to):  # "make it 8" stays in the same half of the day
            new = When(new.at.replace(hour=new.at.hour % 12 + 12 * (was.hour > 11)), new.days)
        days = new.days or plan["days"]
        named = re.search(rf"today|tonight|tomorrow|{_DAY}|^in ", to)
        at = new.at if named else was.replace(hour=new.at.hour, minute=new.at.minute, second=0)
        self.change(plan["id"], when=following(at, days, now()).isoformat(timespec="seconds"), days=days, skip="")
        return self.confirm(next(p for p in self.all() if p["id"] == plan["id"]))

    def _again(self, t: str, when: str, last_task: str) -> str:
        if _WHEN.sub("", when).strip(" ,"):
            return ""  # words that are no time: "in a new tab"
        follow, again = re.match(r"(?:and |can you |please )*also\b|.*\b(?:too|also|as well)$", t), re.search(r"\bdo (?:that|it|this)\b", t)
        plan = next((p for p in self._find("it")), None)
        got = read_when(when, now())
        if plan and (follow or again) and plan["when"]:
            was = datetime.fromisoformat(plan["when"])
            got = got or read_when(f"{when} at {was:%H}:{was:%M}", now())
            if not got or not got.at:
                return ""
            if got.days and (got.at.hour, got.at.minute) == (was.hour, was.minute):  # the same plan on more days
                days = sorted({*(plan["days"] or [was.weekday()]), *got.days})
                self.change(plan["id"], days=days, when=following(was.replace(year=now().year, month=now().month, day=now().day), days, now()).isoformat(timespec="seconds"))
                return self.confirm(next(p for p in self.all() if p["id"] == plan["id"]))
            return self._made(got, plan["steps"])
        if again and last_task:
            got = got or read_when(f"{when} at {now():%H}:{now():%M}", now())
            return self._made(got, steps_of(last_task) or [last_task]) if got else ""
        return ""

    def _listed(self, day: str) -> str:
        today = now()
        def on(p: dict) -> bool:
            if not day or p["event"]:
                return True
            want = today.date() + timedelta(days=day == "tomorrow")
            at = datetime.fromisoformat(p["when"])
            return at.date() == want or bool(p["days"]) and at.date() <= want and want.weekday() in p["days"]
        rows = [f"{'Paused, ' * p['paused']}{(w := told(p, today))[:1].upper()}{w[1:]}: {in_a_row(p['steps'])}" for p in self.all() if on(p)]
        rows += [f"{r['when']}: {r['text']}" for r in self.reminders.shown() if not day or r["when"].casefold().startswith(day)]
        return "\n".join(rows) if rows else f"Nothing is planned{' for ' + day if day else ''}."

    # -- what happened
    def happened(self, text: str) -> None:
        self.saved.set("ran", [*self.saved["ran"], {"when": now().isoformat(timespec="minutes"), "text": text[:400], "seen": False}][-20:])

    def missed(self) -> str:
        rows = [f"{day_words(at := datetime.fromisoformat(r['when']), now()).capitalize()} at {clock(at)}: {r['text']}" for r in self.saved["ran"] if not r["seen"]]
        rows += [f"Waiting for your yes: {in_a_row(p['steps'])}" for p, start in self.waiting.values() if start == float("inf")]
        self.saved.set("ran", [{**r, "seen": True} for r in self.saved["ran"]])
        return "\n".join(rows) or "You didn't miss anything. No plan ran since you last asked."

    # -- when it is time
    def tick(self) -> None:
        """Called every second, and nearly free when nothing is due."""
        if not self.all() and not self.waiting:
            return
        at, self.ticks = now(), self.ticks + 1
        for p in list(self.all()):
            if p["paused"] or not p["when"] or p["id"] in self.waiting or datetime.fromisoformat(p["when"]) > at:
                continue
            when = datetime.fromisoformat(p["when"])
            if p["days"]:  # the plan goes on; what runs now is a copy
                self.change(p["id"], when=following(when, p["days"], at).isoformat(timespec="seconds"), skip="" if p["skip"] and p["skip"] <= when.date().isoformat() else p["skip"])
                if p["skip"] == when.date().isoformat():
                    continue
                p = {**p, "id": p["id"] + "-now"}
            self._due(p, late=at - when > LATE)
        if self.ticks % 3 == 0:
            self._events()
        for id, (p, start) in list(self.waiting.items()):
            if time.monotonic() >= start:
                self._go(id)

    def _due(self, p: dict, late: bool = False) -> None:
        busy = self.idle() < 60
        self.waiting[p["id"]] = p, float("inf") if late else time.monotonic() + HEADS_UP * busy
        if late:
            was = datetime.fromisoformat(p["when"])
            self.card({"id": p["id"], "when": f"Missed: {day_words(was, now()) if was.date() >= now().date() else f'{was:%A}'} {clock(was)}", "routine": in_a_row(p["steps"]),
                       "text": f"The PC was off or asleep. Do you still want me to {in_a_row(p['steps'])}?"})
        elif busy:
            self.card({"id": p["id"], "when": f"Starts in {HEADS_UP} seconds", "routine": in_a_row(p["steps"]), "text": f"I'm about to {in_a_row(p['steps'])}."})

    def _go(self, id: str) -> None:
        p, _ = self.waiting.get(id, (None, 0))
        if p and self.run(p):  # False: a task is running, so it waits for its end
            self.waiting.pop(id, None)
            self.close(id)
            if not p["event"].startswith(("app:", "startup")) and not p["days"]:
                self.remove(id)

    def hold(self, step: str) -> None:
        """A step that needs a yes while nobody is there: it waits on a card."""
        id = "plan" + secrets.token_hex(4)
        p = {"id": id, "when": now().isoformat(timespec="seconds"), "days": [], "event": "", "steps": [step], "paused": False, "skip": ""}
        self.waiting[id] = p, float("inf")
        self.card({"id": id, "when": "Waiting for your yes", "routine": step, "text": f"I left this for you: {step}. Shall I do it now?"})

    def answer(self, id: str, what: str) -> None:
        """Start, later or skip, pressed on the card."""
        p, _ = self.waiting.get(id, (None, 0))
        if not p:
            return
        if what == "start":
            self.waiting[id] = p, 0.0
            return
        del self.waiting[id]
        if not p["event"] and not p["days"]:
            self.remove(id)
        if what == "later":
            self.add(When(now() + timedelta(minutes=10)), p["steps"])

    def started(self) -> None:
        """Sayso has just started: if the PC has too, that is an event."""
        if ctypes.windll.kernel32.GetTickCount64() < 600_000:
            self._fire(lambda e: e == "startup")

    def _fire(self, which: Callable[[str], bool]) -> None:
        for p in self.all():
            if p["event"] and not p["paused"] and p["id"] not in self.waiting and which(p["event"]):
                self._due(p)

    def _events(self) -> None:
        kinds = {p["event"].partition(":")[0] for p in self.all() if not p["paused"]}
        if "app" in kinds:
            apps, before = self.open_apps(), self.apps
            self.apps = apps
            new = apps - before if before is not None else set()
            if new:
                self._fire(lambda e: e.startswith("app:") and any(e[4:].casefold() in n for n in new))
        else:
            self.apps = None
        if "download" in kinds:
            parts, others = self.reminders._files()
            before = self.parts
            self.parts = (parts or before[0], before[1]) if before else (parts, others)
            if self.parts[0] and not self.parts[0] & parts:
                self.parts = None
                self._fire(lambda e: e == "download")
        else:
            self.parts = None
