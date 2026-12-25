"""How it's going: which tasks were finished, and what slowed them down. Only numbers, kept on this PC; never what a task was."""
from __future__ import annotations

from datetime import date, timedelta

MOST = 400
ENDS = ("done", "asked", "failed", "stopped")


def add(runs: list[dict], version: str, end: str, seconds: float, requests: int, lost: float, rested: float) -> list[dict]:
    return [*runs, {"day": date.today().isoformat(), "v": version, "end": end, "s": round(min(max(0, seconds - rested), 3600), 1),
                    "ai": min(requests, 999), "busy": round(min(lost, 3600)), "rest": round(min(rested, 3600))}][-MOST:]


def fits(r) -> bool:
    return (isinstance(r, dict) and all(isinstance(r.get(k), str) for k in ("day", "v")) and r.get("end") in ENDS
            and all(type(r.get(k)) in (int, float) and r[k] >= 0 for k in ("s", "ai", "busy", "rest")))


def _long(seconds: float) -> str:
    if seconds < 1:
        return "under a second"
    if seconds < 90:
        return f"{round(seconds)} second{'s' * (round(seconds) != 1)}"
    return f"{round(seconds / 60)} minutes"


def _middle(numbers: list[float]) -> float:
    return sorted(numbers)[len(numbers) // 2]


def _part(few: list[dict]) -> int:
    """How many of a hundred ended well. A question to the user is neither good nor bad."""
    clear = [r for r in few if r["end"] != "asked"]
    return round(100 * sum(r["end"] == "done" for r in clear) / len(clear)) if clear else 0


def report(runs: list[dict], version: str) -> dict:
    """What the card shows: a headline, rows of (name, value, bar from 0 to 1) and one sentence below."""
    since = (date.today() - timedelta(days=30)).isoformat()
    runs = [r for r in runs if r["day"] >= since]
    clear = [r for r in runs if r["end"] != "asked"]
    if len(clear) < 5:
        return {"head": "Not enough tasks yet", "rows": [], "text": f"Come back after about {max(1, 5 - len(clear))} more. Only numbers are counted, never what you asked for, and they stay on this PC."}
    count = {end: sum(r["end"] == end for r in runs) for end in ENDS}
    most = max(count.values())
    names = {"done": "Finished", "stopped": "You stopped it", "failed": "Didn't work", "asked": "Asked you something"}
    rows = [{"name": names[end], "value": str(n), "part": n / most} for end in ("done", "stopped", "failed", "asked") if (n := count[end])]
    ai, own = [r["s"] for r in runs if r["ai"] and r["end"] == "done"], [r["s"] for r in runs if not r["ai"] and r["end"] == "done"]
    if ai:
        rows.append({"name": "A task with AI", "value": _long(_middle(ai)), "part": -1})
    if own:
        rows.append({"name": "A task without AI", "value": _long(_middle(own)), "part": -1})
    busy, rest = sum(r["busy"] for r in runs), sum(r["rest"] for r in runs)
    if busy >= 5:
        rows.append({"name": "Waiting for busy services", "value": _long(busy), "part": -1})
    if rest >= 5:
        rows.append({"name": "Paused, waiting for you", "value": _long(rest), "part": -1})
    now, before = [r for r in clear if r["v"] == version], [r for r in clear if r["v"] != version]
    text = "The last 30 days. Only numbers, kept on this PC."
    if len(now) >= 5 and len(before) >= 5:
        text = f"Sayso {version} finished {_part(now)}% of its tasks, older versions {_part(before)}%. " + text
    elif busy > max(30, sum(r["s"] for r in runs) / 5):
        text = "A lot of time went to busy services: another connector helps. " + text
    return {"head": f"{_part(runs)}% of your tasks were finished", "rows": rows, "text": text}
