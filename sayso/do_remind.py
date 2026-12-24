"""Actions for reminders and downloads (see reminders.py)."""
from __future__ import annotations

from datetime import datetime

from . import undo
from .extras import ALLOW, QUOTED, Action
from .reminders import EVERY, in_words, now


def _when(cmd) -> datetime:
    try:
        return datetime.fromisoformat(f"{cmd.options['day']}T{cmd.options['at'].zfill(5)}")
    except ValueError:
        raise ValueError("write the time as YYYY-MM-DD HH:MM") from None


def _store(agent):
    if getattr(agent, "reminders", None) is None:
        raise ValueError("reminders don't work here")
    return agent.reminders


def _remind(cmd, agent) -> str:
    routine = cmd.options.get("routine", "")
    if routine and not _store(agent).saved.routine(routine):
        raise ValueError(f"there is no routine called {routine!r}: {', '.join(r['name'] for r in _store(agent).saved['routines']) or 'none is saved'}")
    item = _store(agent).add(_when(cmd), cmd.text or routine, cmd.options.get("every", ""), routine)
    undo.keep(("reminder", item["id"]), f"the reminder “{item['text'][:60]}” is gone", lambda: _store(agent).remove(item["id"]))
    return f"set for {item['when'].replace('T', ' ')}"


def _say(cmd, doing: bool) -> str:
    when, every, routine = _when(cmd), cmd.options.get("every", ""), cmd.options.get("routine", "")
    what = f"“{cmd.text or routine}”" + (f" and offer to start “{routine}”" if routine else "")
    return f"{'Setting a reminder' if doing else 'Remind you'}: {what}, {in_words(when, now())}" + (f", {EVERY[every]}" if every else "")


def _forget(cmd, agent) -> str:
    n = _store(agent).remove(cmd.text or "all")
    if not n:
        raise ValueError("no reminder has that text")
    return f"{n} removed"


def _tell(agent) -> list[str]:
    at = now()
    rows = [f"Now: {at:%A %Y-%m-%d %H:%M}"]
    if getattr(agent, "reminders", None) is not None and (all_ := agent.reminders.shown()):
        rows.append("Reminders: " + "; ".join(f"{r['when']} \"{r['text'][:60]}\"" for r in all_[:8]))
    return rows


_fine = lambda cmd: (ALLOW, "")
ACTIONS = [
    Action("remind", rf"(?P<day>\d{{4}}-\d\d-\d\d)\s+(?P<at>\d\d?:\d\d)(?:\s+(?P<every>daily|weekdays|weekly))?"
                     rf"(?:\s+routine\s+{QUOTED.format('routine')})?(?:\s+{QUOTED.format('text')})?",
           'remind YYYY-MM-DD HH:MM [daily|weekdays|weekly] "text"      remind the user at that time\n'
           'remind YYYY-MM-DD HH:MM [daily|weekdays|weekly] routine "name"      offer to start a saved routine then',
           _say, _fine, _remind, sure=True),
    Action("unremind", rf"(?:all|{QUOTED.format('text')})", 'unremind "part of its text"|all      take reminders back',
           lambda cmd, doing: ("Removing" if doing else "Remove") + (f" the reminder “{cmd.text}”" if cmd.text else " all reminders"),
           _fine, _forget, sure=True),
    Action("whendownloaded", "", "whendownloaded               tell the user as soon as the download that is running now is finished",
           lambda cmd, doing: "Watching the download" if doing else "Tell you when the download is finished",
           _fine, lambda cmd, agent: _store(agent).watch_downloads() or "", sure=True),
]
TOLD = [_tell]
RULES = ["\"Remind me\", at a time or in some minutes or hours: remind, counted from the line Now. A countdown to look at: draw a timer."]
