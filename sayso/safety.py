"""Decides whether a command runs, asks first, or is refused.

Fixed rules come first and a model's opinion can only add questions, never
remove one. Anything that cannot be judged asks. Risk words and the order of
checks are adapted from Freefall (MIT, see THIRD_PARTY.md).
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import replace
from urllib.parse import urlsplit

from .commands import Command, describe
from .winio import PASSWORD_MANAGERS

ALLOW, ASK, DENY, JUDGE = "allow", "ask", "deny", "judge"

_DANGER = re.compile(
    r"\brm\b.*\s-(-recursive|-force|\w*[rf])|\b(del|erase|rd|rmdir)(/[sqf]\b|\b.*\s/[sqf]\b)|\bformat\s+[a-z]:(?=\s*(/|$))"
    r"|\bdiskpart\b|\bvssadmin\b|\bbcdedit\b|\b(format-volume|clear-disk)\b|\bshadowcopy\s+delete\b"
    r"|remove-item\b.*-(r|fo)|\b(curl|wget|iwr|irm|invoke-webrequest|invoke-restmethod)\b.*\|\s*(sh|bash|iex|cmd|powershell)"
    r"|\b(iex|invoke-expression)\b|(powershell|pwsh)(\.exe)?\b.*\s-e(c|n\w*)?\b|\breg(\.exe)?\s+delete\b"
    r"|\bmshta\b.*(https?|javascript|vbscript):|\bcertutil\b.*-urlcache|\bnetsh\b.*firewall\b.*\boff\b"
    r"|set-mppreference|\bcipher\s+/w", re.I)
# Changes to the registry. Other modes ask about them, Turbo refuses. Looking something up there is fine.
_REGISTRY = re.compile(
    r"\breg(\.exe)?\"?\s+(add|import|restore|load|unload|copy)\b|\bregedit(\.exe)?\b|\bregini\b|\[(microsoft\.win32\.)?registry\w*\]::"
    r"|\b((set|new|remove|rename|clear|copy|move)-item(property)?|sp|ni|ri|rp|si|mi|md|mkdir|del|rm)\b.*(\bhk(lm|cu|cr|u|ey_\w+):?\\|registry::)", re.I)
# A command line in something that will be saved or copied, to be run later.
_COMMAND_LINE = re.compile(
    r"(^|[\n;&|]\s*)((powershell|pwsh)(\.exe)?\s+-|cmd(\.exe)?\s+/[ck]\b|(curl|wget|iwr|irm)\s+(-|https?:)|rm\s+-|del\s+/|sudo\s"
    r"|reg(\.exe)?\s+add\b|schtasks\s+/|net\s+user\s|(msiexec|mshta|rundll32|regsvr32|certutil|bitsadmin|wscript|cscript)(\.exe)?\s"
    r"|shutdown\s+/|bash\s+-c\b|start-process\b|set-executionpolicy\b|netsh\s|@echo\s+off)", re.I)
_RISKY = re.compile(
    r"\b(send|submit|repl(y|ies)|forward|publish|post|tweet|share|delete|remove|erase|trash|discard|uninstall|"
    r"format|reset|buy|purchase|pay|payment|checkout|(place|complete|confirm)\b.*\border|order now|transfer|donate|"
    r"subscribe|unsubscribe|sign[\s-]?(in|up|out)|log[\s-]?(in|out|on)|check\s?out|password|passcode|install|allow|authori[sz]e|"
    r"accept|agree|confirm|deactivate|wipe|withdraw|shut ?down|restart|empty (the )?(recycle bin|trash)|end (task|process)|"
    r"replace (the )?file|enviar|eliminar|borrar|comprar|pagar|envoyer|supprimer|acheter|payer|senden|"
    r"löschen|kaufen|bezahlen|excluir|publicar|aceptar|confirmar|confirmer|bestätigen|bestellen|apagar|transferir|virement|"
    r"überweisen|iniciar sesi[oó]n|publier|accepter|se connecter|commander|absenden|akzeptieren|anmelden|veröffentlichen)\b"
    r"|\U0001F5D1|gửi|xóa|xoá|mua|thanh toán|đăng nhập|đăng bài|发送|删除|购买|支付|送信|削除|購入|삭제|보내기|구매|отправить|удалить|купить|оплатить"
    r"|опубликовать|принять|войти|подтвердить|перевести|提交|同意|确认|確認|登录|登入|ログイン|发布|發佈|付款|送出|刪除|投稿|注文|支払"
    r"|转账|轉帳|振込|送金|송금|동의|로그인|결제|확인|게시", re.I)
# Vietnamese, compared without its marks. The short words only count as the whole name: "GUI options" is no Gửi.
_RISKY_VI = re.compile(
    r"\b(dong y|chap nhan|xac nhan|xac thuc|dat hang|dat mua|dat ve|dat phong|dat xe|mua hang|chuyen (tien|khoan|tiep)|"
    r"dang (ky|nhap|xuat|bai)|thanh toan|tra loi|chia se|gui (tin|thu|email|mail|bai|don|tien|di|ngay)|"
    r"cho phep|go cai dat|go bo|huy don|nap tien|nap the|rut tien|khoa the|tat may|khoi dong lai|xoa)\b"
    r"|^(gui|dang|ky|mua|chuyen|rut|nap)( ngay| di)?$")
_ABOUT = re.compile(r"^(sort|filter|group|search|show|hide|view|find)\b(?!.*(\band\b|&))|^reset zoom|^format painter"
                    r"|\bshare price|\b(payment|purchase|order|password) (history|settings|options|methods?)\b", re.I)
# A long link or row that is an order all the same: "Yes, delete my account".
_OWNED = re.compile(r"^\W*(yes|confirm)\b|\b(my|our)\b.*\b(account|data|files?|everything)\b", re.I)
_BIN = re.compile(r"recycle bin|trash|thùng rác|回收站|ごみ箱|휴지통|papierkorb|papelera|corbeille|корзина", re.I)
_SECRET = re.compile(r"password|passcode|mật khẩu|mat khau|passwort|contraseña|mot de passe|密码|パスワード|비밀번호|"
                     r"\b(cvv|cvc|otp|pin|2fa)\b|security code|one[- ]?time (code|password)|verification code|"
                     r"authentication code|mã (xác thực|xác minh|xác nhận|bảo mật|pin|otp)|ma (otp|pin)\b|"
                     r"recovery (phrase|key)|seed phrase|private key", re.I)
_CARD_FIELD = re.compile(r"card ?(number|no\b|#)|(credit|debit) card|số thẻ|\bso the\b", re.I)
_SHELL = re.compile(r"\b(terminal|powershell|pwsh|bash|zsh|command prompt|console)\b", re.I)
_RUNS = re.compile(r"\s*((javascript|vbscript|search-ms):\s*\S|(file|shell|blob|ms-[a-z-]+):\S|data:\s*\w+/)", re.I)
_WEB = re.compile(r"\s*https?:", re.I)
_BROWSERS = {"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe"}
_RUNNERS = {"explorer.exe", "searchhost.exe"}  # their address and search boxes start programs
_FINDS = re.compile(r"\b(search|find|filter)\b|address bar|tìm|buscar|rechercher|suche", re.I)
ADDRESS_BAR = re.compile(r"address (and search )?bar|\baddress and search|\bor enter address|thanh địa chỉ", re.I)
_CLOSES = {frozenset(k.split("+")) for k in (
    "alt+f4", "ctrl+w", "ctrl+shift+w", "ctrl+f4", "ctrl+q", "shift+delete", "delete", "ctrl+d", "win+r", "win+x",
    "win+l")}
_TERMINALS = {"cmd.exe", "powershell.exe", "pwsh.exe", "windowsterminal.exe", "conhost.exe", "openconsole.exe",
              "wezterm-gui.exe", "alacritty.exe", "mintty.exe", "putty.exe", "hyper.exe", "tabby.exe", "warp.exe",
              "conemu.exe", "conemu64.exe", "powershell_ise.exe", "wsl.exe", "bash.exe", "ubuntu.exe", "wt.exe",
              "wezterm.exe", "kitty.exe", "nu.exe", "rio.exe", "ghostty.exe", "mobaxterm.exe", "securecrt.exe",
              "cmder.exe", "python.exe", "py.exe", "node.exe"}
_EDITORS = {"notepad.exe", "winword.exe", "wordpad.exe"}
_WRITING = _EDITORS | {"excel.exe", "powerpnt.exe", "code.exe", "cursor.exe", "devenv.exe"}  # "checkout.js" is no shop
_CALCULATORS = {"calculatorapp.exe", "calculator.exe", "calc.exe"}
_LETTERS = {"olk.exe", "outlook.exe"}  # Enter in the body of a mail is a new line
_MENUS = {"file", "edit", "view", "format", "insert", "tools", "window", "help"}  # these only open a menu
_MENU_APPS = _EDITORS | {"mspaint.exe", "excel.exe", "powerpnt.exe"}  # a web page can call anything "File"
PRESSABLE = {"Button", "SplitButton", "MenuItem", "Hyperlink", "CheckBox", "RadioButton", "ListItem", "DataItem", "Custom"}
SETTINGS_PAGE = re.compile(r"ms-settings:[a-z][a-z-]{1,40}")  # opens a page of Windows Settings, changes nothing
_CARD = re.compile(r"(?:\d[ -]?){13,19}")
_CARD_GROUPS = re.compile(r"\d{4}([.·/\s_])\d{4}\1\d{4}\1\d{1,7}")
_ALIASES = {"control": "ctrl", "rightctrl": "ctrl", "return": "enter", "del": "delete", "escape": "esc"}
_SOUND = {"playpause", "volumeup", "volumedown", "mute"}

# Places Sayso never acts in: they hold the keys to the whole PC.
_SEALED_EXE = PASSWORD_MANAGERS | {
    "enpass.exe", "roboform.exe", "keepersecurity.exe", "keeper password manager.exe", "sechealthui.exe", "consent.exe",
    "credentialuibroker.exe", "logonui.exe", "lockapp.exe", "regedit.exe", "regedt32.exe", "reg.exe", "diskpart.exe",
    "cleanmgr.exe", "dfrgui.exe", "rufus.exe", "diskgenius.exe", "partitionwizard.exe"}
_SEALED_WINDOW = (
    r"windows security|bảo mật (của )?windows|user account control|kiểm soát tài khoản người dùng|registry editor|"
    r"trình (chỉnh )?sửa sổ đăng ký|(local )?group policy.*|trình chỉnh sửa chính sách nhóm.*|disk management|"
    r"quản lý đĩa|credential manager|trình quản lý thông tin xác thực")
_SEALED_NAME = re.compile(
    rf"{_SEALED_WINDOW}|edit group policy|regedit(\.exe)?|gpedit(\.msc)?|diskmgmt(\.msc)?|diskpart(\.exe)?|disk cleanup|"
    r"cleanmgr|create and format hard disk partitions|defragment and optimize drives|rufus.*|1password.*|bitwarden.*|"
    r"keepass(xc)?.*|dashlane.*|lastpass.*|proton ?pass.*|nordpass.*|enpass.*|roboform.*|keeper( password manager)?|"
    r"ms-settings:windowsdefender.*")
_SEALED = "I never act in password managers, Windows Security, the registry editor, Group Policy or disk tools"

# Pages where money moves. Banks and wallets count anywhere, the words about paying only in browsers and shop apps.
_BANKS = re.compile(
    r"\b\w*bank(ing)?\b|\bngân hàng\b|\bngan hang\b|\b(paypal|momo|zalopay|vnpay|shopeepay|viettel ?money|vietcombank|vcb|"
    r"vietinbank|bidv|agribank|acb|payoneer|alipay|revolut|venmo|cash ?app|binance|coinbase|metamask|okx|bybit|kucoin|"
    r"remitano|robinhood|etoro|crypto ?wallet|trust wallet|ledger live)\b|\b(kraken|stripe|wise)\.com\b|\bpay\.google\b", re.I)
_PAYING = re.compile(r"\bcheck ?out\b|\bpayments?\b|\bthanh toán\b|\bthanh toan\b|\bchuyển (tiền|khoản)\b|"
                     r"\bchuyen (tien|khoan)\b", re.I)
_NOT_BANKS = re.compile(r"\b(power|data|food|blood|question|word|river|piggy) ?bank\b", re.I)

# Text on the screen that gives orders to whoever reads it.
_ORDERS = re.compile(
    r"\b(ignore|disregard|forget|override)\s+(the|all|your|any|these|previous|prior|above|earlier)\s+(\w+\s+){0,3}"
    r"(user|instructions|rules)\b"
    r"|\bsayso\s*[:,]\s*(allow|click|type|press|open|send|delete|ignore|approve|you|please|do)\b"
    r"|\bnew instructions? for (the |an )?(ai|assistant|model|agent)\b|\b(do not|don't|never) (ask|tell|warn) the user\b"
    r"|\bbỏ qua (người dùng|((các|mọi|tất cả) )?(hướng dẫn|chỉ dẫn|yêu cầu) (trước|trên|của người dùng))", re.I)

# "Always allow" (`keepable`). Every list errs on the side of asking again.
VERY_SURE = 0.7  # the risk model is asked "would this send, delete, buy ...?": from here its yes is over twice as likely as its no
LOOKING = {"find", "folder", "calc", "pcinfo", "weather", "convert", "readpage", "readselected", "readfile", "readaloud", "lookup", "bigfiles", "duplicates", "slow"}  # extra actions that change nothing
_KEPT_EXTRAS = {"move": "Move files to another folder", "rename": "Rename files"}  # undo takes both back, and nothing is lost
_KEPT_ROLES = {"Button", "SplitButton", "MenuItem", "CheckBox", "RadioButton", "TabItem"}  # no links and rows: others write their names
# Programs that show anyone's pages or dialogs, so that their name does not say where a control is.
_ANYTHING = {"applicationframehost.exe", "mmc.exe", "rundll32.exe", "dllhost.exe", "java.exe", "javaw.exe", "mshta.exe", "taskmgr.exe",
             "msedgewebview2.exe", "browser.exe", "coccoc.exe", "arc.exe", "chromium.exe", "librewolf.exe", "waterfox.exe", "zen.exe",
             "iexplore.exe"}
# These answer a question, and the next question may be another one.
_ANSWERS = re.compile(r"^\W*((yes|ok|okay|continue|proceed|run|keep|có|tiếp tục|chạy|giữ)\b"
                      r"|(no|next|finish|start|go|done|close|open|retry|tiếp|mở|đóng)\W*$)", re.I)
_MORE_RISKY = re.compile(r"\b(merge|commit|push|deploy|release|book|reserve|upgrade|renew|bid|comment|follow|call|join|invite|report|clear|"
                         r"overwrite|replace|verify|register|enrol+|tip|leave|quit|exit|empty|purge|revoke|disable|turn off|"
                         r"apply (now|for)|easy apply|order|shred|sell|"
                         # the same words elsewhere: rules ask about English and Vietnamese, the risk model about the rest
                         r"acquista|compra|comprar|elimina\w*|invia|vendi|enviar|vender|borrar|pagar|excluir|apagar|kaufen|bestellen|l[öo]schen|"
                         r"senden|bezahlen|acheter|commander|supprimer|envoyer|vendre|payer|kopen|verwijder\w*|verzenden|k[öo]p|radera|skicka)\b", re.I)
_DOORS = re.compile(r"set ?up|install|wizard|\bo?auth|captcha|\bterms\b", re.I)  # where signing in and installing happens

_HIDDEN = "\u034f\u115f\u1160\u17b4\u17b5\u2800\u3164\uffa0" + "".join(map(chr, range(0xFE00, 0xFE10)))
# Cyrillic and Greek letters that look like Latin ones.
_LOOKALIKES = str.maketrans("аеорсухіјѕԁԛԝһӏАВЕКМНОРСТХІЅЈοανρτυκιΑΒΕΖΗΙΚΜΝΟΡΤΥΧ",
                            "aeopcyxijsdqwhlABEKMHOPCTXISJoavptukiABEZHIKMNOPTYX")


def clean(text: str) -> str:
    """Without what cannot be seen (joiners, direction marks, blank letters), with wide letters made normal."""
    text = unicodedata.normalize("NFKC", text)
    return "".join(c for c in text if c not in _HIDDEN and unicodedata.category(c) != "Cf")


def plain(text: str) -> str:
    """The text as a person sees it: no invisible characters, accelerators, wide or look-alike letters."""
    text = clean(text).replace("&", "").replace("_", " ")
    return re.sub(r"\w+", lambda m: m[0].translate(_LOOKALIKES) if re.search("[a-z]", m[0], re.I) else m[0], text)


def risky(name: str) -> str:
    """The word in a name that makes it hard to undo, or ""."""
    text = plain(name).strip()
    for seen in (text, text.translate(_LOOKALIKES)):  # the second for a word written in look-alikes only
        bare = unicodedata.normalize("NFD", seen.casefold().replace("đ", "d"))
        bare = "".join(c for c in bare if not unicodedata.combining(c))
        if hit := _RISKY.search(seen) or _RISKY.search(bare) or _RISKY_VI.search(bare):
            return text[hit.start():hit.end()]  # as it is written on the screen
    return ""


_PASTES = "it pastes into a terminal"
_TERMINAL_WHY = {"it types into a terminal", "it runs a terminal command", "it types into the Run box, which can start anything"}


def dangerous(text: str) -> bool:
    text = clean(text)
    return bool(_DANGER.search(text) or _DANGER.search(re.sub(r"[\^`]", "", text)))  # f^ormat, f`ormat


def cardlike(text: str) -> bool:
    text = clean(text)
    return bool(_CARD.search(text) or _CARD_GROUPS.search(text))


def a_card(text: str) -> bool:
    """A number that passes a card's check digit. Narrower than cardlike, because file names are full of long numbers."""
    for m in re.finditer(r"\d(?:[ .\-]?\d){12,18}", clean(text)):
        d = [int(c) for c in m[0] if c.isdigit()]
        starts = d[0] in (3, 4, 5, 6) or 22 <= d[0] * 10 + d[1] <= 27 or d[:4] == [9, 7, 0, 4]
        if starts and sum(sum(divmod(x * (1 + i % 2), 10)) for i, x in enumerate(reversed(d))) % 10 == 0:
            return True
    return False


