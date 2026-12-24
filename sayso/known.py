"""What the user tells Sayso for good: facts, their own words for things, and the file that carries it all to another PC. No AI needed."""
from __future__ import annotations

import json
import re
import time
from datetime import datetime
from pathlib import Path

from . import do_desk, safety

MOST, LONG = 40, 300
_told = [-1e9]  # when something was last remembered: "forget that" also means "never mind"
_LEAD = r"(?:(?:hey |ok )?(?:sayso,? )?(?:please |can you |could you )?)"
_REMEMBER = re.compile(rf"{_LEAD}(?:remember|keep in mind|note for later|don't forget)(?: this)?(?:,? that\b|:)\s*(?P<fact>.+)", re.I | re.S)
_MINE = re.compile(rf"{_LEAD}remember (?!.*\blayout\b)(?P<fact>(?:my|i am|i'm|i|we|our)\b.+)", re.I | re.S)
_LIST = re.compile(rf"{_LEAD}(?:what do you (?:know|remember)(?: about me)?|what have you remembered|(?:show|tell) me what you (?:know|remember)(?: about me)?|what did i (?:tell|ask) you to remember)", re.I)
_FORGET = re.compile(rf"{_LEAD}forget (?:(?P<all>(?:everything|all)(?: (?:that )?you (?:know|remember)(?: about me)?| about me| i told you))|(?P<last>that|the last (?:one|thing))|(?:that |about |what i said about )?(?P<which>.+))", re.I)
_MEANS = re.compile(rf"{_LEAD}(?:when(?:ever)? i say|if i say)\s+(?:[\"“](?P<q>[^\"”]+)[\"”]|(?P<name>[^,]+?))\s*(?:,\s*(?:then\s+)?|\s+(?=i mean\b|you should\b|(?:just )?do\b))"
                    r"(?:i mean|you should|i want you to|just do|do this:?|it means)?\s*[\"“]?(?P<task>.+?)[\"”]?", re.I | re.S)
_SAVE = re.compile(rf"{_LEAD}(?:save|back ?up|export) (?:my |the )?(?:sayso )?(?:setup|set-up|settings)(?: to a file)?", re.I)
_LOAD = re.compile(rf"{_LEAD}(?:load|restore|import|bring back) (?:my |the )?(?:saved |sayso )*(?:setup|set-up|settings|backup)(?: from (?:a |the )?file)?", re.I)
_HELP = re.compile(rf"{_LEAD}(?:what can (?:you do|i (?:say|ask)(?: you)?)(?: here)?|what do i say|help(?: me)?|show me (?:some )?examples|what are you able to do)", re.I)
# What may travel in a file. Keys, permissions, the mode and what was done stay on this PC.
_LISTS = {"facts": None, "routines": "name", "texts": "name", "howtos": "name"}
_PLAIN = ("instructions", "app_notes", "words", "never")

_ANYWHERE = ["open Spotify and play Say So by Doja Cat", "click Send", "type “on my way” and send it", "every weekday at 8 AM open Claude", "tidy my downloads", "why is my PC slow?",
             "remember that my dog is called Mochi", "when I say work time, open Claude and turn on do not disturb", "make a budget sheet for a trip to Da Nang", "undo that"]
_HERE = (({"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe"},
          ["summarize this page", "tell me when this page changes", "search on YouTube for lo-fi", "quiz me on this page", "close the tab"]),
         ({"discord.exe", "discordptb.exe", "telegram.exe", "whatsapp.exe", "slack.exe", "ms-teams.exe"}, ["click on the chat with Sam", "type “be right there” and send it", "translate this to Vietnamese", "catch me up on this chat"]),
         ({"explorer.exe"}, ["tidy my downloads", "zip my photos folder", "find duplicate photos", "make these pictures smaller", "show my biggest files"]),
         ({"winword.exe", "notepad.exe", "excel.exe", "powerpnt.exe"}, ["fix the spelling of this", "make this shorter", "read this aloud", "make it a Word file in Documents"]),
         ({"spotify.exe"}, ["play Say So by Doja Cat", "next song", "volume 30", "pause when I'm in a call"][:3]))


def _clean(text: str) -> str:
    return " ".join(text.replace("’", "'").split()).strip()


