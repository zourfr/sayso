"""Which models of a service the user can choose from. A service's own list also names models that a key can't use, so
those of the free services are tried with one word and a small picture. For the others that would cost money or a part
of the user's plan, so there only the one the user picks is tried."""
from __future__ import annotations

import re
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
from PIL import Image

from .model import ModelError, _problem
from .services import _MODELS, NAMES, free
from .settings import MODEL

TRIED = {"gemini", "groq"}  # free, with a limit of its own for each model
HERE = {"lmstudio", "custom"}  # the user's own server, where models come and go
MOST = 40
_PICTURE = Image.new("RGB", (320, 180), (90, 120, 160))
_WAIT = 15.0  # seconds for the first word
_NOT = {"gemini": r"image|banana|omni|robotics|computer|tts|transcribe|latest|customtools|embed|live|audio",
        "groq": r"whisper|tts|guard|orpheus|compound|embed|safeguard",
        "openai": r"audio|realtime|transcribe|tts|search|image|codex|instruct|preview|-pro\b|-\d{4}-\d\d-\d\d$",
        "lmstudio": r"embed|whisper|tts|rerank", "custom": r"embed|whisper|tts|rerank"}
_ONLY = {"gemini": r"gem", "openai": r"gpt-(4o|4\.1|[5-9])|o[3-9]|chatgpt", "anthropic": r"claude"}  # those that see


def offered(service: str, member) -> list[dict]:
    """What the service itself names, best or newest first. Costs nothing. Raises ModelError when it doesn't answer."""
    if service == "chatgpt":
        return [_entry(m["slug"], m["name"]) for m in member.login.catalog()]
    try:
        r = member.http.get(member.base + "/models" + {"gemini": "?pageSize=1000", "anthropic": "?limit=100"}.get(service, ""), timeout=15)
    except httpx.HTTPError as exc:
        raise ModelError(f"I can't reach {NAMES[service]} to ask for its models.") from exc
    if r.status_code != 200:
        raise _problem(r.status_code) if service == "gemini" else member._problem(r.status_code, "", r.text)
    try:
        if service == "gemini":
            all_ = [_entry(m["name"].removeprefix("models/"), m.get("displayName")) for m in r.json()["models"]
                    if "generateContent" in (m.get("supportedGenerationMethods") or ()) and m.get("thinking")]
            newest = lambda m: (m["name"].startswith("gemini"), float((re.search(r"\d+(\.\d+)?", m["name"]) or [0])[0]))
            all_.sort(key=newest, reverse=True)
        elif service == "openrouter":
            return [_entry(m["id"], m.get("name")) for m in free(r.json()["data"])][:MOST]
        else:
            data = r.json()["data"]
            if service in ("openai", "groq", "deepseek"):
                data = sorted(data, key=lambda m: -(m.get("created") or 0))
            all_ = [_entry(m["id"], m.get("display_name")) for m in data]
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise ModelError(f"{NAMES[service]} sent a list of models that I can't read.") from exc
    if service == "deepseek":
        seeing = {m for level in _MODELS[service].values() for m in level}
        return [m for m in all_ if m["name"] in seeing]
    names = {m["name"] for m in all_}
    return [m for m in all_ if MODEL.fullmatch(m["name"]) and re.match(_ONLY.get(service, ""), m["name"])
            and not re.search(_NOT.get(service, "^$"), m["name"], re.I)
            and not (m["name"].endswith("-preview") and m["name"][:-8] in names)][:MOST]  # it is out of its preview


def _entry(name: str, title: str | None = "", about: str = "", busy: bool = False) -> dict:
    return {"name": name, "title": " ".join((title or name).split())[:80], "about": about, "busy": busy}


def attempt(member, name: str) -> tuple[str, str]:
    """One word about a small picture. "yes" and how long it took, "busy" when it may work later, or "no", and why."""
    began = time.monotonic()
    try:
        said = "".join(member.plan("Say ok.", _PICTURE, "Answer with one word.", name, _WAIT)).strip()
    except ModelError as exc:
        return "no" if exc.wait is None else "busy", str(exc)
    return ("yes", f"{time.monotonic() - began:.1f} s") if said else ("no", "It gave no answer.")


def usable(service: str, make, was: list[dict] = ()) -> list[dict]:
    """The list to choose from. `make`: builds somebody to ask. `was`: the list of before, when only its busy ones are to be tried again."""
    if was:
        found = list(was)
    else:
        member = make()
        try:
            found = offered(service, member)
        finally:
            member.close()
    if service not in TRIED:
        return found

    def one(m: dict) -> dict | None:
        if was and not m["busy"]:
            return m
        member = make()
        try:
            verdict, said = attempt(member, m["name"])
        finally:
            member.close()
        return None if verdict == "no" else {**m, "about": said if verdict == "yes" else "busy right now", "busy": verdict == "busy"}

    with ThreadPoolExecutor(8, "models") as pool:
        return [m for m in pool.map(one, found) if m]
