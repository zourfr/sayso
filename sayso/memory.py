"""Tasks that worked, kept as steps, so that the same request needs no planning by the AI next time.

Only what the words of the task explain completely is kept: a task about "today" or "this", one that ends in an answer,
one that had to ask, or one whose text the model made up is always done afresh. When the screen is not as it was, the
steps stop and the model goes on. Every step still passes the same safety checks. Kept on this PC, in settings.json.
"""
from __future__ import annotations

import re
from dataclasses import asdict, fields, replace
from urllib.parse import parse_qsl, quote_plus, urlencode, urlsplit

from . import extras, do_text, early  # extras first: it loads do_text
from .commands import OWN, Command

MOST, STEPS = 60, 12
_KEEP = {"open", "click", "type", "press", "scroll", "draw", "erase", "volume", "brightness", "darkmode", "media", "window"}
# With these words the same sentence means something else each time, or wants an answer.
_NOT_THE_SAME = re.compile(
    r"\b(today|tonight|tomorrow|yesterday|now|current|currently|latest|newest|recent|last|first|next|previous|again|another|other|random|same|selected|"
    r"copied|clipboard|what|who|whom|when|where|why|how|which|whether|tell|say if|check|read|see if|find out|summari[sz]e|summary|explain|compare|count|"
    r"reply|answer|respond|translate|describe|recommend|cheapest|best|hôm nay|ngày mai|hôm qua|bây giờ|mới nhất|tiếp theo|trước|gì|ai|khi nào|ở đâu|tại sao|"
    r"bao nhiêu|kiểm tra|đọc|tóm tắt|dịch|trả lời|giải thích)\b|\?", re.I)
_POINTS = re.compile(r"\b(this|that|these|those|here|there|it|them|này|đó|kia|nó)\b", re.I)
_TROUBLE = re.compile(r" REJECTED: | REFUSED: |NOT APPROVED| skipped: | FAILED| INTERRUPTED|^THE USER CHANGED|^the user took over|^the user saw|"
                      r"^\(after that the screen|^\(the known steps|^your last reply")
_LOOKS = re.compile(r"\b(search|find|look\s+up|look\s+for|tìm)\b", re.I)
_FILLER = {"search", "find", "look", "up", "for", "on", "in", "the", "a", "an", "to", "of", "at", "with", "and", "tìm", "kiếm", "trên", "cho"}
_ALSO = re.compile(r"[,;]|\b(and|then|và|rồi|sau đó)\b", re.I)  # in place of the words to search for: another part of the task
_QUERY = ("q", "query", "search_query", "search", "k", "keyword")
_FIELDS = {f.name for f in fields(Command)}


def norm(text: str) -> str:
    return re.sub(rf"^{early._POLITE}", "", " ".join(text.split()), flags=re.I).casefold().strip(" .!…\"“”")


def _queries(cmd: Command) -> list[str]:
    """What an address searches for."""
    return [v for k, v in parse_qsl(urlsplit(cmd.text).query) if k in _QUERY] if cmd.verb == "open" and "://" in cmd.text else []


def _slot(task: str, did: list[tuple]) -> str:
    """The words that were searched for, when others could stand in their place: "cats" in "search youtube for cats"."""
    from .safety import _FINDS
    found = {norm(q) for cmd, *_ in did for q in _queries(cmd)}
    found |= {norm(cmd.text) for cmd, on, *_ in did if cmd.verb == "type" and on and _FINDS.search(on["name"])}
    if len(found) != 1 or not _LOOKS.search(task):
        return ""
    word = found.pop()
    if not word or task.count(word) != 1 or _ALSO.search(word) or not set(re.findall(r"\w+", task.replace(word, " "))) - _FILLER:
        return ""  # without a place to search in, "find cats" and "find my invoice" are not the same task
    named = [on["name"] for cmd, on, *_ in did if on and cmd.verb == "click"] + [cmd.text for cmd, *_ in did if cmd.verb == "type" and norm(cmd.text) != word]
    return "" if any(word in norm(n) for n in named) else word


