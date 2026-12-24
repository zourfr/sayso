"""Text: read the whole page or the selection in front, and keep texts the user types often."""
from __future__ import annotations

import re
import textwrap
import time

from . import winio
from .extras import ALLOW, QUOTED, Action

PAGE, SELECTED = 12000, 6000  # letters the model gets
PATIENCE = 6  # seconds for a page that is still growing
MOST, NAME, LENGTH = 20, 40, 500  # saved texts, letters of a name and of a text
SHOWN = 3000  # letters of saved texts that go with every request
# What safety.py does not look for, because it judges names of fields and not what somebody wants kept.
_SECRET_NAME = re.compile(r"api[ _-]?(key|token|secret)|\b(token|secret|pwd|passwd)\b|passphrase|(door|pass|pin) ?code|mật mã|mat ma", re.I)
_SAYS_IT = re.compile(r"(password|passcode|passwd|pwd|mật khẩu|mat khau|\bpin\b|\botp\b|\bcvv\b|\bcvc\b|api[ _-]?key|secret|token)"
                      r"\s*(code\s*)?(:|=|\bis\b|\blà\b)\s*\S", re.I)
_KEY = re.compile(r"\b(sk-|sk_|rk_|ghp_|gho_|github_pat_|xox[abp]-|AIza|AKIA|gsk_|eyJ)[\w-]{12,}|-----BEGIN [A-Z ]*PRIVATE KEY")


# ---- reading -------------------------------------------------------------
def _window(agent) -> int:
    """The front window, when its text may be read."""
    hwnd = getattr(agent, "hwnd", 0)
    if not hwnd or winio.is_ours(hwnd):
        raise ValueError("there is no other window in front to read; open it first")
    from . import safety
    if getattr(agent, "private", False) or safety.sealed(winio.window_exe(hwnd), winio.window_title(hwnd)):
        raise ValueError("I must not read this window")
    return hwnd


def _clean(text: str) -> str:
    """Without the marks for pictures and the halves of cut letters, with plain line ends."""
    text = text.encode("utf-8", "replace").decode().replace("\r\n", "\n").replace("\r", "\n")
    return text.replace("\ufffc", " ").strip()


def _page(cmd, agent) -> str:
    hwnd, raw, end = _window(agent), "", time.monotonic() + PATIENCE
    while True:  # Edge hands over a PDF about ten pages a second, beginning when it is first asked
        more = agent.controls.page_text(hwnd, PAGE * 2)  # more than PAGE, because blank lines go
        grew, raw = len(more) > len(raw), max(raw, more, key=len)
        if not grew or len(raw) >= PAGE * 2 or time.monotonic() > end or agent.stop.wait(0.4):
            break
    text = "\n".join(line for line in (" ".join(r.split()) for r in _clean(raw).split("\n")) if line)
    if not text:
        raise ValueError("this window doesn't give its text; scroll and read it from the screenshot")
    if len(text) <= PAGE and len(raw) < PAGE * 2:
        return text
    note = "(only the beginning, the page goes on)\n"
    return note + text[:PAGE - len(note)]


def _aloud(cmd, agent) -> str:
    text = cmd.text
    if not text:
        try:
            text = _selected(cmd, agent)
        except ValueError:
            text = _page(cmd, agent)
    agent.ui.send("aloud", text=text[:20000])
    return "Reading it aloud. Say or type anything to stop."


def _selected(cmd, agent) -> str:
    raw = agent.controls.selected_text(_window(agent), SELECTED + 1)
    text = _clean(raw)
    if not text:
        raise ValueError("nothing is selected, or this app doesn't say what is: ask the user to select it, "
                         "or look at the screenshot")
    agent.selected = True
    text = text.replace("\t", "\\t").replace("\n", "\\n")  # as type writes them, and so paragraphs survive
    if len(raw) <= SELECTED and len(text) <= SELECTED:
        return text
    note = "(only the beginning of a longer selection: do not type over it) "
    return note + text[:SELECTED - len(note)]


# ---- texts to keep ---------------------------------------------------------
def _secret(name: str, text: str) -> bool:
    """Whether this looks like a password, PIN, key or card number."""
    from . import safety
    name, text = safety.plain(name), safety.clean(text)
    if safety._SECRET.search(name) or safety._CARD_FIELD.search(name) or _SECRET_NAME.search(name):
        return True
    if safety.a_card(text) or _SAYS_IT.search(text) or _KEY.search(text):
        return True
    # one word of mixed letters, digits and signs, and neither an address nor a link
    if len(text) < 8 or any(c.isspace() for c in text) or re.search(r"@[\w-]+\.\w|://|^www\.", text):
        return False
    kinds = (r"[a-z]", r"[A-Z]", r"\d", r"[^\w\s./-]")
    return bool(re.search(r"\d", text)) and sum(bool(re.search(k, text)) for k in kinds) >= 3


