"""Requests the PC can do by itself: no AI, no internet, no waiting. Whatever does not match completely goes to the model.

`read` turns the words into the same command lines the model writes, so every check that guards those guards these too.
"""
from __future__ import annotations

import contextlib
import os
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Callable
from urllib.parse import quote_plus

from . import extras, do_apps, do_bulk, do_desk, do_facts, do_files, do_pc, do_windows, early, safety, winio  # extras first: it loads the do_ files
from .reminders import in_words

_SMALL = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_NUMBERS = {**{w: n for n, w in enumerate(_SMALL)}, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "a": 1, "an": 1, "half an": .5, "half a": .5}
_UNITS = {"s": 1, "m": 60, "h": 3600}
_N = r"(?:\d+(?:\.\d+)?|half an?|" + "|".join(sorted(set(_NUMBERS) - {"half an", "half a"}, key=len, reverse=True)) + ")"
_PART = rf"({_N})[\s-]*(seconds?|secs?|s|minutes?|mins?|m|hours?|hrs?|h)\b"
_LONG = rf"(?P<long>{_PART}(?:\s*(?:and\s+|,\s*)?{_PART})*(?P<half>\s+and\s+a\s+half)?)".replace("(" + _N, "(?:" + _N).replace("(seconds", "(?:seconds")
_THE = r"(?:(?:the|my|this)\s+)?"
_THIS = r"(?:this(?:\s+(?:window|app))?|the\s+(?:current\s+)?window|it)"
_DAYS = "monday tuesday wednesday thursday friday saturday sunday".split()
_AT = r"(?P<{0}>noon|midnight|\d{{1,2}}(?:[:.]\d\d)?(?:\s*(?:am|pm|a\.m\.?|p\.m\.?))?|\d{{1,2}}\s*o'?clock)"
# Another part of the task. "salt and pepper" is none.
_DO = ("open|launch|start|close|minimi[sz]e|maximi[sz]e|restore|hide|show|put|move|snap|make|switch|go|turn|set|mute|unmute|play|pause|stop|skip|take|search|look|find|google|tell|send|write|type|click|press|"
       "read|copy|paste|save|print|remind|note|add|delete|remove|buy|order|book|call|email|mail|message|ask|give|get|check|compare|summari[sz]e|translate|explain|download|upload|post|share|reply|scroll|lock|"
       "shut|restart|reboot|sleep|log|sign|cancel|calculate|what|when|who|how|do|then|let|watch|pick|choose|create|rename|sort|use|change|run|see|try|keep")
_MORE = re.compile(rf"[,;]|\b(then|after that)\b|\band\s+(?:(?:{_DO})\b|\S+\s+\S+\s+\S)", re.I)


@dataclass
class Now:
    lines: list[str] = field(default_factory=list)  # commands, as the model would write them
    say: str = ""  # the answer. "" is what the command itself reports


def _quoted(text: str) -> str:
    return '"' + " ".join(text.split()).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _number(word: str) -> float:
    return _NUMBERS[word] if word in _NUMBERS else float(word)


def _seconds(text: str) -> int:
    total, last = 0.0, 0
    for n, unit in re.findall(_PART, text):
        last = _UNITS[unit[0]]
        total += _number(n) * last
    return round(total + (last / 2 if re.search(r"and\s+a\s+half$", text) else 0))


