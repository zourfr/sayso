"""The day at a glance and what was done, from what this PC knows. No AI; only the weather uses the internet."""
from __future__ import annotations

import re
from collections import Counter
from datetime import datetime, timedelta

_BRIEF = re.compile(r"(?:hey |hi )?(?:good morning|morning)(?: sayso)?|(?:give me |show me |what'?s )?(?:my |a |the )?(?:daily |morning )?brief(?:ing)?|brief me|"
                    r"what(?:'s| is) (?:my day|(?:on|up|up for|on for) today)(?: look(?:ing)? like)?|what does my day look like|how(?:'s| is) my day(?: looking)?", re.I)
_RECAP = re.compile(r"what (?:did|have) (?:i|we|you) (?:do|done|ask|asked)(?: you| for me)?(?: to do)? (?P<a>today|yesterday|this week)|"
                    r"(?:recap|sum up)(?: of)? (?:my day|(?P<b>today|yesterday|this week|my week))|(?P<c>daily|weekly) recap", re.I)
_HOME = re.compile(r"\b(?:i|we) live in ([^.,;!?]{2,40})|\bmy (?:home ?town|city|town) is ([^.,;!?]{2,40})", re.I)


def _said(task: str) -> str:
    return re.sub(r"^(?:please|can you|could you)\s+|\s+please$", "", " ".join(task.replace("’", "'").split()).strip(" .!?"), flags=re.I)


def brief(task: str) -> bool:
    return bool(_BRIEF.fullmatch(_said(task)))


def recap(task: str) -> str:
    """"today", "yesterday" or "week" when they ask what was done, else ""."""
    if not (m := _RECAP.fullmatch(_said(task))):
        return ""
    when = (m["a"] or m["b"] or m["c"] or "today").casefold()
    return "week" if "week" in when else when if when == "yesterday" else "today"


def home(facts: list[str]) -> str:
    return next(((m[1] or m[2]).strip() for f in reversed(facts) if (m := _HOME.search(f))), "")


def briefing(now: datetime, weather: str, today: str, missed: str, free: tuple[int, int], place: str) -> str:
    """`today` and `missed`: lines, or "" for nothing. `free`: bytes free and in all."""
    part = "Good morning" if 4 <= now.hour < 12 else "Good afternoon" if 12 <= now.hour < 18 else "Good evening"
    out = [f"{part}. It's {now:%A}, {now.day} {now:%B}."]
    if weather:
        out.append(weather)
    out.append("Today:\n" + today if today else "Nothing is planned for today.")
    if missed:
        out.append("While you were away:\n" + missed)
    if free[1] and free[0] < free[1] / 10:
        out.append(f"Your disk is nearly full: {free[0] / 1e9:.0f} GB left. Say “what's taking up space?”")
    if not place:
        out.append("For the weather, tell me once: “remember that I live in …”")
    return "\n\n".join(out)


def summary(entries: list[dict], when: str, now: datetime) -> str:
    """`entries`: past tasks, newest first, each with task, ok and when."""
    first = now.date() - timedelta(days={"today": 0, "yesterday": 1, "week": 6}[when])
    last = first if when == "yesterday" else now.date()
    mine = [e for e in entries if first <= datetime.fromisoformat(e["when"]).date() <= last]
    label = {"today": "Today", "yesterday": "Yesterday", "week": "In the last 7 days"}[when]
    if not mine:
        return f"{label} you asked me nothing that I kept."
    count = Counter(" ".join(e["task"].split()).strip(" .!?").casefold() for e in mine)
    shown = {" ".join(e["task"].split()).strip(" .!?").casefold(): " ".join(e["task"].split()).strip(" .!?") for e in mine}
    rows = [f"• {shown[k][:80]}{'…' * (len(shown[k]) > 80)}{f' ({n} times)' * (n > 1)}" for k, n in count.most_common(7)]
    done = sum(e["ok"] for e in mine)
    alone = sum(e.get("how") in ("pc", "memory") for e in mine)
    head = f"{label} you asked me {len(mine)} thing{'s' * (len(mine) > 1)}. {done} worked{f', {alone} of them without AI' if alone else ''}."
    more = len(count) - len(rows)
    return head + "\n" + "\n".join(rows) + (f"\nand {more} more, in Settings > Memory" if more > 0 else "")
