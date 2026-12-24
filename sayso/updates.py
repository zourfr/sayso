"""Whether a newer Sayso is out. It only looks: nothing is downloaded or run, the user opens the release page."""
from __future__ import annotations

import re
import unicodedata
from datetime import date

import httpx

URL = "https://api.github.com/repos/zourfr/sayso/releases/latest"
PAGES = "https://github.com/zourfr/sayso/"


def due(last: str) -> bool:
    """One look a day. `last`: the date of the last one, as 2026-12-24, or ""."""
    return last != date.today().isoformat()


def _numbers(version: str) -> list[int]:
    out = [int(n) for n in version.split(".")]
    while out and not out[-1]:  # 0.9 and 0.9.0 are the same
        out.pop()
    return out


def look(version: str, http=None) -> dict | None:
    """The release that is newer than `version`, or None. Anything that goes wrong is None too."""
    try:
        r = (http or httpx).get(URL, timeout=8, headers={"User-Agent": "Sayso", "Accept": "application/vnd.github+json"})
        if r.status_code != 200:
            return None
        found = r.json()
        new = re.fullmatch(r"v?(\d+(?:\.\d+)*)", found["tag_name"])[1]
        url = found["html_url"]
        # ".." would let an address that begins rightly lead somewhere else
        if found.get("draft") or found.get("prerelease") or not url.startswith(PAGES) or ".." in url or "%" in url:
            return None
        if _numbers(new) <= _numbers(version):
            return None
        notes = (found.get("body") or "").replace("\r\n", "\n").replace("\t", " ")
        notes = "".join(c for c in notes if c == "\n" or unicodedata.category(c)[0] != "C")
        return {"version": new, "notes": notes.strip()[:600], "url": url}
    except (httpx.HTTPError, OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
