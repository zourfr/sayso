"""Sign in with ChatGPT: the user's own plan does the thinking, over OpenAI's documented route for apps that run on the user's PC.

https://developers.openai.com/siwc/token-sharing-open-source, read on 24 December 2026. The sign-in happens in the user's browser.
Sayso never sees the password. The renewable token is in Windows Credential Manager, the short one only in memory.
"""
from __future__ import annotations

import base64
import functools
import hashlib
import json
import re
import secrets
import socket
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable, Iterator
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
from PIL import Image

from . import vault
from .commands import whole_lines
from .model import LAST_SILENCE, OVERLOADED, RISK, SYSTEM, Gemini, ModelError, _how_long, _resting, _told, jpeg, refused, used_up

AUTH, API = "https://auth.openai.com", "https://api.openai.com/v1"
NAME = vault.CHATGPT
USAGE = "https://chatgpt.com/settings/usage"
PORT, BACK = 1455, "/auth/callback"
PLAN = "chatgpt.tokens.use.direct"
SCOPES = f"openid profile email offline_access resource.invoke {PLAN}"
_CHUNK = 1200  # letters. Windows keeps at most 2560 bytes in one entry, two for each letter
_ENDED = {"invalid_grant", "invalid_refresh_token", "token_expired", "refresh_token_expired", "refresh_token_invalidated", "refresh_token_reused"}
_AGAIN = "Your ChatGPT sign-in has ended. Sign in again in Settings, under Connectors."
_GONE = "I can't reach OpenAI. Check your internet connection, then try again."
_KNOWN = ("gpt-6.1-sol",)  # from OpenAI's own example, for when the list could not be read
EMPTY = 1800  # seconds until a used-up plan is asked again; OpenAI does not say when it is full
_SMALL = re.compile(r"mini|nano|lite|fast|instant|luna", re.I)
_PAGE = """<!doctype html><meta charset="utf-8"><title>Sayso</title><body style="font:18px Segoe UI,sans-serif;display:grid;place-items:center;height:90vh">
<p>You can close this tab and go back to Sayso.</p>"""


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _signed(token: str, keys: list[dict]) -> dict:
    """What an ID token says, once its RS256 signature fits one of OpenAI's keys. Raises ValueError otherwise."""
    head, body, mark = token.split(".")
    kind = json.loads(_unb64(head))
    if kind.get("alg") != "RS256":
        raise ValueError("another kind of signature")
    signature = _unb64(mark)
    digest = hashlib.sha256(f"{head}.{body}".encode()).digest()
    for key in keys:
        if key.get("kty") != "RSA" or kind.get("kid") and key.get("kid") != kind["kid"]:
            continue
        n, e = (int.from_bytes(_unb64(key[k]), "big") for k in "ne")
        size = (n.bit_length() + 7) // 8
        want = b"\0\1" + b"\xff" * (size - 54) + b"\0" + bytes.fromhex("3031300d060960864801650304020105000420") + digest
        if size >= 256 and len(signature) == size and secrets.compare_digest(pow(int.from_bytes(signature, "big"), e, n).to_bytes(size, "big"), want):
            return json.loads(_unb64(body))
    raise ValueError("the signature does not fit")


class _Door(ThreadingHTTPServer):
    """Waits on this PC for the browser to come back from OpenAI. Only the answer to this very sign-in counts."""
    daemon_threads, allow_reuse_address = True, False

    def __init__(self, port: int, state: str) -> None:
        self.state, self.answer = state, None
        super().__init__(("127.0.0.1", port), _Back)
        self.timeout = 0.2

    def server_bind(self) -> None:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):  # no other program may listen on the same port
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def handle_error(self, request, client_address) -> None:
        pass  # a browser that hung up


class _Back(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *_) -> None:
        pass  # the address holds the code

    def do_GET(self) -> None:
        at = urlsplit(self.path)
        said = {k: v[0] for k, v in parse_qs(at.query).items()}
        mine = at.path == BACK and secrets.compare_digest(said.get("state", "").encode(), self.server.state.encode())
        page = _PAGE.encode() if mine else b""
        self.send_response(200 if mine else 404)
        for name, value in (("content-type", "text/html; charset=utf-8"), ("content-length", str(len(page))), ("referrer-policy", "no-referrer"),
                            ("cache-control", "no-store")):
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(page)
        if mine and not self.server.answer:
            self.server.answer = said


