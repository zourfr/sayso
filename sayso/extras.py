"""Actions that Sayso does by itself, without clicking through an app. Each do_*.py file holds a list of them.

A result goes to the model as data. `check` gives the verdict before `run` may start; safety.extra can only make it stricter.
"""
from __future__ import annotations

import importlib
import re
from dataclasses import dataclass
from typing import Callable

ALLOW, ASK, DENY, JUDGE = "allow", "ask", "deny", "judge"  # as in safety.py, which cannot be imported at the top of a do_*.py file
MODULES = ("do_windows", "do_pc", "do_files", "do_remind", "do_plans", "do_facts", "do_text", "do_desk", "do_sketch", "do_learn", "do_apps", "do_docs", "do_bulk")
RESULT = 1500  # letters of a result the model gets
QUOTED = r'"(?P<{}>(?:[^"\\]|\\.)*)"'  # QUOTED.format("text"): the parser takes the backslashes out


@dataclass(frozen=True)
class Action:
    verb: str  # one lower-case word that is not a command yet
    form: str  # a regular expression for what follows the verb; named groups end up in cmd.options, "text" in cmd.text
    help: str  # its lines in the instructions for the model, written like the others there
    say: Callable  # (cmd, doing) -> "Move “a.txt” to “Work”", or "Moving ..." while it happens. Complete, people approve it
    check: Callable  # (cmd) -> (safety.ALLOW | ASK | DENY | JUDGE, why); why continues "I'm asking because ..."
    run: Callable  # (cmd, agent) -> what the model should know now, "" for nothing. ValueError tells the model what is wrong
    look: bool = False  # True when it changes what is on the screen
    sure: bool = False  # True when it either works or raises, so no new screenshot is needed to know
    most: int = 0  # letters of a long result, such as a page. The model gets it once, with the next request


ACTIONS: dict[str, Action] = {}
TOLD: list[Callable] = []  # each gives lines about the computer for every request to the model, or none
RULES: list[str] = []  # more lines for the rules in the instructions


def load() -> None:
    for name in MODULES:
        try:
            module = importlib.import_module(f".{name}", __package__)
        except ModuleNotFoundError as exc:
            if exc.name != f"{__package__}.{name}":
                raise
            continue
        for action in module.ACTIONS:
            assert action.verb not in ACTIONS, action.verb
            ACTIONS[action.verb] = action
        TOLD.extend(getattr(module, "TOLD", []))
        RULES.extend(getattr(module, "RULES", []))


def instructions(system: str) -> str:
    """The model's instructions with these actions in them."""
    lines = "".join(a.help.strip("\n") + "\n" for a in ACTIONS.values())
    sure = ", ".join(a.verb for a in ACTIONS.values() if a.sure)
    rules = "".join(f"- {r}\n" for r in [*RULES, f"After {sure}, write done in the same reply when nothing else is left to do."])
    return system.replace('note "text"  ', lines + 'note "text"  ', 1).replace("- Write at most 5 lines", rules + "- Write at most 5 lines", 1)


def told(agent) -> list[str]:
    rows: list[str] = []
    for tell in TOLD:
        try:
            rows += [" ".join(r.split())[:300] for r in tell(agent)]
        except OSError:
            pass  # knowing less is better than no answer
    return rows


def as_data(result: str, most: int = RESULT) -> str:
    """One line, so that nothing in it can pose as another line of the request."""
    return " | ".join(re.sub(r"[^\S ]", " ", r.strip()) for r in result.splitlines() if r.strip())[:most]  # spaces stay: they indent code


load()
FORMS = {verb: re.compile(rf"{verb}\s+{a.form}" if a.form else verb) for verb, a in ACTIONS.items()}
