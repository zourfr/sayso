"""Jobs on many files at once: tidy a folder, zip and unzip, convert pictures, find big or double files, rename in bulk.

The path rules are those of do_files.py. Nothing is ever overwritten or deleted, and what is made or moved goes into
do_files.JOURNAL, so that one undo takes a whole job back. do_files is imported inside the functions (import circle).
"""
from __future__ import annotations

import contextlib
import ctypes
import hashlib
import os
import re
import shutil
import stat
import time
import zipfile
import zlib
from ctypes import wintypes

from .extras import ALLOW, ASK, DENY, QUOTED, RESULT, Action

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.CreateFileW.restype = wintypes.HANDLE
_k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                             wintypes.DWORD, wintypes.HANDLE]
_k32.CloseHandle.argtypes = [wintypes.HANDLE]

CLOUD = 0x1000 | 0x40000 | 0x400000  # offline or recall: reading it would download it
FRESH = 120  # seconds: a file changed this lately may still be in the making
MOST_FILES, MOST_BYTES = 2000, 2 * 1024**3  # one job
SCAN_SECONDS, SCAN_FILES = 8.0, 60_000
MOST_PICTURES, MOST_PIXELS, MOST_PICTURE_BYTES = 200, 64_000_000, 80 * 1024**2
SMALL = 1_000_000  # bytes of a "smaller" picture
PDF_SIDE = 2500

UNFINISHED = (".crdownload", ".part", ".partial", ".tmp", ".download", ".opdownload")
SHORTCUTS = (".lnk", ".url", ".pif")
KINDS = {
    "Pictures": ".jpg .jpeg .png .gif .bmp .webp .tif .tiff .heic .heif .avif .ico .svg .raw .cr2 .nef .dng .psd",
    "Documents": ".pdf .doc .docx .txt .md .rtf .odt .ods .odp .xls .xlsx .xlsm .csv .ppt .pptx .epub .log .json .xml .htm .html",
    "Videos": ".mp4 .mkv .avi .mov .wmv .webm .m4v .mpg .mpeg .3gp",
    "Music": ".mp3 .wav .flac .m4a .aac .ogg .opus .wma .mid",
    "Archives": ".zip .rar .7z .tar .gz .bz2 .xz .tgz",
    "Installers": ".exe .msi .msix .msixbundle .appx .appxbundle .iso .img",
}
KIND_OF = {ext: kind for kind, exts in KINDS.items() for ext in exts.split()}
PICTURES = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff")
SKIP_DOUBLES = {"node_modules", ".git", "__pycache__", ".venv", "venv"}  # copies in there are meant to be


# ---- shared --------------------------------------------------------------
def _files():
    from . import do_files
    return do_files


def _shown(path: str) -> str:
    f = _files()
    return f.clean(f.disp(path))