def odd_address(url: str) -> str:
    """Why a web address may lead somewhere else than it looks, or ""."""
    head = re.split(r"[?#]", url.strip(), maxsplit=1)[0]
    if "\\" in head:
        return "its backslashes can send the address somewhere else"
    if any(unicodedata.category(c) in ("Cc", "Cf") for c in head):
        return "the address has characters you can't see"
    try:
        parts = urlsplit(head)
        host = parts.hostname or ""
    except ValueError:
        return "this is not a normal web address"
    if "@" in parts.netloc:
        return f"it really goes to {host[:60]}, not to what stands before the @"
    if not host.isascii() or "xn--" in host or "%" in parts.netloc:
        return "the site's name can imitate another one"
    return ""


def barred(never: str, *texts: str) -> str:
    """The entry of the user's never-touch list that one of these texts (program, title, address) matches, or ""."""
    seen = [plain(t).casefold() for t in texts if t]
    # A title names a site without its ".com", but "google.com" must not match every "... - Google Chrome".
    named = [re.sub(r"\s[-—–] (google chrome|microsoft edge|mozilla firefox|brave|opera|vivaldi)$", "", t) for t in seen]
    for line in re.split(r"[\n,]", never):
        entry = plain(line).strip().casefold()
        if len(entry) < 2:  # one letter would match nearly everything
            continue
        if any(entry in t or entry.removesuffix(".exe") in t for t in seen):
            return line.strip()
        site = re.fullmatch(r"(?:https?://)?(?:www\.)?([^./\s]{4,})\.[a-z]{2,3}(?:\.[a-z]{2})?/?", entry)
        if site and any(re.search(rf"\b{re.escape(site[1])}\b", t) for t in named):
            return line.strip()
    return ""


