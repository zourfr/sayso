"""What Sayso remembers between starts: one small file on this PC, never sent anywhere by itself."""
from __future__ import annotations

import json
import logging
import os
import re
import sys
import threading
import time
import winreg
from datetime import datetime
from pathlib import Path

from . import going, tongues

FOLDER = Path(os.environ.get("LOCALAPPDATA", ".")) / "Sayso"
# Turbo is no choice here: it is never written down, so a restart always ends it.
CHOICES = {"mode": ("auto", "always", "plan"), "model": ("Fast", "Smart"), "theme": ("auto", "light", "dark"),
           "place": ("left", "center", "right"), "open_key": ("ctrl+space", "ctrl+shift+space", "alt+s"),
           "talk_key": ("f9", "f8", "rightctrl"), "dictate_key": ("f8", "f9", "rightctrl", "off"), "way": ("hands", "alongside"),
           "quiet_after": ("1", "0.75", "1.5", "2.5", "never")}  # seconds of silence that end the listening
_JOBS = ("tasks", "teach", "speech", "safety")
_SERVICES = [{"id": "gemini", "jobs": list(_JOBS)}, {"id": "openrouter", "jobs": ["tasks", "teach", "safety"]},
             {"id": "groq", "jobs": list(_JOBS)}, {"id": "chatgpt", "jobs": ["tasks", "teach"]}, {"id": "ollama", "jobs": ["tasks", "teach"]},
             {"id": "openai", "jobs": list(_JOBS)}, {"id": "anthropic", "jobs": ["tasks", "teach", "safety"]}, {"id": "deepseek", "jobs": ["tasks", "teach", "safety"]},
             {"id": "lmstudio", "jobs": ["tasks", "teach"]}, {"id": "custom", "jobs": ["tasks", "teach"]}]  # in the order they are asked, with what each one does
DEFAULTS = {**{k: v[0] for k, v in CHOICES.items()}, "place": "center", "speak": False, "instructions": "", "never": "", "or_model": "", "local_model": "", "chosen": {}, "found": {}, "keys": [], "services": _SERVICES, "mic": "", "board": [], "early": True, "mic_ready": False, "steps": False,
            "reminders": [], "plans": [], "facts": [], "offered": [], "ran": [], "layouts": {}, "clips": False, "howtos": [], "looked": "", "texts": [], "learn": True, "learned": [], "teach": False, "allowed": [], "history": True, "language": "", "usage": {"day": "", "keys": {}}, "speed": {},
            "routines": [], "recent": [], "words": "", "app_notes": "", "names": True, "trusted": [], "seen": "", "updating": "", "second": "", "runs": []}  # seen: the version whose news was shown; updating: the one that is being installed
MODEL = re.compile(r"[\w./:~@+-]{1,200}", re.A)  # the name of a model, as services write them
_saving = threading.Lock()
_BEFORE = {"act": ("auto", False), "show": ("plan", False), "teach": ("auto", True)}  # the modes up to version 0.6
_RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _a_time(text) -> bool:
    try:
        return datetime.fromisoformat(text).tzinfo is None
    except (TypeError, ValueError):
        return False


