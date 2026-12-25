"""Names in what was heard. The speech model gets the likely ones as a hint, and what it still gets wrong is put right here, on this PC.

Three sources, the surest first: the user's own words, names on the screen and installed apps, and 40,000 brands (lists/brands.txt, from Wikidata).
"""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path

LISTS = Path(__file__).parent / "lists"
MOST = 120  # names in one hint
_TOKEN = re.compile(r"[^\W_]+(?:['’.&][^\W_]+)*")
_JOINS = re.compile(r"[ \-]*(?:& ?)?")  # between two parts of one name there is no comma or full stop
_DIGITS = dict(zip("0123456789", "zero one two three four five six seven eight nine".split()))
_LITTLE = set("a an the my your his her our their this that all one it i you we no not in on at to for of is are".split())
_LISTED = {"ListItem", "TreeItem", "TabItem", "DataItem", "Hyperlink", "Text", "Button", "Edit", "Document"}
_SOUNDS = [(re.compile(a), b) for a, b in (("^kn", "n"), ("ph", "f"), ("s?ch|sh", "s"), ("gh(?=t)", ""), ("gh", "g"), ("ck|q", "k"), ("c(?=[eiy])", "s"), ("c", "k"), ("x", "ks"), ("z", "s"),
                                           ("w", "u"), ("[ae][iy]", "ai"), ("y", "i"), (r"(.)\1+", r"\1"))]


def key(text: str) -> str:
    """The letters alone, so that "7 eleven", "Seven-Eleven" and "7-Eleven" are the same."""
    text = "".join(c for c in unicodedata.normalize("NFKD", text.casefold().replace("&", " and ").replace("+", " plus ")) if not unicodedata.combining(c))
    return "".join(c for c in re.sub(r"(?<!\d)\d(?!\d)", lambda m: _DIGITS[m[0]], text) if c.isalnum())


@lru_cache(4096)
def sound(text: str) -> str:
    """Roughly how it is said: "Tivox" and "Tyvox" are the same."""
    text = key(text)
    for old, new in _SOUNDS:
        text = old.sub(new, text)
    return text