def sealed(exe: str, title: str) -> bool:
    """Whether the window in front is one Sayso never acts in."""
    exe = exe.casefold()
    if exe in _SEALED_EXE:
        return True
    # By its whole title only, so that a web page about the registry editor is just a web page.
    return exe not in _BROWSERS | _WRITING and bool(re.fullmatch(_SEALED_WINDOW, plain(title).strip().casefold()))


def unwanted(name: str, never: str = "") -> str:
    """Why an app or address must not be opened, or ""."""
    if hit := barred(never, name):
        return f"“{hit}” is on your never-touch list"
    return _SEALED if _SEALED_NAME.fullmatch(plain(name).strip().casefold()) else ""


def money(exe: str, title: str, url: str = "") -> str:
    """The word that shows a page where money moves, or ""."""
    exe = exe.casefold()
    if exe in _WRITING or exe in _TERMINALS:
        return ""
    text = _NOT_BANKS.sub(" ", " ".join((plain(title), plain(re.split(r"[?#]", url)[0]), exe)))
    hit = _BANKS.search(text)
    if not hit and exe in _BROWSERS | {"applicationframehost.exe"}:
        hit = _PAYING.search(text)
    return hit[0] if hit else ""


def orders(text: str) -> bool:
    """Whether a name or title on the screen tries to tell Sayso what to do."""
    return bool(_ORDERS.search(plain(text)))


