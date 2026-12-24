"""Which services the user has connected, in which order they are asked, and what each one does.

Keys and the ChatGPT sign-in are in Windows Credential Manager. The settings file only has their names and order.
"""
from __future__ import annotations

import secrets
import threading
import time
from datetime import date
from statistics import median

from . import ollama, vault
from .model import _left, key_state
from .services import NAMES, NOKEY, base_of, check_address, models_of

JOBS = ("tasks", "teach", "speech", "safety")
CAN = {"gemini": JOBS, "openrouter": ("tasks", "teach", "safety"), "groq": JOBS, "chatgpt": ("tasks", "teach"), "ollama": ("tasks", "teach", "safety"),
       "openai": JOBS, "anthropic": ("tasks", "teach", "safety"), "deepseek": ("tasks", "teach", "safety"),
       "lmstudio": ("tasks", "teach", "safety"), "custom": JOBS}
KEYLESS = ("chatgpt", "ollama", "lmstudio")  # connected with a sign-in, or simply there. They have one entry, with their own name as its id
TITLE = {"chatgpt": "ChatGPT Subscription", "openai": "OpenAI API", "anthropic": "Claude API"}
ABOUT = {"gemini": "Free key. Does every job", "openrouter": "Free key. Many models in one place", "groq": "Free key. Quick, good at writing down speech",
         "chatgpt": "Uses your own ChatGPT plan, no key", "ollama": "Models on this PC, private and free",
         "openai": "Paid key. Does every job", "anthropic": "Paid key. Claude models", "deepseek": "Paid key, low prices",
         "lmstudio": "Models on this PC, private and free", "custom": "Any server that works like OpenAI's"}  # before it is connected
NOTES = {"chatgpt": "Every step counts towards the limits of your ChatGPT plan. Pictures of your screen go to OpenAI.",
         "ollama": "Runs on this PC, so nothing it is asked leaves it. Small models are slower and make more mistakes.",
         "openai": "Pictures of your screen and what you say go to OpenAI. This costs money for every task.",
         "anthropic": "Pictures of your screen go to Anthropic. This costs money for every task. It can't write down speech.",
         "deepseek": "Pictures of your screen go to DeepSeek. This costs money for every task. It can't write down speech.",
         "lmstudio": "Runs on this PC. Start the server in LM Studio and load a model that can see pictures, with room for at least 8000 tokens.",
         "custom": "Pictures of your screen, and your voice for speech, go to whoever runs that address. A paid service costs money for every task. The model must be able to see pictures."}
MOST = 10  # keys of one service


def mask(key: str) -> str:
    """Enough of a key to tell it from another one: its start and its end."""
    if len(key) < 24:  # too short to show both without giving most of it away
        return "•" * 8 + key[-2:]
    return f"{key[:12 if key.startswith('sk-or-') else 8]}…{key[-4:]}"


