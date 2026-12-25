"""A newer Sayso: looks once a day, and downloads and installs it when the user says so.

Nothing is downloaded before that. Only the .msi of Sayso's own releases is taken, only from GitHub, and only when its size and
SHA-256 are the ones GitHub tells with the release. Windows Installer does the rest, so no program of ours replaces files."""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
import threading
import unicodedata
from datetime import date
from pathlib import Path

import httpx

URL = "https://api.github.com/repos/zourfr/sayso/releases/latest"
PAGES = "https://github.com/zourfr/sayso/"
FILES = PAGES + "releases/download/"
MOST = 100_000_000  # bytes; Sayso has 14 million
NO_ANSWER = "GitHub didn't answer. Check your internet and try again."


class Failed(Exception):
    """With a sentence for the user."""


def due(last: str) -> bool:
    """One look a day. `last`: the date of the last one, as 2026-12-24, or ""."""
    return last != date.today().isoformat()


def _numbers(version: str) -> list[int]:
    out = [int(n) for n in version.split(".")]
    while out and not out[-1]:  # 0.9 and 0.9.0 are the same
        out.pop()
    return out


def newer(a: str, b: str) -> bool:
    try:
        return _numbers(a) > _numbers(b)
    except ValueError:
        return False


def _notes(body: str) -> str:
    """What is new, as plain text. The release page begins with how to install it, which nobody needs here."""
    text = body.replace("\r\n", "\n").replace("\t", " ")
    text = "".join(c for c in text if c == "\n" or unicodedata.category(c)[0] != "C")
    text = re.split(r"(?mi)^#+ *what[’']?s new\b.*$", text, maxsplit=1)[-1]
    text = re.sub(r"\n +(?![-*] )(?=\S)", " ", text)  # a line that goes on
    text = re.sub(r"\[([^\]\n]*)\]\([^)\n]*\)", r"\1", text)
    text = re.sub(r"(?m)^#+ +|\*\*|`", "", text)
    text = re.sub(r"(?m)^( *)[-*] ", r"\1• ", text).strip()
    return text if len(text) <= 1500 else text[:1500].rsplit("\n", 1)[0].rstrip() + "\n…"


def _ours(url: str, under: str) -> bool:
    return url.startswith(under) and ".." not in url and "%" not in url  # those would let an address that begins rightly lead elsewhere


def _file(assets, version: str) -> dict | None:
    """The .msi of this release with what is needed to check it, or None: then only the page can be opened."""
    for a in assets if isinstance(assets, list) else ():
        sha = re.fullmatch(r"sha256:([0-9a-f]{64})", a.get("digest") or "")
        if (a.get("name") in (f"Sayso-{version}.msi", "Sayso.msi") and a.get("state") == "uploaded" and sha and _ours(a["browser_download_url"], FILES)
                and type(a.get("size")) is int and 0 < a["size"] <= MOST):
            return {"url": a["browser_download_url"], "size": a["size"], "sha256": sha[1]}
    return None


def check(version: str, http=None) -> dict | None:
    """The release that is newer than `version`, or None. Failed when GitHub gives no usable answer."""
    try:
        r = (http or httpx).get(URL, timeout=8, headers={"User-Agent": "Sayso", "Accept": "application/vnd.github+json"})
        if r.status_code in (403, 429):
            raise Failed("GitHub allows only so many looks per hour from one internet connection. Try again in an hour.")
        if r.status_code != 200:
            raise Failed(NO_ANSWER)
        found = r.json()
        new = re.fullmatch(r"v?(\d+(?:\.\d+)*)", found["tag_name"])[1]
        url = found["html_url"]
        if found.get("draft") or found.get("prerelease") or not _ours(url, PAGES):
            raise Failed(NO_ANSWER)
        if not newer(new, version):
            return None
        return {"version": new, "notes": _notes(found.get("body") or ""), "url": url, "file": _file(found.get("assets"), new)}
    except (httpx.HTTPError, OSError, ValueError, KeyError, TypeError, AttributeError):
        raise Failed(NO_ANSWER) from None


def where(folder: Path, version: str) -> Path:
    return folder / "update" / f"Sayso-{version}.msi"


def good(path: Path, file: dict) -> bool:
    """Whether the file on this PC is the one of the release."""
    try:
        if path.stat().st_size != file["size"]:
            return False
        with path.open("rb") as f:
            return hashlib.file_digest(f, "sha256").hexdigest() == file["sha256"]
    except OSError:
        return False


def _github(url: str) -> bool:
    u = httpx.URL(url)
    return u.scheme == "https" and u.port is None and not u.userinfo and (u.host == "github.com" or u.host.endswith(".githubusercontent.com"))


def fetch(file: dict, to: Path, progress, stop: threading.Event, http: httpx.Client | None = None) -> bool:
    """Downloads the file to `to`. False when it was stopped, Failed when it is not the right one. Nothing half stays behind."""
    part = to.with_suffix(".part")
    try:
        to.parent.mkdir(parents=True, exist_ok=True)
        with http or httpx.Client() as http:
            url = file["url"]
            for _ in range(5):  # GitHub sends on to where it keeps its files
                if not _github(url):
                    raise Failed("The download led away from GitHub, so I stopped it.")
                with http.stream("GET", url, timeout=20, headers={"User-Agent": "Sayso", "Accept-Encoding": "identity"}) as r:
                    if r.has_redirect_location:
                        url = str(r.url.join(r.headers["location"]))
                        continue
                    if r.status_code != 200:
                        raise Failed(NO_ANSWER)
                    have, sha = 0, hashlib.sha256()
                    with part.open("wb") as out:
                        for piece in r.iter_bytes(65536):
                            if stop.is_set():
                                return False
                            have += len(piece)
                            if have > file["size"]:
                                break
                            sha.update(piece)
                            out.write(piece)
                            progress(have / file["size"])
                    if have != file["size"] or sha.hexdigest() != file["sha256"]:
                        raise Failed("The download isn't the file that was published, so I deleted it. Try again.")
                    os.replace(part, to)
                    return True
        raise Failed(NO_ANSWER)
    except (httpx.HTTPError, httpx.InvalidURL):
        raise Failed("The download broke off. Check your internet and try again.") from None
    except OSError:
        raise Failed("I couldn't save the download. Check that there's free space and try again.") from None
    finally:
        try:
            part.unlink(missing_ok=True)
        except OSError:
            pass


def tidy(folder: Path, version: str) -> None:
    """Removes downloads that are no longer needed: only files that `fetch` itself made."""
    for f in (folder / "update").glob("Sayso-*"):
        m = re.fullmatch(r"Sayso-([\d.]+)\.(msi|part)", f.name)
        if m and (m[2] == "part" or not newer(m[1], version)):
            try:
                f.unlink()
            except OSError:
                pass


def install(path: Path) -> None:
    """Windows Installer replaces the files and opens the new Sayso. It is started last, when Sayso itself is ending.

    /qb!: Windows' small progress window and its own messages when something is wrong, but no Cancel in the middle."""
    system = Path(os.environ["SystemRoot"]) / "System32"  # also the folder it runs in: Sayso's own would be in use
    subprocess.Popen([str(system / "msiexec.exe"), "/i", str(path), "/qb!", "/norestart"], cwd=system)