def _natural(path: str):
    return [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", os.path.basename(path).casefold())], path


def _s(n: int, word: str = "file") -> str:
    return f"{n} {word}{'s' * (n != 1)}"


def _barred(agent, path: str) -> bool:
    from . import safety
    return bool(safety.barred(getattr(agent, "never", ""), path))


def _stopped(agent) -> bool:
    stop = getattr(agent, "stop", None)
    return bool(stop and stop.is_set())


def _busy(path: str) -> bool:
    """Whether another program has it open. Asks for it alone and lets go at once; nothing is read."""
    handle = _k32.CreateFileW(path, 0x80000000 | 0x10000, 0, None, 3, 0x80, None)  # read+delete, share nothing
    if handle == wintypes.HANDLE(-1).value or handle is None:
        return ctypes.get_last_error() in (32, 33)
    _k32.CloseHandle(handle)
    return False


def _plain_file(name: str, st: os.stat_result) -> bool:
    """A file that may be moved or renamed in bulk, going by its name and listing."""
    f = _files()
    low = name.casefold()
    if not stat.S_ISREG(st.st_mode) or f._is_link(st) or low.startswith("~$") or low.endswith(UNFINISHED + SHORTCUTS):
        return False
    try:
        f._check_name(name)
    except f.Denied:
        return False
    return True


def _made(path: str) -> None:
    """A new file or folder of ours, so that undo sends it to the Recycle Bin."""
    f = _files()
    f.JOURNAL.append(("copy", path, f._snapshot(path)))
    f.remember(path)


def _unused(path: str, taken: set = frozenset()) -> str:
    """This path, or "name (2).ext" and so on when something is there."""
    stem, ext = os.path.splitext(path)
    out, n = path, 1
    while os.path.lexists(out) or os.path.normcase(out) in taken:
        n += 1
        out = f"{stem} ({n}){ext}"
    return out


def _split(text: str, change: bool = False) -> list[str]:
    """"folder" or "a; b; c" as full paths. A name that holds a ";" itself is tried whole first."""
    f = _files()
    one = f.changeable if change else f.locate
    if ";" in text:
        try:
            return [one(text)]
        except f.Denied:
            raise
        except ValueError:
            pass
    parts = [p.strip() for p in text.split(";") if p.strip()]
    if not parts:
        raise ValueError("say which files")
    if len(parts) == 1 and os.path.isdir(f.locate(parts[0])):
        return [f.locate(parts[0])]  # a folder whose files are meant, which may be a main folder
    return list(dict.fromkeys(one(p) for p in parts))


# ---- tidy ----------------------------------------------------------------
def plan_tidy(o: dict, text: str) -> dict:
    f = _files()
    folder = f.folder_at(o["path"])
    own = f.same(os.path.basename(folder))
    there = {f.same(e.name): (e.path, st) for e, st in f._entries(folder)}
    moves, taken, left = [], set(), 0
    for e, st in sorted(f._entries(folder), key=lambda i: _natural(i[0].path)):
        if not _plain_file(e.name, st):
            left += not stat.S_ISDIR(st.st_mode)
            continue
        kind = KIND_OF.get(os.path.splitext(e.name)[1].casefold(), "Other")
        if f.same(kind) == own:
            continue  # it is where it belongs
        if time.time() - st.st_mtime < FRESH or not st.st_file_attributes & CLOUD and _busy(e.path):
            left += 1
            continue
        sub, info = there.get(f.same(kind), (os.path.join(folder, kind), None))
        if info is not None and (not stat.S_ISDIR(info.st_mode) or f._is_link(info)):
            left += 1
            continue
        dst = _unused(os.path.join(sub, e.name), taken)
        if info is None and os.path.lexists(sub):  # there, but hidden
            left += 1
            continue
        if len(moves) >= MOST_FILES:
            left += 1
            continue
        taken.add(os.path.normcase(dst))
        moves.append((e.path, dst, kind))
    if not moves:
        raise ValueError(f"there is nothing to sort in {_shown(folder)!r}")
    return {"path": folder, "moves": moves, "left": left}


def _counts(kinds: list[str]) -> str:
    order = [*KINDS, "Other"]
    return ", ".join(f"{kinds.count(k)} to {k}" for k in order if k in kinds)


def say_tidy(v: dict, doing: bool) -> str:
    moves = v.get("moves")
    if moves is None:
        return f"{'Sorting' if doing else 'Sort'} the files in “{v['path']}” by kind"
    return f"{'Sorting' if doing else 'Sort'} {_s(len(moves))} in {v['path']}: {_counts([m[2] for m in moves])}"


def do_tidy(p: dict, agent) -> str:
    f = _files()
    done, failed = [], 0
    for src, dst, kind in p["moves"]:
        if _stopped(agent):
            break
        if _barred(agent, src):
            failed += 1
            continue
        try:
            sub = os.path.dirname(dst)
            if not os.path.isdir(sub):
                os.mkdir(sub)
                f.JOURNAL.append(("folder", sub, None))
            f._moved(src, f.free(dst))
            done.append(kind)
        except (OSError, ValueError):
            failed += 1
    out = f"sorted {_s(len(done))} in {_shown(p['path'])}: {_counts(done)}" if done else "no file was moved"
    if failed:
        out += f". {_s(failed)} stayed (in use, gone or protected)"
    if p["left"]:
        out += f". {_s(p['left'])} left alone (shortcuts, unfinished, new or open)"
    return out


# ---- zip -----------------------------------------------------------------
def _gather(paths: list[str]) -> list[tuple[str, str, int]]:
    """(full path, name inside the zip, size) of everything that goes in. Hidden things and links stay out."""
    f = _files()
    out, used, total = [], set(), 0

    def add(path: str, name: str, st: os.stat_result) -> None:
        nonlocal total
        if st.st_file_attributes & CLOUD:
            raise ValueError("some of it is only online (OneDrive): zipping would download it")
        stem, ext, n = *os.path.splitext(name), 1
        while name.casefold() in used:
            n += 1
            name = f"{stem} ({n}){ext}"
        used.add(name.casefold())
        total += st.st_size
        out.append((path, name, st.st_size))
        if len(out) > MOST_FILES or total > MOST_BYTES:
            raise ValueError("that is too much to zip (2000 files or 2 GB at most)")

    for top in paths:
        if not os.path.isdir(top):
            add(top, os.path.basename(top), os.stat(top))
            continue
        todo = [(top, os.path.basename(top))]
        while todo:
            folder, inside = todo.pop()
            for e, st in f._entries(folder):
                if f._is_link(st):
                    continue
                if stat.S_ISDIR(st.st_mode):
                    todo.append((e.path, f"{inside}/{e.name}"))
                else:
                    add(e.path, f"{inside}/{e.name}", st)
    return out


def plan_zip(o: dict, text: str) -> dict:
    f = _files()
    items = _split(o["items"])
    name = o["path"].strip()
    if not name.casefold().endswith(".zip"):
        name += ".zip"
    if "/" not in name and "\\" not in name:  # a bare name goes beside the first thing
        name = os.path.join(os.path.dirname(items[0]), name)
        if not any(f._under(name, r[2]) for r in f.roots()):
            name = os.path.join(items[0], os.path.basename(name))
    target = f.locate(name, new=True)
    f.free(target)
    if not os.path.isdir(os.path.dirname(target)):
        raise ValueError("the folder the zip goes into is not there: make that first")
    if any(os.path.isdir(i) and f._under(target, i) for i in items):
        raise ValueError("the zip can't go inside the folder that is zipped")
    if not _gather(items):
        raise ValueError("there is nothing to zip")
    return {"path": target, "items": "; ".join(items), "list": items}


def do_zip(p: dict, agent) -> str:
    files = [x for x in _gather(p["list"]) if not _barred(agent, x[0])]
    target, skipped, whole = p["path"], 0, False
    out = zipfile.ZipFile(target, "x", zipfile.ZIP_DEFLATED, strict_timestamps=False)  # fails if it exists
    try:
        with out:
            for path, name, _ in files:
                if _stopped(agent):
                    raise ValueError("stopped, so no zip was made")
                try:
                    with open(path, "rb"):
                        pass
                except OSError:
                    skipped += 1
                    continue
                out.write(path, name)
        whole = True
    finally:
        if not whole:
            with contextlib.suppress(OSError):
                os.unlink(target)  # our own half-made file
    _made(target)
    return (f"made {_shown(target)} with {_s(len(files) - skipped)} ({_files()._size(os.path.getsize(target))})"
            + (f". {_s(skipped)} couldn't be read and are not in it" if skipped else ""))


# ---- unzip ---------------------------------------------------------------
def _members(archive: str) -> tuple[list, int]:
    """(info, parts) of what would come out, and their size. Denied for anything that could land elsewhere."""
    f = _files()
    out, seen, total, packed = [], set(), 0, 0
    try:
        with zipfile.ZipFile(archive) as z:
            infos = z.infolist()
    except (zipfile.BadZipFile, NotImplementedError, UnicodeDecodeError) as exc:
        raise ValueError("that is not a zip file I can read") from exc
    if len(infos) > 2 * MOST_FILES:
        raise f.Denied("it holds too many files")
    for info in infos:
        name = info.filename.replace("\\", "/")
        parts = [p for p in name.split("/") if p not in ("", ".")]
        if name.startswith("/") or ".." in parts or any(":" in p for p in parts):
            raise f.Denied("it holds a path that leads outside its folder")
        if stat.S_ISLNK(info.external_attr >> 16):
            raise f.Denied("it holds a link, which could lead anywhere")
        if not parts or parts[0] == "__MACOSX" or parts[-1].casefold() in ("desktop.ini", "autorun.inf", ".ds_store"):
            continue
        for part in parts:
            f._check_name(part)
        if info.flag_bits & 1:
            raise ValueError("it is locked with a password: the user opens it themself")
        key = "/".join(parts).casefold()
        if info.is_dir():
            out.append((info, parts))
            continue
        if key in seen:
            raise f.Denied("it holds the same name twice")
        seen.add(key)
        total += info.file_size
        packed += info.compress_size
        out.append((info, parts))
    if len(seen) > MOST_FILES or total > MOST_BYTES:
        raise f.Denied("unpacked it is too big (2000 files or 2 GB at most)")
    if total > 100 * 1024**2 and total > 200 * max(packed, 1):
        raise f.Denied("it unpacks to far more than it holds, like a zip bomb")
    if not seen:
        raise ValueError("there is no file in it")
    return out, total


def plan_unzip(o: dict, text: str) -> dict:
    f = _files()
    archive = f.locate(o["path"])
    if os.path.isdir(archive):
        raise ValueError(f"{_shown(archive)!r} is a folder")
    if os.stat(archive).st_file_attributes & CLOUD:
        raise ValueError("it is only online (OneDrive): unzipping would download it")
    members, total = _members(archive)
    stem = os.path.splitext(os.path.basename(archive))[0].rstrip(" .") or "Unzipped"
    f._check_name(stem)
    target = os.path.join(os.path.dirname(archive), stem)
    if os.path.normcase(target) == os.path.normcase(archive):
        target += " unzipped"
    if total > shutil.disk_usage(os.path.dirname(archive)).free - 200 * 1024**2:
        raise ValueError("there is not enough room on the disk")
    return {"path": archive, "target": _unused(target), "count": sum(not i.is_dir() for i, _ in members)}


def do_unzip(p: dict, agent) -> str:
    archive, target = p["path"], p["target"]
    members, total = _members(archive)
    try:  # the mark "from the internet" goes along, so Windows still warns about what came out
        with open(archive + ":Zone.Identifier", "rb") as mark:
            zone = mark.read(4096)
    except OSError:
        zone = b""
    os.mkdir(target)
    made, written, whole = [], 0, False
    try:
        with zipfile.ZipFile(archive) as z:
            for info, parts in members:
                if _stopped(agent):
                    raise ValueError("stopped, so nothing was unzipped")
                here = target
                for part in parts if info.is_dir() else parts[:-1]:
                    here = os.path.join(here, part)
                    if not os.path.isdir(here):
                        os.mkdir(here)
                        made.append(here)
                if info.is_dir():
                    continue
                path = os.path.join(here, parts[-1])
                with z.open(info) as src, open(path, "xb") as dst:
                    made.append(path)
                    while chunk := src.read(1 << 20):
                        written += len(chunk)
                        if written > total:
                            raise ValueError("it is bigger than it says, so I stopped")
                        dst.write(chunk)
                if zone:
                    with contextlib.suppress(OSError), open(path + ":Zone.Identifier", "wb") as mark:
                        mark.write(zone)
        whole = True
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, EOFError, zlib.error) as exc:
        raise ValueError("the zip is damaged or packed in a way I can't read, so nothing was unzipped") from exc
    finally:
        if not whole:  # only what this run made
            for path in [*reversed(made), target]:
                with contextlib.suppress(OSError):
                    os.rmdir(path) if os.path.isdir(path) else os.unlink(path)
    _made(target)
    return f"unzipped {_s(p['count'])} into {_shown(target)}"