def recipe(task: str, answer: str, agent) -> dict | None:
    """What to keep of a task that has just ended well, or None."""
    did, key = agent.did, norm(task)
    if (not did or agent.wishes or len(did) > STEPS or not key or len(key) > 200 or agent.asked or agent.ordered or agent.private_seen or agent.refused
            or any(_TROUBLE.search(h) for h in agent.history)):
        return None
    if _NOT_THE_SAME.search(key) or did[0][0].verb != "open" and _POINTS.search(key):
        return None
    if len(answer) > 200 or answer.rstrip().endswith("?") or set(re.findall(r"\d+", answer)) - set(re.findall(r"\d+", key)):
        return None  # it found something out, and that may be different next time
    steps = []
    for cmd, on, exe in did:
        if cmd.verb not in _KEEP or cmd.verb == "window" and cmd.options.get("to") == "close":
            return None
        if cmd.verb == "click" and not (on and on["name"]) or cmd.verb == "type" and not on or cmd.verb == "scroll" and cmd.element is not None:
            return None  # a bare spot on the screen, or a text that could land anywhere
        said = [cmd.text] if cmd.verb in ("type", *OWN) else _queries(cmd)
        if any(norm(s) not in key for s in said) or do_text._secret((on or {}).get("name", ""), cmd.text.strip()) and cmd.verb == "type":
            return None  # the model made this up, so next time it may want something else
        step = {k: v for k, v in asdict(cmd).items() if v != getattr(Command(""), k)}
        if on and cmd.verb in ("click", "type", "press"):
            step["on"] = [on["role"], on["name"]]
            step["empty"] = not on.get("value")
        if cmd.verb not in ("open", *OWN, *extras.ACTIONS):
            step["exe"] = exe
        steps.append(step)
    return {"task": key, "slot": _slot(key, did), "steps": steps, "end": agent.exe}


def command(step: dict) -> Command:
    cmd = Command(**{k: v for k, v in step.items() if k in _FIELDS})
    cmd.points, cmd.keys = tuple(cmd.points), tuple(cmd.keys)
    return cmd


def _filled(step: dict, old: str, new: str) -> dict:
    """The step with other words to search for."""
    if step["verb"] == "type" and norm(step["text"]) == old:
        return {**step, "text": new + "\n" * step["text"].endswith("\n")}
    if step["verb"] == "open" and "://" in step["text"]:
        at = urlsplit(step["text"])
        query = [(k, new if k in _QUERY and norm(v) == old else v) for k, v in parse_qsl(at.query, keep_blank_values=True)]
        return {**step, "text": at._replace(query=urlencode(query, quote_via=quote_plus)).geturl()}
    return step


class Memory:
    def __init__(self, saved) -> None:
        self.saved = saved

    def find(self, task: str) -> dict | None:
        """The steps for these words, also when they only differ in what is searched for."""
        if not self.saved["learn"]:
            return None
        key, all_ = norm(task), self.saved["learned"]
        if hit := next((r for r in all_ if r["task"] == key), None):
            return hit
        for r in all_:
            if not r["slot"]:
                continue
            before, _, after = r["task"].partition(r["slot"])
            word = key[len(before):len(key) - len(after)].strip()
            if not (key.startswith(before) and key.endswith(after) and len(key) > len(before) + len(after) and 0 < len(word) <= 80):
                continue
            if _ALSO.search(word) or _POINTS.search(word) or _NOT_THE_SAME.search(word):
                continue
            at = task.casefold().rfind(word)
            said = task[at:at + len(word)] if at >= 0 else word
            return {**r, "steps": [_filled(s, r["slot"], said) for s in r["steps"]]}
        return None

    def learn(self, task: str, answer: str, agent) -> bool:
        """True when it can do this by itself from now on."""
        new = recipe(task, answer, agent) if self.saved["learn"] else None
        if new:
            self.saved.set("learned", [new, *(r for r in self.saved["learned"] if r["task"] != new["task"])][:MOST])
        return bool(new)

    def forget(self, task: str = "") -> None:
        """This one, or everything."""
        hit = self.find(task) if task else None
        if not task or hit:
            self.saved.set("learned", [r for r in self.saved["learned"] if task and r["task"] != hit["task"]])


def fits(step: dict, agent) -> Command | None:
    """The step for the screen as it is now, or None when what it needs is not there."""
    cmd = command(step)
    if "exe" in step and step["exe"] != agent.exe:
        return None
    if "on" not in step:
        return cmd
    same = [n for n, e in enumerate(agent.items, 1) if [e["role"], e["name"]] == step["on"]]
    if cmd.element is None:  # the keyboard has to be there already
        same = [n for n in same if agent.items[n - 1]["focused"]]
    if len(same) != 1 or cmd.verb == "type" and step.get("empty") and agent.items[same[0] - 1].get("value"):
        return None  # two of that name, or a field that is not empty as it was then
    return cmd if cmd.element is None else replace(cmd, element=same[0])