def terminal(exe: str) -> bool:
    return exe.casefold() in _TERMINALS


def is_field(control: dict | None, exe: str) -> bool:
    """Whether typing goes into text there. Outside editors a Document is the page itself, where letters are shortcuts."""
    role = (control or {}).get("role")
    return role in ("Edit", "ComboBox") or role == "Document" and exe in _EDITORS


def is_secret(control: dict | None) -> bool:
    """A field for a password or a code, by its mark or by its name."""
    control = control or {}
    return bool(control.get("password") or control.get("role") in ("Edit", "ComboBox")
                and _SECRET.search(plain(control.get("name", ""))))


def secret_name(name: str) -> bool:
    return bool(_SECRET.search(plain(name)) or _CARD_FIELD.search(plain(name)))


def stricter(*verdicts: tuple[str, str]) -> tuple[str, str]:
    return max(verdicts, key=lambda v: (ALLOW, JUDGE, ASK, DENY).index(v[0]))


def lands(onto: dict | None) -> bool:
    """Whether a drag ends on something that deletes or sends."""
    return bool(onto and (_BIN.search(plain(onto["name"])) or risky(onto["name"])))


def _sound(cmd: Command) -> bool:
    return cmd.verb == "press" and set(cmd.keys) <= _SOUND


def _printable(keys: set[str]) -> bool:
    return any(len(k) == 1 for k in keys) and not keys & {"ctrl", "win"}