# ---- pictures ------------------------------------------------------------
def _open(path: str):
    """An opened picture whose header passed the limits; nothing is decoded yet."""
    from PIL import Image
    st = os.stat(path)
    if st.st_file_attributes & CLOUD:
        raise ValueError("it is only online (OneDrive)")
    if st.st_size > MOST_PICTURE_BYTES:
        raise ValueError("the file is too big")
    try:
        im = Image.open(path)
        if im.width * im.height > MOST_PIXELS:
            im.close()
            raise ValueError("it has too many pixels")
    except Image.DecompressionBombError as exc:
        raise ValueError("it has too many pixels") from exc
    except (OSError, SyntaxError) as exc:
        raise ValueError("it is not a picture I can read") from exc
    return im


def plan_pictures(o: dict, text: str) -> dict:
    f = _files()
    items = _split(o["items"])
    to = o["to"].strip().casefold()
    if to.isdigit() and not 16 <= int(to) <= 20000:
        raise ValueError("the longest side must be 16 to 20000 pixels")
    if len(items) == 1 and os.path.isdir(items[0]):
        files = [e.path for e, st in f._entries(items[0]) if _plain_file(e.name, st) and e.name.casefold().endswith(PICTURES)]
    else:
        files = items
        if wrong := next((i for i in files if os.path.isdir(i) or not i.casefold().endswith(PICTURES)), None):
            raise ValueError(f"{_shown(wrong)!r} is not a picture I can read (jpg png webp bmp gif tif)")
    if not files:
        raise ValueError("there are no pictures there (jpg png webp bmp gif tif)")
    if len(files) > MOST_PICTURES:
        raise ValueError(f"that is more than {MOST_PICTURES} pictures: give fewer")
    return {"items": "; ".join(items), "list": sorted(files, key=_natural), "to": to,
            "folder": items[0] if os.path.isdir(items[0]) else ""}