class Settings(dict):
    def __init__(self, folder: Path = FOLDER) -> None:
        super().__init__(json.loads(json.dumps(DEFAULTS)))
        self.file = folder / "settings.json"
        try:
            saved = json.loads(self.file.read_text(encoding="utf-8-sig"))  # Notepad may add a mark at the start
        except FileNotFoundError:
            return
        except (OSError, ValueError, RecursionError) as exc:
            logging.getLogger("sayso").warning("The settings file could not be read: %s", exc)
            return
        for name, value in saved.items() if isinstance(saved, dict) else ():
            if name == "mode" and value in list(_BEFORE):  # a list, as a broken value may have no hash
                value, self["teach"] = _BEFORE[value]
            if name in ("routines", "facts", "recent", "board", "keys", "reminders", "plans", "ran", "howtos", "texts", "learned", "allowed", "runs") and isinstance(value, list):
                value = [v for v in value if self._fits(name, [v])]  # one bad entry does not lose the rest
            if self._fits(name, value):
                self[name] = value
        have = [s["id"] for s in self["services"]]  # an older version knew fewer of them
        self["services"] += [json.loads(json.dumps(s)) for s in _SERVICES if s["id"] not in have]
        first = saved.get("service") if isinstance(saved, dict) else None  # version 0.3.0 had one chosen service
        if "services" not in saved and isinstance(first, str):
            self["services"].sort(key=lambda s: s["id"] != first)

    @staticmethod
    def _fits(name: str, value) -> bool:
        if name in CHOICES:
            return value in CHOICES[name]
        if name == "routines":
            return isinstance(value, list) and all(
                isinstance(r, dict) and isinstance(r.get("name"), str) and isinstance(r.get("task"), str) for r in value)
        if name == "board":
            return isinstance(value, list) and all(isinstance(i, dict) and isinstance(i.get("name"), str) and isinstance(i.get("text"), str)
                                                   and all(isinstance(i.get(k), str) for k in ("color", "ink", "font"))
                                                   and isinstance(i.get("size"), int) for i in value)
        if name == "reminders":
            return isinstance(value, list) and all(isinstance(r, dict) and all(isinstance(r.get(k), str) for k in ("id", "text", "every", "routine"))
                                                   and r["every"] in ("", "daily", "weekdays", "weekly") and _a_time(r.get("when")) for r in value)
        if name == "howtos":
            return isinstance(value, list) and len(value) <= 20 and all(isinstance(h, dict) and isinstance(h.get("name"), str) and isinstance(h.get("text"), str) and len(h["text"]) <= 800 for h in value)
        if name == "plans":
            return isinstance(value, list) and all(isinstance(p, dict) and all(isinstance(p.get(k), str) for k in ("id", "when", "event", "skip")) and (p["when"] == "" if p["event"] else _a_time(p["when"]))
                                                   and isinstance(p.get("paused"), bool) and isinstance(p.get("steps"), list) and p["steps"] and all(isinstance(s, str) for s in p["steps"])
                                                   and isinstance(p.get("days"), list) and all(d in range(7) for d in p["days"]) for p in value)
        if name == "ran":  # what the plans did, for "what did I miss?"
            return isinstance(value, list) and all(isinstance(r, dict) and _a_time(r.get("when")) and isinstance(r.get("text"), str) and isinstance(r.get("seen"), bool) for r in value)
        if name == "learned":  # tasks that worked, as steps (memory.py)
            return isinstance(value, list) and all(isinstance(r, dict) and all(isinstance(r.get(k), str) for k in ("task", "slot", "end")) and isinstance(r.get("steps"), list)
                                                   and all(isinstance(s, dict) and isinstance(s.get("verb"), str) for s in r["steps"]) for r in value)
        if name == "allowed":  # what no longer asks in Auto (safety.py decides whether it counts)
            return isinstance(value, list) and all(isinstance(a, dict) and all(isinstance(a.get(k), str) for k in ("app", "what", "name", "shown")) for a in value)
        if name == "texts":  # what the user wants typed often, by name
            return isinstance(value, list) and all(isinstance(t, dict) and isinstance(t.get("name"), str) and isinstance(t.get("text"), str) for t in value)
        if name == "speed":  # for each service, how many seconds its last answers took to begin
            return isinstance(value, dict) and set(value) <= {s["id"] for s in _SERVICES} and all(
                isinstance(last, list) and len(last) <= 5 and all(type(n) in (int, float) and 0 <= n < 600 for n in last) for last in value.values())
        if name == "usage":  # requests of today for each key
            return (isinstance(value, dict) and isinstance(value.get("day"), str) and isinstance(value.get("keys"), dict)
                    and all(isinstance(n, int) for n in value["keys"].values()))
        if name == "never":  # apps and sites to leave alone, one on each line or with commas
            return isinstance(value, str) and len(value) <= 1000
        if name == "words":
            return isinstance(value, str) and len(value) <= 4000
        if name == "app_notes":
            return isinstance(value, str) and len(value) <= 4000
        if name == "keys":  # their names and order; the keys are in Windows Credential Manager
            return isinstance(value, list) and all(isinstance(k, dict) and all(isinstance(k.get(x), str) for x in ("id", "service", "name"))
                                                   and len(k["name"]) <= 40 for k in value)
        if name == "services":
            return (isinstance(value, list) and all(isinstance(s, dict) and isinstance(s.get("jobs"), list) and all(j in _JOBS for j in s["jobs"])
                                                    for s in value)
                    and {"gemini", "groq", "openrouter"} <= (ids := {str(s.get("id")) for s in value}) <= {s["id"] for s in _SERVICES} and len(ids) == len(value))
        if name == "local_model":  # the name of an Ollama model, such as maker/model:4b
            return isinstance(value, str) and re.fullmatch(r"[\w./:-]*", value, re.A) is not None and len(value) <= 200
        if name == "or_model":  # the name of an OpenRouter model, such as maker/model:free
            return isinstance(value, str) and re.fullmatch(r"([\w.~-]+/[\w.:-]+)?", value, re.A) is not None and len(value) <= 100
        if name == "chosen":  # the model the user picked, for each service that has no setting of its own for it
            return isinstance(value, dict) and all(isinstance(m, str) and MODEL.fullmatch(m) for m in value.values())
        if name == "found":  # which models can be chosen: for each service or own address when that was asked, and the list
            return isinstance(value, dict) and all(isinstance(f, dict) and type(f.get("at")) in (int, float) and isinstance(f.get("models"), list) and all(
                isinstance(m, dict) and all(isinstance(m.get(k), str) for k in ("name", "title", "about")) and isinstance(m.get("busy"), bool)
                for m in f["models"]) for f in value.values())
        if name == "runs":  # how the last tasks went, only numbers
            return isinstance(value, list) and all(map(going.fits, value))
        if name == "second":  # the other language of the quick actions
            return value in ("", *tongues.NAMES)
        if name in ("recent", "trusted", "facts", "offered"):
            return isinstance(value, list) and all(isinstance(r, str) for r in value)
        return name in DEFAULTS and type(value) is type(DEFAULTS[name])

    def set(self, name: str, value) -> None:
        if not self._fits(name, value):
            raise ValueError(f"{name} cannot be {value!r}")
        self[name] = value
        self.save()

    def save(self) -> None:
        try:
            with _saving:  # tasks, keys and the window's messages each have a thread
                self.file.parent.mkdir(parents=True, exist_ok=True)
                part = self.file.with_suffix(".new")
                part.write_text(json.dumps(self, ensure_ascii=False, indent=1), encoding="utf-8")
                for more in range(50, -1, -1):
                    try:
                        part.replace(self.file)  # never leaves half a file behind
                        break
                    except PermissionError:  # a virus scanner or another program is reading it: over in a moment
                        if not more:
                            raise
                        time.sleep(0.02)
        except (OSError, ValueError) as exc:  # locked by another program, a full disk
            logging.getLogger("sayso").warning("The settings could not be saved: %s", exc)

    def remember(self, task: str) -> None:
        self["recent"] = [task, *(t for t in self["recent"] if t.casefold() != task.casefold())][:12]
        self.save()

    def add_routine(self, name: str, task: str) -> None:
        name, task = " ".join(name.split())[:60], task.strip()[:2000]
        if name and task:
            self["routines"] = [*(r for r in self["routines"] if r["name"].casefold() != name.casefold()),
                                {"name": name, "task": task}]
            self.save()

    def remove_routine(self, name: str) -> None:
        self["routines"] = [r for r in self["routines"] if r["name"] != name]
        self.save()

    def routine(self, said: str) -> str | None:
        """The steps behind a routine's name, however it was typed or spoken."""
        want = said.casefold().strip(" .!?")
        return next((r["task"] for r in self["routines"] if r["name"].casefold().strip(" .!?") == want), None)


# ---- start with Windows (installed app only) ----
def installed() -> bool:
    return Path(sys.executable).name.lower() == "sayso.exe"


def starts_with_windows() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN) as k:
            return sys.executable.lower() in winreg.QueryValueEx(k, "Sayso")[0].lower()
    except OSError:
        return False


def start_with_windows(on: bool) -> None:
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _RUN) as k:
        if on:
            winreg.SetValueEx(k, "Sayso", 0, winreg.REG_SZ, f'"{sys.executable}" --background')
        else:
            try:
                winreg.DeleteValue(k, "Sayso")
            except FileNotFoundError:
                pass
