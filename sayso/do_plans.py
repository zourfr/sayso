"""Actions for what should happen later (see plans.py)."""
from __future__ import annotations

import re

from . import plans, undo
from .extras import ALLOW, QUOTED, Action


def _store(agent) -> plans.Plans:
    if getattr(agent, "plans", None) is None:
        raise ValueError("plans don't work here")
    return agent.plans


def _read(cmd) -> tuple[plans.When, list[str]]:
    when = plans.read_when(cmd.options["when"], plans.now())
    if not when:
        raise ValueError('write WHEN like "tomorrow at 8:00 PM", "every weekday at 7:30 AM", "in 20 minutes" or "when I open Discord"')
    if when.ask:
        raise ValueError("write AM or PM, or ask the user which one they mean")
    return when, [s.strip() for s in cmd.text.split(";") if s.strip()]


def _plan(cmd, agent) -> str:
    when, steps = _read(cmd)
    if not steps:
        raise ValueError("a plan needs steps")
    made = _store(agent).add(when, steps)
    undo.keep(("plan", made["id"]), f"the plan “{steps[0][:60]}” is gone", lambda: _store(agent).remove(made["id"]))
    return _store(agent).confirm(made)


def _forget(cmd, agent) -> str:
    hits = [p for p in _store(agent).all() if cmd.text.casefold() in " ".join(p["steps"]).casefold()]
    if len(hits) != 1:
        raise ValueError(f"{len(hits)} plans have that text")
    _store(agent).remove(hits[0]["id"])
    return "cancelled"


def _tell(agent) -> list[str]:
    all_ = agent.plans.shown() if getattr(agent, "plans", None) is not None else []
    return ["Plans: " + "; ".join(f"{p['when']}: {p['text'][:80]}" for p in all_[:8])] if all_ else []


_fine = lambda cmd: (ALLOW, "")  # nothing happens yet: each step is judged when it runs
ACTIONS = [
    Action("plan", rf"{QUOTED.format('when')}\s+{QUOTED.format('text')}",
           'plan "every weekday at 7:30 AM" "open Claude; open Spotify"      do it later: at a time, "in 20 minutes" or "when I open Discord". Steps are short requests in the user\'s own words',
           lambda cmd, doing: ("Planning" if doing else "Plan") + f" {cmd.options['when']}: {re.sub('; *', ', ', cmd.text)}", _fine, _plan, sure=True),
    Action("unplan", QUOTED.format("text"), 'unplan "part of its text"      cancel a plan', lambda cmd, doing: ("Cancelling" if doing else "Cancel") + f" the plan “{cmd.text}”", _fine, _forget, sure=True),
]
TOLD = [_tell]
RULES = ["Something to do later or when something happens: plan, never wait. If AM or PM is not clear, ask. To see new notifications: press win+n."]