def _ready(im, flat: bool):
    """Upright, without anything the camera wrote into it. `flat`: no see-through parts, on white."""
    from PIL import Image, ImageOps
    icc = im.info.get("icc_profile") if im.mode in ("RGB", "RGBA") else None
    out = ImageOps.exif_transpose(im)
    alpha = out.mode in ("RGBA", "LA", "PA") or "transparency" in out.info
    if alpha:
        out = out.convert("RGBA")
        if flat:
            white = Image.new("RGB", out.size, "white")
            white.paste(out, mask=out.getchannel("A"))
            out = white
    elif out.mode not in ("RGB", "L"):
        out = out.convert("RGB")
    out.info = {}
    return out, icc


def _sized(im, side: int):
    from PIL import Image
    ratio = side / max(im.size)
    return im.resize((max(1, round(im.width * ratio)), max(1, round(im.height * ratio))), Image.LANCZOS)


def _save(im, path: str, icc, quality: int = 92) -> None:
    import io
    kind = {"jpg": "JPEG", "jpeg": "JPEG", "png": "PNG", "webp": "WEBP"}[path.rsplit(".", 1)[1].lower()]
    buf = io.BytesIO()
    im.save(buf, kind, **({"icc_profile": icc} if icc else {}), **({} if kind == "PNG" else {"quality": quality}))
    with open(path, "xb") as out:
        out.write(buf.getvalue())