class Login:
    """One ChatGPT sign-in. `who` is what stays after signing out: which app registration and which PC this is."""

    def __init__(self, name: str = NAME, auth: str = AUTH, api: str = API) -> None:
        self.name, self.auth, self.api = name, auth, api
        self.lock = threading.RLock()
        self._access, self._until = "", 0.0
        self.who = self._read(name) or {}
        self._renew = (self._read(f"{name} token") or {}).get("refresh", "")

    @functools.cached_property
    def http(self) -> httpx.Client:
        return httpx.Client(timeout=httpx.Timeout(20, connect=10))  # slow to make, so only when it is needed

    # -- Windows Credential Manager
    @staticmethod
    def _read(name: str) -> dict | None:
        text, n = "", 1
        while part := vault.load(f"{name} {n}"):
            text, n = text + part, n + 1
        try:
            return json.loads(text) if text else None
        except ValueError:  # half written
            return None

    @staticmethod
    def _write(name: str, what: dict | None) -> None:
        text = json.dumps(what) if what else ""
        parts = [text[i:i + _CHUNK] for i in range(0, len(text), _CHUNK)]
        for n, part in enumerate(parts, 1):
            vault.save(part, f"{name} {n}")
        n = len(parts) + 1
        while vault.load(f"{name} {n}"):  # left from a longer one
            vault.delete(f"{name} {n}")
            n += 1

    def _forget_token(self) -> None:
        self._access, self._until, self._renew = "", 0.0, ""
        self._write(f"{self.name} token", None)

    # -- how it stands
    def __bool__(self) -> bool:
        return bool(self._renew)

    @property
    def id(self) -> str:
        """Not a secret, and the same after signing in again."""
        return self.who.get("client_id", "")

    @property
    def email(self) -> str:
        return self.who.get("email", "")

    @property
    def models(self) -> list[dict]:
        return self.who.get("models") or [{"slug": m, "name": m} for m in _KNOWN]

    # -- signing in and out
    def _config(self) -> dict:
        r = self.http.get(f"{self.auth}/.well-known/openid-configuration")
        r.raise_for_status()
        found = r.json()
        for name in ("jwks_uri", "revocation_endpoint"):
            at, mine = urlsplit(found[name]), urlsplit(self.auth)
            if at.scheme != mine.scheme or at.netloc != mine.netloc and not at.netloc.endswith(".openai.com"):
                raise ValueError("an address that is not OpenAI's")
        return found

    def _door(self, state: str) -> _Door:
        try:
            return _Door(PORT, state)
        except OSError:
            if self.id:  # only the first sign-in has to use the usual port
                return _Door(0, state)
            raise ModelError(f"Another program is using port {PORT}, which the ChatGPT sign-in needs. Close it, then try again.") from None

    def sign_in(self, open_browser: Callable[[str], None], stop: threading.Event | None = None, timeout: float = 300) -> str:
        """Opens OpenAI's own page and waits for the user. Returns the account's email address, or raises ModelError in plain words."""
        host = self.who.get("host") or f"urn:uuid:{uuid.uuid4()}"
        if not self.who.get("host"):
            self.who = {**self.who, "host": host}
            self._write(self.name, self.who)
        client = self.id
        state, nonce, proof = (secrets.token_urlsafe(48) for _ in range(3))
        door = self._door(state)
        back = f"http://127.0.0.1:{door.server_port}{BACK}"
        try:
            open_browser(f"{self.auth}/api/accounts/authorize?" + urlencode({
                "client_id": client or "dynamic_agent_client", **({} if client else {"agent_name_hint": "Sayso"}),
                "ext_agent_host_id": host, "response_type": "code", "redirect_uri": back, "scope": SCOPES, "resource": API, "state": state, "nonce": nonce,
                "code_challenge_method": "S256", "code_challenge": _b64(hashlib.sha256(proof.encode()).digest()),
                **({"prompt": "consent"} if client and self.who.get("declined") else {})}))
            end = time.monotonic() + timeout
            while not door.answer:
                if stop and stop.is_set():
                    raise ModelError("The ChatGPT sign-in was cancelled.")
                if time.monotonic() > end:
                    raise ModelError("The ChatGPT sign-in took too long. Try again.")
                door.handle_request()
            said = door.answer
        finally:
            door.server_close()
        if said.get("error"):
            if said["error"] == "access_denied":
                if client:
                    self._know(declined=True)
                raise ModelError("You didn't allow it, so nothing was connected. You can try again any time.")
            raise ModelError("OpenAI could not finish the sign-in. Try again.")
        issued = said.get("client_id") or client
        if not said.get("code") or not issued or client and issued != client:
            raise ModelError("OpenAI's answer was not complete, so nothing was connected. Try again.")
        return self._finish(issued, said["code"], proof, back, nonce)

    def _finish(self, client: str, code: str, proof: str, back: str, nonce: str) -> str:
        wrong = "I couldn't be sure that the answer came from OpenAI, so nothing was connected. Try again."
        try:
            r = self.http.post(f"{self.auth}/api/accounts/oauth/token", data={
                "grant_type": "authorization_code", "client_id": client, "code": code, "code_verifier": proof, "redirect_uri": back, "resource": API})
            if r.status_code != 200:
                raise ModelError("OpenAI could not finish the sign-in. Try again.")
            got, config = r.json(), self._config()
            keys = self.http.get(config["jwks_uri"])
            keys.raise_for_status()
            claims = _signed(got["id_token"], keys.json()["keys"])
            meant = claims["aud"] if isinstance(claims["aud"], list) else [claims["aud"]]
            if claims["iss"] != self.auth or client not in meant or claims["exp"] < time.time() - 60 or claims["nonce"] != nonce or not claims["sub"]:
                raise ValueError("made for somebody else")
        except httpx.TransportError:
            raise ModelError(_GONE, 2) from None
        except (ValueError, KeyError, TypeError, AttributeError, httpx.HTTPError):  # `from None`: nothing of the answer may get into the log
            raise ModelError(wrong) from None
        with self.lock:
            if self.who.get("sub") not in (None, claims["sub"]):  # an app registration belongs to one account
                self.who = {"host": self.who["host"]}
                self._forget_token()
                self._write(self.name, self.who)
                raise ModelError("That is another ChatGPT account than last time. Sign in once more to use it.")
            allowed = PLAN in got.get("scope", "").split() and got.get("access_token") and got.get("refresh_token")
            self._know(client_id=client, sub=claims["sub"], email=str(claims.get("email", ""))[:200], declined=not allowed)
            if not allowed:
                raise ModelError("You're signed in, but Sayso may not use your ChatGPT plan yet. Sign in again and allow it.")
            self._keep(got)
        for told in (_resting, _told):  # what went wrong before does not count any more
            for k in [k for k in told if k[:2] == (self.api, hash(self.id))]:
                del told[k]
        try:
            self.catalog()
        except ModelError:
            pass  # asked again by check()
        return self.email

    def _know(self, **more) -> None:
        with self.lock:
            self.who = {**self.who, **more}
            self._write(self.name, self.who)

    def _keep(self, got: dict) -> None:
        """The renewable token works once, so the new one is saved before anything else happens."""
        self._access, self._until = got["access_token"], time.monotonic() + float(got.get("expires_in") or 3600)
        if got.get("refresh_token"):
            self._renew = got["refresh_token"]
            self._write(f"{self.name} token", {"refresh": self._renew})

    def sign_out(self) -> bool:
        """False when OpenAI could not be told. The sign-in is gone from this PC either way."""
        with self.lock:
            told = not self._renew
            for wait in (0, 0.5, 1.5):
                if told:
                    break
                time.sleep(wait)
                try:
                    told = self.http.post(self._config()["revocation_endpoint"], timeout=8, data={
                        "token": self._renew, "token_type_hint": "refresh_token", "client_id": self.id}).status_code == 200
                except (httpx.HTTPError, ValueError, KeyError, TypeError):
                    pass
            self._forget_token()
            return told

    def token(self, old: str = "") -> str:
        """The key for the next hour. `old`: one that OpenAI has just refused."""
        with self.lock:
            if self._access and self._access != old and time.monotonic() < self._until - 120:
                return self._access
            if not self._renew:
                raise refused(_AGAIN, 3600)
            try:
                r = self.http.post(f"{self.auth}/api/accounts/oauth/token", data={
                    "grant_type": "refresh_token", "client_id": self.id, "refresh_token": self._renew, "resource": API})
            except httpx.HTTPError:
                raise ModelError(_GONE, 2) from None
            try:
                got = r.json()
                if r.status_code == 200:
                    self._keep(got)
                    return self._access
                code = _code(got)
            except (ValueError, KeyError, TypeError):
                code = ""
            if code in _ENDED:
                self._forget_token()
                raise refused(_AGAIN, 3600)
            if r.status_code < 500 and r.status_code != 429:
                raise ModelError("OpenAI didn't renew the ChatGPT sign-in. Sign in again in Settings.", rest=3600)
            raise ModelError("ChatGPT is busy right now. Wait a minute, then try again.", 2, rest=60)

    def catalog(self) -> list[dict]:
        """The models of this account that read pictures, in OpenAI's order. Costs nothing."""
        token = ""
        for _ in range(2):  # once more with a new token when the first is not accepted
            token = self.token(token)
            try:
                r = self.http.get(f"{self.api}/models", headers={"authorization": f"Bearer {token}"})
            except httpx.HTTPError:
                raise ModelError(_GONE, 2) from None
            if r.status_code != 401:
                break
        if r.status_code != 200:
            raise _problem(r.status_code, r.headers.get("retry-after", ""), r.text)
        try:
            found = [{"slug": m["slug"], "name": m.get("display_name") or m["slug"], "effort": _effort(m)} for m in r.json()["models"]
                     if m.get("visibility") == "list" and "image" in (m.get("input_modalities") or ["image"])][:12]
        except (ValueError, KeyError, TypeError, AttributeError):
            found = []
        if not found:
            raise ModelError("Your ChatGPT account has no model that Sayso can use.", rest=3600)
        if found != self.who.get("models"):
            self._know(models=found)
        return found