def _spoken(seconds: int) -> str:
    parts = [(seconds // 3600, "hour"), (seconds % 3600 // 60, "minute"), (seconds % 60, "second")]
    return " ".join(f"{n} {unit}{'s' * (n != 1)}" for n, unit in parts if n)


MODES = {"always": "Always ask", "plan": "Rehearse", "auto": "Auto", "turbo": "Turbo", "teach": "Show me"}


def mode_in(words: str) -> str:
    """"switch to Plan" is "plan", "stop teaching me" is "teach off", and the same for Turbo. "" for anything that is not clearly about the mode."""
    t = " ".join(words.casefold().split()).strip(" .!?")
    t = re.sub(r"^please |,? please$", "", t)
    name = r"(always ask|plan|rehearse|auto|automatic|turbo|teach me|teaching|show me|alongside|hands[- ]on)"
    if re.fullmatch(r"(?:turn|switch) off turbo(?: mode)?|(?:turn|switch) turbo(?: mode)? off", t):
        return "turbo off"
    if re.fullmatch(r"(?:do it|work) alongside(?: me)?", t):
        return "alongside"
    if re.fullmatch(r"(?:stop teaching|stop showing) me|(?:turn|switch) off (?:teach me|teaching)(?: mode)?|(?:turn|switch) (?:teach me|teaching)(?: mode)? off", t):
        return "teach off"
    m = re.fullmatch(rf"(?:switch|change|go|turn|set)(?: the| your| my)?(?: permission)?(?: mode)?(?: back)? (?:to|on)(?: the)? {name}(?: mode)?|{name} mode(?: on)?", t)
    said = (m[1] or m[2]) if m else ""
    return {"always ask": "always", "automatic": "auto", "teach me": "teach", "teaching": "teach", "show me": "teach", "rehearse": "plan", "hands-on": "hands", "hands on": "hands"}.get(said, said)


# ---- one kind of request each. They get the words in lower case, without "please" and without the full stop.
def _levels(t: str, **_) -> Now | None:
    set_ = r"(?:(?:set|turn|put|change|make|bring)\s+)?"
    for what, name in (("volume", r"(?:volume|sound)"), ("brightness", r"(?:(?:screen\s+)?brightness|screen)")):
        thing = _THE + (name if what == "volume" else r"(?:screen\s+)?brightness")
        if m := re.fullmatch(rf"{set_}{thing}\s+(?:(?:up|down)\s+)?(?:to\s+|at\s+)?(\d{{1,3}}(?:[.,]\d+)?)\s*(?:%|percent)?", t):
            n = float(m[1].replace(",", "."))
            return Now([f"{what} {n:.0f}"]) if n <= 100 else None
        if m := re.fullmatch(rf"{set_}{thing}\s+(up|down)(?:\s+(?:a\s+)?(?:bit|little))?|turn\s+(up|down)\s+{thing}(?:\s+(?:a\s+)?(?:bit|little))?", t):
            return Now([f"{what} {m[1] or m[2]}"])
        if re.fullmatch(rf"{set_}{thing}\s+(?:to\s+)?(?:max|maximum|full)", t):
            return Now([f"{what} 100"])
    if t in ("louder", "make it louder", "quieter", "make it quieter"):
        return Now(["volume up" if "louder" in t else "volume down"])
    if m := re.fullmatch(rf"(un)?mute(?:\s+{_THE}(?:sound|volume|pc|computer|speakers?))?", t):
        return Now([f"volume {m[1] or ''}mute"])
    return None


def _switches(t: str, **_) -> Now | None:
    if m := re.fullmatch(r"(?:(?:turn|switch)\s+(on|off)\s+)(dark|light)\s+mode|(?:(?:turn|switch|change)\s+)?(?:to\s+)?(dark|light)\s+mode(?:\s+(on|off))?", t):
        on, kind = (m[1] or m[4] or "on") == "on", m[2] or m[3]
        return Now([f"darkmode {'on' if on == (kind == 'dark') else 'off'}"])
    if re.fullmatch(r"(?:take|make|save)?\s*(?:a\s+)?(?:screenshot|screen\s?shot)(?:\s+of\s+(?:my|the)\s+screen)?", t):
        return Now(["screenshot"])
    if re.fullmatch(r"lock(?:\s+(?:my|the|this))?\s+(?:pc|computer|laptop|screen)", t):
        return Now(["power lock"])
    if m := re.fullmatch(r"(pause|stop|unpause|resume|next|skip|previous|last)(?:\s+(?:the|this|my))?\s*(?:music|songs?|tracks?|video)?", t):
        if t in ("stop", "unpause", "last", "resume", "next", "skip", "previous") or m[1] in ("next", "skip", "previous", "last") and t.endswith("video"):
            return None  # "next" can mean a page, and the next video is a button of the site
        to = {"next": "next", "skip": "next", "previous": "previous", "last": "previous"}.get(m[1], "playpause")
        return Now([f"media {to}"], {"playpause": "Pressed play or pause.", "next": "Next track.", "previous": "Previous track."}[to])
    return None


_PC = r"(?:(?:the|my|this|your)\s+)?(?:pc|computer|laptop|machine|system|windows)"
_POWER = {
    "shutdown": rf"(?:shut\s?-?down|power\s+(?:off|down))(?:\s+{_PC})?|(?:shut|power|turn|switch)\s+{_PC}\s+(?:down|off)|(?:turn|switch)\s+off\s+{_PC}",
    "restart": rf"(?:re-?start|reboot)(?:\s+{_PC})?", "hibernate": rf"hibernate(?:\s+{_PC})?", "sleep": rf"(?:go\s+to\s+)?sleep|put\s+{_PC}\s+to\s+sleep|sleep\s+{_PC}",
    "signout": rf"(?:sign|log)(?:\s+me)?\s?(?:out|off)(?:\s+(?:of\s+)?{_PC})?",
    "cancel": rf"(?:cancel|abort|stop)\s+(?:the\s+)?(?:planned\s+)?(?:shut\s?-?down|restart|reboot)|(?:don't|do\s+not)\s+(?:shut\s?down|restart)(?:\s+{_PC})?"}


def _power(t: str, now: datetime, **_) -> Now | None:
    for to, form in _POWER.items():
        if not (m := re.fullmatch(rf"(?:{form})(?P<when>\s+(?:in|after)\s+{_LONG}|\s+at\s+{_AT.format('at')})?", t)):
            continue
        if to == "hibernate" and not do_windows.can_hibernate():
            return Now(say=do_windows.NO_HIBERNATION)
        if not m["when"]:
            return Now([f"power {to}"])
        at = now + timedelta(seconds=_seconds(m["long"])) if m["long"] else _clock(m["at"], now, now)
        minutes = -int((now - at).total_seconds() // 60) if at else 0  # rather a moment late than early
        return Now([f"power {to} {minutes}"]) if to in ("shutdown", "restart") and 0 < minutes <= 1440 else None
    return None


# ---- Windows Settings: the page, and what people call it
_PAGES = {name: page for page, names in {
    "bluetooth": "bluetooth", "network-wifi": "wifi", "network-airplanemode": "airplane mode|flight mode", "network-mobilehotspot": "hotspot|mobile hotspot", "network-status": "network|internet", "network-vpn": "vpn",
    "network-proxy": "proxy", "display": "display|screen|monitor|resolution|screen resolution", "display-advanced": "refresh rate", "nightlight": "night light|night mode", "display-advancedgraphics": "graphics",
    "sound": "sound|audio|speaker", "apps-volume": "volume mixer", "notifications": "notification", "quiethours": "focus|focus assist|do not disturb", "powersleep": "power|battery|sleep|power and sleep|power mode",
    "batterysaver": "battery saver|energy saver", "storagesense": "storage", "multitasking": "multitasking", "clipboard": "clipboard", "project": "projection", "about": "about|system info", "printers": "printer|scanner",
    "mousetouchpad": "mouse", "devices-touchpad": "touchpad|trackpad", "typing": "typing|keyboard", "camera": "camera|webcam", "privacy-microphone": "microphone|mic", "privacy-location": "location", "privacy": "privacy",
    "appsfeatures": "app|installed apps", "defaultapps": "default app|default browser", "startupapps": "startup|startup app", "yourinfo": "windows account", "signinoptions": "windows sign in|windows hello|fingerprint",
    "regionlanguage": "language|region", "dateandtime": "date|time|date and time|time zone", "themes": "theme", "personalization": "personalization|personalisation", "personalization-background": "wallpaper|background",
    "personalization-colors": "color|colour", "lockscreen": "lock screen", "taskbar": "taskbar", "personalization-start": "start menu", "fonts": "font", "easeofaccess": "accessibility", "easeofaccess-display": "text size",
    "windowsupdate": "update|windows update", "recovery": "recovery", "activation": "activation", "troubleshoot": "troubleshoot", "gaming-gamemode": "game mode", "gaming-gamebar": "game bar"}.items() for name in names.split("|")}
_ONLY_YOU = {"network-airplanemode", "network-mobilehotspot", "network-vpn", "nightlight", "quiethours", "batterysaver", "privacy-location", "gaming-gamemode", "notifications"}  # Windows lets no app switch these
_CHANGES = {"wallpaper", "background", "resolution", "screen resolution", "refresh rate", "language", "region", "time zone", "theme", "text size", "lock screen", "default browser", "power mode"}
_ERRANDS = {"windowsupdate": r"check\s+for\s+(?:windows\s+)?updates|update\s+windows|(?:open\s+)?windows\s+update", "printers": r"add\s+a\s+(?:new\s+)?printer", "appsfeatures": r"uninstall\s+(?:an?|some)\s+(?:app|program)s?",
            "bluetooth": r"(?:connect|pair|add)\s+(?:a|my)\s+(?:new\s+)?bluetooth\s+(?:device|headphones|headset|speaker|mouse|keyboard)", "network-wifi": r"(?:connect\s+to|join|show)\s+(?:the\s+|a\s+)?wifi(?:\s+networks?)?"}


def _settings(t: str, **_) -> Now | None:
    page = lambda name: _PAGES.get(name) or _PAGES.get(name.removesuffix("s"), "")
    if m := (re.fullmatch(rf"(?:turn|switch)\s+(?P<to>on|off)\s+{_THE}(?P<what>.+)", t) or re.fullmatch(rf"(?:(?:turn|switch)\s+)?{_THE}(?P<what>.+?)\s+(?P<to>on|off)", t)
             or re.fullmatch(rf"(?P<to>enable|disable|mute|unmute)\s+{_THE}(?P<what>.+)", t)):
        what, to = m["what"].replace("microphone", "mic"), "off" if m["to"] in ("off", "disable", "mute") else "on"
        if what == "mic" or what in ("wifi", "bluetooth") and "mute" not in m["to"]:
            return Now([f"pc {what} {to}"])
        if "mute" in m["to"] or page(what) not in _ONLY_YOU:
            return None
        return Now([f'open "ms-settings:{page(what)}"'], f"Windows lets no app switch {what}, so I opened its page. The switch is there.")
    go = r"(?:(?:open|show|go\s+to|take\s+me\s+to|change)\s+)?(?:me\s+)?"
    m = re.fullmatch(rf"{go}{_THE}(.+?)\s+settings?", t) or re.fullmatch(rf"{go}{_THE}settings?\s+for\s+{_THE}(.+)", t)
    found = page(m[1]) if m else ""
    if m := re.fullmatch(rf"change\s+{_THE}(.+)", t):
        found = found or page(m[1]) * (m[1] in _CHANGES)
    found = found or next((p for p, form in _ERRANDS.items() if re.fullmatch(form, t)), "")
    return Now([f'open "ms-settings:{found}"'], "The settings page is open.") if found else None


# ---- things of the PC that need one word each
_A = r"(?:(?:the|my|a|an)\s+)?"
_SCREEN = r"(?:screen|monitor|display)"
_WAYS = {
    "taskview": rf"(?:(?:show|open)\s+)?{_A}task\s?view|show\s+(?:me\s+)?all\s+(?:(?:my|the|open)\s+)+windows", "newdesktop": rf"(?:(?:open|make|create)\s+)?{_A}new\s+(?:virtual\s+)?desktop",
    "nextdesktop": r"(?:(?:go|switch)\s+to\s+)?(?:the\s+)?next\s+desktop", "previousdesktop": r"(?:(?:go|switch)\s+(?:back\s+)?to\s+)?(?:the\s+)?previous\s+desktop", "closedesktop": r"close\s+this\s+(?:virtual\s+)?desktop",
    "cliphistory": rf"(?:(?:show|open)\s+)?(?:me\s+)?{_A}clipboard(?:\s+history)?", "emoji": rf"(?:(?:show|open|insert)\s+)?(?:me\s+)?{_A}emojis?(?:\s+(?:panel|picker|keyboard))?",
    "snip": rf"(?:take\s+)?{_A}(?:snip|partial\s+screenshot|screenshot\s+of\s+(?:a\s+)?(?:part|area)(?:\s+of\s+(?:the|my)\s+screen)?)", "quicksettings": rf"(?:(?:show|open)\s+)?{_A}(?:quick\s+settings|action\s+center)",
    "notifications": rf"(?:show|open)\s+(?:me\s+)?{_A}notifications", "emptybin": rf"(?:empty|clear)\s+{_A}(?:recycle\s+bin|bin|trash)", "bin": rf"(?:open|show)\s+(?:me\s+)?{_A}(?:recycle\s+bin|trash)",
    "extend": rf"extend\s+{_A}(?:screens?|displays?|desktop)", "duplicate": rf"(?:duplicate|mirror)\s+{_A}{_SCREEN}s?", "secondscreen": rf"(?:use\s+)?(?:the\s+)?(?:second|external)\s+{_SCREEN}\s+only|use\s+only\s+the\s+(?:second|external)\s+{_SCREEN}",
    "firstscreen": rf"(?:use\s+)?(?:the\s+)?(?:pc|laptop|first|main)\s+{_SCREEN}\s+only|use\s+only\s+the\s+(?:pc|laptop|first|main)\s+{_SCREEN}"}
_KNOWS = {
    "ip": r"(?:what(?:'s|\s+is)\s+)?(?:my|the)\s+(?:local\s+)?ip(?:\s+address)?", "windows": r"(?:what|which)\s+(?:version\s+of\s+)?windows(?:\s+version)?\s+(?:is\s+this|do\s+i\s+have|am\s+i\s+(?:on|using))|(?:my\s+)?windows\s+version",
    "network": r"(?:what(?:'s|\s+is)\s+)?(?:my|the)\s+wifi(?:\s+name)?|(?:what|which)\s+(?:wifi|network)\s+am\s+i\s+(?:on|using|connected\s+to)", "screen": rf"(?:what(?:'s|\s+is)\s+)?(?:my|the)\s+{_SCREEN}(?:'s)?\s+(?:resolution|size)",
    "apps": r"(?:what(?:'s|\s+is)|(?:which|what)\s+(?:app|program)\s+is)\s+using\s+(?:up\s+)?(?:all\s+|the\s+most\s+)?(?:my\s+)?(?:memory|ram)|(?:what|which\s+(?:app|program))\s+uses\s+the\s+most\s+(?:memory|ram)",
    "open": r"what(?:'s|\s+is)\s+(?:running|open)|(?:what|which)\s+(?:apps|programs|windows)\s+are\s+(?:open|running)", "name": rf"what(?:'s|\s+is)\s+{_PC}(?:'s)?\s+(?:called|name)"}
_FOLDERS = {"downloads": "Downloads", "documents": "Documents", "pictures": "Pictures", "desktop": "Desktop", "screenshots": "Pictures/Screenshots", "music": "Music", "videos": "Videos"}


def _places(t: str, **_) -> Now | None:
    for verb, table in (("pcinfo", _KNOWS), ("pc", _WAYS)):
        if what := next((w for w, form in table.items() if re.fullmatch(form, t)), ""):
            return Now([f"{verb} {what}"])
    if m := re.fullmatch(rf"(?:open|show|go\s+to)\s+(?:me\s+)?(my\s+|the\s+)?({'|'.join(_FOLDERS)})(\s+folder)?", t):
        if not m[3] and (m[2] in ("music", "videos") and m[1] != "my " or m[2] == "desktop" and not t.startswith("open")):
            return None  # an app of that name, or the desktop itself
        return Now([f'openfile "{_FOLDERS[m[2]]}"'], f"{m[2].capitalize()} is open.")
    return None


# ---- keys for the window in front
_PRESS = {
    "alt+tab": r"switch\s+windows?|(?:next|other|previous)\s+window", "pagedown": r"page\s+down", "pageup": r"page\s+up", "ctrl+home": r"(?:scroll|go)\s+(?:back\s+)?(?:up\s+)?to\s+the\s+top(?:\s+of\s+the\s+page)?",
    "ctrl+end": r"(?:scroll|go)\s+(?:down\s+)?to\s+the\s+(?:bottom|end)(?:\s+of\s+the\s+page)?", "alt+left": r"go\s+back(?:\s+(?:a|one)\s+page)?", "alt+right": r"go\s+forward(?:\s+(?:a|one)\s+page)?",
    "f5": r"(?:refresh|reload)(?:\s+(?:the|this)\s+(?:page|site|tab))?", "ctrl+t": r"(?:open\s+)?(?:a\s+)?new\s+tab", "ctrl+shift+t": r"re-?open\s+(?:the\s+)?(?:last\s+|closed\s+|last\s+closed\s+)?tab",
    "ctrl+n": r"(?:open\s+)?(?:a\s+)?new\s+window", "ctrl+shift+n": r"(?:open\s+)?(?:an?\s+)?(?:new\s+)?(?:incognito|private|inprivate)\s+(?:window|tab)", "ctrl+w": r"close\s+(?:the|this)\s+tab", "ctrl+tab": r"(?:go\s+to\s+|switch\s+to\s+)?(?:the\s+)?next\s+tab", "ctrl+shift+tab": r"(?:go\s+to\s+|switch\s+to\s+)?(?:the\s+)?previous\s+tab", "ctrl+plus": r"zoom\s+in", "ctrl+-": r"zoom\s+out", "ctrl+0": r"reset\s+(?:the\s+)?zoom",
    "f11": r"(?:go\s+|exit\s+|leave\s+)?full\s?-?screen(?:\s+mode)?", "ctrl+c": r"copy(?:\s+(?:this|that|it))?", "ctrl+v": r"paste(?:\s+(?:this|that|it|here|it\s+here))?", "ctrl+a": r"select\s+(?:all|everything)",
    "ctrl+s": r"save(?:\s+(?:this|the)(?:\s+(?:file|document))?)?", "ctrl+p": r"print(?:\s+this)?(?:\s+(?:page|document))?"}


_BROWSER = re.compile(r"(?:Google Chrome|Brave|Edge|Firefox|Opera|Vivaldi)\W*$")


def _keys(t: str, front: Callable[[], str] = lambda: "", **_) -> Now | None:
    if m := re.fullmatch(r"scroll\s+(up|down)(?:\s+(a\s+(?:bit|little)|a\s+lot|more|the\s+page))?", t):
        return Now([f"scroll {m[1]} {3 if m[2] in ('a bit', 'a little') else 15 if m[2] == 'a lot' else 6}"], "Scrolled.")
    if _BROWSER.search(front()):
        if m := re.fullmatch(r"(?:find|search(?:\s+for)?)\s+(.{1,80}?)\s+on\s+(?:this|the)\s+page|search\s+(?:this|the)\s+page\s+for\s+(.{1,80})", t):
            return Now(["press ctrl+f", f"type {_quoted(m[1] or m[2])}"], "Here is what this page has.")
        if re.fullmatch(r"(?:bookmark|save)\s+(?:this|the)\s+(?:page|site|tab)(?:\s+as\s+a\s+bookmark)?", t):
            return Now(["press ctrl+d"], "Bookmarked. Press Enter to keep it.")
    keys = next((k for k, form in _PRESS.items() if re.fullmatch(form, t)), "")
    if not keys and (m := re.fullmatch(r"(?:press|hit)\s+(?:the\s+)?(.+?)(?:\s+key)?", t)):
        parts = re.sub(r"\bcontrol\b", "ctrl", re.sub(r"\bwindows\b", "win", re.sub(r"\bpage (up|down)\b", r"page\1", m[1]))).replace(" arrow", "")
        parts = re.split(r"\s*\+\s*|\s+", parts)
        keys = "+".join(parts) if all(p in winio.KEYS for p in parts) and len(m[1]) > 1 else ""
    if not keys or keys == "ctrl+c" and safety.terminal(winio.window_exe(winio.foreground())):
        return None  # in a terminal it stops the program
    if keys == "ctrl+w" and not _BROWSER.search(front()):
        return None  # elsewhere it can close the whole window
    return Now([f"press {keys}"], "Done.")


def _open_now(name: str) -> str:
    return name if do_windows.is_open(name) else ""


def _which(name: str, front: Callable[[], str], known: Callable[[str], str]) -> str:
    """The open window that is meant, "" when there is none of that name."""
    if re.fullmatch(_THIS + "|that", name):
        return known("it") or ("" if name in ("it", "that") else front())  # alone, "it" can be anything
    return known(re.sub(r"^(?:the|my)\s+|\s+(?:window|app)$", "", name))


_EXCEPT = r"(?:everything|all(?:\s+(?:the\s+)?(?:windows|apps))?)\s+(?:except|but)(?:\s+for)?\s+"
_FORMS = (  # which window, and what to do with it. Without a name it is the one in front
    ("only", rf"(?:minimi[sz]e|hide)\s+{_EXCEPT}(.+)|(?:minimi[sz]e|hide)\s+(?:the\s+|all\s+)*other\s+windows"), ("closeothers", rf"close\s+{_EXCEPT}(.+)|close\s+(?:the\s+|all\s+)*other\s+(?:windows|apps)"),
    ("notontop", r"(?:turn\s+)?always\s+on\s+top\s+off|turn\s+off\s+always\s+on\s+top|unpin\s+(this\s+window)|stop\s+keeping\s+(.+?)\s+on\s+top"),
    ("ontop", r"(?:turn\s+on\s+)?always\s+on\s+top(?:\s+on)?|(?:keep|pin)\s+(.+?)\s+(?:always\s+)?on\s+top|(?:make|put|set)\s+(.+?)\s+(?:to\s+)?always\s+on\s+top"),
    ("center", r"cent(?:er|re)\s+(.+)|(?:move|put)\s+(.+?)\s+(?:to|in|into)\s+the\s+(?:cent(?:er|re)|middle)(?:\s+of\s+(?:the|my)\s+screen)?"),
    ("minimize", r"minimi[sz]e(?:\s+(.+))?|hide\s+(.+)"), ("full", r"maximi[sz]e(?:\s+(.+))?|make\s+(.+?)\s+(?:full\s?screen|bigger|maximi[sz]ed)"), ("restore", r"(?:un-?maximi[sz]e|restore)\s+(.+)"), ("close", r"(?:close|quit|exit|kill|end|terminate)\s+(?:task\s+)?(.+?)(?:\s+task)?"),
    ("front", r"(?:switch|go)\s+(?:back\s+)?to\s+(.+)"))


def _windows(t: str, front: Callable[[], str], known: Callable[[str], str] = _open_now, **_) -> Now | None:
    if re.fullmatch(r"(?:show|go\s+to)\s+(?:me\s+)?(?:the|my)\s+desktop|(?:minimi[sz]e|hide)\s+(?:everything|all(?:\s+(?:(?:the|my|open)\s+)*(?:windows|apps|tabs?))?)", t):
        return Now(["window all minimize"])
    if re.fullmatch(r"(?:bring\s+back|restore|un-?minimi[sz]e)\s+(?:everything|all(?:\s+(?:(?:the|my)\s+)?windows)?|(?:the|my)\s+windows)|bring\s+(?:all\s+)?(?:(?:the|my)\s+)?(?:windows|everything)\s+back", t):
        return Now(["window all restore"])
    if re.fullmatch(r"close\s+(?:everything|all\s+(?:(?:the|my|open)\s+)*(?:windows|apps))", t):
        return Now(["window all close"])
    beside = re.fullmatch(r"(?:put|show|open|arrange|snap)\s+(.+?)\s+and\s+(.+?)\s+side\s+by\s+side", t) or re.fullmatch(r"side\s+by\s+side\s*:?\s+(.+?)\s+and\s+(.+)", t) or re.fullmatch(r"put\s+(.+?)\s+(?:next\s+to|beside)\s+(.+)", t)
    if beside:
        a, b = (_which(n, front, known) for n in beside.groups())
        return Now([f"window {_quoted(n)} {to}" for to, n in (("front", a), ("front", b), ("left", a), ("right", b))], "They are side by side.") if a and b and a != b else None
    if m := re.fullmatch(r"(?:move|send|put)\s+(.+?)\s+(?:to|on)\s+(?:the|my)\s+(?:other|second|next)\s+(?:screen|monitor|display)", t):
        name = _which(m[1], front, known)
        return Now([*[f"window {_quoted(name)} front"] * (not re.fullmatch(_THIS, m[1])), "pc otherscreen"]) if name else None
    side = r"(?:the\s+)?(?P<v>top|bottom)?[\s-]*(?P<h>left|right|top|bottom)(?:\s+(?:half|side|corner))?(?:\s+of\s+(?:the|my)\s+screen)?"
    if m := re.fullmatch(rf"(?:snap|move|put|dock)\s+(?P<name>.+?)\s+(?:to|on|in|at)\s+{side}", t):
        name, to = _which(m["name"], front, known), (m["v"] or "") + m["h"]
        return Now([f"window {_quoted(name)} {to}"]) if name and to in do_windows._PLACES else None
    for to, form in _FORMS:
        if m := re.fullmatch(form, t):
            said = next((g for g in m.groups() if g), "this")
            said = "this window" if to == "close" and re.fullmatch(r"this\s+(?:program|app)|window", said) else said
            if to == "close" and not re.fullmatch(_THIS, said) and not _which(said, front, known) and do_apps.matching(said)[1]:
                return Now([f"endapp {_quoted(said)}"])  # it has no window, so it sits beside the clock
            if to == "front" and re.fullmatch(_THIS, said) or not (name := _which(said, front, known)):
                return None  # "close the tab", or an app that has to be opened first
            return Now([f"window {_quoted(name)} {to}"])
    return None


def _timers(t: str, taken: set[str], original: str, **_) -> Now | None:
    start = r"(?:(?:set|start|create|make|begin|run)\s+)?(?:me\s+)?(?:up\s+)?(?:an?\s+|the\s+)?"
    called = r"(?:\s+(?:for|called|named|labell?ed)\s+(?:the\s+|my\s+)?(?P<name>[^,;]{1,60}))?"
    m = (re.fullmatch(rf"{start}(?:timer|countdown)\s+(?:for\s+|of\s+)?{_LONG}{called}", t)
         or re.fullmatch(rf"{start}{_LONG}\s+(?:timer|countdown){called}", t)
         or re.fullmatch(rf"{start}(?P<name>\w+)\s+timer\s+(?:for\s+|of\s+)?{_LONG}", t))
    if m:
        seconds = _seconds(m["long"])
        if not 0 < seconds <= 86400 or m["name"] and (_MORE.search(m["name"]) or m["name"] in ("sleep", "shutdown")):
            return None
        words = _as_said(m["name"], original)
        return Now([f"draw {_free('timer', taken)} timer seconds={seconds}" + (f" {_quoted(words)}" if words else "")],
                   f"{_spoken(seconds)}, starting now{f': {words}' if words else ''}.")
    if m := re.fullmatch(r"(?:stop|cancel|end|turn\s+off|remove|delete|clear|erase|hide)\s+(all\s+)?(?:(?:the|my)\s+)*(timer|stopwatch|note)s?(?:\s+(?:from|off)\s+(?:the|my)\s+screen)?", t):
        mine = sorted(n for n in taken if re.fullmatch(rf"{m[2]}(?:-\d+)?", n))
        return Now([f"erase {n}" for n in mine], f"The {m[2]}{'s are' if len(mine) > 1 else ' is'} gone.") if len(mine) == 1 or mine and m[1] else None
    if re.fullmatch(rf"{start}stop\s?watch", t):
        return Now([f"draw {_free('stopwatch', taken)} stopwatch"], "The stopwatch is running.")
    if m := re.fullmatch(r"(?:(?:put|write|make|add|take|stick)\s+)?(?:an?\s+|new\s+)*(?:sticky\s+)?note(?:\s+on\s+(?:the|my)\s+screen)?(?::|\s+(?:that\s+says|saying))\s*(.+)", t):
        return Now([f"draw {_free('note', taken)} note {_quoted(_as_said(m[1], original))}"], "It's on your screen.")
    return None


def _free(name: str, taken: set[str]) -> str:
    return next(n for n in (name, *(f"{name}-{i}" for i in range(2, 100))) if n not in taken)


def _as_said(part: str | None, original: str) -> str:
    """The same words with the capitals the user gave them."""
    at = original.casefold().rfind(part.casefold()) if part else -1
    return (original[at:at + len(part)] if at >= 0 else part or "").strip(" .\"“”'")


# ---- maths
_WORDS = ((r"\bdivided by\b|\bover\b|÷", "/"), (r"\bmultiplied by\b|\btimes\b|×", "*"), (r"\bplus\b", "+"), (r"\bminus\b|−", "-"), (r"\bpercent\b", "%"),
          (r"\bsquared\b", "**2"), (r"\bcubed\b", "**3"), (r"\bto the power of\b|\^", "**"), (r"(?<=[\d)])\s*x\s*(?=[\d(])", "*"),
          (r"(?:the\s+)?square root of\s+(\d+(?:\.\d+)?)", r"sqrt(\1)"), (r"(?<=\d),(?=\d{3}\b)", ""))
_ASKED = r"(?:what(?:'s| is)|how much is|calculate|compute|work out|solve)\s+"
# length, weight, volume, area, speed, time, data, pressure and energy in one basic unit each; temperatures need a sum.
# "name size other names", with _ for a blank
_SIZES, _NAMES = {}, {}
for _kind, _rows in {
        "length": "mm .001 millimeter millimetre; cm .01 centimeter centimetre; m 1 meter metre; km 1000 kilometer kilometre; in .0254 inch inches; ft .3048 foot feet; yd .9144 yard; mi 1609.344 mile",
        "weight": "mg .001 milligram; g 1 gram; kg 1000 kilogram kilo; t 1000000 tonne; oz 28.349523125 ounce; lb 453.59237 pound; st 6350.29318 stone",
        "volume": "ml 1 milliliter millilitre; l 1000 liter litre; gal 3785.411784 gallon; US_cups 236.5882365 cup; tbsp 14.78676478 tablespoon; tsp 4.92892159 teaspoon; fl_oz 29.5735296 fluid_ounce; pints 473.176473 pint",
        "area": "m² 1 square_meter square_metre sqm m2; km² 1000000 square_kilometer square_kilometre km2; ft² .09290304 square_foot square_feet sq_ft sqft; ha 10000 hectare; acres 4046.8564224 acre",
        "speed": "km/h 1 kph kmh kilometers_per_hour kilometres_per_hour; mph 1.609344 miles_per_hour; m/s 3.6 meters_per_second metres_per_second; knots 1.852 knot",
        "time": "seconds 1 second sec; min 60 minute; h 3600 hour hr; days 86400 day; weeks 604800 week; years 31536000 year",
        "data": "bytes .000001 byte; kb .001 kilobyte; mb 1 megabyte; gb 1000 gigabyte; tb 1000000 terabyte", "pressure": "kpa 1000 kilopascal; bar 100000; psi 6894.757293; atm 101325 atmosphere",
        "energy": "kj 1000 kilojoule; kcal 4184 kilocalorie; kwh 3600000 kilowatt_hour", "heat": "c 0 celsius °c degrees_celsius; f 0 fahrenheit °f degrees_fahrenheit"}.items():
    for _row in _rows.split(";"):
        _key, _size, *_also = (w.replace("_", " ") for w in _row.split())
        _SIZES[_key] = float(_size), _kind
        _NAMES.update({n: _key for n in (_key.lower(), *_also)})
_MONEY = {c: c for c in "aud brl cad chf cny czk dkk eur gbp hkd huf idr ils inr jpy krw mxn myr nok nzd php pln ron sek sgd thb try usd vnd zar".split()}
_MONEY |= {"dollar": "usd", "us dollar": "usd", "$": "usd", "euro": "eur", "€": "eur", "british pound": "gbp", "£": "gbp", "yen": "jpy", "dong": "vnd", "vietnamese dong": "vnd", "yuan": "cny",
           "won": "krw", "rupee": "inr", "baht": "thb", "swiss franc": "chf", "canadian dollar": "cad", "australian dollar": "aud", "singapore dollar": "sgd"}
_X, _P = r"(-?\d+(?:\.\d+)?)", r"(\d+(?:\.\d+)?)\s*%"
_SUMS = (  # what people say -> the sum, with the numbers in the order they are said
    (rf"(?:a\s+)?half\s+(?:of\s+)?{_X}", "{0} / 2"), (rf"(?:a\s+|one\s+)?third\s+of\s+{_X}", "{0} / 3"), (rf"(?:a\s+|one\s+)?quarter\s+of\s+{_X}", "{0} / 4"),
    (rf"(?:double|twice)\s+{_X}", "{0} * 2"), (rf"triple\s+{_X}", "{0} * 3"), (rf"(?:the\s+)?square\s+of\s+{_X}", "({0}) ** 2"),
    (rf"{_P}\s+off\s+(?:of\s+)?{_X}", "{1} * (1 - {0}%)"), (rf"{_X}\s+(?:with\s+|minus\s+)?{_P}\s+(?:off|discount)", "{0} * (1 - {1}%)"), (rf"add\s+{_P}\s+to\s+{_X}", "{1} * (1 + {0}%)"),
    (rf"(?:round\s+)?{_X}\s+(?:rounded\s+)?to\s+the\s+nearest\s+{_X}", "round({0} / {1}) * {1}"), (rf"round\s+{_X}", "round({0})"),
    (rf"(?:round\s+)?{_X}\s+(?:rounded\s+)?to\s+{_X}\s+(?:decimals?|decimal\s+places?)", "round({0}, {1})"),
    (rf"(?:what\s+)?(?:%|percentage)\s+(?:is\s+)?{_X}\s+of\s+{_X}|{_X}\s+is\s+what\s+(?:%|percentage)\s+of\s+{_X}|{_X}\s+out\s+of\s+{_X}\s+(?:in|as\s+a)\s+(?:%|percentage)", "round({0} * 100 / {1}, 2)"))


def _digits(text: str) -> str:
    """"twenty five plus 3 thousand" is "25 plus 3000"."""
    tens = "|".join(w for w, n in _NUMBERS.items() if n >= 20)
    text = re.sub(rf"\b({tens})[\s-]({'|'.join(_SMALL[1:10])})\b", lambda m: str(_NUMBERS[m[1]] + _NUMBERS[m[2]]), text)
    text = re.sub(rf"\b({'|'.join([*_SMALL, *tens.split('|')])})\b", lambda m: str(_NUMBERS[m[1]]), text)
    return re.sub(r"\b(\d+(?:\.\d+)?)\s+(hundred|thousand|million)\b", lambda m: f"{float(m[1]) * {'h': 100, 't': 1000, 'm': 10 ** 6}[m[2][0]]:.10g}", text)


def _unit(word: str, table: dict) -> str:
    return table.get(word) or table.get(word.removesuffix("s"), "")


def _converted(text: str) -> Now | None:
    n, u = r"(?P<n>-?\d[\d.,]*|half\s+an?|an?)", r"[$€£a-z°/²][a-z°/²2 ]*?"
    if m := re.fullmatch(r"(\d+)\s*(?:'|ft|foot|feet)\s*(\d+(?:\.\d+)?)\s*(?:\"|in|inches)?\s+(?:to|in)\s+(?:cm|centimet(?:er|re)s?)", text):
        return Now(say=f"{m[1]} ft {m[2]} in = {(int(m[1]) * 12 + float(m[2])) * 2.54:,.6g} cm")
    m = (re.fullmatch(rf"(?:convert\s+)?(?P<a>[$€£]){n}\s+(?:to|in|into)\s+(?P<b>{u})", text) or re.fullmatch(rf"(?:convert\s+)?{n}\s*(?P<a>{u})\s+(?:to|in|into)\s+(?P<b>{u})", text)
         or re.fullmatch(rf"how\s+many\s+(?P<b>{u})\s+(?:are\s+|is\s+)?(?:there\s+)?in\s+{n}\s*(?P<a>{u})", text))
    if not m:
        return None
    amount = m["n"].rstrip(".,").replace(",", "")
    a, b = _unit(m["a"], _MONEY) or "gbp" * (m["a"] == "pounds"), _unit(m["b"], _MONEY) or "gbp" * (m["b"] == "pounds")
    if a and b and (m["a"], m["b"]) != ("pounds", "pounds"):
        return Now([f"convert {amount} {a.upper()} {b.upper()}"]) if amount[0].isdigit() else None
    a, b = _unit(m["a"], _NAMES), _unit(m["b"], _NAMES)
    if not a or not b or _SIZES[a][1] != _SIZES[b][1]:
        return None
    x = _number(" ".join(amount.split()))
    if _SIZES[a][1] == "heat":
        y = x if a == b else x * 9 / 5 + 32 if b == "f" else (x - 32) * 5 / 9
    else:
        y = x * _SIZES[a][0] / _SIZES[b][0]
    show = lambda n, u: (f"{n:,.6g}" if abs(n) < 1e6 else f"{n:,.0f}") + (f" °{u.upper()}" if u in ("c", "f") else f" {u}")
    return Now(say=f"{show(x, a)} = {show(y, b)}")


def _bill(t: str) -> Now | None:
    """A tip, and a bill for several people."""
    money = lambda sum_: f"{float(do_facts.calculate(sum_).removeprefix('about ')):,.2f}".removesuffix(".00")
    if m := re.fullmatch(rf"(?:a\s+)?{_P}\s+tip\s+(?:on|for)\s+{_X}|tip\s+{_P}\s+(?:on|for)\s+{_X}", t):
        rate, bill = (g for g in m.groups() if g)
        return Now(say=f"The tip is {money(f'{bill} * {rate} / 100')}, together {money(f'{bill} * (1 + {rate} / 100)')}.")
    if m := re.fullmatch(rf"split\s+{_X}\s+(?:between|among|by)\s+([1-9]\d?)(?:\s+(?:people|persons|friends|ways|of\s+us))?(?:\s+(?:with|plus)\s+(?:a\s+)?{_P}\s+tip)?", t):
        return Now(say=f"Each pays {money(f'{m[1]} * (1 + {m[3] or 0} / 100) / {m[2]}')}.")
    return None


def _maths(t: str, **_) -> Now | None:
    asked = re.match(_ASKED, t)
    written = t[asked.end():] if asked else t.removesuffix("=").strip()
    if found := _converted(sum_ := _digits(written)):
        return found
    sum_ = re.sub(r"[$€£](?=\d)|(?<=\d),(?=\d{3}\b)", "", re.sub(r"\bper\s?cent\b", "%", sum_))
    if found := _bill(sum_):
        return found
    if m := re.fullmatch(r"(?:the\s+)?(average|sum)\s+of\s+(.+)", sum_):
        numbers = re.split(r"\s*,\s*(?:and\s+)?|\s+(?:and\s+)?", m[2])
        if len(numbers) < 2 or not all(re.fullmatch(_X, n) for n in numbers):
            return None
        sum_ = f"({' + '.join(numbers)}) / {len(numbers) if m[1] == 'average' else 1}"
    elif m := next((m for form, to in _SUMS if (m := re.fullmatch(form, sum_)) and (sum_ := to.format(*[g for g in m.groups() if g]))), None):
        with contextlib.suppress(ValueError):
            return Now(say=f"{written} = {_grouped(do_facts.calculate(sum_))}" + "%" * ("100 /" in sum_))
        return None
    for old, new in _WORDS:
        sum_ = re.sub(old, new, sum_)
    sum_ = re.sub(r"^(.+?)\s*([+-])\s*(\d+(?:\.\d+)?)\s*%$", r"(\1) * (1 \2 \3%)", sum_)  # 200 + 10% means a tenth more
    if not re.fullmatch(r"(?:[\d\s.+*/%()-]|sqrt|\bof\b)+", sum_) or not re.search(r"\d\s*%?\)*\s*(?:[+*/%-]|of)|sqrt", sum_):
        return None
    if not asked and re.fullmatch(r"[\d\s()+-]+|\d+/\d+(?:/\d+)?", sum_) and not re.search(r"\s[+-]\s|\d\+\d", sum_):
        return None  # a date or a telephone number
    try:
        result = do_facts.calculate(sum_)
    except ValueError:
        return None
    if len(result) > 60 or result == sum_.strip():
        return None
    return Now(say=f"{written} = {_grouped(result)}")


def _grouped(number: str) -> str:
    return re.sub(r"^((?:about )?-?)(\d{4,})(?=\.|$)", lambda m: m[1] + f"{int(m[2]):,}", number)


def _chance(t: str, **_) -> Now | None:
    if re.fullmatch(r"(?:flip|toss)\s+a\s+coin|heads\s+or\s+tails", t):
        return Now(['calc "coin"'])
    if m := re.fullmatch(r"(?:roll|throw)\s+(?:(a|the|\w+)\s+)?(?:dic?e|d(\d{1,4}))", t):
        n = {"the": 1, None: 1, **_NUMBERS}.get(m[1]) or (int(m[1]) if m[1].isdigit() else 0)
        return Now([f'calc "roll {n} {m[2] or 6}"']) if n in range(1, 21) else None
    if m := re.fullmatch(r"(?:(?:pick|choose|give\s+me|generate)\s+)?(?:a\s+)?(random\s+)?number(?:\s+(?:between|from)\s+(\d{1,9})\s+(?:and|to)\s+(\d{1,9}))?", t):
        return Now([f'calc "random {m[2] or 1} {m[3] or 100}"']) if m[1] or m[2] else None
    return None


# ---- dates
_MONTHS = "january february march april may june july august september october november december".split()
_HOLIDAYS = {"christmas eve": (24, 12), "christmas": (25, 12), "new year's eve": (31, 12), "new year": (1, 1), "new year's day": (1, 1), "valentine's day": (14, 2), "halloween": (31, 10)}


def _date(text: str, today: date, past: bool = False) -> date | None:
    """"25 december", "march 3rd, 1990", "friday", "christmas". Without a year the next one, or the last one with `past`."""
    text = re.sub(r"^(?:on\s+)?(?:the\s+)?", "", text)
    if text in ("today", "tomorrow", "yesterday"):
        return today + timedelta(days=("yesterday", "today", "tomorrow").index(text) - 1)
    if text in _DAYS:
        return today + (timedelta(days=-((today.weekday() - _DAYS.index(text)) % 7 or 7)) if past else timedelta(days=(_DAYS.index(text) - today.weekday()) % 7 or 7))
    names = "|".join(f"{n[:3]}(?:{n[3:]})?" for n in _MONTHS)
    m = (re.fullmatch(r"(?P<y>\d{4})-(?P<m>\d\d)-(?P<d>\d\d)", text) or re.fullmatch(rf"(?P<d>\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?(?P<m>{names})(?:,?\s+(?P<y>\d{{4}}))?", text)
         or re.fullmatch(rf"(?P<m>{names})\s+(?:the\s+)?(?P<d>\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(?P<y>\d{{4}}))?", text))
    if text not in _HOLIDAYS and not m:
        return None
    day, month = _HOLIDAYS[text] if text in _HOLIDAYS else (int(m["d"]), int(m["m"]) if m["m"].isdigit() else [n[:3] for n in _MONTHS].index(m["m"][:3]) + 1)
    year = int(m["y"]) if m and m["y"] else 0
    try:
        found = date(year or today.year, month, day)
        return found if year or not (found > today if past else found < today) else date(today.year + (-1 if past else 1), month, day)
    except ValueError:
        return None


def _dates(t: str, now: datetime, **_) -> Now | None:
    today, long, days = now.date(), lambda d: f"{d:%A}, {d.day} {d:%B %Y}", lambda n: f"{n:,} day{'s' * (n != 1)}"
    if m := re.fullmatch(r"(?:how\s+(?:many\s+days|long)(?:\s+is\s+it|\s+are\s+there|\s+left)?|days)\s+(until|till?|to|since)\s+(.+)", t):
        since = m[1] == "since"
        n = (((today - day) if since else (day - today)).days) if (day := _date(m[2], today, since)) else -1
        return None if n < 0 else Now(say=f"{days(n)} {'since' if since else 'until'} {long(day)}." if n else "That is today.")
    if m := re.fullmatch(r"(?:how\s+many\s+)?days\s+(?:are\s+there\s+)?(?:between|from)\s+(.+?)\s+(?:and|to)\s+(.+)", t):
        a = _date(m[1], today)
        b = _date(m[2], a) if a else None
        return Now(say=f"{days(abs((b - a).days))} between {long(a)} and {long(b)}.") if b else None
    if m := re.fullmatch(rf"(?:what|which)\s+(?:day|weekday)(?:\s+of\s+the\s+week)?\s+(?:is|was|will)\s+(?:it\s+on\s+)?(.+?)(?:\s+(?:be|on))?|when\s+is\s+({'|'.join(_HOLIDAYS)})", t):
        return Now(say=f"That {'was' if day < today else 'is'} {long(day)}.") if (day := _date(m[1] or m[2], today)) else None
    if m := re.fullmatch(r"(?:what(?:'s|\s+is)?\s+)?(?:the\s+)?(?:date|day)\s+(?:is\s+it\s+|will\s+it\s+be\s+)?in\s+(\d{1,4})\s+(day|week)s?|(?:what(?:'s|\s+(?:date|day)\s+(?:is|was))\s+)?(\d{1,4})\s+(day|week)s?\s+(ago|from\s+(?:now|today))", t):
        return Now(say=f"{long(today + timedelta(days=int(m[1] or m[3]) * (7 if 'week' in (m[2], m[4]) else 1) * (-1 if m[5] == 'ago' else 1)))}.")
    if m := re.fullmatch(r"how\s+old\s+(?:is|am|are)\s+(?:someone|i|you)(?:\s+if\s+(?:i|you)\s+(?:was|were))?\s+born\s+(?:on\s+)?(.+\d{4}|\d{4}-.+)", t):
        born = _date(m[1], today)
        return Now(say=f"{today.year - born.year - ((today.month, today.day) < (born.month, born.day))} years old.") if born and born <= today else None
    if re.fullmatch(r"(?:what|which)\s+week(?:\s+number)?\s+is\s+(?:it|this)|week\s+number", t):
        return Now(say=f"It's week {today.isocalendar().week}.")
    if (m := re.fullmatch(r"(?:what\s+time\s+is\s+it|(?:what(?:'s|\s+is)\s+)?(?:the\s+)?(?:current\s+)?time)(?:\s+(?:now|right\s+now))?\s+in\s+(.+)", t)) and (there := do_pc.time_in(m[1], now)):
        return Now(say=f"It's {there:%H:%M} in {m[1].title() if len(m[1]) > 3 else m[1].upper()}{'' if there.date() == today else f' ({there:%A})'}.")
    return None


# ---- the clock
def _clock(text: str, day: datetime, now: datetime) -> datetime | None:
    """The time on that day. A bare "6" today is the next six o'clock; on another day only the model may guess."""
    if text in ("noon", "midnight"):
        return day.replace(hour=12 if text == "noon" else 0, minute=0) + timedelta(days=text == "midnight")
    m = re.fullmatch(r"(\d{1,2})(?:[:.](\d\d))?\s*(a|p)?.*", text)
    hour, minute = int(m[1]), int(m[2] or 0)
    if minute > 59 or hour > 23 or m[3] and not 1 <= hour <= 12:
        return None
    if m[3]:
        return day.replace(hour=hour % 12 + 12 * (m[3] == "p"), minute=minute)
    at = day.replace(hour=hour, minute=minute)
    if hour > 12 or hour == 0 or re.match(r"0\d|\d\d:", text) and hour != 12 and text[0] == "0":
        return at
    if day.date() == now.date():
        return next((w for w in (at, at + timedelta(hours=12)) if w > now), None) if hour < 12 else at
    return at if hour >= 8 else None


def _reminders(t: str, now: datetime, original: str, **_) -> Now | None:
    when = (rf"(?:in\s+{_LONG}|(?:(?P<day>today|tonight|tomorrow|(?:on\s+|next\s+)?(?:{'|'.join(_DAYS)}))\s+)?(?:at\s+)?{_AT.format('at')}"
            rf"(?:\s+(?P<day2>today|tonight|tomorrow|(?:on\s+)?(?:{'|'.join(_DAYS)})))?)")
    every = r"(?P<every>every\s*day|daily|every\s+(?:week|work)day|weekdays|every\s+week)?"
    m = (re.fullmatch(rf"remind\s+me\s+{every}\s*{when}\s*(?:to|that|about)\s+(?P<what>.+)", t)
         or re.fullmatch(rf"remind\s+me\s+(?:to|that|about)\s+(?P<what>.+?)\s+{every}\s*{when}", t))
    if not m:
        return None
    if m["long"]:
        at = now + timedelta(seconds=_seconds(m["long"]))
        at += timedelta(minutes=bool(at.second))  # the list keeps minutes: rather a moment late than early
    else:
        named = (m["day"] or m["day2"] or "").split()
        day = named[-1] if named else ""
        if len(named) > 1 and named[0] == "next":
            return None  # "next Friday" means two different days
        add = 1 if day == "tomorrow" else (_DAYS.index(day) - now.weekday()) % 7 if day in _DAYS else 0
        at = _clock(m["at"], now + timedelta(days=add), now)
        if at and day == "tonight" and at.hour < 12:
            at += timedelta(hours=12) if at.hour > 4 else timedelta(0)
        if at and at <= now and day in _DAYS:
            at += timedelta(days=7)
        if not at or at <= now and not m["every"]:
            return None
    every = m["every"] or ""
    repeat = "" if not every else "weekly" if every.endswith("week") else "weekdays" if "week" in every or "work" in every else "daily"
    if repeat == "weekly" and not (m["day"] or m["day2"]) or re.search(r"\b(every|each)\b", m["what"]) or m["long"] and repeat:
        return None
    words = _as_said(m["what"], original)
    return Now([f"remind {at:%Y-%m-%d %H:%M}{' ' + repeat if repeat else ''} {_quoted(words)}"],
               f"I'll remind you: {words}. {in_words(at, now)}" + (f", then {'every week' if repeat == 'weekly' else 'every weekday' if repeat == 'weekdays' else 'every day'}" if repeat else "") + ".")


# ---- copied texts, files, layouts, focus time: see do_desk.py
def _clips(t: str, **_) -> Now | None:
    show = re.fullmatch(r"(?:show|list|open)(?:\s+me)?\s+(?:my\s+|the\s+)?(?:clipboard|copy)\s+history|what\s+(?:have\s+i|did\s+i)\s+cop(?:y|ied)(?:\s+(?:lately|recently|today))?", t)
    m = show or (re.fullmatch(r"paste\s+(?:the\s+|that\s+)?(?:(?P<nth>second|third|fourth|fifth|2nd|3rd|4th|5th)[\s-]+(?:to[\s-]+)?last|(?P<prev>previous))\s+(?:thing|text|one)(?:\s+i\s+copied)?", t)
                 or re.fullmatch(r"paste\s+(?:the|that)\s+(?P<what>[\w.@-]+)\s+(?:that\s+)?i\s+copied(?:\s+(?:earlier|before|a\s+while\s+ago))?", t))
    if not m:
        return None
    if not do_desk.CLIPS.on and show:
        return None  # then Windows shows its own history
    if not do_desk.CLIPS.on:
        return Now([], "Clipboard history is off. You can turn it on in the settings.")
    items = do_desk.CLIPS.entries()
    if show:  # answered here, so that no copied text reaches a model
        rows = [f"{n}. {' '.join(text.split())[:80]}" for n, text in enumerate(items, 1)]
        return Now([], "\n".join(rows) or "Nothing has been copied since I started.")
    if m.groupdict().get("what"):
        n = do_desk.CLIPS.find("" if m["what"] in ("thing", "text", "one") else "link" if m["what"] in ("url", "address") else m["what"])
    else:
        n = 2 if m["prev"] else {"second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4, "fifth": 5, "5th": 5}[m["nth"]]
    return Now([f"pasteclip {n}"], "Pasted.") if 0 < n <= len(items) else Now([], "I have no copied text like that.")


def copied(words: str) -> str:
    """The list of copied texts, when that is what the words ask for."""
    t = " ".join(words.casefold().split()).strip(" .!?")
    now = _clips(t) if re.match(r"(?:show|list|open|what)\b", t) else None
    return now.say if now else ""


_KIND = "|".join(sorted(do_desk.KINDS, key=len, reverse=True))
_NEW = r"(?P<new>newest|latest|last|most\s+recent)"
_WHEN = rf"(?P<when>today|yesterday|this\s+week|last\s+week|(?:on\s+)?(?:{'|'.join(_DAYS)}))"
_FILE = (rf"(?:find|open|show)(?:\s+me)?\s+(?:the|my|that)\s+(?:{_NEW}\s+)?(?P<kind>{_KIND})"
         rf"(?:\s+(?:that\s+)?i\s+(?:just\s+)?(?P<got>downloaded|saved|made|took))?(?:\s+(?:from\s+)?{_WHEN})?")
_NAMED = rf"(?:find\s+(?:the|my)\s+(?:file|document)(?:\s+(?:called|named))?|(?:find|open)\s+(?:the|my)\s+(?P<kind>{_KIND})\s+(?:called|named))\s+(?P<name>[^,;]{{1,60}})"


def _span(when: str, now: datetime) -> tuple[datetime, datetime]:
    day, one = now.replace(hour=0, minute=0, second=0, microsecond=0), timedelta(days=1)
    monday = day - one * day.weekday()
    if when.endswith("week"):
        return (monday, day + one) if when.startswith("this") else (monday - one * 7, monday)
    back = 0 if when == "today" else 1 if when == "yesterday" else (now.weekday() - _DAYS.index(when.split()[-1])) % 7 or 7
    return day - one * back, day - one * (back - 1)


def _files(t: str, now: datetime, **_) -> Now | None:
    kind, words, new, got, when = "file", "", "", "", ""
    if m := re.fullmatch(_FILE, t):
        kind, new, got, when = m["kind"], m["new"], m["got"], m["when"]
        if not (new or got or when):
            return None
    elif m := re.fullmatch(_NAMED, t):
        kind, words = m["kind"] or "file", m["name"]
        if _MORE.search(words) or re.search(rf"\b(?:on|in)\s+(?:my\s+|the\s+)?(?:{_ON}|downloads|documents|desktop|pictures)\b", words):
            return None
    else:
        return None
    since, until = _span(when, now) if when else (None, None)
    found = do_desk.find(kind, words, since, until, got == "downloaded")
    if not found:
        return Now([], "I found no file like that in Downloads, Desktop, Documents or Pictures.")
    if len(found) == 1 or new:
        return Now([f"openfile {_quoted(do_files.disp(found[0]))}"], f"Opened {os.path.basename(found[0])}.")
    return Now([], f"{len(found)} fit, the newest are:\n" + "\n".join(do_files.visible(do_files.disp(p)) for p in found[:5]))


def _layouts(t: str, **_) -> Now | None:
    name = r"(?P<name>[\w][\w -]{0,30}?)"
    for to, form, say in (("save", rf"(?:save|remember)\s+(?:this|the|my|the\s+current)\s+(?:window\s+)?layout\s+as\s+(?:my\s+)?{name}(?:\s+layout)?", "Saved"),
                          ("setup", rf"(?:set\s+up|restore|load|apply)\s+(?:my|the)\s+{name}\s+layout", "Done"),
                          ("forget", rf"(?:forget|delete|remove)\s+(?:my|the)\s+{name}\s+layout", "Forgot")):
        if m := re.fullmatch(form, t):
            if _MORE.search(m["name"]) or m["name"] in ("keyboard", "window", "screen", "page"):
                return None
            line = f"layout {to} {_quoted(m['name'])}"
            return Now([line], "" if to == "setup" else f"{say} the {m['name']} layout.")
    return None


def _focus(t: str, known: Callable[[str], str], **_) -> Now | None:
    if re.fullmatch(r"(?:stop|end|cancel|turn\s+off)\s+(?:the\s+|my\s+)?focus\s+(?:time|mode|session)", t):
        return Now(["focus off"], "Focus time is off.")
    start = r"(?:(?:help\s+me|let\s+me|i\s+want\s+to|i\s+need\s+to)\s+focus|(?:(?:start|begin|set)\s+)?(?:a\s+)?focus(?:\s+(?:time|mode|session))?)"
    m = re.fullmatch(rf"{start}\s+for\s+{_LONG}(?:\s*,?\s*(?:and\s+)?(?:then\s+)?close\s+(?P<apps>.+))?", t)
    if not m:
        return None
    minutes = round(_seconds(m["long"]) / 60)
    names = [n for n in re.split(r"\s*,\s*(?:and\s+)?|\s+and\s+(?:close\s+)?", m["apps"] or "") if n]
    if not 0 < minutes <= 600 or any(re.match(rf"(?:everything|all|it|this|that)\b|(?:{_DO})\b", n) for n in names):
        return None
    found = [(n, _which(n, lambda: "", known)) for n in names]
    closed = [f"window {_quoted(w)} close" for _, w in found if w]
    absent = [n for n, w in found if not w]
    say = f"Focus time for {_spoken(minutes * 60)}. I couldn't turn on Do Not Disturb: Windows lets no app do that."
    return Now([*closed, f"focus {minutes}"], say + (f" I see no open window of {' or '.join(absent)}." if absent else ""))


# ---- the web, and what the PC knows
_SITES = {  # what people call it: (its name, the address of a search)
    "google|the web|the internet|online": ("Google", "https://www.google.com/search?q="), "youtube": ("YouTube", "https://www.youtube.com/results?search_query="), "bing": ("Bing", "https://www.bing.com/search?q="),
    "duckduckgo": ("DuckDuckGo", "https://duckduckgo.com/?q="), "wikipedia": ("Wikipedia", "https://en.wikipedia.org/w/index.php?search="), "google maps|maps": ("Google Maps", "https://www.google.com/maps/search/?api=1&query="),
    "google images": ("Google Images", "https://www.google.com/search?udm=2&q="), "google news": ("Google News", "https://news.google.com/search?q="), "amazon": ("Amazon", "https://www.amazon.com/s?k="),
    "ebay": ("eBay", "https://www.ebay.com/sch/i.html?_nkw="), "reddit": ("Reddit", "https://www.reddit.com/search/?q="), "github": ("GitHub", "https://github.com/search?q="),
    "spotify": ("Spotify", "https://open.spotify.com/search/"), "netflix": ("Netflix", "https://www.netflix.com/search?q="), "tiktok": ("TikTok", "https://www.tiktok.com/search?q="), "twitter|x": ("X", "https://x.com/search?q="),
    "pinterest": ("Pinterest", "https://www.pinterest.com/search/pins/?q="), "steam": ("Steam", "https://store.steampowered.com/search/?term="), "play store|the play store": ("Google Play", "https://play.google.com/store/search?c=apps&q=")}
_SEARCH = {name: site for names, site in _SITES.items() for name in names.split("|")}
_ON = "|".join(sorted(_SEARCH, key=len, reverse=True))
_HOMES = {"youtube": "https://www.youtube.com/", "google": "https://www.google.com/", "gmail": "https://mail.google.com/", "google maps": "https://www.google.com/maps", "google drive": "https://drive.google.com/",
          "google docs": "https://docs.google.com/", "google calendar": "https://calendar.google.com/", "wikipedia": "https://www.wikipedia.org/", "facebook": "https://www.facebook.com/", "instagram": "https://www.instagram.com/",
          "reddit": "https://www.reddit.com/", "github": "https://github.com/", "amazon": "https://www.amazon.com/", "netflix": "https://www.netflix.com/", "tiktok": "https://www.tiktok.com/", "chatgpt": "https://chatgpt.com/"}
_POINTED = re.compile(r"\b(this|it|that|these|those|selected|here|my)\b", re.I)  # on the screen, or the user's own
# After a bare "search for": something on the PC or in the app in front, not on the web.
_IN_BROWSER = re.compile(r"\s+(?:in|on|with|using)\s+(?:my\s+|the\s+)?(" + "|".join(sorted(winio._BROWSERS, key=len, reverse=True)) + r")(?:\s+browser)?$")
_AT_HOME = {re.sub(r"^https?://(?:www\.)?|/$", "", address): name for name, address in _HOMES.items() if name in _SEARCH}  # "youtube.com" is a place to search
_OWN = re.compile(r"\b(files?|folders?|documents?|e?-?mails?|messages?|inbox|chats?|tabs?|page|window|apps?|clipboard|settings|photos|notes|text|word|sentence)\b|\.\w{2,4}$|\bon\s+\w+$", re.I)
_TONGUES = dict(p.split(":") for p in ("english:en french:fr spanish:es german:de italian:it portuguese:pt dutch:nl polish:pl russian:ru ukrainian:uk turkish:tr arabic:ar hindi:hi vietnamese:vi thai:th indonesian:id japanese:ja "
                                       "korean:ko chinese:zh-CN swedish:sv danish:da norwegian:no finnish:fi greek:el czech:cs hungarian:hu romanian:ro tagalog:tl latin:la").split())


def _web(t: str, original: str, **_) -> Now | None:
    def page(address: str, part: str, say: str) -> Now | None:
        words = _as_said(part, original)
        if _MORE.search(words) or len(words) > 200 or _POINTED.search(words):
            return None
        return Now([f"open {_quoted(address + quote_plus(words).replace('+', '%20'))}"], say.format(words))

    if m := re.fullmatch(r"(?:open|go\s+to|visit)\s+((?:https?://)?(?:[a-z0-9-]+\.)+(?:com|org|net|io|dev|app|edu|gov|vn|uk|ai|co|me|tv)(?:/\S*)?)", t):
        address = _as_said(m[1], original)
        return Now([f"open {_quoted(address if '://' in address else 'https://' + address)}"], f"{address.split('://')[-1]} is open.")
    if m := re.fullmatch(r"(?:(?:what|how)(?:'s|\s+is)\s+the\s+)?weather(?:\s+(?:like|forecast))?\s+(?:in|for)\s+([^\W\d_][^\d;]{1,60}?)(?:\s+(?:today|tomorrow|now|this\s+week))?", t):
        return None if re.search(r"\band\b|^(?:today|tomorrow|the|next)\b", m[1]) or _POINTED.search(m[1]) else Now([f"weather {_quoted(_as_said(m[1], original))}"])
    if re.fullmatch(r"(?:(?:show|open)\s+(?:me\s+)?)?(?:the\s+)?(?:latest\s+|today's\s+)?news(?:\s+today)?", t):
        return Now(['open "https://news.google.com/"'], "Here are the news.")
    if m := re.fullmatch(r"(?:show\s+me\s+)?(?:the\s+)?(?:latest\s+)?news\s+about\s+(.+)", t):
        return page(_SEARCH["google news"][1], m[1], "Here are the news.")
    if m := re.fullmatch(r"(?:(?:show|get|give)\s+(?:me\s+)?)?(?:the\s+)?(?:directions|route)(?:\s+from\s+(.+?))?\s+to\s+(.+)|navigate\s+to\s+(.+)", t):
        start = _as_said(m[1], original)
        return None if _MORE.search(start) else page("https://www.google.com/maps/dir/?api=1&" + f"origin={quote_plus(start)}&" * bool(start) + "destination=", m[2] or m[3], "Here is the way to {}.")
    if m := re.fullmatch(r"(?:show\s+(?:me\s+)?)?(?:a\s+|the\s+)?map\s+of\s+(.+)", t):
        return page(_SEARCH["maps"][1], m[1], "Here is the map.")
    if m := re.fullmatch(rf"(?:translate\s+(.+?)\s+(?:in)?to|how\s+do\s+(?:you|i)\s+say\s+(.+?)\s+in)\s+({'|'.join(_TONGUES)})", t):
        return None if _OWN.search(m[1] or m[2]) else page(f"https://translate.google.com/?sl=auto&tl={_TONGUES[m[3]]}&op=translate&text=", m[1] or m[2], "Here is the translation.")
    if m := re.fullmatch(r"(?:define|(?:what(?:'s|\s+is)\s+)?the\s+(?:meaning|definition)\s+of|what\s+does)\s+(?:the\s+word\s+)?([^\W\d_][\w'-]*)(\s+mean)?", t):
        return page(_SEARCH["google"][1] + "define%20", m[1], "Here is what “{}” means.") if t.startswith("what does") == bool(m[2]) and m[1] not in ("he", "she", "they", "life") else None
    if m := re.fullmatch(r"(?:show\s+(?:me\s+)?)?(?:images|pictures)\s+of\s+(.+)", t):
        return page(_SEARCH["google images"][1], m[1], "Here are pictures of “{}”.")
    m = (re.fullmatch(rf"(?:search|look)\s+(?:(?:on|in)\s+)?(?P<on>{_ON})\s+for\s+(?P<what>.+)|search\s+(?:on|in)\s+(?P<on2>{_ON})\s+(?P<what2>.+)", t) or re.fullmatch(rf"(?:search\s+(?:for\s+)?|look\s+up\s+|find\s+)(?P<what>.+?)\s+on\s+(?P<on>{_ON})", t)
         or re.fullmatch(r"(?P<on>google|bing)\s+(?P<what>.+)", t) or re.fullmatch(r"(?:search\s+for|look\s+up)\s+(?P<what>.+?)(?P<on>\0)?", t)
         or re.fullmatch(r"search\s+(?!.*\sfor\s)(?P<what>\S+\s.+?)(?P<on>\0)?", t))
    said = m.groupdict() if m else {}
    on, what = said.get("on") or said.get("on2"), said.get("what") or said.get("what2") or ""
    if not what or _MORE.search(what) or len(what) > 200 or re.search(r"\b(this|it|that|these|selected)\b", what) or not on and (_OWN.search(what) or _POINTED.search(what)):
        return None
    words, (name, address) = _as_said(what, original), _SEARCH[on or "google"]
    return Now([f"open {_quoted(address + (quote_plus(words) if '?' in address else quote_plus(words).replace('+', '%20')))}"], f"Here is what {name} has for “{words}”.")


_STATE = (
    (r"(?:how\s+much\s+)?(?:free\s+)?(?:disk\s+|storage\s+)?space(?:\s+(?:do\s+i\s+have|is)?\s*(?:left|free)?)?|how\s+full\s+is\s+my\s+(?:disk|drive)|how\s+much\s+storage\s+(?:do\s+i\s+have|is\s+left)(?:\s+left)?", "_drives"),
    (r"how\s+much\s+(?:memory|ram)\s+(?:do\s+i\s+have|is\s+(?:used|free)|am\s+i\s+using)|(?:memory|ram)\s+usage", "_memory"), (rf"how\s+long\s+has\s+{_PC}\s+been\s+(?:on|up|running)|uptime", "_uptime"),
    (rf"(?:am\s+i|is\s+{_PC}|is\s+(?:the|my)\s+(?:internet|wifi))\s+(?:online|on|working|connected|down|offline)", "_online"))


def _tells(t: str, original: str, **_) -> Now | None:
    if re.fullmatch(r"read\s+(?:(?:this|it|that|the\s+(?:page|article|text|selected\s+text|selection))(?:\s+(?:page|article|text|message|email))?\s+)?(?:aloud|out\s+loud|to\s+me|out)|read\s+(?:this|it)\s+(?:aloud|out\s+loud)\s+to\s+me", t):
        return Now(["readaloud"])
    if re.fullmatch(r"(?:stop|quit)\s+(?:reading|talking|speaking)(?:\s+(?:aloud|out\s+loud))?|be\s+quiet|shut\s+up|shush", t):
        return Now(say="OK.")
    if m := re.fullmatch(r"(?:look\s+up|search|find)\s+(.{2,80}?)\s+(?:on|in)\s+wikipedia|(?:what\s+does\s+)?wikipedia\s+(?:says?\s+about\s+|on\s+)?(.{2,80})|who\s+(?:is|was)\s+(\w[\w.'-]*(?:\s+\w[\w.'-]*){1,3})", t):
        who = next(g for g in m.groups() if g)
        if not re.search(r"\b(?:this|that|he|she|the|my|your|in|on|at|calling|here|there|online|it|and|open|say)\b", who) or not m[3]:
            return Now([f"lookup {_quoted(_as_said(who, original))}"])
    return None


def _doctor(t: str, **_) -> Now | None:
    if re.fullmatch(rf"why\s+is\s+(?:{_PC}|everything)\s+(?:so\s+|this\s+)?(?:slow|lagg?(?:ing|y)|hot|loud)|{_PC}\s+is\s+(?:so\s+)?(?:slow|lagg?(?:ing|y))|what(?:'s|\s+is)\s+(?:slowing\s+(?:down\s+)?{_PC}(?:\s+down)?|(?:using|eating|taking)\s+(?:up\s+)?"
                    r"(?:all\s+)?(?:my|the|so\s+much)\s+(?:cpu|processor))", t):
        return Now(["slow"])
    if (m := re.fullmatch(r"(?:force[\s-]+(?:close|quit|stop)|kill)\s+(.+)|(?:close|quit|end|shut\s+down)\s+(.+?)\s+(?:completely|entirely|for\s+good)", t)) and do_apps.matching(m[1] or m[2])[1]:
        return Now([f"endapp {_quoted(m[1] or m[2])}"])
    return None


def _facts(t: str, now: datetime, **_) -> Now | None:
    if re.fullmatch(r"(?:what(?:'s| is)\s+the\s+time|what\s+time\s+is\s+it)(?:\s+now)?", t):
        return Now(say=f"It's {now:%H:%M}.")
    if re.fullmatch(r"what(?:'s|\s+is)\s+(?:the\s+date|today'?s\s+date)(?:\s+today)?|what\s+(?:day|date)\s+is\s+(?:it|today)(?:\s+today)?", t):
        return Now(say=f"It's {now:%A}, {now.day} {now:%B %Y}.")
    if re.fullmatch(r"(?:how\s+much\s+battery(?:\s+(?:is\s+left|do\s+i\s+have(?:\s+left)?))?|(?:what(?:'s|\s+is)\s+)?(?:my|the)?\s*battery(?:\s+(?:level|status))?)", t):
        return Now(say=do_facts._battery() + ".")
    tell = next((name for form, name in _STATE if re.fullmatch(form, t)), "")
    return Now(say=getattr(do_facts, tell)() + ".") if tell else None


# ---- several at once
_JOIN = re.compile(r"(\s*,?\s*\b(?:and\s+then|and\s+after\s+that|after\s+that|then|and)\b\s*,?\s*|\s*[,;]\s*)", re.I)
_VERB = re.compile(r"(?:please\s+)?(open|launch|start|close|quit|exit|kill|end|minimi[sz]e|maximi[sz]e|restore|hide|put|move|snap|(?:turn|switch)\s+(?:on|off))\b", re.I)
_REPORT = re.compile(r"(?:open|openfile|draw|erase|press|scroll|media)\b")  # these say nothing worth reading


def _app(name: str, apps: list) -> str:
    """The exact name in the Start menu. "chrome" is Google Chrome, when no other app ends like that."""
    name = re.sub(r"^(?:the|my)\s+|\s+app$", "", name.casefold())
    hits = [a[0] for a in apps if a[0].casefold() == name] or [a[0] for a in apps if a[0].casefold().endswith(" " + name)]
    return hits[0] if hits and len(set(hits)) == 1 else ""


def _chain(original: str, now: datetime, front: Callable[[], str], taken: set[str], apps: list) -> Now | None:
    """ "open Claude, Brave and Word, then close Notepad": every part has to be clear, or nothing is done."""
    bits = _JOIN.split(original)
    parts, joins = [re.sub(r"^also\s+", "", b, flags=re.I) for b in bits[::2]], bits[1::2]
    lines, says, opened, it, verb, count, i = [], [], {}, "", "", 0, 0
    missing: list[str] = []

    def known(name: str) -> str:
        return it if name == "it" else opened.get(name) or opened.get(_app(name, apps)) or _open_now(name)

    def one(words: str) -> Now | None:
        if m := re.fullmatch(r"(?:please\s+)?(?:open|launch|start)\s+(?:up\s+)?(.+?)[ .!?]*", words, re.I):
            both = re.fullmatch(r"(.+?)\s+and\s+(.+?)\s+side\s+by\s+side", m[1], re.I)
            names = [_app(n, apps) for n in (both.groups() if both else (m[1],))]
            if all(names):
                opened.update({k: n for n in names for k in (n, n.casefold())})
                return Now([f"open {_quoted(n)}" for n in names] + [f"window {_quoted(n)} {to}" for n, to in zip(names, ("left", "right"))] * bool(both))
        search = re.fullmatch(r"(?:search|look)(?:\s+(?:for|up))?\s+(.+?)[ .!?]*", words, re.I)
        if search and lines and (place := re.fullmatch(r'open "([^"]+)"', lines[-1])):
            if site := _AT_HOME.get(re.sub(r"^https?://(?:www\.)?|/$", "", place[1])):  # "open YouTube and search for lofi" searches there
                if found := _one(f"search on {site} for {search[1]}", now, front, taken, known, apps):
                    lines.pop()
                    return found
            if "://" not in place[1] and place[1].casefold() not in winio._BROWSERS and not re.search(rf"\bon\s+(?:{_ON})$|\bgoogle\b", search[1], re.I):
                return None  # in that app, not on the web
        return _one(words, now, front, taken | {n.split()[1] for n in lines if n.startswith("draw")}, known, apps)

    while i < len(parts):
        if not parts[i]:  # it ends in "and"
            return None
        for j in range(min(i + 3, len(parts)), i, -1):  # "search for salt and pepper" is one
            words = parts[i] + "".join(joins[k] + parts[k + 1] for k in range(i, j - 1))
            said = f"{verb} {words}"
            if found := one(words) or (one(said) if verb and not re.match(rf"(?:{_DO})\b", words, re.I) else None):
                break
        else:
            absent = _absent(parts[i], apps, known) or _absent(f"{verb} {parts[i]}", apps, known)
            if not absent:
                return None
            missing.append(absent)
            verb, count, i = (m[1] if (m := _VERB.match(parts[i])) else verb), count + 1, i + 1
            continue
        if count and lines and lines[-1].startswith("power"):
            return None  # nothing comes after a shutdown
        lines += found.lines
        says += [found.say] * (not found.lines)
        named = re.findall(r'^(?:open|window) "([^"\\]+)"', "\n".join(found.lines), re.M)
        it = named[-1].removeprefix("new ") if named and "://" not in named[-1] and not named[-1].startswith("ms-") else it
        verb, count, i = (m[1] if (m := _VERB.match(words)) else verb), count + 1, j
    if not 1 <= count <= 6:
        return None
    if missing:
        says += [f"{'The rest is done. ' * bool(lines)}I see no open window of {' or '.join(missing)}."]
    return Now(lines, "\n".join(says) or ("Done." if all(map(_REPORT.match, lines)) else ""))


def _absent(words: str, apps: list, known: Callable[[str], str]) -> str:
    """The installed app these words want closed or moved while it has no window: no reason to ask a model."""
    m = re.fullmatch(r"(?:please\s+)?(?:close|quit|exit|kill|end|terminate|minimi[sz]e|maximi[sz]e|hide|restore)\s+(?:task\s+)?(?:the\s+)?(.+?)(?:\s+(?:app|task))?[ .!?]*", words, re.I)
    name = _app(m[1], apps) if m else ""
    return name if name and not known(name) else ""


def _page(t: str, original: str) -> Now | None:
    """A web page or a search in the web, and nothing else."""
    m = re.fullmatch(r"(?:open|go to|visit)\s+(.+)", t)
    found = Now([f'open "{_HOMES[m[1]]}"'], f"{_as_said(m[1], original)} is open.") if m and m[1] in _HOMES else _web(t, original)
    return found if found and all(line.startswith('open "http') for line in found.lines) else None


def _one(original: str, now: datetime, front: Callable[[], str], taken: set[str], known: Callable[[str], str], apps: list) -> Now | None:
    said = re.sub(rf"^{early._POLITE}", lambda m: "" if re.search(r"\w", m[0]) else m[0], original, flags=re.I)  # "$20" and "(2 + 3)" keep their sign
    t = re.sub(r"(?:\s+(?:please|for me|now|right now|thanks|thank you))+$", "", said.casefold().replace("’", "'").rstrip(" .!?…"))
    t = re.sub(r"\bblue tooth\b", "bluetooth", re.sub(r"\bwi[\s-]fi\b", "wifi", t))
    if apps and (m := _IN_BROWSER.search(t)) and (browser := _app(m[1], apps)):  # "search for shoes in Brave"
        if found := _page(t[:m.start()], original):
            return Now([f"open {_quoted(browser)}", *found.lines], found.say)
    if apps and (m := re.fullmatch(r"open\s+(.+?)\s+in\s+(?:an?\s+)?(?:private|incognito|inprivate)(?:\s+(?:mode|window|tab))?", t)) and m[1] in winio._BROWSERS and (browser := _app(m[1], apps)):
        return Now([f"open {_quoted(browser)}", f"press ctrl+shift+{'p' if 'firefox' in m[1] else 'n'}"], f"A private window of {browser} is open.")
    for kind in (_clips, _facts, _doctor, _tells, _dates, _maths, _chance, _levels, _switches, _power, _settings, _places, _timers, _reminders, _files, _layouts, _focus, _web, _windows, _keys):
        if found := kind(t, now=now, front=front, taken=taken, original=original, known=known):
            return found
    if apps and (m := re.fullmatch(r"open\s+(?:up\s+)?(?:(?:a|one)\s+)?(?:new|another|second|one\s+more)\s+(.+?)(?:\s+window)?", t)) and (name := _app(m[1], apps)):
        return Now([f"open {_quoted('new ' + name)}"], f"A new {name} window is open.")
    if apps and (m := re.fullmatch(r"(?:open|go to|visit)\s+(.+)", t)) and m[1] in _HOMES and not _app(m[1], apps):
        return Now([f'open "{_HOMES[m[1]]}"'], f"{_as_said(m[1], original)} is open.")
    return None


_HELLO = {r"(?:hey|hi|hello|yo|hiya|good (?:morning|afternoon|evening))(?: (?:sayso|bro|dude|man|there|buddy))*": "Hi. What should I do?",
          r"(?:(?:hey|hi|yo)[, ]+(?:bro |man )?)?(?:what'?s up|wassup|sup|how are you(?: doing)?|how's it going)(?: (?:sayso|bro|dude|man))*": "All good here. What should I do?",
          r"(?:thanks|thank you|thx|ty)(?: (?:so much|a lot|sayso|bro|man))*|(?:good|nice|great) job(?: (?:sayso|bro))?": "Any time.",
          r"(?:who|what) are you|what(?:'s| is) your name": "I'm Sayso. Tell me what to do on this PC, and I do it. Say “what can you do” for examples.",
          r"(?:good ?night|bye|goodbye|see you)(?: (?:sayso|bro))?": "See you."}


def _hello(task: str) -> Now | None:
    t = re.sub(r"\s+", " ", re.sub(r"[.!?,]+", " ", task.casefold().replace("’", "'"))).strip()
    return next((Now(say=say) for form, say in _HELLO.items() if re.fullmatch(form, t)), None)


_HANGS = re.compile(r"\b(?:if|unless|until|when|whenever|while|instead|without|except|every|each|before|after)\b", re.I)  # then the parts belong together
_QUICK = re.compile(r"(?:open|window|volume|brightness|media|darkmode)\b")


def lead(task: str, now: datetime, front: Callable[[], str] = lambda: "", taken: set[str] = frozenset(), apps: Callable[[], list] = lambda: []) -> tuple[Now, str] | None:
    """The first parts of a long request that need no model, and what is left for it: "open Brave" and "find a good recipe"."""
    said = re.sub(rf"^{early._POLITE}", "", " ".join(task.split()), flags=re.I)
    bits = _JOIN.split(said)
    if len(bits) < 3 or _HANGS.search(said):
        return None
    for k in range(min(len(bits) - 2, 9), 0, -2):
        first, rest = "".join(bits[:k]), "".join(bits[k + 1:])
        if re.match(rf"(?:search|look)\b(?!.*\bgoogle\b)", first, re.I):  # "search for Vogue and play it": perhaps in the app in front
            found = read(first, now, front, taken, apps)
            if found and any("google.com/search" in line for line in found.lines):
                return None
        if re.match(rf"(?:also\s+)?(?:{_DO})\b", rest, re.I) and (found := read(first, now, front, taken, apps) or _chain(first, now, front, set(taken), apps())):
            return (found, rest) if found.lines and all(map(_QUICK.match, found.lines)) and "no open window" not in found.say else None
    return None


def read(task: str, now: datetime, front: Callable[[], str] = lambda: "", taken: set[str] = frozenset(), apps: Callable[[], list] = lambda: []) -> Now | None:
    """What to do for these words, or None when a model has to read them. `apps` gives the names in the Start menu."""
    original = " ".join(task.split())
    if not original or len(original) > 300:
        return None
    if found := _hello(original):
        return found
    if found := _one(original, now, front, set(taken), _open_now, apps() if re.match(rf"{early._POLITE}(?:open|go to|visit)\s", original, re.I) or _IN_BROWSER.search(original.casefold().rstrip(" .!?")) else []):
        return found
    if line := do_bulk.plain(original):
        return Now([line])
    said = re.sub(rf"^{early._POLITE}", "", original, flags=re.I)
    if _JOIN.search(said):
        return _chain(said, now, front, set(taken), apps())
    absent = _absent(said, apps(), _open_now)
    return Now([], f"I see no open window of {absent}.") if absent else None