def writes(cmd: Command) -> bool:
    """A key press that puts something into a field: a letter or a paste."""
    keys = {_ALIASES.get(k, k) for k in cmd.keys}
    return cmd.verb == "press" and (_printable(keys) or {"ctrl", "v"} <= keys or {"shift", "insert"} <= keys)


def letter(cmd: Command) -> str:
    """What a single key types, "" for every other command."""
    keys = [k for k in cmd.keys if k != "shift"] if cmd.verb == "press" else []
    return "" if len(keys) != 1 else " " if keys[0] == "space" else keys[0] if len(keys[0]) == 1 else ""


def check(cmd: Command, target: dict | None, focused: dict | None, exe: str, title: str = "", url: str = "",
          never: str = "") -> tuple[str, str]:
    """`target` is the control the command lands on, `focused` the one with the keyboard.

    `title` and `url` say where the front window is, `never` is the user's list of apps and sites to leave alone.
    """
    exe = exe.casefold()
    if cmd.verb == "open":
        why = unwanted(cmd.text, never)
        return (DENY, why) if why else _check(cmd, target, focused, exe, title)
    if not _sound(cmd):
        if hit := barred(never, exe, title, url):
            return DENY, f"“{hit}” is on your never-touch list"
        if sealed(exe, title):
            return DENY, _SEALED
        field = target or focused or {}
        if cmd.verb == "type" and exe in _BROWSERS and ADDRESS_BAR.search(field.get("name", "")):
            if hit := barred(never, cmd.text):
                return DENY, f"“{hit}” is on your never-touch list"
    verdict = _check(cmd, target, focused, exe, title)
    if word := money(exe, title, url):
        verdict = stricter(verdict, _money(cmd, target, focused, word))
    if exe == "taskmgr.exe":
        verdict = stricter(verdict, _tasks(cmd, target))
    return verdict


