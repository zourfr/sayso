"""What was heard, read as an order to the PC: a first word that lost its beginning, an app or a person that was taken for something else,
and "no, I meant ..." after it went wrong."""
from __future__ import annotations

import re

from . import do_windows, names

# The start of a sentence is lost when somebody speaks before the microphone is on. Only what can hardly mean anything else is completed.
_STARTS = [(re.compile(rf"(?:{a})\b(?=\s+\w)", re.I), b) for a, b in (
    (r"(?:re)?(?:mind|ind|nd)?\s*me\s+to", "remind me to"), (r"(?:i?ni|mi|i)?mi[sz]e", "minimize"), (r"(?:a?xi|a)mi[sz]e", "maximize"), (r"e?ssage", "message"),
    (r"(?:ear|ar)ch", "search"), (r"aunch", "launch"), (r"(?:a\s+)?timer\s+for", "set a timer for"), (r"(?:n|an)\s+you", "can you"),
    (r"you(?=\s+(?:please\s+)?(?:open|close|launch|minimi[sz]e|maximi[sz]e|search|remind|message|write|set|play|check)\b)", "can you"))]
_BEFORE_APP = [(re.compile(rf"(?:{a})\s+(?:the\s+)?(?=\w)", re.I), b) for a, b in ((r"p?en|ope", "open "), (r"lose|los|ose|oze", "close "))]
_END = r"(?=\s*(?:$|[.,!?;]|and\b|then\b|now\b|please\b|for me\b))"
_OPEN = r"open|launch|start|run|ask"
_ORDER = re.compile(rf"\b({_OPEN}|close|quit|exit|kill|minimi[sz]e|maximi[sz]e|restore|hide|focus|switch to)\s+(?:up\s+)?(?:the\s+)?([^\W\d_]{{3,}}){_END}", re.I)
# These are things on a PC themselves, so they are never a badly heard app.
_THINGS = set("""note notes tab tabs window windows mail mails email emails file files folder folders timer timers reminder reminders alarm music camera door
    settings everything all this that these those them it one browser app apps page site link chat door light lights drive screen screenshot calendar map maps
    news video videos photo photos picture pictures game games store menu list plan plans recording download downloads document documents sheet desktop
    computer laptop task tasks process program first last next me him her""".split())


_NOBODY = set("""me him her them it this that everyone everybody someone somebody nobody back all us you a an the my your group new last first next other same
    chat dm people guys""".split())
_WHO = r"([^\W\d_][\w.'’-]*(?:\s+[\w.'’-]+){0,2}?)"
_APPS = r"(?:discord|telegram|slack|whatsapp|messenger|zalo|signal|teams)"
_PEOPLE = [re.compile(p, re.I) for p in (
    rf"((?:^|[.,!?;]\s*|\b(?:and|then|please|you|also|bro|yo|hey)\s+)(?:message|text|dm|msg|write to)\s+){_WHO}(?=\s*(?:$|[.,:;!?\"“]|(?:on|in|via|through|saying|and|then|now|please|that)\b))",
    rf"(\b(?:open|go to|click(?:\s+on)?)\s+(?:the\s+)?){_WHO}(?=(?:['’]s)?\s+(?:dms?|chat)\b)",
    rf"(\bto\s+){_WHO}(?=\s+(?:on|in|via|through)\s+{_APPS}\b)")]


def begun(text: str, apps: list[str]) -> str:
    """The sentence with its first word whole again: "me to call mom" was "remind me to call mom"."""
    for cut, whole in _STARTS:
        if m := cut.match(text):
            return text if m[0].casefold() == whole else whole.capitalize() + text[m.end():]
    for cut, whole in _BEFORE_APP:
        if m := cut.match(text):
            rest = names.key(text[m.end():])
            if any(len(k) >= 4 and rest.startswith(k) for k in map(names.key, apps)):
                return whole.capitalize() + text[m.end():]
    return text


def _bones(word: str) -> str:
    """The consonants, with the ones that are easily mixed up as one: "glow" and "claw" both begin as "Claude" does."""
    return re.sub("[aeiou]", "", names.sound(re.sub("w$", "", names.key(word)).replace("th", "t")).translate(str.maketrans("gdbvz", "ktpfs")))