_NUMBERS = re.compile(r"\b\d{3}-\d{2}-\d{4}\b|\b(?:ssn|social security|passport|national id|id (?:card|number)|account number|iban|routing number)\b|\b(?:code|combination)\b[^.]{0,20}?\d{3,}", re.I)


def _secret(text: str) -> bool:
    return bool(_NUMBERS.search(text) or safety.secret_name(text) or safety.a_card(text) or any(do_desk._KEYLIKE.fullmatch(w) for w in text.split()))


def examples(exe: str = "") -> str:
    here = next((lines for apps, lines in _HERE if exe.casefold() in apps), [])
    rows = (["In this app:", *(f"• {e}" for e in here), "", "Anywhere:"] if here else ["You can say things like:"]) + [f"• {e}" for e in _ANYWHERE[:6 if here else 10]]
    return "\n".join([*rows, "", "Or just say what you want done. I ask before anything risky."])


def told(saved) -> str:
    """For the model: the user's own instructions and what they asked to remember."""
    facts = "\n".join(f"- {f}" for f in saved["facts"])
    return "\n".join(filter(None, [saved["instructions"], facts and "What they asked you to remember about them (use it only where it matters):\n" + facts]))


def talk(words: str, saved, exe: str = "", docs: Path | None = None) -> str:
    """The answer when this is about what Sayso knows, else ""."""
    text = _clean(words).rstrip(" .!?")
    if _HELP.fullmatch(text):
        return examples(exe)
    if m := _REMEMBER.fullmatch(text) or _MINE.fullmatch(text):
        return _remember(m["fact"].strip(), saved)
    if _LIST.fullmatch(text):
        return "You asked me to remember:\n" + "\n".join(f"• {f}" for f in saved["facts"]) if saved["facts"] else "Nothing yet. Say “remember that …” and I'll keep it on this PC."
    if m := _MEANS.fullmatch(text):
        return _means((m["q"] or m["name"]).strip(" .,!?"), m["task"].strip(), saved)
    if m := _FORGET.fullmatch(text):
        return _forget(m, saved)
    if _SAVE.fullmatch(text):
        return save(saved, docs or _documents())
    return ""


def loads(words: str) -> bool:
    return bool(_LOAD.fullmatch(_clean(words).rstrip(" .!?")))


def _remember(fact: str, saved) -> str:
    if len(fact) > LONG:
        return "That's a lot at once. Tell me the short version, and I'll remember it."
    if _secret(fact):
        return "I don't keep passwords, keys or card numbers. A password manager is the right place for that."
    facts = [f for f in saved["facts"] if f.casefold() != fact.casefold()]
    if len(facts) >= MOST:
        return f"I already remember {MOST} things. Say “what do you remember”, then “forget …” for one of them."
    saved.set("facts", [*facts, fact])
    _told[0] = time.monotonic()
    return f"I'll remember that: {fact}."


def _forget(m, saved) -> str:
    facts = saved["facts"]
    if m["all"]:
        saved.set("facts", [])
        return "I forgot everything you asked me to remember." if facts else "There was nothing to forget."
    if m["last"]:
        if not facts or time.monotonic() - _told[0] > 300:
            return ""
        saved.set("facts", facts[:-1])
        return f"Forgotten: {facts[-1]}."
    which = re.sub(r"^(?:my|the|what)\s+|\s+means$", "", m["which"], flags=re.I).strip(" \"“”")
    if saved.routine(which):
        saved.remove_routine(next(r["name"] for r in saved["routines"] if r["name"].casefold().strip(" .!?") == which.casefold()))
        return f"“{which}” no longer means anything special."
    words = set(re.findall(r"\w+", which.casefold())) - {"it", "this", "that", "about", "what", "i", "said", "all", "the", "a"}
    hits = [f for f in facts if words and words <= set(re.findall(r"\w+", f.casefold()))]
    if len(hits) == 1:
        saved.set("facts", [f for f in facts if f != hits[0]])
        return f"Forgotten: {hits[0]}."
    return "That fits more than one thing:\n" + "\n".join(f"• {f}" for f in hits) if hits else ""