def _alike(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


class Known:
    """The lists. Reading them takes a moment, so it is done once, when the user first speaks."""

    def __init__(self) -> None:
        self.brands: dict[str, tuple[str, int]] = {}  # its letters -> (as it is written, in how many Wikipedias it stands)
        self.echoes: dict[str, list[tuple[str, int]]] = {}  # the best known of one word, by their consonants
        fame = 0
        for line in (LISTS / "brands.txt").read_text("utf-8").splitlines():  # the best known first
            if line[0] == "=":
                fame = int(line[1:])
                continue
            self.brands.setdefault(key(line), (line, fame))
            if fame >= 40 and " " not in line and len(line) >= 5:
                self.echoes.setdefault(re.sub("[aeiou]", "", sound(line)), []).append((line, fame))
        words, _, people = (LISTS / "words.txt").read_text("utf-8").partition("\n=\n")
        self.words, self.people = set(words.split()), {p.casefold() for p in people.split()}

    def plain(self, token: str) -> bool:
        token = token.casefold().replace("’", "'")
        return token in self.words or token.removesuffix("'s") in self.words or token.isdigit()


@lru_cache(1)
def known() -> Known:
    return Known()


def split(words: str) -> list[str]:
    """The user's own list: one on each line, or with commas. "glow = Claude" is the name Claude."""
    return list(dict.fromkeys(w for w in (" ".join(p.rpartition("=")[2].split()) for p in re.split(r"[\n,;]", words)) if w))


def taught(words: str) -> dict[str, str]:
    """What is heard wrong again and again, from the lines "glow = Claude": its letters -> the name."""
    pairs = (p.partition("=") for p in re.split(r"[\n,;]", words) if "=" in p)
    return {key(heard): " ".join(name.split()) for heard, _, name in pairs if key(heard) and name.strip()}


def _own(span: str, parts: list[str], mine: list[str], least: float) -> tuple[float, str]:
    """The name from a short list that this must be, and how sure that is."""
    k, best = known(), (0.0, "")
    if all(map(k.plain, parts)):
        return best  # "if you say so" is not the app Sayso. The speech model has the list and hears which one is meant
    here = sound(span)
    a_name = any(p.casefold() in k.people for p in parts) or key(span) in k.brands
    for name in mine:
        there = sound(name)
        if len(there) < 3 or here[:1] != there[:1]:
            continue
        r = 1.0 if key(span) == key(name) else 0.99 if here == there else _alike(here, there) if len(there) >= 4 and not a_name else 0
        if r >= least and r > best[0]:
            best = r, name
    return best


def _brand(span: str, parts: list[str], first: bool) -> str:
    """The brand with exactly these letters, written the way the brand writes itself."""
    k = known()
    name, fame = k.brands.get(key(span), ("", 0))
    if not name or name == span:
        return ""
    raised = any(p[0].isupper() for p in parts[first:])
    own = len(_TOKEN.findall(name))
    if len(parts) == 1:
        if k.plain(span) or span[0].isupper() and span.casefold() in k.people or len(span) < 4 and fame < 40 or own > 1 and fame < 15:
            return ""
    elif not raised and parts[0].casefold() in _LITTLE and (fame < 90 or len(parts) == own):
        return ""  # "your name" is a film as well
    elif not raised and fame < (62 if len(parts) > own else 40 if all(map(k.plain, parts)) else 10):
        return ""  # "the best buy" and "a blue sky" are no shop and no app
    if name.casefold() == span.casefold() and not span.islower() and (span[1:] != span[1:].lower() or name[1:] == name[1:].lower()):
        return ""  # only the capitals differ, and the ones that are there are fine
    return name


def _echo(word: str) -> str:
    """A very well known brand that sounds just like a word that does not exist, as Spotify and "Spotifi"."""
    k = known()
    if len(word) < 5 or k.plain(word) or word.casefold() in k.people or key(word) in k.brands:
        return ""
    here = sound(word)
    r, _, name = max(((_alike(here, sound(n)), fame, n) for n, fame in k.echoes.get(re.sub("[aeiou]", "", here), ()) if sound(n)[:1] == here[:1]),
                     default=(0, 0, ""))
    return name if r >= 0.85 else ""


_ORDER = re.compile(r"\b(?:open|close|launch|start|quit|exit|kill|minimi[sz]e|maximi[sz]e|restore|hide|focus|switch to|ask)\s+(?:up\s+)?([^\W\d_]{4,})(?=\s*(?:$|[.,!?;]|and\b|then\b|now\b|please\b|for me\b))", re.I)


def _ordered(text: str, apps: list[str]) -> str:
    """ "close cloud" means Claude: after such a verb comes an app, so there an ordinary word may be a name that sounds much like it."""
    exact, bones = {key(a) for a in apps}, lambda t: re.sub("[aeiou]", "", sound(t))

    def right(m: re.Match) -> str:
        word = m[1]
        if key(word) in exact or any(key(a).startswith(key(word)) or key(a).endswith(key(word)) for a in apps) or len(bones(word)) < 3:
            return m[0]
        r, _, name = max(((_alike(sound(word), sound(a)), -n, a) for n, a in enumerate(apps) if " " not in a and bones(a) == bones(word)), default=(0, 0, ""))
        return m[0][:m.start(1) - m.start()] + name if r >= 0.7 else m[0]

    return _ORDER.sub(right, text)


def fix(text: str, mine: list[str] = (), near: list[str] = (), english: bool = True, order: bool = True, lessons: dict[str, str] = {}) -> str:
    """The same words with the names put right. `order`: it is said to Sayso, and not dictated into a letter. `lessons`: see taught()."""
    k = known()
    # An ordinary word or another name is only changed where a name must follow (orders.py): "glow in the dark" stays.
    exact = {key(n) for n in (*mine, *near)}
    lessons = {h: n for h, n in lessons.items() if h not in exact and h not in k.brands and h not in k.people}
    if english and order:
        text = _ordered(text, [*mine, *near])
    tokens = list(_TOKEN.finditer(text))
    out, at, i = [], 0, 0
    while i < len(tokens):
        spans = []
        for n in range(1, 5):
            if i + n > len(tokens) or n > 1 and not _JOINS.fullmatch(text[tokens[i + n - 2].end():tokens[i + n - 1].start()]):
                break
            spans.append((text[tokens[i].start():tokens[i + n - 1].end()], [t[0] for t in tokens[i:i + n]]))
        first = i == 0 or bool(re.search(r"[.!?]\s*[\"“']?$", text[:tokens[i].start()]))
        new, size = next(((lessons[key(s)], n) for n, (s, parts) in enumerate(spans, 1) if key(s) in lessons and not all(map(k.plain, parts))), ("", 1))
        for names, least in ((mine, 0.8), (near, 0.87)):
            if not new:
                (_, new), size = max(((_own(span, parts, names, least), n) for n, (span, parts) in enumerate(spans[:3], 1)), key=lambda x: x[0][0], default=((0, ""), 1))
        if not new:
            for size in range(len(spans), 0, -1):
                if new := _brand(*spans[size - 1], first) if english or len(key(spans[size - 1][0])) > 4 else "":
                    break
        if not new and english:
            size, new = 1, _echo(spans[0][0])
        if new:
            span = spans[size - 1][0]
            tail = re.search(r"['’]s$", span)
            if tail and not new.casefold().endswith(("'s", "’s")) and not key(new).endswith("s"):
                new += tail[0]
            out += [text[at:tokens[i].start()], new]
            at = tokens[i + size - 1].end()
        i += size if new else 1
    return "".join(out) + text[at:]


def on_screen(title: str, items: list[dict]) -> list[str]:
    """Names in the window in front: people in a chat, channels, files. No addresses, numbers or ordinary words."""
    k, found = known(), {}
    for text in (title, *(e["name"] for e in items if e["role"] in _LISTED and not e.get("password"))):
        for word in re.findall(r"(?<![\w@./\\-])[^\W\d_][\w-]{2,24}(?![\w@/\\]|\.\w)", text[:300]):
            if not k.plain(word) and sum(c.isdigit() for c in word) < 4 and word != word.lower() or word.casefold() in k.people and word[0].isupper():
                found.setdefault(word, None)
        if len(found) >= 40:
            break
    return list(found)[:40]


def hints(mine: list[str], near: list[str], apps: list[str]) -> list[str]:
    """What the speech model is told to expect."""
    return list({key(n): n for n in reversed([*mine, *near, *apps]) if key(n)}.values())[::-1][:MOST]


def swapped(old: str, new: str) -> list[tuple[str, str]]:
    """Which words of one sentence stand where in the other: ("glow", "Claude")."""
    a, b = _TOKEN.findall(old), _TOKEN.findall(new)
    ops = SequenceMatcher(None, [w.casefold() for w in a], [w.casefold() for w in b], autojunk=False).get_opcodes()
    return [(" ".join(a[i:j]), " ".join(b[x:y])) for what, i, j, x, y in ops if what == "replace"]


def nearest(who: str, people: list[str]) -> tuple[float, str]:
    """The person whose name sounds most like this, and how much. 1 when it can be nobody else."""
    here, have = sound(who), {n: sound(re.sub(r"\d+", "", n)) for n in people}
    if part := [n for n in have if len(key(who)) >= 4 and key(who) in key(n)]:
        return (1.0, part[0]) if len(part) == 1 else (0.0, "")
    ways = lambda n: {have[n], sound(n.split()[0])}  # "Meera" is Mira Chen as well
    return max(((_alike(here, w), n) for n in have for w in ways(n) if w[:1] == here[:1] and len(w) >= 3), default=(0.0, ""), key=lambda x: x[0]) if len(here) >= 2 else (0.0, "")


def corrected(old: str, new: str) -> list[tuple[str, str]]:
    """The names a user put right by hand, to know them next time, each with what was heard."""
    k = known()
    a, b = _TOKEN.findall(old), _TOKEN.findall(new)
    found = []
    for what, i, j, x, y in SequenceMatcher(None, [w.casefold() for w in a], [w.casefold() for w in b], autojunk=False).get_opcodes():
        if what != "replace" or y - x > 3:
            continue
        for word in b[x:y]:
            strange = not k.plain(word) or x and word[0].isupper()
            if strange and len(word) >= 3 and not any(c.isdigit() for c in word[-4:]) and max(_alike(sound(word), sound(s)) for s in (*a[i:j], "".join(a[i:j]))) >= 0.5:
                found.append((" ".join(a[i:j]) if y - x == 1 else "", word))
    return found