def _like(word: str, app: str) -> tuple[float, bool]:
    """How much a word sounds like an app, and whether it is certainly meant."""
    a, b = _bones(word), _bones(app)
    if a[:2] != b[:2] or len(a) < 2 or abs(len(a) - len(b)) > 1:
        return 0, False
    here, there = names.sound(word), names.sound(app)
    r = names._alike(here, there)
    return r, here[0] == there[0] and (r >= 0.7 or a == b and r >= 0.55)


def open_names(apps: list[str]) -> list[str]:
    """What the open windows are called, as the Start menu writes it where it can."""
    found = {}
    for w in do_windows._windows():
        called = max(((do_windows._called(w, a), -len(a), a) for a in apps), default=(0, 0, ""))
        stem = w.exe.removesuffix(".exe")
        found.setdefault(called[2] if called[0] else stem[:1].upper() + stem[1:], None)
    return [n for n in found if n]


def apps_meant(text: str, apps: list[str], running: list[str], taught: dict[str, str] = {}) -> tuple[str, tuple[str, str] | None]:
    """The text with misheard apps put right, and (what was heard, the app) when that one is only a guess to ask about."""
    k, doubt = names.known(), None
    installed, open_ = {names.key(a) for a in (*apps, *running)}, {names.key(a) for a in running}

    def right(m: re.Match) -> str:
        nonlocal doubt
        verb, word = m[1], m[2]
        here, brand = names.key(word), names.known().brands.get(names.key(word), ("", 0))
        starts = re.fullmatch(_OPEN, verb, re.I)
        have = installed if starts else open_  # what is not open cannot be closed, so there "Clock" may still be Claude
        if word.casefold() in _THINGS or any(h.startswith(here) or h.endswith(here) for h in have):
            return m[0]
        if here in taught:
            return m[0] if names.key(taught[here]) == here else m[0][:m.start(2) - m.start()] + taught[here]
        if brand[1] >= 25 and not k.plain(word):
            return m[0]
        choice = sorted(((*_like(word, a), a in running, a) for a in dict.fromkeys([*running, *(apps if starts else ())]) if " " not in a), key=lambda c: (-c[0], not c[2]))
        choice = [c for c in choice if c[0] >= (0.4 if c[2] else 0.7)]
        if not choice:
            return m[0]
        r, sure, _, name = choice[0]
        if not sure or here in installed or len(choice) > 1 and r - choice[1][0] < 0.08:
            if doubt:
                return m[0]  # one question at a time
            doubt = word, name
        return verb + " " + name

    return _ORDER.sub(right, text), doubt


def people_meant(text: str, people: list[str], taught: dict[str, str] = {}, ask: bool = True) -> tuple[str, tuple[str, str] | None]:
    """The same for whoever a message is for, among the people the user has written to or named in My words."""
    exact, doubt = {names.key(p) for p in people} | {names.key(p.split()[0]) for p in people}, None

    def right(m: re.Match) -> str:
        nonlocal doubt
        who = re.sub(r"['’]s$", "", m[2])
        here = names.key(who)
        if who.casefold().split()[0] in _NOBODY or here in exact:
            return m[0]
        r, name = (1.0, taught[here]) if here in taught else names.nearest(who, people)
        if r >= 0.8:
            return m[1] + name + m[2][len(who):]
        if r < 0.5 or doubt or not ask:
            return m[0]
        doubt = who, name
        return m[1] + name + m[2][len(who):]

    for form in _PEOPLE:
        text = form.sub(right, text)
    return text, doubt


def teachable(heard: str, name: str, known: list[str]) -> bool:
    """Whether "glow = Claude" can be kept without spoiling other sentences. `known`: apps and the user's own names."""
    here, words = names.key(heard), heard.casefold().split()
    if len(here) < 3 or here == names.key(name) or not 0 < len(words) <= 3 or re.search(r"[=,;\n]", heard + name):
        return False
    ordinary = all(map(names.known().plain, words))  # then it only counts where a name must follow
    return not (set(words) & (_THINGS | _NOBODY) and len(words) == 1) and (ordinary or here not in {names.key(n) for n in known})