class Keys:
    def __init__(self, saved) -> None:
        self.saved, self.lock, self._login = saved, threading.RLock(), None
        self.local: list[dict] | None = None  # the models of Ollama, None while it was not looked at or isn't running
        self.looked = False
        self.tried: dict[str, tuple[str, float]] = {}  # what the last test of each one said, and when
        listed = {k["id"] for k in saved["keys"]}
        if "chatgpt" not in listed and vault.load(f"{vault.CHATGPT} token 1"):
            saved["keys"] = [*saved["keys"], {"id": "chatgpt", "service": "chatgpt", "name": "ChatGPT"}]
        for service in vault.NAMES:  # from before there could be more than one
            if service not in listed and vault.load(vault.NAMES[service]):
                saved["keys"] = [*saved["keys"], {"id": service, "service": service, "name": self._name(service)}]
        self.secret = {k["id"]: s for k in saved["keys"] if (s := self._secret(k))}

    @property
    def login(self):
        """The one ChatGPT sign-in, which everybody shares. Read only when it is needed."""
        with self.lock:
            if not self._login:
                from .chatgpt import Login
                self._login = Login()
            return self._login

    def _secret(self, k: dict) -> str:
        if k["service"] == "ollama":
            return ollama.KEY
        if k["service"] == "chatgpt":
            return self.login.id if self.login else ""
        if k["service"] == "lmstudio":
            return NOKEY
        if k["service"] == "custom":
            try:
                check_address(k.get("base"))  # a settings file changed by hand must not send a key in the clear
            except ValueError:
                return ""
            return vault.load(vault.place(k["id"])) or NOKEY
        return vault.load(vault.place(k["id"]))

    def __bool__(self) -> bool:
        return bool(self.secret)

    def _name(self, service: str) -> str:
        used = {k["name"] for k in self.saved["keys"] if k["service"] == service}
        return next(f"Key {n}" for n in range(1, 99) if f"Key {n}" not in used)

    def of(self, service: str) -> list[dict]:
        """The keys of a service that are really there, the one to use first at the top."""
        return [k for k in self.saved["keys"] if k["service"] == service and k["id"] in self.secret]

    def doing(self, job: str) -> list[str]:
        return [s["id"] for s in self.saved["services"] if job in s["jobs"]]

    def add(self, service: str, key: str, base: str = "", model: str = "") -> None:
        """`base` and `model`: only for an address of the user's own, where the key may be left out."""
        more = {}
        if service == "custom":
            key, model = key or NOKEY, model.strip()[:100]
            more = {"base": check_address(base), **({"model": model} if model else {})}
        with self.lock:
            if any(self.secret.get(k["id"]) == key and k.get("base") == more.get("base") and k.get("model") == more.get("model")
                   for k in self.saved["keys"]) if more else key in self.secret.values():
                raise ValueError("You have already added this key.")
            if len(self.of(service)) >= MOST:
                raise ValueError(f"{MOST} keys are the most for one service. Remove one first.")
            new = secrets.token_hex(4)
            if key != NOKEY:
                vault.save(key, vault.place(new))
            self.secret[new] = key
            self.saved.set("keys", [*self.saved["keys"], {"id": new, "service": service, "name": self._name(service), **more}])

    def connect(self, service: str) -> None:
        """One without a key: it is there from now on."""
        with self.lock:
            self.secret[service] = self._secret({"id": service, "service": service})
            if not any(k["id"] == service for k in self.saved["keys"]):
                self.saved.set("keys", [*self.saved["keys"], {"id": service, "service": service, "name": NAMES[service]}])

    def rename(self, key: str, name: str) -> None:
        name = " ".join(name.split())[:40]
        with self.lock:
            if name:
                self.saved.set("keys", [{**k, "name": name} if k["id"] == key else k for k in self.saved["keys"]])

    def remove(self, key: str) -> None:
        with self.lock:
            if secret := self.secret.pop(key, None):
                if key not in KEYLESS and secret != NOKEY:
                    vault.delete(vault.place(key))
                self.saved.set("keys", [k for k in self.saved["keys"] if k["id"] != key])

    def move(self, key: str, by: int) -> None:
        """One place up (-1) or down (1) among the keys of the same service."""
        with self.lock:
            all_keys = list(self.saved["keys"])
            mine = self.of(next((k["service"] for k in all_keys if k["id"] == key), ""))
            at = next((n for n, k in enumerate(mine) if k["id"] == key), -1)
            if at >= 0 and 0 <= at + by < len(mine):
                a, b = all_keys.index(mine[at]), all_keys.index(mine[at + by])
                all_keys[a], all_keys[b] = all_keys[b], all_keys[a]
                self.saved.set("keys", all_keys)

    def move_service(self, service: str, by: int) -> None:
        with self.lock:
            order = list(self.saved["services"])
            there = [n for n, s in enumerate(order) if s["id"] == service or self.of(s["id"])]  # past the ones that are not connected
            at = next(n for n, place in enumerate(there) if order[place]["id"] == service)
            if 0 <= at + by < len(there):
                a, b = there[at], there[at + by]
                order[a], order[b] = order[b], order[a]
                self.saved.set("services", order)

    def set_job(self, service: str, job: str, on: bool) -> None:
        with self.lock:
            self.saved.set("services", [{**s, "jobs": [j for j in CAN[service] if (on if j == job else j in s["jobs"])]}
                                        if s["id"] == service else s for s in self.saved["services"]])

    def label(self, key: str) -> str:
        """"Google", or "Google, Work account" when there are several keys to tell apart."""
        k = next((k for k in self.saved["keys"] if k["id"] == key), None)
        if not k:
            return ""
        alone = sum(1 for other in self.saved["keys"] if other["service"] == k["service"]) == 1
        return NAMES[k["service"]] + ("" if alone else f", {k['name']}")

    # -- how quick each one is
    def timed(self, service: str, seconds: float) -> None:
        """Remembers how long a service took to begin its answer, the last five times. Saved aside, so no task waits."""
        with self.lock:
            was = self.saved["speed"]
            self.saved["speed"] = {**was, service: [*was.get(service, []), round(seconds, 2)][-5:]}
        threading.Thread(target=self.saved.save, daemon=True).start()

    def speed(self, service: str) -> float | None:
        last = self.saved["speed"].get(service)
        return median(last) if last else None

    def _by_speed(self) -> list[dict]:
        """The services as "Put the fastest first" would leave them. Those nothing is known about keep their order."""
        def place(s: dict) -> tuple:
            states = {self._state(k["id"], k["service"])["state"] for k in self.of(s["id"])}
            if not states:
                return 3, 0.0  # not connected
            if not states & {"ready", "partly", "busy"}:
                return 2, 0.0  # used up, refused or not running
            quick = self.speed(s["id"])
            return (1, 0.0) if quick is None else (0, quick)
        return sorted(self.saved["services"], key=place)

    def can_be_faster(self) -> bool:
        """Whether it is worth offering: two connected ones were timed, and the order would change."""
        def connected(order: list) -> list:
            return [s["id"] for s in order if self.of(s["id"])]

        now = connected(self.saved["services"])
        return sum(self.speed(name) is not None for name in now) >= 2 and connected(self._by_speed()) != now

    def fastest_first(self) -> None:
        with self.lock:
            self.saved.set("services", self._by_speed())

    # -- how much each one was used
    def count(self, key: str, calls: int) -> None:
        """Requests Sayso made with this key today. Other apps that use the same key are not in here."""
        if calls and key in self.secret:
            with self.lock:
                today, was = date.today().isoformat(), self.saved["usage"]
                used = was["keys"] if was["day"] == today else {}
                self.saved.set("usage", {"day": today, "keys": {**{k: n for k, n in used.items() if k in self.secret}, key: used.get(key, 0) + calls}})

    def _state(self, key: str, service: str) -> dict:
        usage = self.saved["usage"]
        n = usage["keys"].get(key, 0) if usage["day"] == date.today().isoformat() else 0
        used = f"{n} request{'' if n == 1 else 's'} today" if n else "not used today"
        said, when = self.tried.get(key, ("", 0.0))
        more = f" · {said}" if time.monotonic() - when < 60 else ""
        if service == "ollama":
            base, models = ollama.BASE, (self.saved["local_model"],)
            if self.looked and self.local is None:
                return {"state": "off", "status": "Not running. Open the Ollama app", "part": -1}
            if self.local is not None and models[0] not in [m["name"] for m in self.local if m["sees"]]:
                return {"state": "refused", "status": "Choose a model", "part": -1}
        elif service == "chatgpt":
            from .chatgpt import ChatGPT
            base, models = self.login.api, ChatGPT.lineup_of(self.login, self.saved["model"])
            if not self.login:
                return {"state": "refused", "status": "Your sign-in has ended. Sign in again", "part": -1}
        else:
            mine = next((k for k in self.saved["keys"] if k["id"] == key), {})
            base = mine.get("base") if service == "custom" else base_of(service)
            own = self.saved["or_model"] if service == "openrouter" else mine.get("model", "")
            models = models_of(service, self.saved["model"], own, base)
        kind, seconds = key_state(self.secret[key], base, models)
        back = f"in about {round(seconds / 3600)} h" if seconds > 5400 else f"in about {max(1, round(seconds / 60))} min"
        left = _left.get((base, hash(self.secret[key]), models[0]))
        if left and date.fromtimestamp(left[2]) != date.today():
            left = None
        text = {"ready": "Ready", "refused": "Refused. Check your ChatGPT account" if service == "chatgpt" else "Refused. Check this key", "used": f"Used up. Next try {back}", "busy": f"Busy. Next try {back}",
                "partly": "Best model rests, a smaller one steps in"}[kind]
        if left:
            used = f"{left[0]} of {left[1]} left today"
        return {"state": kind, "status": f"{text} · {used}{more}", "part": left[0] / left[1] if left else -1}

    def shown(self) -> list[dict]:
        """For the settings: never a whole key."""
        def ends(k: dict) -> str:
            if k["service"] == "custom":  # where the pictures go, and the ends of the key if there is one
                return " · ".join(filter(None, ("" if self.secret[k["id"]] == NOKEY else mask(self.secret[k["id"]]), k["base"])))
            return self.login.email if k["id"] == "chatgpt" else "" if k["id"] in KEYLESS else mask(self.secret[k["id"]])
        return [{"id": s["id"], "name": TITLE.get(s["id"], NAMES[s["id"]]), "can": list(CAN[s["id"]]), "jobs": s["jobs"], "keyless": s["id"] in KEYLESS,
                 "about": ABOUT[s["id"]], "note": NOTES.get(s["id"], ""),
                 "speed": "" if (quick := self.speed(s["id"])) is None else f"answers in {quick:.1f} s",
                 **({"models": self.local or [], "chosen": self.saved["local_model"]} if s["id"] == "ollama" else {}),
                 "keys": [{"id": k["id"], "name": k["name"], "mask": ends(k), **self._state(k["id"], k["service"])} for k in self.of(s["id"])]}
                for s in self.saved["services"]]