def _effort(m: dict) -> str:
    """The least thinking a model offers, as far as OpenAI says so."""
    offered = [e.get("effort") if isinstance(e, dict) else e for e in m.get("supported_reasoning_levels") or []]
    return next((e for e in ("none", "minimal", "low") if e in offered), "")


def _code(body) -> str:
    error = body.get("error") if isinstance(body, dict) else None
    return str((error.get("code") if isinstance(error, dict) else error) or "")


def _problem(status: int, retry_after: str = "", body: str = "", code: str = "") -> ModelError:
    if not code:
        try:
            code = _code(json.loads(body))
        except ValueError:
            pass
    told = _how_long(retry_after, "")
    if code == "subscription_sharing_usage_limit_exceeded":
        return used_up("You've reached the limit of your ChatGPT plan, or the one you set for Sayso. See it in ChatGPT under Settings, Usage.", max(told or 0, EMPTY))
    if code in ("subscription_sharing_usage_unavailable", "subscription_sharing_user_unavailable") or status >= 500 or status == 408:
        return ModelError("ChatGPT is busy right now. Wait a minute, then try again.", 2.0 if told is None else told, rest=OVERLOADED)
    if status == 429:
        wait = 10.0 if told is None else told
        return ModelError("ChatGPT gets too many requests at once. Wait a minute, then try again.", wait, rest=wait)
    if status == 401:
        return refused("ChatGPT didn't accept the sign-in. Sign in again in Settings, under Connectors.", 3600)
    if status == 403:
        return refused("OpenAI doesn't let your ChatGPT account be used in Sayso. Choose another service in Settings.", 3600)
    return ModelError("ChatGPT couldn't use that request. Try again, or choose another service in Settings.",
                      rest=3600 if status == 404 or code == "subscription_sharing_unsupported_capability" else 60)