def _means(name: str, task: str, saved) -> str:
    if not name or not task or len(name) > 60 or name.casefold() == task.casefold():
        return ""
    if _secret(task):
        return "I don't keep passwords, keys or card numbers, so I left that out."
    saved.add_routine(name, task)
    return f"OK. When you say “{name}”, I'll {task[0].lower() + task[1:] if not task[:2].isupper() else task}."


# ---- to another PC and back
def _documents() -> Path:
    from . import do_files
    return Path(do_files._known()["Documents"])


def save(saved, folder: Path) -> str:
    data = {"sayso": 1, **{k: saved[k] for k in (*_LISTS, *_PLAIN)}, "plans": saved["plans"]}
    left = 0
    for k in (*_LISTS, "plans"):  # what a person may have put there long ago
        safe = [v for v in data[k] if not any(map(_secret, [v] if isinstance(v, str) else [s for x in v.values() for s in (x if isinstance(x, list) else [x]) if isinstance(s, str)]))]
        left, data[k] = left + len(data[k]) - len(safe), safe
    for k in _PLAIN:
        safe = [line for line in data[k].split("\n") if not _secret(line)]
        left, data[k] = left + data[k].count("\n") + 1 - len(safe), "\n".join(safe)
    file = folder / f"Sayso setup {datetime.now():%Y-%m-%d %H.%M}.json"
    try:
        with open(file, "x", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
    except FileExistsError:
        return f"It's already saved: {file.name} in Documents."
    except OSError:
        return "I couldn't write to your Documents folder."
    return f"Saved as “{file.name}” in Documents: routines, plans, texts, app notes and what you asked me to remember. Your keys are not in it.{f" I left out {left} that looked like a password or code." if left else ""}\nOn another PC, put it in Documents and say “load my setup”."


def newest(folder: Path | None = None) -> tuple[Path, dict] | None:
    for file in sorted((folder or _documents()).glob("Sayso setup *.json"), key=lambda f: f.name, reverse=True):
        try:
            if file.stat().st_size < 2_000_000 and isinstance(data := json.loads(file.read_text(encoding="utf-8-sig")), dict) and data.get("sayso") == 1:
                return file, data
        except (OSError, ValueError, RecursionError):
            continue
    return None


def holds(data: dict) -> str:
    """What a file brings, before any of it is taken over."""
    names = {"facts": "things to remember", "routines": "routines", "texts": "texts", "howtos": "how-tos", "plans": "plans"}
    parts = [f"{len(data[k])} {n}" for k, n in names.items() if isinstance(data.get(k), list) and data[k]] + ["your instructions" for _ in [0] if data.get("instructions")]
    return ", ".join(parts) or "nothing"


def load(saved, data: dict) -> str:
    """Adds what is new. Nothing of the user's is replaced, and plans arrive paused."""
    added = []
    for name, by in _LISTS.items():
        new = [v for v in data.get(name, []) if saved._fits(name, [v])] if isinstance(data.get(name), list) else []
        have = {(v[by] if by else v).casefold() for v in saved[name]}
        new = [v for v in new if (v[by] if by else v).casefold() not in have and not (not by and (_secret(v) or len(v) > LONG))]
        merged = [*saved[name], *new][:{"facts": MOST, "howtos": 20}.get(name, 200)]
        if len(merged) > len(saved[name]):
            added.append(f"{len(merged) - len(saved[name])} {({'facts': 'things to remember', 'howtos': 'learned how-tos'}).get(name, name)}")
            saved.set(name, merged)
    for name in _PLAIN:
        text = data.get(name)
        if isinstance(text, str) and text.strip() and not saved[name].strip() and saved._fits(name, text):
            added.append({"never": "your never-touch list", "app_notes": "app notes", "words": "your words"}.get(name, name))
            saved.set(name, text)
    ids = {p["id"] for p in saved["plans"]}
    plans = [{**p, "paused": True} for p in data.get("plans", []) if saved._fits("plans", [p]) and p["id"] not in ids] if isinstance(data.get("plans"), list) else []
    if plans:
        saved.set("plans", [*saved["plans"], *plans][:50])
        added.append(f"{len(plans)} plan{'s' * (len(plans) > 1)}, paused until you resume them")
    return "Added " + ", ".join(added) + "." if added else "Everything in that file is already here."