def _convert(src: str, to: str) -> str | None:
    """The new file's path, or None when there is nothing to do."""
    import io
    stem, ext = os.path.splitext(src)
    ext = ext.lower()
    keep = ext if ext in (".jpg", ".jpeg", ".png", ".webp") else ".png"
    with _open(src) as raw:
        if getattr(raw, "n_frames", 1) > 1 and ext in (".gif", ".png", ".webp"):
            raise ValueError("it moves, and I only convert still pictures")
        if to == "smaller" and ext in (".jpg", ".jpeg") and os.path.getsize(src) <= SMALL:
            return None
        if to.isdigit() and max(raw.size) <= int(to):
            return None
        im, icc = _ready(raw, flat=to in ("jpg", "smaller") or keep in (".jpg", ".jpeg") and to not in ("png", "webp"))
        if to in ("jpg", "png", "webp"):
            path = _unused(f"{stem}.{to}")
            _save(im, path, icc)
        elif to == "half":
            path = _unused(f"{stem} (half){keep}")
            _save(_sized(im, max(1, max(im.size) // 2)), path, icc)
        elif to.isdigit():
            path = _unused(f"{stem} ({to}px){keep}")
            _save(_sized(im, int(to)), path, icc)
        else:
            path = _unused(f"{stem} (smaller).jpg")
            if max(im.size) > 3000:
                im = _sized(im, 3000)
            while True:
                buf = io.BytesIO()
                im.save(buf, "JPEG", quality=82, optimize=True, **({"icc_profile": icc} if icc else {}))
                if buf.tell() <= SMALL or max(im.size) <= 600:
                    break
                im = _sized(im, int(max(im.size) * 0.8))
            with open(path, "xb") as out:
                out.write(buf.getvalue())
    return path


def do_pictures(p: dict, agent) -> str:
    files = [x for x in p["list"] if not _barred(agent, x)]
    to = p["to"]
    made, failed, same, stopped = [], [], 0, False
    pdf = ""
    if to == "pdf" and files:
        folder = p["folder"] or os.path.dirname(files[0])
        base = os.path.basename(p["folder"]) if p["folder"] else os.path.splitext(os.path.basename(files[0]))[0]
        pdf = _unused(os.path.join(folder, f"{base}.pdf"))
    pages = 0
    try:
        for src in files:
            if _stopped(agent):
                stopped = True
                break
            try:
                if pdf:
                    with _open(src) as raw:
                        im, _ = _ready(raw, flat=True)
                        if max(im.size) > PDF_SIDE:
                            im = _sized(im, PDF_SIDE)
                        if not pages:
                            open(pdf, "xb").close()  # claims the name: nothing else is overwritten
                        im.save(pdf, "PDF", resolution=150, append=bool(pages))
                        pages += 1
                elif path := _convert(src, to):
                    _made(path)
                    made.append(path)
                else:
                    same += 1
            except (OSError, ValueError, SyntaxError, MemoryError) as exc:
                failed.append(f"{_files().clean(os.path.basename(src))} ({getattr(exc, 'strerror', None) or exc})")
    finally:
        if pdf and os.path.exists(pdf):
            if pages:
                _made(pdf)
            else:
                os.unlink(pdf)
    if pdf and pages:
        out = f"made {_shown(pdf)} with {_s(pages, 'page')}"
    elif made:
        out = f"made {_s(len(made), 'new picture')} beside the originals: " + ", ".join(
            _files().clean(os.path.basename(x)) for x in made[:4]) + (f" and {len(made) - 4} more" if len(made) > 4 else "")
    else:
        out = "no new file was made"
    if same:
        out += f". {same} already small enough"
    if failed:
        out += f". {len(failed)} skipped: " + "; ".join(failed[:3])
    return out + (". Stopped before the end" if stopped else "")


def say_pictures(v: dict, doing: bool) -> str:
    n, to = len(v.get("list", [])), v.get("to", "")
    what = _s(n, "picture") if n else f"the pictures in “{v['items']}”"
    if to == "pdf":
        return f"{'Putting' if doing else 'Put'} {what} into one PDF"
    how = {"half": "at half the size", "smaller": "as smaller jpg files"}.get(to) or (
        f"at most {to} pixels long" if to.isdigit() else f"as {to}")
    return f"{'Making' if doing else 'Make'} copies of {what} {how}"


# ---- looking for big and double files ------------------------------------
def _scan(tops: list[str], skip: set = frozenset(), end: float = 0.0) -> tuple[list[tuple[str, os.stat_result]], bool]:
    """Every file on this PC below these folders, and whether all of it was looked at. Nothing is opened."""
    f = _files()
    end = end or time.monotonic() + SCAN_SECONDS
    out, todo, done, i = [], list(tops), set(), 0
    while i < len(todo):
        folder, i = todo[i], i + 1
        if os.path.normcase(folder) in done:
            continue
        done.add(os.path.normcase(folder))
        if time.monotonic() > end or len(out) >= SCAN_FILES:
            return out, False
        for e, st in f._entries(folder):
            if f._is_link(st):
                continue
            if stat.S_ISDIR(st.st_mode):
                if not st.st_file_attributes & (0x40000 | 0x400000) and e.name.casefold() not in skip:
                    todo.append(e.path)
            elif not st.st_file_attributes & CLOUD:
                out.append((e.path, st))
    return out, True


def plan_look(o: dict, text: str) -> dict:
    return {"folder": _files().folder_at(o["folder"])} if "folder" in o else {}


def _tops(p: dict) -> list[str]:
    return [p["folder"]] if "folder" in p else [r[2] for r in _files().roots()]


def do_bigfiles(p: dict, agent) -> str:
    f = _files()
    files, all_of_it = _scan(_tops(p))
    rows = sorted((x for x in files if not _barred(agent, x[0])), key=lambda x: -x[1].st_size)[:15]
    if not rows:
        return "there are no files there"
    out = ["the biggest files, biggest first" + ("" if all_of_it else " (I stopped early, there may be bigger ones)") + ":"]
    used = len(out[0])
    f.SEEN.clear()
    for path, st in rows:
        line = f"{f._size(st.st_size)}  {_shown(path)}"
        if used + len(line) + 3 > RESULT - 30:
            out.append(f"and {len(rows) - len(out) + 1} more")
            break
        used += len(line) + 3
        out.append(line)
        f.remember(path)
    return "\n".join(out)


def _digest(path: str, end: float, most: int = 0) -> bytes | None:
    """None when time ran out or it can't be read."""
    h = hashlib.sha256()
    try:
        with open(path, "rb") as fh:
            while chunk := fh.read(65536 if most else 1 << 20):
                h.update(chunk)
                if most:
                    break
                if time.monotonic() > end:
                    return None
    except OSError:
        return None
    return h.digest()


def _doubles(tops: list[str], agent) -> tuple[list[tuple[int, list[str]]], bool]:
    """(size, paths) of identical files, most wasted space first."""
    end = time.monotonic() + SCAN_SECONDS
    files, all_of_it = _scan(tops, SKIP_DOUBLES, end - SCAN_SECONDS / 2)
    end = time.monotonic() + SCAN_SECONDS / 2 if not all_of_it else end
    sizes: dict[int, list[str]] = {}
    for path, st in files:
        if st.st_size >= 1024 and not _barred(agent, path):
            sizes.setdefault(st.st_size, []).append(path)
    groups = []
    for size, paths in sorted(((s, p) for s, p in sizes.items() if len(p) > 1), key=lambda i: -i[0] * (len(i[1]) - 1)):
        if time.monotonic() > end:
            all_of_it = False
            break
        heads: dict[bytes, list[str]] = {}
        for path in paths:
            if d := _digest(path, end, 1):
                heads.setdefault(d, []).append(path)
        for near in heads.values():
            if len(near) < 2:
                continue
            whole: dict[bytes, list[str]] = {}
            for path in near:
                if time.monotonic() > end or not (d := _digest(path, end)):
                    all_of_it = all_of_it and time.monotonic() <= end
                    continue
                whole.setdefault(d, []).append(path)
            for same in whole.values():
                real = {}
                for path in same:  # two names of one file take no extra space
                    with contextlib.suppress(OSError):
                        st = os.stat(path)
                        real.setdefault((st.st_dev, st.st_ino), path)
                if len(real) > 1:
                    groups.append((size, sorted(real.values(), key=lambda x: (len(x), x.casefold()))))
    return sorted(groups, key=lambda g: -g[0] * (len(g[1]) - 1)), all_of_it


def do_duplicates(p: dict, agent) -> str:
    f = _files()
    groups, all_of_it = _doubles(_tops(p), agent)
    early = "" if all_of_it else " (I stopped early, there may be more: name a folder)"
    if not groups:
        return "no identical files found" + early
    wasted = sum(size * (len(paths) - 1) for size, paths in groups)
    out = [f"{_s(len(groups), 'group')} of identical files, {f._size(wasted)} taken by the extra copies{early}. Nothing was deleted:"]
    used, shown = len(out[0]), 0
    f.SEEN.clear()
    for size, paths in groups:
        line = f"{len(paths)} x {f._size(size)}: " + " = ".join(_shown(x) for x in paths[:4]) + (
            f" and {len(paths) - 4} more" if len(paths) > 4 else "")
        if used + len(line) + 3 > RESULT - 40:
            break
        used, shown = used + len(line) + 3, shown + 1
        out.append(line)
        for path in paths[:4]:
            f.remember(path)
    if len(groups) > shown:
        out.append(f"and {len(groups) - shown} more groups")
    return "\n".join(out)


# ---- rename many ---------------------------------------------------------
def _date(path: str, st: os.stat_result) -> str:
    """The day the photo was taken, or else the day the file was last changed."""
    if path.casefold().endswith(PICTURES) and not st.st_file_attributes & CLOUD:
        with contextlib.suppress(OSError, ValueError, SyntaxError, KeyError):
            with _open(path) as im:
                exif = im.getexif()
                taken = str(exif.get_ifd(0x8769).get(36867) or "")
            if m := re.match(r"((?:19|20)\d\d):(\d\d):(\d\d)", taken):
                return "-".join(m.groups())
    return _files()._day(st.st_mtime)


def plan_renameall(o: dict, text: str) -> dict:
    f = _files()
    items = _split(o["items"], change=True)
    pattern = o["pattern"].strip()
    if not re.search(r"\{(n|name|date)\}", pattern):
        raise ValueError("the pattern needs {n}, {name} or {date}")
    if re.search(r"[{}]", re.sub(r"\{(n|name|date)\}", "", pattern)) or "/" in pattern or "\\" in pattern:
        raise ValueError("the pattern may hold {n}, {name}, {date} and ordinary letters, no folders")
    if len(items) == 1 and os.path.isdir(items[0]):
        files = [e.path for e, st in f._entries(items[0]) if _plain_file(e.name, st)
                 and (st.st_file_attributes & CLOUD or not _busy(e.path))]
    else:
        if any(os.path.isdir(i) for i in items):
            raise ValueError("give one folder, or files only")
        files = items
        if wrong := next((i for i in files if i.casefold().endswith(UNFINISHED + SHORTCUTS)), None):
            raise ValueError(f"{_shown(wrong)!r} is a shortcut or not finished, so it keeps its name")
    if not files:
        raise ValueError("there are no files to rename there")
    if len(files) > MOST_FILES:
        raise ValueError(f"that is more than {MOST_FILES} files")
    files = sorted(files, key=lambda x: (os.path.normcase(os.path.dirname(x)), _natural(x)))
    width, moving = max(3, len(str(len(files)))), {os.path.normcase(x) for x in files}
    moves, taken = [], set()
    for i, src in enumerate(files, 1):
        stem, ext = os.path.splitext(os.path.basename(src))
        values = {"n": str(i).zfill(width), "name": stem}
        if "{date}" in pattern:
            values["date"] = _date(src, os.stat(src))
        name = re.sub(r"\{(n|name|date)\}", lambda m: values[m[1]], pattern)
        if ext and name.casefold().endswith(ext.casefold()):
            name = name[:-len(ext)]
        name = name.strip() + ext
        f._check_name(name)
        if len(name) > 255 or name == ext:
            raise ValueError("the new names would be empty or too long")
        folder = os.path.dirname(src)
        dst, n = os.path.join(folder, name), 1
        # a name that another of these files is about to leave counts as free
        while os.path.normcase(dst) in taken or os.path.lexists(dst) and os.path.normcase(dst) not in moving:
            n += 1
            dst = os.path.join(folder, f"{os.path.splitext(name)[0]} ({n}){ext}")
        taken.add(os.path.normcase(dst))
        if dst != src:
            moves.append((src, dst))
    if not moves:
        raise ValueError("they already have those names")
    return {"items": "; ".join(items), "pattern": pattern, "moves": moves}


def say_renameall(v: dict, doing: bool) -> str:
    f = _files()
    moves = v.get("moves")
    if not moves:
        return f"{'Renaming' if doing else 'Rename'} the files in “{v['items']}” to “{v['pattern']}”"
    src, dst = moves[0]
    return (f"{'Renaming' if doing else 'Rename'} {_s(len(moves))}, for example "
            f"“{f.visible(os.path.basename(src))}” to “{f.visible(os.path.basename(dst))}”")


def do_renameall(p: dict, agent) -> str:
    f = _files()
    todo = [(s, d) for s, d in p["moves"] if not _barred(agent, s)]
    failed, done, parked = len(p["moves"]) - len(todo), 0, {}  # set aside: where it is now, and its old name
    while todo and not _stopped(agent):
        later = []
        for src, dst in todo:
            if os.path.lexists(dst) and os.path.normcase(src) != os.path.normcase(dst):
                later.append((src, dst))
                continue
            try:
                f._moved(src, dst)
                done += 1
            except (OSError, ValueError):
                failed += 1
        if len(later) == len(todo):  # names that swap places, or one that stayed in the way
            waiting = {os.path.normcase(s) for s, _ in later}
            pick = next((i for i, (s, d) in enumerate(later) if os.path.normcase(d) in waiting and s not in parked), None)
            if pick is None:
                failed += len(later)
                todo = later
                break
            src, dst = later[pick]
            aside = _unused(os.path.join(os.path.dirname(src), "renaming " + os.path.basename(src)))
            try:
                f._moved(src, aside)
                later[pick] = (aside, dst)
                parked[aside] = src
            except (OSError, ValueError):
                del later[pick]
                failed += 1
        todo = later
    for src, dst in todo:  # stopped halfway: nothing keeps a name it had only for a moment
        for name in (dst, parked.get(src, "")) if src in parked else ():
            if name and not os.path.lexists(name):
                try:
                    f._moved(src, name)
                    break
                except (OSError, ValueError):
                    continue
    return f"renamed {_s(done)}" + (f". {failed} kept their name (in use, gone or protected)" if failed else "")


# ---- the actions ---------------------------------------------------------
def _action(verb: str, form: str, help: str, plan, verdict: tuple[str, str], words, run) -> Action:
    """Like do_files.action, but the plan is made once per command: what runs is what the sentence counted."""
    def planned(cmd) -> dict:
        if getattr(cmd, "bulk", None) is None:
            try:
                cmd.bulk = plan(cmd.options, cmd.text)
            except OSError as exc:
                raise ValueError(f"it failed: {exc.strerror or exc}") from exc
        return cmd.bulk

    def say(cmd, doing: bool) -> str:
        f = _files()
        try:
            values = planned(cmd)
        except ValueError:
            values = cmd.options  # check() says what is wrong with it
        return words({k: f.visible(f.disp(v)) if k in ("path", "folder") else f.visible(v) if isinstance(v, str) else v
                      for k, v in values.items()}, doing)

    def check(cmd) -> tuple[str, str]:
        try:
            values = planned(cmd)
        except _files().Denied as exc:
            return DENY, str(exc)
        cmd.options.update({k: values[k] for k in cmd.options if isinstance(values.get(k), str)})
        return verdict

    def go(cmd, agent) -> str:
        try:
            return run(planned(cmd), agent)
        except OSError as exc:
            raise ValueError(f"it failed: {exc.strerror or exc}") from exc

    return Action(verb, form, help, say, check, go)


def _q(name: str) -> str:
    return QUOTED.format(name)


def _say_look(what: str, doing_what: str):
    return lambda v, doing: f"{doing_what if doing else what} in " + (f"“{v['folder']}”" if v.get("folder") else "your folders")


_FINE = (ALLOW, "")

ACTIONS = [
    _action("tidy", _q("path"), 'tidy "Downloads"             sort its loose files into subfolders by kind', plan_tidy,
            (ASK, "it moves many of your files"), say_tidy, do_tidy),
    _action("zip", _q("path") + r"\s+" + _q("items"), 'zip "a.zip" "folder; file"   pack them', plan_zip, _FINE,
            lambda v, d: f"{'Zipping' if d else 'Zip'} “{v['items']}” into “{v['path']}”", do_zip),
    _action("unzip", _q("path"), 'unzip "Downloads/a.zip"      into a new folder', plan_unzip, _FINE,
            lambda v, d: f"{'Unzipping' if d else 'Unzip'} “{v['path']}” into a new folder", do_unzip),
    _action("pictures", _q("items") + r'\s+(?P<q>"?)(?P<to>jpg|png|webp|pdf|half|smaller|\d{2,5})(?P=q)',
            'pictures "folder; a.png" jpg new copies: jpg png webp pdf half smaller 1600', plan_pictures, _FINE,
            say_pictures, do_pictures),
    # "|verb" in the form also lets the verb stand alone
    _action("bigfiles", _q("folder") + "|bigfiles", 'bigfiles "Downloads"         biggest files; folder optional',
            plan_look, _FINE, _say_look("Look for the biggest files", "Looking for the biggest files"), do_bigfiles),
    _action("duplicates", _q("folder") + "|duplicates", 'duplicates "Pictures"        identical files; folder optional',
            plan_look, _FINE, _say_look("Look for identical files", "Looking for identical files"), do_duplicates),
    _action("renameall", _q("items") + r"\s+" + _q("pattern"), 'renameall "folder" "Trip {n}" also {name} {date}',
            plan_renameall, (ASK, "it changes the names of many files"), say_renameall, do_renameall),
]
RULES: list[str] = []


# ---- everyday sentences --------------------------------------------------
_F = r"(?P<f>downloads|documents|desktop|pictures|music|videos)"
_MINE = r"(?:(?:my|the)\s+)?"
_IN = rf"(?:\s+(?:in|inside|on)\s+{_MINE}{_F}(?:\s+folder)?)?"


def _line(verb: str, *parts: str) -> str:
    return " ".join([verb, *('"' + p.replace("\\", "\\\\").replace('"', '\\"') + '"' for p in parts)])


def _where(name: str, folder: str | None, is_dir: bool) -> str | None:
    """"Folder/name" when it is right there in one of the user's folders. Looks up, never searches."""
    f = _files()
    hits = []
    for root, _, real in f.roots():
        if folder and root.casefold() != folder.casefold():
            continue
        path = os.path.join(real, name)
        if os.path.isdir(path) if is_dir else os.path.isfile(path):
            hits.append(f"{root}/{name}")
    return hits[0] if len(hits) == 1 else None


def plain(text: str) -> str | None:
    """One command line for a sentence that can only mean that, without a model; otherwise None."""
    t = " ".join(text.split()).replace("’", "'").rstrip(" .!?")
    t = re.sub(r"^(?:(?:please|hey sayso,?|sayso,?|can you|could you)\s+)+", "", t, flags=re.I)
    t = re.sub(r"(?:,?\s+(?:please|for me|thanks|thank you|now))+$", "", t, flags=re.I)

    def m(pattern: str):
        return re.fullmatch(pattern, t, re.I)

    if hit := (m(rf"(?:tidy(?:\s+up)?|clean(?:\s+up)?|organi[sz]e|sort(?:\s+out)?)\s+{_MINE}{_F}(?P<folder>\s+folder)?")
               or m(rf"(?:tidy(?:\s+up)?|clean\s+up|organi[sz]e|sort(?:\s+out)?)\s+{_MINE}(?P<folder>files)\s+(?:in|on)\s+{_MINE}{_F}(?:\s+folder)?")):
        # "clean up my desktop" may well mean the open windows
        if hit["f"].casefold() == "desktop" and not hit["folder"] and not re.match(r"organi|sort", t, re.I):
            return None
        return _line("tidy", hit["f"].capitalize())
    big = r"(?:biggest|largest)\s+files"
    if hit := (m(rf"(?:what(?:'s|\s+is)\s+)(?:taking|using)\s+up\s+(?:all\s+)?(?:(?:my|the)\s+)?(?:disk\s+)?(?:space|storage)"
                 rf"(?:\s+on\s+(?:my|this|the)\s+(?:pc|computer|laptop|disk|drive))?{_IN}")
               or m(rf"(?:(?:show|find|list)(?:\s+me)?|what\s+are)\s+{_MINE}{big}{_IN}")):
        return _line("bigfiles", hit["f"].capitalize()) if hit["f"] else "bigfiles"
    if hit := m(rf"(?:find|show|list|check\s+for|look\s+for)(?:\s+me)?\s+{_MINE}(?:duplicate[d]?|identical)\s+"
                rf"(?P<what>files|photos|pictures){_IN}"):
        folder = hit["f"] or ("pictures" if hit["what"].casefold() != "files" else "")
        return _line("duplicates", folder.capitalize()) if folder else "duplicates"
    name = r"(?P<name>[^\\/:*?\"<>|,;]{1,60}?)"
    if hit := m(rf"zip(?:\s+up)?\s+{_MINE}{name}\s+folder{_IN}"):
        if re.fullmatch(rf"{_F}|this|that|a|new", hit["name"], re.I):
            return None
        if path := _where(hit["name"], hit["f"], True):
            real = os.path.basename(path)
            return _line("zip", f"{path}.zip", path) if real else None
        return None
    if hit := m(rf"(?:unzip|extract|unpack)\s+{_MINE}{name[:-2]}?\.zip){_IN}"):
        path = _where(hit["name"], hit["f"], False)
        return _line("unzip", path) if path else None
    return None