class ChatGPT:
    """The same methods as Gemini and Chat, so the agent does not know the difference. Many of these can share one Login."""

    service, cut = "chatgpt", False

    def __init__(self, login: Login, level: str = "Fast", own: str = "") -> None:
        self.login, self.base = login, login.api
        self.models = self.lineup_of(login, level, own)
        self.model = self.models[0]
        self.calls = 0
        self._who = (self.base, hash(login.id))
        self.http = httpx.Client(timeout=httpx.Timeout(60, connect=10))

    rest, ready, close, _whole = Gemini.rest, Gemini.ready, Gemini.close, Gemini._whole

    def _failed(self, model: str, exc: ModelError) -> ModelError:
        """The limit belongs to the plan, so no other model of it is asked in vain."""
        for m in dict.fromkeys((model, *self.models)) if exc.kind == "used" else (model,):
            Gemini._failed(self, m, exc)
        return exc

    @staticmethod
    def lineup_of(login: Login, level: str, own: str = "") -> tuple:
        slugs = [m["slug"] for m in login.models]
        if own in slugs:
            return (own,)  # no other one uses up the plan unasked
        small = [s for s in slugs if _SMALL.search(s)]
        big = [s for s in slugs if s not in small]
        first, second = (big, small) if level == "Smart" else (small, small[1:] or big)  # a big one uses up the plan sooner
        return tuple([*first[:1], *second[:1]] if first and second else slugs[:2])

    def lineup(self, model: str = "") -> list[str]:
        return sorted(self.models, key=lambda m: not self.ready(m))

    def check(self) -> None:
        """Raises ModelError when it would not answer now. One word, as OpenAI tells only then that the limit is used up."""
        self.login.catalog()
        for _ in self._words("Say ok.", None, "Answer with one word.", self.model, LAST_SILENCE):
            pass
        for told in (_resting, _told):  # it answers, so what went wrong before is over
            for k in [k for k in told if k[:2] == self._who]:
                del told[k]

    def plan(self, context: str, img: Image.Image, system: str = SYSTEM, model: str = "", silence: float = LAST_SILENCE) -> Iterator[str]:
        """Yields each command line as soon as the model has finished writing it. Without a picture: the whole answer, as it is."""
        words = self._words(context, img, system, model or self.model, silence)
        return whole_lines(words) if img else self._whole(words)

    def _words(self, context: str, img: Image.Image | None, system: str, model: str, silence: float, edge: int = 1440) -> Iterator[str]:
        """The reply in pieces. Only a finished answer counts whole: without OpenAI's last word, a half line is left out."""
        effort = next((m.get("effort") for m in self.login.models if m["slug"] == model), "")
        body = {"model": model, "store": False, "stream": True, "instructions": system, **({"reasoning": {"effort": effort}} if effort else {}),
                "input": [{"role": "user", "content": [
                    *([{"type": "input_image", "image_url": "data:image/jpeg;base64," + jpeg(img, edge), "detail": "high"}] if img else []),
                    {"type": "input_text", "text": context}]}]}
        self.cut, held, finish = False, "", ""
        self.calls += 1
        try:
            for old in (False, True):  # once more with a new token when the first is not accepted
                token = self.login.token(token if old else "")
                with self.http.stream("POST", f"{self.base}/responses", json=body, headers={"authorization": f"Bearer {token}"},
                                      timeout=httpx.Timeout(20, connect=10, read=silence)) as r:
                    if r.status_code != 200:
                        r.read()
                        if r.status_code == 401 and not old:
                            continue
                        raise self._failed(model, _problem(r.status_code, r.headers.get("retry-after", ""), r.text))
                    for raw in r.iter_lines():
                        if not raw.startswith("data:") or raw[5:].strip() == "[DONE]":
                            continue
                        data = json.loads(raw[5:])
                        kind, whole = data.get("type", ""), data.get("response") or {}
                        if kind == "response.output_text.delta":
                            held += data["delta"]
                            done, line, held = held.rpartition("\n")
                            if line:
                                yield done + line
                        elif kind == "response.refusal.delta":
                            finish = "content_filter"
                        elif kind in ("response.failed", "error"):
                            code = _code(whole) or str(data.get("code") or _code(data))
                            raise self._failed(model, _problem(500, code=code))
                        elif kind == "response.incomplete":
                            finish = (whole.get("incomplete_details") or {}).get("reason") or "cut"
                            break
                        elif kind == "response.completed":
                            finish = finish or "stop"
                            break
                break
        except httpx.ReadTimeout:
            raise self._failed(model, _problem(503)) from None
        except httpx.HTTPError:
            raise ModelError(_GONE, 2) from None
        except (ValueError, KeyError, AttributeError, TypeError):
            raise self._failed(model, _problem(503)) from None
        if finish == "content_filter":
            raise ModelError("ChatGPT would not answer that. Try saying it another way.")
        if not finish:
            raise ModelError("ChatGPT stopped in the middle of its answer. Try again.", 2, rest=20)
        self.cut = finish != "stop"
        if held.strip() and not self.cut:
            yield held

    def risk(self, question: str, img: Image.Image) -> float:
        """0 to 1: how likely this action is hard to undo. Raises when there is no usable answer, then the user is asked."""
        model = self.lineup()[0]
        if not self.ready(model):
            raise ModelError("The safety check is busy.")
        end, text = time.monotonic() + 8, ""
        for piece in self._words(f'{question}\n\nAnswer only with JSON: {{"risk": 0.0}} with a number from 0 (surely not) to 1 (surely).', img, RISK, model, 8, 1024):
            text += piece
            if time.monotonic() > end:
                raise ModelError("The safety check did not answer.")
        value = json.loads(re.sub(r"^```(?:json)?|```$", "", text.strip()))["risk"]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
            raise ValueError("risk out of range")
        return float(value)

    def transcribe(self, wav: bytes) -> str:
        raise ModelError("ChatGPT doesn't write down speech for other apps. Choose Google or Groq for speech in Settings.", rest=3600)
