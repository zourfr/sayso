"""The API keys, kept in Windows Credential Manager."""
from __future__ import annotations

import ctypes
import os
from ctypes import wintypes

NAME = "Sayso Gemini API key"
CHATGPT = "Sayso ChatGPT sign-in"  # in pieces, see chatgpt.py
NAMES = {"gemini": NAME, "groq": "Sayso Groq API key", "openrouter": "Sayso OpenRouter API key"}
_api = ctypes.WinDLL("advapi32", use_last_error=True)


class _Credential(ctypes.Structure):
    _fields_ = [("flags", wintypes.DWORD), ("type", wintypes.DWORD), ("name", wintypes.LPWSTR),
                ("comment", wintypes.LPWSTR), ("written", wintypes.FILETIME), ("size", wintypes.DWORD),
                ("blob", ctypes.POINTER(ctypes.c_char)), ("persist", wintypes.DWORD), ("count", wintypes.DWORD),
                ("attributes", ctypes.c_void_p), ("alias", wintypes.LPWSTR), ("user", wintypes.LPWSTR)]


_api.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                           ctypes.POINTER(ctypes.POINTER(_Credential))]
_api.CredWriteW.argtypes = [ctypes.POINTER(_Credential), wintypes.DWORD]
_api.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
_api.CredFree.argtypes = [ctypes.c_void_p]


def place(key: str) -> str:
    """Where a key is kept, by its short id. The ids "gemini", "groq" and "openrouter" are from older versions."""
    return NAMES.get(key) or f"Sayso key {key}"


def load(name: str = NAME) -> str:
    if name == NAME and os.environ.get("GEMINI_API_KEY"):
        return os.environ["GEMINI_API_KEY"].strip()
    found = ctypes.POINTER(_Credential)()
    if not _api.CredReadW(name, 1, 0, ctypes.byref(found)):
        return ""
    try:
        return ctypes.string_at(found.contents.blob, found.contents.size).decode("utf-16-le")
    finally:
        _api.CredFree(found)


def save(key: str, name: str = NAME) -> None:
    data = key.encode("utf-16-le")
    blob = ctypes.create_string_buffer(data, len(data))
    entry = _Credential(type=1, name=name, size=len(data), blob=ctypes.cast(blob, ctypes.POINTER(ctypes.c_char)),
                        persist=2, user="sayso")
    if not _api.CredWriteW(ctypes.byref(entry), 0):
        raise OSError(f"Windows could not save the key (error {ctypes.get_last_error()}).")


def delete(name: str = NAME) -> None:
    _api.CredDeleteW(name, 1, 0)