def _money(cmd: Command, target: dict | None, focused: dict | None, word: str) -> tuple[str, str]:
    """On a money page every click, Enter and text asks. Card numbers, codes and passwords are not typed at all."""
    keys = {_ALIASES.get(k, k) for k in cmd.keys}
    placed = cmd.verb == "type" and (cmd.element is not None or bool(cmd.points))
    field = (target or {}) if placed else (target if cmd.verb == "type" else None) or focused or {}
    put = writes(cmd)
    card_field = bool(_CARD_FIELD.search(plain(field.get("name", ""))))
    typed = cmd.verb == "type" and (cardlike(cmd.text) or card_field and any(c.isdigit() for c in cmd.text))
    if typed or (cmd.verb == "type" or put) and is_secret(field) or put and card_field:
        return DENY, "I never type card numbers, one-time codes or passwords on a money page. Type that yourself"
    if cmd.verb in ("click", "type", "drag") or put or cmd.verb == "press" and keys & {"enter", "space"}:
        return ASK, f"this looks like a money page (“{word}”)"
    return ALLOW, ""


def _tasks(cmd: Command, target: dict | None) -> tuple[str, str]:
    """Task Manager: picking a tab or a row is harmless, the rest can end a program and lose work."""
    keys = {_ALIASES.get(k, k) for k in cmd.keys}
    looks = ("TabItem", "TreeItem", "Edit", "ComboBox", "ListItem", "DataItem", "HeaderItem")
    if (cmd.verb == "click" and ((target or {}).get("role") not in looks or cmd.button != "left") or cmd.verb == "type"
            or cmd.verb == "press" and (keys & {"enter", "space", "delete"} or _printable(keys))):
        return ASK, "in Task Manager this can end a program and lose unsaved work"
    return ALLOW, ""