def _wanted(cmd) -> tuple[str, str]:
    name, text = " ".join(cmd.options["name"].split()), cmd.text.strip()
    if not name or not text or len(name) > NAME or len(text) > LENGTH:
        raise ValueError(f"a name has 1 to {NAME} letters and a text 1 to {LENGTH}")
    if _secret(name, text):
        raise ValueError("I don't keep passwords, PINs, keys or card numbers; a password manager is the place for them")
    return name, text


def _store(agent):
    if getattr(agent, "reminders", None) is None:
        raise ValueError("saved texts don't work here")
    return agent.reminders.saved


def _others(saved, name: str) -> list[dict]:
    return [t for t in saved["texts"] if t["name"].casefold() != name.casefold()]


def _save(cmd, agent) -> str:
    name, text = _wanted(cmd)
    saved = _store(agent)
    rest = _others(saved, name)
    if len(rest) >= MOST:
        raise ValueError(f"{MOST} texts are saved already; forgettext one first")
    saved.set("texts", [*rest, {"name": name, "text": text}])
    return "saved"


def _forget(cmd, agent) -> str:
    saved = _store(agent)
    rest = _others(saved, " ".join(cmd.options["name"].split()))
    if len(rest) == len(saved["texts"]):
        raise ValueError(f"no saved text has that name. Saved: {', '.join(t['name'] for t in rest) or 'none'}")
    saved.set("texts", rest)
    return "forgotten"


def _written(text: str) -> str:
    """As it goes between the quotes of type."""
    return text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t")


def _tell(agent) -> list[str]:
    """The saved texts, newest first, in rows short enough for extras.told."""
    if getattr(agent, "reminders", None) is None:
        return []
    rows, left, over = [], SHOWN, []
    for t in reversed(agent.reminders.saved["texts"]):
        name, text = _written(t["name"][:NAME]), _written(t["text"][:LENGTH])
        if len(text) > left:
            over.append(name)
            continue
        left -= len(text)
        for i, part in enumerate(textwrap.wrap(text, 220, break_on_hyphens=False)):
            rows.append(f'Saved text "{name}"{" goes on after a space" if i else ""}: {part}')
    if rows:
        rows.insert(0, "The user's saved texts, written as type needs them:")
    if over:
        rows += textwrap.wrap("Saved texts too long to show here: " + ", ".join(over), 290)
    return rows


_fine = lambda cmd: (ALLOW, "")
ACTIONS = [
    Action("readpage", "", "readpage                     all the text of the open page or document, also what is scrolled away",
           lambda cmd, doing: "Reading the page" if doing else "Read the page", _fine, _page, most=PAGE),
    Action("readaloud", rf"(?:{QUOTED.format('text')})?", 'readaloud "text"             say it with the PC\'s voice; without text: what is selected, else the page', lambda c, doing=False: "Reading it aloud" if doing else "Read it aloud",
           lambda c: (ALLOW, ""), _aloud),
    Action("readselected", "", 'readselected                 the text the user selected; type "new text" then replaces it',
           lambda cmd, doing: "Reading the selected text" if doing else "Read the selected text", _fine, _selected,
           most=SELECTED),
    Action("savetext", rf"{QUOTED.format('name')}\s+{QUOTED.format('text')}",
           'savetext "name" "text"       keep a text the user types often, such as an address',
           lambda cmd, doing: f"{'Saving' if doing else 'Save'} the text “{cmd.options['name']}”: “{cmd.text}”",
           lambda cmd: _wanted(cmd) and (ALLOW, ""), _save, sure=True),
    Action("forgettext", QUOTED.format("name"), 'forgettext "name"            remove a saved text',
           lambda cmd, doing: f"{'Forgetting' if doing else 'Forget'} the saved text “{cmd.options['name']}”",
           _fine, _forget, sure=True),
]
TOLD = [_tell]
RULES = ["To summarise or answer about a page or PDF, use readpage.",
         'For "this" or "the selected text", use readselected. If the user wants it changed, reply with type "new text", '
         "which goes over it, and done in that same reply. Do not write it a second time. Else answer with done."]
