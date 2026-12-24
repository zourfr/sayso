"""One sentence for a message: "message Sam on Discord: I'm on my way". The chat is found by its name, the text is the user's own, and sending asks as always."""
from __future__ import annotations

import re
from typing import NamedTuple

APPS = {"discord": ("Discord PTB", "Discord Canary", "Discord"), "telegram": ("Telegram Desktop", "Telegram"), "slack": ("Slack",), "whatsapp": ("WhatsApp",),
        "messenger": ("Messenger",), "zalo": ("Zalo",), "signal": ("Signal",), "teams": ("Microsoft Teams", "Teams")}
JUMP = {"discord": "ctrl+k", "slack": "ctrl+k", "telegram": "ctrl+k"}  # the keys that search for a chat
_PLEASE = r"(?:(?:hey|hi|yo|please|can you|could you|can u|pls)[ ,]+)*"
_APP = rf"(?:\s+(?:on|in|via|through|with)\s+(?P<app>{'|'.join(APPS)}|discord ptb|discord canary))?"
_IN = r"(?:\s+in\s+(?P<lang>[a-z]{4,20}))?"
_WHO = r"(?P<who>[^\s:,\"“”][^:,\"“”]{0,40}?)"
_FIRST = rf"(?:open\s+(?P<app0>{'|'.join(APPS)}|discord ptb|discord canary)\s*,?\s+(?:and then|and|then)\s+)?"
_OWN = r"(?:i|i'm|i'll|i've|i'd|we|we're|we'll|it's|there's)\s"
_SEND = r"(?:\s*,?\s+(?:and then|and|then)\s+send(?:\s+it)?)?"
_QUOTE = r"[\"“](?P<quoted>[^\"“”]{1,1500})[\"”]"
_THEN = rf"\s*,?\s+(?:and then|and|then)\s+(?:send|type|tell|say(?:\s+to)?|message|text)(?:\s+(?:them|him|her|to them|to him|to her))?{_IN}"
_FORMS = [re.compile(_PLEASE + form + r"[ .!]*", re.I | re.S) for form in (
    rf"(?:message|text|dm|msg|write to)\s+{_WHO}{_APP}{_IN}\s*(?:[:,]|\bsaying\b)?\s*{_QUOTE}",
    rf"(?:message|text|dm|msg|write to)\s+{_WHO}{_APP}{_IN}\s*(?::|,?\s+saying(?:\s+that)?\s)\s*(?P<bare>\S.{{0,1500}}?)",
    rf"(?:message|text|dm|msg)\s+{_WHO}{_APP}{_IN}\s+that\s+(?P<own>{_OWN}.{{1,1500}}?){_SEND}",
    rf"(?:send|say|type)\s+{_QUOTE}\s+to\s+{_WHO}{_APP}{_IN}",
    rf"send\s+{_WHO}{_APP}{_IN}\s+{_QUOTE}",
    rf"{_FIRST}(?:click(?:\s+on)?|open|go to)\s+{_WHO}(?:'s)?\s+(?:dms?|chat){_APP}{_THEN}\s*:?\s*{_QUOTE}{_SEND}",
    rf"{_FIRST}(?:click(?:\s+on)?|open|go to)\s+{_WHO}(?:'s)?\s+(?:dms?|chat){_APP}{_THEN}\s+that\s+(?P<own>{_OWN}.{{1,1500}}?){_SEND}",
    rf"(?:send|type|say|tell)\s+(?:this\s+|it\s+)?(?:to\s+)?(?P<open>them|him|her){_IN}\s*[:,]?\s*{_QUOTE}{_SEND}")]
_CHAT = re.compile(_PLEASE + rf"{_FIRST}(?:click(?:\s+on)?|open|go to)\s+(?:the\s+)?{_WHO}(?:'s)?\s+(?:dms?|chat){_APP}[ .!]*", re.I)
_NOBODY = {"me", "them", "him", "her", "it", "this", "that", "everyone", "everybody", "someone", "back", "all", "us", "you", "a", "the", "group", "new", "last", "first", "next", "previous", "other", "same"}
_LANGUAGES = {"vietnamese", "english", "spanish", "french", "german", "italian", "portuguese", "japanese", "korean", "chinese", "russian", "arabic", "hindi", "thai",
              "indonesian", "dutch", "polish", "turkish", "swedish", "ukrainian", "greek", "czech", "danish", "finnish", "norwegian", "malay", "filipino", "tagalog"}


class Message(NamedTuple):
    who: str  # "" for the chat that is open
    text: str
    app: str  # "discord", or "" when they named none
    language: str  # to translate it into, or ""


def wanted(task: str) -> Message | None:
    """Who and what, when the words leave no doubt about either."""
    said = " ".join(task.split()).replace("’", "'")
    for form in _FORMS:
        if not (m := form.fullmatch(said)):
            continue
        got = m.groupdict()
        if got.get("open"):  # whoever the chat in front is with
            lang = (got["lang"] or "").casefold()
            return Message("", got["quoted"].strip(), "", lang.capitalize()) if not lang or lang in _LANGUAGES else None
        who = _name(got["who"])
        lang = (got.get("lang") or "").casefold()
        text = (got.get("quoted") or got.get("bare") or got.get("own") or "").strip()
        if not text or not who or lang and lang not in _LANGUAGES:
            return None
        app = (got.get("app") or got.get("app0") or "").casefold()
        return Message(who, text, app, lang.capitalize())
    return None


def chat(task: str) -> Message | None:
    """Only the chat with somebody: "open Discord and click on Sam's dm"."""
    m = _CHAT.fullmatch(" ".join(task.split()).replace("’", "'"))
    return Message(who, "", (m["app"] or m["app0"] or "").casefold(), "") if m and (who := _name(m["who"])) else None


def _name(said: str) -> str:
    """A person as the user calls them, or "" when it may be something else."""
    who = re.sub(r"^(?:to|my friend)\s+|(?:'s)?\s+(?:dms?|chat)$", "", said.strip(), flags=re.I).strip()
    return "" if not who or who.casefold().split()[0] in _NOBODY or len(who.split()) > 4 or re.search(r"\b(?:and|or|about|then)\b", who, re.I) else who


def other(field: str) -> str:
    """Who the box to type in says the chat is with: "Message @Sam" is Sam."""
    m = re.fullmatch(r"(?:message|write to|nhắn tin (?:cho|tới)|nhắn cho)\s+@?(\S.*)", field.strip(), re.I)
    return m[1].strip() if m else ""


def names(app: str) -> tuple[str, ...]:
    """What the app may be called, best first."""
    kind = app.split()[0] if app else ""
    all_ = APPS.get(kind, ())
    return tuple(sorted(all_, key=lambda n: n.casefold() != app)) if " " in app else all_


def letters(text: str) -> str:
    return "".join(re.findall(r"\w", text.casefold()))


def shows(name: str, title: str, field: str) -> bool:
    """Whether the window or the box to type in is about this person."""
    want = letters(name)
    return len(want) > 1 and (want in letters(title) or bool(re.search(r"message|write|nhắn|tin nhắn|type|@", field, re.I)) and want in letters(field))


def person(control: str) -> str:
    """The name on a row such as "sam (direct message), 2 unread"."""
    return re.split(r"\s*[(,]", control.strip(), maxsplit=1)[0].strip()