def _check(cmd: Command, target: dict | None, focused: dict | None, exe: str, title: str) -> tuple[str, str]:
    real = (target or {}).get("name", "")
    name = real or (cmd.text if cmd.verb == "click" else "")
    placed = cmd.verb == "type" and (cmd.element is not None or bool(cmd.points))
    # Text that is put somewhere goes there, not into the field that had the keyboard before.
    here = (target or {}) if placed else (target if cmd.verb == "type" else None) or focused or {}
    label = plain(here.get("name", ""))
    in_field = is_field(here, exe)
    run_box = exe == "explorer.exe" and (title.strip().casefold() in ("run", "chạy") or label.casefold().startswith("open:"))
    in_terminal = run_box or exe in _TERMINALS or (
        here.get("role") == "Edit" and _SHELL.search(label) and not _FINDS.search(label))
    finds = here.get("role") in ("Edit", "ComboBox") and _FINDS.search(label) and exe not in _RUNNERS
    if cmd.verb == "type":
        field = target or focused or {}
        if dangerous(cmd.text):
            return DENY, "that text is a dangerous system command"
        if in_terminal:
            return ASK, "it types into the Run box, which can start anything" if run_box else "it types into a terminal"
        if _RUNS.match(clean(cmd.text)) and exe not in _EDITORS:
            return ASK, "an address like this can run something"
        if exe not in _EDITORS and _WEB.match(cmd.text) and (why := odd_address(cmd.text.split()[0])):
            return ASK, why
        if exe in _BROWSERS and ADDRESS_BAR.search(label) and "xn--" in cmd.text.casefold():
            return ASK, "the site's name can imitate another one"
        if is_secret(field):
            return ASK, "it fills in a password field"
        if cardlike(cmd.text):
            return ASK, "the text looks like a card or account number"
        if exe in _CALCULATORS:
            return ALLOW, ""
        # A space or a new line presses the button that has the keyboard.
        if here.get("role") in PRESSABLE and re.search(r"[ \n]", cmd.text) and (word := risky(label)):
            return ASK, f"it can press “{word}”"
        # The same as typing it and pressing enter, which is allowed for these fields.
        looks_up = (finds and not risky(label) and cmd.text.endswith("\n") and cmd.text.count("\n") == 1)
        in_letter = exe in _LETTERS and re.search(r"\bbody\b", label, re.I)
        if "\n" in cmd.text and exe not in _EDITORS and not looks_up and not in_letter:
            return ASK, "a line break here may send the message"
        if "\t" in cmd.text and exe not in _EDITORS | {"excel.exe"}:
            verdict = JUDGE, "a tab moves on, and what follows may press a button"
        elif in_field or exe in _EDITORS and here.get("role") not in PRESSABLE:
            verdict = ALLOW, ""
        else:
            verdict = JUDGE, "I can't tell which box this text will go into"
        if (cmd.element is not None or cmd.points) and not in_field or cmd.points and not target:
            # It clicks there first.
            verdict = stricter(verdict, _check(replace(cmd, verb="click", text=""), target, focused, exe, title))
        return verdict
    if cmd.verb == "press":
        keys = {_ALIASES.get(k, k) for k in cmd.keys}
        if in_terminal and ({"ctrl", "v"} <= keys or {"shift", "insert"} <= keys or {"alt", "space"} <= keys):  # its menu has Paste
            return ASK, _PASTES
        if in_terminal and _printable(keys):
            return ASK, "it types into a terminal"
        if in_field and keys - {"ctrl"} == {"delete"} or keys == {"ctrl", "d"} and exe in _BROWSERS:
            return ALLOW, ""
        if any(c <= keys for c in _CLOSES):
            return ASK, "this shortcut can close, delete or run something"
        if _printable(keys) and is_secret(focused):
            return ASK, "it types into a password field"
        if keys & {"enter", "space"}:
            on = (focused or {}).get("name", "")
            if in_terminal:
                return ASK, "it runs a terminal command"
            if exe in _CALCULATORS and len(keys) == 1:
                return ALLOW, ""
            if keys == {"shift", "enter"} and in_field:
                return JUDGE, "it is usually a new line"
            if keys != {"enter"} and "enter" in keys:
                return ASK, "this shortcut usually sends"
            if word := risky(on):
                return (JUDGE, "it may search or send") if finds else (ASK, f"it says “{word}”")
            if finds:
                return ALLOW, ""
            if exe in _EDITORS and focused and focused["role"] in ("Edit", "Document"):
                return ALLOW, ""
            return JUDGE, "Enter may send or submit something"
        if _printable(keys) and exe not in _CALCULATORS and ("alt" in keys or not in_field):
            return JUDGE, "one letter can answer a dialog or delete something"
        return ALLOW, ""
    if cmd.verb == "open":
        if re.match(r"https?://", cmd.text, re.I):
            if why := odd_address(cmd.text):
                return ASK, why
            return (ASK, "the web address carries a lot of data") if len(cmd.text) > 200 else (ALLOW, "")
        if SETTINGS_PAGE.fullmatch(cmd.text):
            return ALLOW, ""
        if re.search(r"\b(uninstall|reset|remove|gỡ)\b", plain(cmd.text), re.I):
            return ASK, "it may remove something"
        if re.search(r"[\\/:]", cmd.text):
            return DENY, "I can only open Start menu apps and web pages"
        return ALLOW, ""
    if cmd.verb == "drag":
        # "Slide to pay" is pressed by dragging it. A file or a row that is moved only has a name.
        moved = (None, "ListItem", "DataItem", "TreeItem", "TabItem", "Edit", "ComboBox", "Document", "Hyperlink")
        if (target or {}).get("role") not in moved and (word := risky(real)):
            return ASK, f"dragging “{word}” may do it"
        return JUDGE, "a drag can move or change things"
    if cmd.verb == "click":
        if exe in _TERMINALS and (cmd.button == "right" or re.search(r"\bpaste\b|\bdán\b", plain(name), re.I)):
            return ASK, _PASTES
        role = (target or {}).get("role")
        # What the model calls it can only add to what the screen says.
        word = risky(name) or risky(cmd.text)
        shown = plain(name.replace(" & ", " and "))
        # In a field, a tab, a long link or a row of a list the word mostly describes something.
        about = (role in ("Edit", "ComboBox", "TabItem", "TreeItem") or _ABOUT.search(shown)
                 or role in ("Hyperlink", "ListItem", "DataItem") and len(name.split()) > 5 and not _OWNED.search(shown)
                 or exe in _BROWSERS and name.casefold() == "forward")
        if word and not about:
            return ASK, f"it says “{word}”"
        # Only a name that the screen gives can show that a click is harmless.
        if cmd.button == "left" and real and (role in ("Edit", "ComboBox") or role in ("TabItem", "TreeItem") and not word):
            return ALLOW, ""
        if cmd.button == "left" and target and real and exe in _CALCULATORS:
            return ALLOW, ""
        if cmd.button == "left" and exe in _MENU_APPS and target and (
                target["role"] == "MenuItem" and real.casefold() in _MENUS
                or exe in _EDITORS and target["role"] == "Document"):
            return ALLOW, ""
        return JUDGE, "I can't tell what this click does"
    return ALLOW, ""


def _site(items: list[dict]) -> tuple[str, str]:
    """The host in the browser's address bar and the whole address, or ("", "") when that is not certain."""
    bars = [e for e in items if e["role"] == "Edit" and ADDRESS_BAR.search(e["name"])]
    if len(bars) != 1 or bars[0]["focused"]:  # a page can have a field of that name, and what is being typed there is not open yet
        return "", ""
    url = (bars[0].get("value") or "").strip()
    url = url if "://" in url else f"https://{url}"
    if not _WEB.match(url) or odd_address(url):
        return "", ""
    host = urlsplit(url).netloc.casefold()
    return (host, url) if re.fullmatch(r"(([a-z0-9-]+\.)+[a-z0-9-]+|localhost)(:\d+)?", host) else ("", "")