_NO = r"(?:(?:no+|nope|nah|wait|sorry|oops|actually|hey|bro|please)[\s,.!]+)*"
_MEANT = [re.compile(_NO + form + r"[\s.!]*", re.I) for form in (
    r"i\s+(?:meant|mean|said|was saying)(?:\s+to\s+say)?\s+(?P<new>.+?)(?:\s*,?\s+(?:and\s+)?not\s+(?P<old>.+?))?",
    r"not\s+(?P<old>[^,]+?)\s*,\s*(?:but\s+)?(?:i\s+(?:meant|said)\s+)?(?P<new>.+?)")]
_NAMED = re.compile(r"(?:no+|nope|nah)[\s,.!]+(?P<new>\w[\w .'’-]{1,40}?)[\s.!]*", re.I)
_VERBS = re.compile(rf"(?:please\s+)?(?:{_OPEN}|close|quit|minimi[sz]e|maximi[sz]e|restore|hide|switch to|go to|message|text|dm|tell|send|write|type|search|look up|google|play|pause|set|turn|remind|"
                    r"make|create|show|find|delete|move|copy|click|press|scroll|mute|unmute|call|add|read|translate|draw|take|put)\s+\S", re.I)
_OBJECT = re.compile(rf"\b(?:{_OPEN}|close|quit|exit|kill|minimi[sz]e|maximi[sz]e|restore|hide|focus|switch to|play)\s+(?:up\s+)?(?:the\s+)?([\w+.'’-]+(?:\s+[\w+.'’-]+){{0,3}}?){_END}", re.I)
_AMOUNT = re.compile(r"\b\d+(?:[.:,]\d+)?(?:\s*(?:%|percent|minutes?|mins?|hours?|seconds?|[ap]\.?m)(?!\w))?", re.I)


def instead(last: str, said: str, known: list[str]) -> tuple[str, str, str] | None:
    """The last request as it was meant, after "no, I meant Brave", with what was wrong and what is right. None when that is not clear."""
    said = " ".join(said.split())
    m = next(filter(None, (form.fullmatch(said) for form in _MEANT)), None) or _NAMED.fullmatch(said)
    if not m or not last:
        return None
    clean = lambda t: re.sub(r"^(?:the|to)\s+", "", (t or "").strip(" .,!\"'“”"), flags=re.I)
    new, old = clean(m["new"]), clean(m.groupdict().get("old"))
    if not new or new.casefold().split()[0] in {*_NOBODY, "i", "what", "is", "to", "not", "no"} or m.re is _NAMED and names.key(new) not in {names.key(n) for n in known}:
        return None  # "no thanks" is no name
    if _VERBS.match(new):
        return new, "", ""
    change = lambda a, b: (last[:a] + new + last[b:], last[a:b], new)
    if old:
        at = re.search(rf"(?<!\w){re.escape(old)}(?!\w)", last, re.I)
        return change(*at.span()) if at else None
    if _AMOUNT.fullmatch(new):
        there = list(_AMOUNT.finditer(last))
        if len(there) != 1:
            return None
        a, b = there[0].span()
        number = re.compile(r"\d+(?:[.:,]\d+)?")
        return change(a, b if not number.fullmatch(new) else a + number.match(last[a:b]).end())
    if len(new.split()) > 4:
        return None
    alike = lambda t: names._alike(names.sound(t), names.sound(new))
    places = [x.span(1) for x in _OBJECT.finditer(last)] + [x.span(2) for form in _PEOPLE for x in form.finditer(last)]
    if len(places) == 1:
        return change(*places[0])
    if not places:  # any words that sound like it
        words = list(names._TOKEN.finditer(last))
        places = [(words[i].start(), words[j].end()) for i in range(len(words)) for j in range(i, min(i + 3, len(words)))]
        least = 0.6
    else:
        least = 0.4
    r, a, b = max(((alike(last[a:b]), a, b) for a, b in places), default=(0, 0, 0))
    return change(a, b) if r >= least else None
