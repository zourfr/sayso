"""The rest of a sentence while the user types it: from their own routines and earlier tasks, then apps, then things Sayso can do."""
from __future__ import annotations

import re

SAMPLES = ("tidy my downloads", "find duplicate photos", "what's taking up space?", "why is my PC slow?", "what can I say?", "what did I miss?", "what did I do today?", "what's planned",
           "read this aloud", "sum up this page", "quiz me on this page", "explain this simply", "show numbers", "undo that", "save my setup", "volume 40", "brightness 60", "dark mode",
           "light mode", "next song", "minimize all windows", "tell me when this page changes", "tell me when the download is finished", "watch me do this", "start a 10 minute timer",
           "remind me in 20 minutes to ", "remember that ", "weather in ", "search youtube for ", "translate the selected text", "make a budget sheet for ", "message ", "good morning")
_APP = re.compile(r"((?:please )?(?:(?:open|launch|start|close|minimi[sz]e|maximi[sz]e)(?: .+? and)*(?: open| close| minimi[sz]e| maximi[sz]e)?) )(\S.*)", re.I)


def rest(words: str, own: list[str], apps: list[str]) -> str:
    """What to add to `words`, or "". `own`: routines and earlier tasks, best first. `apps`: names in the Start menu."""
    if len(words.strip()) < 2 or words != words.lstrip() or "\n" in words or "  " in words:
        return ""
    low = words.casefold()
    for whole in own:
        if len(whole) <= 90 and "\n" not in whole and whole.casefold().startswith(low) and len(whole) > len(words):
            return whole[len(words):]
    if m := _APP.fullmatch(words):
        begun = m[2].rpartition(" and ")[2]
        fits = sorted((a for a in apps if len(begun) > 0 and a.casefold().startswith(begun.casefold()) and len(a) <= 40), key=len)
        if fits:
            return fits[0][len(begun):]
    if len(low) >= 3:
        return next((s[len(words):] for s in SAMPLES if s.casefold().startswith(low) and len(s) > len(words)), "")
    return ""