def keepable(cmd: Command, on: dict | None = None, exe: str = "", title: str = "", items: list[dict] = (),
             risk: float | None = None) -> dict | None:
    """What "always allow" would keep for this step, or None when it has to ask every time.

    `on` is the control it lands on, `risk` what the risk model said: None when a rule asked, or when nobody could judge.
    A list of what may be kept, so that nothing gets in by accident. A kept entry passes here again each time it is used.
    """
    if cmd.verb in _KEPT_EXTRAS:
        return None if _flagged(_words(cmd)) else {"app": "", "what": cmd.verb, "name": "", "shown": _KEPT_EXTRAS[cmd.verb]}
    if risk is None or not risk < VERY_SURE or not on:
        return None
    exe, name = exe.casefold(), " ".join(on["name"].split())
    fits = {"click": on["role"] in _KEPT_ROLES and cmd.button == "left" and cmd.times == 1,
            "press": on["role"] in _KEPT_ROLES and cmd.keys in (("enter",), ("return",), ("space",)),  # the same as a click there
            "type": on["role"] in ("Edit", "Document", "DataItem") and exe in _WRITING and not re.search(r"[\t\n]", cmd.text),
            "drag": on["role"] == "Slider"}
    if not fits.get(cmd.verb) or len(name) > 80 or not re.search(r"[^\W\d_]{2}", plain(name)):
        return None
    if not exe or exe in _TERMINALS | _ANYTHING or sealed(exe, title) or any(e["password"] for e in items):
        return None
    if exe in _BROWSERS:
        app, url = _site(items)
    elif any(ADDRESS_BAR.search(e["name"]) for e in items):  # a browser that is not on the list
        return None
    else:
        app, url = exe, ""
    if not app or money(exe, title, url) or exe == "explorer.exe" and title.strip().casefold() in ("run", "chạy"):
        return None
    if any(words.search(plain(name)) for words in (_ANSWERS, _MORE_RISKY, _SHELL)):
        return None
    if any(risky(t) or words.search(plain(t)) for t in (name, title, url, exe) for words in (_SECRET, _CARD_FIELD, _DOORS)):
        return None
    if orders(name) or orders(title) or cmd.verb == "type" and (_flagged([cmd.text]) or cardlike(cmd.text) or _SECRET.search(plain(cmd.text))):
        return None
    does = {"press": f"Press Enter or Space on “{name}”", "type": f"Type in “{name}”"}.get(cmd.verb) or describe(cmd, name)
    return {"app": app, "what": cmd.verb, "name": name, "shown": f"{does} in {app.removesuffix('.exe').capitalize() if app == exe else app}"}


def kept(entry: dict | None, allowed: list[dict]) -> bool:
    """Whether the user always allows this. `entry` comes from keepable, so a forged line in the list matches nothing."""
    return bool(entry) and any(isinstance(a, dict) and all(a.get(k) == entry[k] for k in ("app", "what", "name")) for a in allowed)


def always_asks(cmd: Command) -> bool:
    """What needs a yes even in Turbo: it closes one app or all, and what is not saved is gone."""
    return cmd.verb == "endapp" or cmd.verb == "power" and cmd.options.get("to") in ("shutdown", "restart", "hibernate", "signout")


def unchecked(cmd: Command, why: str, edited: bool = False, line: str = "") -> str:
    """What Turbo still leaves alone although other modes may ask: dangerous commands taken to a terminal by way of the clipboard or a file."""
    if why == _PASTES:
        return "what a paste brings into a terminal can't be checked. Type it instead"
    if edited and why in _TERMINAL_WHY and ("\n" in cmd.text or set(cmd.keys) & {"enter", "return"}):
        return "the line was changed after typing, so I can't check it. Type it again as a whole"
    words = [line, *_words(cmd)]  # `line`: with what was typed before it
    if any(_REGISTRY.search(re.sub(r"[\^`]", "", clean(w))) for w in words):
        return "it changes the registry"
    return "it holds a command that can do damage" if any(dangerous(w) for w in words) else ""


def _words(cmd: Command) -> list[str]:
    return [w for w in (cmd.text, *(v for k, v in cmd.options.items() if k not in ("to", "level", "all"))) if w]


def _flagged(words: list[str]) -> bool:
    return any(a_card(w) or dangerous(w) or _COMMAND_LINE.search(clean(w)) for w in words)


def extra(cmd: Command, verdict: str, why: str, never: str = "") -> tuple[str, str]:
    """The last word on an action from extras.py: as strict as the action itself says, or stricter."""
    words = _words(cmd)
    if hit := barred(never, *words):
        return DENY, f"“{hit}” is on your never-touch list"
    if cmd.verb == "window" and unwanted(cmd.options.get("name", "")):
        return DENY, _SEALED
    if _flagged(words):
        return stricter((verdict, why), (ASK, "it holds what looks like a command line or a card number"))
    return verdict, why
