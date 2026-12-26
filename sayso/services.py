"""Every service that speaks the same language as OpenAI, and the team of everyone who may do a job.

Gemini stays the default. A service is only ever asked when the user has connected it. The others: chatgpt.py and ollama.py.
Models and free limits were looked up on 24 December 2026. OpenRouter's free models are asked for while Sayso runs.
https://developers.openai.com/api/docs/models and /guides/speech-to-text
https://platform.claude.com/docs/en/cli-sdks-libraries/libraries/openai-sdk (it takes pictures, but no temperature or json_object)
https://api-docs.deepseek.com/guides/vision and /guides/thinking_mode
https://lmstudio.ai/docs/developer/openai-compat
"""
from __future__ import annotations

import ipaddress
import json
import re
import time
from typing import Iterator
from urllib.parse import urlsplit

import httpx
from PIL import Image

from .commands import whole_lines
from .model import BASE, LAST_SILENCE, MODELS, OVERLOADED, RISK, SYSTEM, Gemini, Heard, ModelError, _how_long, _left, jpeg, refused, stand_ins, used_up

NAMES = {"gemini": "Google", "groq": "Groq", "openrouter": "OpenRouter", "chatgpt": "ChatGPT", "ollama": "Ollama",
         "openai": "OpenAI", "anthropic": "Anthropic", "deepseek": "DeepSeek", "lmstudio": "LM Studio", "custom": "Your own address"}
_BASES = {"groq": "https://api.groq.com/openai/v1", "openrouter": "https://openrouter.ai/api/v1", "openai": "https://api.openai.com/v1",
          "anthropic": "https://api.anthropic.com/v1", "deepseek": "https://api.deepseek.com", "lmstudio": "http://localhost:1234/v1"}
NOKEY = "no-key"  # stands in where a server of the user's own needs none
_OWN = ("lmstudio", "custom")  # the user's own server: which models it has is asked, and it may be slow to load one
_LOADING = 90
# Best first. All read pictures.
_MODELS = {"groq": {"Smart": ("qwen/qwen3.8-27b",), "Fast": ("qwen/qwen3.8-27b",)},
           "openai": {"Smart": ("gpt-6.1-sol",), "Fast": ("gpt-6-luna",)},
           "anthropic": {"Smart": ("claude-sonnet-5-6",), "Fast": ("claude-haiku-5-5",)},
           "deepseek": {"Smart": ("deepseek-flash",), "Fast": ("deepseek-flash",)}}  # the only one of theirs that sees
_SPEECH = {"groq": ("whisper-large-v3", "whisper-large-v3-turbo"),  # the first one knows more of the smaller languages
           "openai": ("gpt-transcribe",), "custom": ("whisper-1",)}  # the name most servers of this kind answer to
ROUTER = "openrouter/free"  # OpenRouter's own pick among its free models
# OpenRouter's free models come and go, and any one of them is often full, so it is asked which there are now.
# These stand in when it can't be asked.
_SPARE = ("google/gemma-4-31b-it:free", "nvidia/nemotron-3.5-super-vl:free", "google/gemma-4-26b-a4b-it:free", ROUTER)
_FIRST = ("google/gemma-4-31b", "nvidia/nemotron-3.5-super-vl", "google/gemma", "qwen/", "mistralai/", "meta-llama/")  # see well, keep to instructions
_good: dict[tuple, str] = {}  # (server, key) -> the free model that answered last. It is asked first
_strikes: dict[tuple, int] = {}  # (server, key, model) -> how often in a row it was full
_free: dict[str, tuple[float, tuple]] = {}  # server -> until when this holds, and the free models to ask
_ROOM = 9000  # letters of a request for Groq, whose free limit is 8000 tokens a minute, picture included


def service_of(key: str, otherwise: str = "") -> str:
    """Which service a key is for, by how it begins. `otherwise`: for one that begins in a way not known here."""
    if otherwise in _OWN:
        return otherwise  # a key for the user's own server must not go anywhere else, however it begins
    for start, name in (("gsk_", "groq"), ("sk-or-", "openrouter"), ("sk-ant-", "anthropic"), ("sk-proj-", "openai"),
                        ("sk-svcacct-", "openai"), ("AIza", "gemini"), ("AQ.", "gemini")):
        if key.startswith(start):
            return name
    if not otherwise and key.startswith("sk-"):  # OpenAI's older keys and DeepSeek's look alike
        return "deepseek" if re.fullmatch(r"sk-[0-9a-f]{32}", key) else "openai"
    return otherwise or "gemini"


def _near(host: str) -> bool:
    """This PC, or one on the user's own network."""
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        return False


def check_address(address: str) -> str:
    """The base of a server of the user's own, tidied. Raises ValueError when a key or a picture would not be safe there."""
    address = str(address or "").strip().rstrip("/")
    try:
        parts = urlsplit(address)
        parts.port  # raises for one that is no number
    except ValueError:
        raise ValueError("That is not an address. It looks like https://example.com/v1") from None
    if parts.scheme not in ("http", "https") or not parts.hostname or len(address) > 200 or re.search(r"\s", address):
        raise ValueError("The address must begin with https://, or http:// for this PC.")
    if parts.username or parts.password or parts.query or parts.fragment:
        raise ValueError("Leave names, passwords and anything after ? out of the address.")
    if parts.scheme == "http" and not _near(parts.hostname):
        raise ValueError("Use https:// for that address. Plain http:// is only for this PC or your own network.")
    return address


def _shorter(context: str, room: int) -> str:
    """Leaves out the last controls when there is no room for all of them. The rest of the request stays whole."""
    lines = context.split("\n")
    rows = [n for n, line in enumerate(lines) if re.match(r"#\d+ ", line)]
    over = len(context) - room
    while rows and over > 0:
        n = rows.pop()
        over -= len(lines[n]) + 1
        lines[n] = ""
    if over > 0:  # something long that was read
        n = max(range(len(lines)), key=lambda n: len(lines[n]))
        lines[n] = lines[n][:max(200, len(lines[n]) - over)]
    return "\n".join(line for line in lines if line)


def _sees(m: dict) -> bool:
    kind = m.get("architecture") or {}
    return "image" in (kind.get("input_modalities") or ()) and (kind.get("output_modalities") or ["text"]) == ["text"]


def free(models: list) -> list:
    """The free ones that can work with a screen, best first, out of OpenRouter's whole list."""
    good = [m for m in models if str(m.get("id")).endswith(":free") and _sees(m)
            # these judge or read, or are too small to follow orders about a screen
            and not re.search(r"guard|safety|moderation|ocr|embed|nano|tiny", m["id"])]
    good.sort(key=lambda m: (next((n for n, p in enumerate(_FIRST) if m["id"].startswith(p)), len(_FIRST)), -(m.get("created") or 0)))
    return good


def pick(models: list) -> tuple:
    """The few free models to ask, best first. The router comes last."""
    return (*(m["id"] for m in free(models)[:5]), *[ROUTER for m in models if m.get("id") == ROUTER and _sees(m)][:1])


def look_up(base: str, http: httpx.Client) -> None:
    """Asks OpenRouter once a day which free models read pictures. This costs nothing of any limit."""
    until, known = _free.get(base, (0, ()))
    if until > time.time():
        return
    try:
        found = pick(http.get(f"{base}/models", timeout=6).json()["data"])
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        found = ()
    _free[base] = (time.time() + (86400 if found else 600), found or known)


def models_of(service: str, level: str, own_model: str = "", base: str = "") -> tuple:
    if service == "gemini":
        model = own_model or MODELS[level]
        return (model, *stand_ins(model))
    if service in _OWN:
        return (own_model,) if own_model else _free.get(base or _BASES.get(service, ""), (0, ()))[1][:1] or ("default",)
    if service != "openrouter":
        if own_model and service != "groq":
            return (own_model,)  # it costs money, so only the one the user chose
        return tuple(dict.fromkeys(m for m in (own_model, *_MODELS[service][level]) if m))
    if own_model and not own_model.endswith(":free"):
        return (own_model,)  # a paid one: the user chose who may see the screen, so no other model steps in
    free = _free.get(base or _BASES[service], (0, ()))[1] or _SPARE
    return tuple(dict.fromkeys(m for m in (own_model, *free) if m))


def look_own(base: str, http: httpx.Client) -> None:
    """Asks the user's own server which models it has, and keeps the answer a minute."""
    until, known = _free.get(base, (0, ()))
    if until > time.time():
        return
    try:
        found = tuple(m["id"] for m in http.get(f"{base}/models", timeout=6).json()["data"]
                      if not re.search(r"embed|whisper|tts|rerank", m["id"], re.I))
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        found = ()
    _free[base] = (time.time() + (60 if found else 5), found or known)


def base_of(service: str) -> str:
    return _BASES.get(service, BASE)


def _openrouter(status: int, retry_after: str, body: str) -> ModelError | None:
    """What OpenRouter means where the number alone does not say it. None: the same as with the others."""
    told = _how_long(retry_after, body)
    if status == 429:
        limit = re.search(r"free-models-per-(day|min)", body)
        if not limit:  # the company behind this one model is full, another model is not
            wait = 10.0 if told is None else told
            return ModelError("OpenRouter's free models are busy right now. Wait a minute, or choose another service in "
                              "Settings.", wait, rest=max(wait, 30.0))
        back = re.search(r"X-RateLimit-Reset\W+(\d{10})", body, re.I)  # in milliseconds, of which the seconds are enough
        back = int(back[1]) if back else time.time() // 86400 * 86400 + 86400  # its day begins at midnight UTC
        left = max(1.0, back - time.time())
        if limit[1] == "day":
            when = time.strftime("%I:%M %p", time.localtime(back)).lstrip("0")
            exc = used_up(f"You've used today's free requests at OpenRouter. They're back at {when}. Until then, choose "
                          "another service in Settings.", left)
        else:
            left = min(left, 60.0)
            exc = ModelError("That was too many requests in one minute for OpenRouter. Wait a moment, then try again.", left, rest=left)
        exc.every = True  # the limit is the account's, so no other model of OpenRouter can help
        return exc
    if status == 404 and re.search(r"data policy|privacy", body, re.I):
        return ModelError("Your OpenRouter privacy settings block its free models. Allow them at openrouter.ai/settings/privacy, "
                          "then try again.", rest=3600)
    if status == 403 and re.search(r"moderation|flagged", body, re.I):  # about the request, not the key
        return ModelError("OpenRouter would not take that request. Try saying it another way.", rest=60)
    if status >= 500 or status == 408:  # one model's trouble, and mostly short
        return ModelError("OpenRouter is busy right now. Wait a minute, then try again.", 2.0 if told is None else told, rest=60.0)
    return None


class Chat:
    """A service that speaks as OpenAI does. The same methods as Gemini, so the agent does not know the difference."""

    def __init__(self, service: str, key: str, level: str = "Fast", own_model: str = "", base: str = "") -> None:
        self.service, self.base = service, base or _BASES[service]
        self.level, self.own = level, own_model
        self.calls = 0
        self._who = (self.base, hash(key))
        headers = {} if key == NOKEY else {"authorization": f"Bearer {key}"}
        if service == "anthropic":  # its list of models wants these
            headers.update({"x-api-key": key, "anthropic-version": "2023-06-01"})
        # A proxy has no business between this PC and a server next to it.
        self.http = httpx.Client(headers=headers, timeout=httpx.Timeout(60, connect=10), trust_env=not _near(urlsplit(self.base).hostname or ""))

    rest, ready, close, _whole = Gemini.rest, Gemini.ready, Gemini.close, Gemini._whole

    @property
    def models(self) -> tuple:
        if self.service == "openrouter" and (not self.own or self.own.endswith(":free")):
            look_up(self.base, self.http)
        elif self.service in _OWN and not self.own:
            look_own(self.base, self.http)
        found = models_of(self.service, self.level, self.own, self.base)
        good = _good.get(self._who)
        return (good, *(m for m in found if m != good)) if good in found and not self.own else found

    @property
    def model(self) -> str:
        return self.models[0]

    def _failed(self, model: str, exc: ModelError) -> ModelError:
        if self.service == "openrouter" and exc.kind == "busy" and exc.rest and not getattr(exc, "every", False):
            # Everybody's free requests share one pool, which can be full all day. So it is left alone for longer each time.
            n = _strikes[(*self._who, model)] = _strikes.get((*self._who, model), 0) + 1
            exc.rest = max(exc.rest, min(30.0 * 4 ** (n - 1), 3600.0))
        for one in self.models if getattr(exc, "every", False) else (model,):
            Gemini._failed(self, one, exc)
        return exc

    def lineup(self, model: str = "") -> list[str]:
        return sorted(self.models, key=lambda m: not self.ready(m))

    def _problem(self, status: int, retry_after: str = "", body: str = "") -> ModelError:
        name, told = NAMES[self.service], _how_long(retry_after, body)
        if self.service == "openrouter":
            if special := _openrouter(status, retry_after, body):
                return special
            if status == 404:
                _free.pop(self.base, None)  # a model has gone, so the list is asked for again
        if self.service != "openrouter" and (status == 402 or re.search(r"insufficient_quota|credit balance is too low", body)):
            return used_up(f"{name} says your account has no credit left. Add some on its website, or choose another service "
                           "in Settings.", told)
        if status == 429:
            day = re.search(r"per[- ]day|\(RPD\)|\(TPD\)", body, re.I)
            if day:
                return used_up(f"You've used today's free limit at {name}. Choose another service in Settings, or try "
                               "again tomorrow.", told)
            wait = 10.0 if told is None else told
            return ModelError(f"You've reached {name}'s limit. Wait a minute, or choose another service in Settings.", wait, rest=wait)
        if status == 402:
            return ModelError("This OpenRouter model costs money and your credit is used up. Clear the model in Settings to "
                              "use the free ones.", rest=600)
        if status == 413:
            return ModelError(f"This screen is too much for {name}'s free limit. Choose another service in Settings.", rest=20)
        if status in (401, 403):
            return refused(f"{name} didn't accept your key. Change it in Settings, under Connectors.", rest=3600)
        if status == 404:
            return ModelError(f"{name} doesn't have this model for your key. Choose another one in Settings.", rest=3600)
        if status >= 500 or status == 408:
            return ModelError(f"{name} is busy right now. Wait a minute, then try again.", 2.0 if told is None else told, rest=OVERLOADED)
        if self.service in _OWN:
            return ModelError(f"{name} couldn't use that request. The model may not be able to see pictures.", rest=60)
        return ModelError(f"{name} couldn't use that request. Try again, or choose another service in Settings.", rest=60)

    def _gone(self) -> ModelError:
        if self.service == "lmstudio":
            return ModelError("LM Studio's server isn't running. Start it in LM Studio, then try again.", 2)
        if self.service == "custom":
            return ModelError("I can't reach your server. Check that it runs and that the address is right.", 2)
        return ModelError(f"I can't reach {NAMES[self.service]}. Check your internet connection, then try again.", 2)

    def check(self) -> None:
        """Raises ModelError when this key cannot be used. Costs nothing."""
        try:
            r = self.http.get(self.base + ("/key" if self.service == "openrouter" else "/models"), timeout=15)
        except httpx.HTTPError as exc:
            raise self._gone() from exc
        if r.status_code in (400, 401, 403):
            raise ModelError(f"{NAMES[self.service]} doesn't accept this key. Copy the whole key and try again.")
        if r.status_code == 404 and self.service in _OWN:
            raise ModelError("No OpenAI-style server answers at that address. It usually ends in /v1.")
        if r.status_code != 200:
            raise self._problem(r.status_code)
        if self.service in _OWN and not self.own:
            _free.pop(self.base, None)
            look_own(self.base, self.http)
            if self.base not in _free or not _free[self.base][1]:
                raise ModelError("LM Studio has no model yet. Download one that can see pictures in LM Studio." if self.service == "lmstudio"
                                 else "That server didn't name a model. Type the model's name.")

    def _body(self, model: str, text: str, img: Image.Image, edge: int, most: int, system: str = "") -> dict:
        service = self.service
        body = {"model": model, "messages": [*([{"role": "system", "content": system}] if system else []),
                                             {"role": "user", "content": [
                                                 *([{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + jpeg(img, edge)}}] if img else []),
                                                 {"type": "text", "text": text}]}]}
        if service not in ("openai", "anthropic", "custom"):  # the newest models of the first two refuse it, and so may a server not known here
            body["temperature"] = 0.2
        # Thinking that can't be turned off counts against the limit, so it gets room of its own.
        body["max_completion_tokens" if service in ("groq", "openai") else "max_tokens"] = most + (4000 if service in ("anthropic", "openai", *_OWN) else 0)
        if service == "groq":
            if "qwen" in model:  # the others don't know this word
                body["reasoning_effort"] = "none"
        elif service == "openai":
            if not model.startswith(("gpt-4", "chatgpt")):  # those don't think
                body["reasoning_effort"] = "none" if "luna" in model else "low"  # Sol has no "none"
        elif service == "deepseek":
            body["thinking"] = {"type": "disabled"}
        elif service == "openrouter":
            body["reasoning"] = {"effort": "low" if system else "none", "exclude": True}
            if not (model.endswith(":free") or model == ROUTER):  # free models may need this, paid ones never
                body["provider"] = {"data_collection": "deny"}
        return body

    def plan(self, context: str, img: Image.Image, system: str = SYSTEM, model: str = "",
             silence: float = LAST_SILENCE) -> Iterator[str]:
        """Yields each command line as soon as the model has finished writing it. Without a picture: the whole answer, as it is."""
        words = self._words(context, img, system, model or self.model, silence)
        return whole_lines(words) if img else self._whole(words)

    def _words(self, context: str, img: Image.Image, system: str, model: str, silence: float) -> Iterator[str]:
        """The reply in pieces. A line the length limit cut off is not something the model meant, so it is left out."""
        groq = self.service == "groq"
        body = self._body(model, _shorter(context, _ROOM) if groq and img else context, img, 1024 if groq else 1440,
                          (900 if groq else 2600) if img else 800 + len(context) // 2, system)
        self.calls += 1
        finish, held, said = "", "", False
        if self.service in _OWN:
            silence = max(silence, _LOADING)
        heard = time.monotonic()
        try:
            with self.http.stream("POST", f"{self.base}/chat/completions", json={**body, "stream": True},
                                  timeout=httpx.Timeout(max(20, silence) if self.service in _OWN else 20, connect=10, read=silence)) as r:
                left, most = (r.headers.get(f"x-ratelimit-{n}-requests", "") for n in ("remaining", "limit"))
                if groq and left.isdigit() and most.isdigit() and int(most):  # Groq says how many are left today
                    _left[(*self._who, model)] = (int(left), int(most), time.time())
                if r.status_code != 200:
                    r.read()
                    raise self._failed(model, self._problem(r.status_code, r.headers.get("retry-after", ""), r.text))
                for raw in r.iter_lines():
                    if time.monotonic() - heard > silence:  # OpenRouter's remarks keep the line open for as long as a model is stuck
                        raise httpx.ReadTimeout("no words")
                    if raw.startswith("data:") and raw[5:].strip() != "[DONE]":
                        data = json.loads(raw[5:])
                    elif raw.startswith('{"error"'):  # not a stream at all, only what went wrong
                        data = json.loads(raw)
                    else:
                        continue
                    if data.get("error"):
                        code = data["error"].get("code")
                        raise self._failed(model, self._problem(code if isinstance(code, int) else 500, "", raw))
                    for choice in data.get("choices", [])[:1]:
                        finish = choice.get("finish_reason") or finish
                        piece = (choice.get("delta") or {}).get("content") or ""
                        if piece:
                            held, said, heard = held + piece, True, time.monotonic()
                    done, line, held = held.rpartition("\n")
                    if line:
                        yield done + line
                        heard = time.monotonic()  # the time it took to do that line is not the model's silence
        except httpx.ReadTimeout as exc:
            problem = self._problem(503)
            problem.rest = OVERLOADED  # it cost many seconds, so it rests longer than one that says no at once
            raise self._failed(model, problem) from exc
        except httpx.HTTPError as exc:
            raise self._gone() from exc
        except (ValueError, AttributeError, TypeError) as exc:
            raise self._failed(model, self._problem(503)) from exc
        if finish == "content_filter":
            raise ModelError(f"{NAMES[self.service]} would not answer that. Try saying it another way.")
        if not said:  # only thinking, or nothing at all: another model should try
            raise self._failed(model, self._problem(503))
        if self.service == "openrouter":
            _good[self._who] = model
            _strikes.pop((*self._who, model), None)
        self.cut = finish not in ("", "stop")
        if held.strip() and not self.cut:
            yield held

    def risk(self, question: str, img: Image.Image) -> float:
        """0 to 1: how likely this action is hard to undo. Raises when there is no usable answer, then the user is asked."""
        asked = f'{question}\n\n{RISK}\nAnswer only with JSON: {{"risk": 0.0}} with a number from 0 (surely not) to 1 (surely).'
        end, problem = time.monotonic() + 8, ModelError("The safety check is busy.")
        for model in self.lineup():  # the ready ones come first, and a busy one makes way at once
            if not self.ready(model) or time.monotonic() > end:
                break
            self.calls += 1
            # 60 is all the answer needs, but a free model may think first however it is asked not to
            body = self._body(model, asked, img, 1024, 60 if self.service == "groq" else 400)
            if "temperature" in body:
                body["temperature"] = 0
            if self.service not in ("anthropic", *_OWN):  # they refuse this kind
                body["response_format"] = {"type": "json_object"}
            try:
                r = self.http.post(f"{self.base}/chat/completions", json=body, timeout=max(1.0, end - time.monotonic()))
            except httpx.HTTPError as exc:
                raise ModelError("The safety check did not answer.") from exc
            if r.status_code != 200:
                problem = self._failed(model, self._problem(r.status_code, r.headers.get("retry-after", ""), r.text))
                continue
            data = r.json()
            if data.get("error"):
                code = data["error"].get("code")
                problem = self._failed(model, self._problem(code if isinstance(code, int) else 500, "", r.text))
                continue
            found = re.search(r"\{[^{}]*\}", data["choices"][0]["message"]["content"] or "")  # there may be words around it
            value = json.loads(found[0] if found else "")["risk"]
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
                raise ValueError("risk out of range")
            return float(value)
        raise problem

    def transcribe(self, wav: bytes, names: list[str] = ()) -> str:
        """The words, or "" when nobody spoke. Whisper invents words for silence, but Groq's knows that it is guessing."""
        failed, hint = None, ", ".join(names)[:600].rpartition(",")[0]  # it reads about 220 tokens at most
        groq = self.service == "groq"
        for model in _SPEECH.get(self.service, ()):
            if not self.ready(model):
                continue
            self.calls += 1
            try:
                r = self.http.post(f"{self.base}/audio/transcriptions", timeout=20, files={"file": ("speech.wav", wav, "audio/wav")},
                                   data={"model": model, **({"response_format": "verbose_json", "temperature": "0"} if groq else {"response_format": "json"}),
                                         **({"prompt": hint} if hint else {})})
            except httpx.HTTPError as exc:
                raise self._gone() from exc
            if r.status_code != 200:
                failed = self._failed(model, self._problem(r.status_code, r.headers.get("retry-after", ""), r.text))
                continue
            try:
                data = r.json()
                if groq:
                    said = [s for s in data.get("segments") or []
                            if not (s.get("no_speech_prob", 0) > 0.6 and s.get("avg_logprob", 0) < -0.4) and s.get("avg_logprob", 0) > -1.2]
                    words = " ".join(s["text"].strip() for s in said).strip()
                else:
                    words = data["text"].strip()
            except (ValueError, KeyError, TypeError, AttributeError) as exc:
                raise self._failed(model, self._problem(503)) from exc
            return "" if words == hint else Heard(words, data.get("language"))
        if self.service not in _SPEECH:
            raise ModelError(f"{NAMES[self.service]} doesn't write down speech for Sayso.", rest=3600)
        raise failed or ModelError(f"You've reached {NAMES[self.service]}'s limit. Choose another service in Settings.", rest=600)


class Team:
    """Everyone who may do a job, first come first: one member for each key. The next one steps in when one is busy or used up."""

    def __init__(self, members: list, judges: list | None = None) -> None:
        self.members, self.judges = members, members if judges is None else judges
        self.names: dict[str, tuple] = {}  # what the agent calls a model -> (who has it, the model)
        def kind(m):  # servers of the user's own differ in the models they have
            return (service(m), m.base, m.own) if service(m) == "custom" else service(m)

        for one in dict.fromkeys(map(kind, members)):
            same = [m for m in members if kind(m) == one]
            for model in self._all(same[0]):  # the best model with every key, before a lesser one
                for m in same:
                    n = sum(1 for _, other in self.names.values() if other == model)
                    self.names[f"{model} (key {n + 1})" if n else model] = (m, model)
        self.model = next(iter(self.names), "")
        self.asking = lambda member: None  # told each time somebody is asked for the next steps
        self.timed = lambda service, seconds: None  # told how long somebody took to begin an answer about the screen

    @staticmethod
    def _all(member) -> tuple:
        return getattr(member, "models", None) or (member.model, *stand_ins(member.model))

    @property
    def everyone(self) -> list:
        return list({id(m): m for m in (*self.members, *self.judges)}.values())

    @property
    def calls(self) -> int:
        return sum(m.calls for m in self.everyone)

    def lineup(self, model: str = "") -> list[str]:
        return sorted(self.names, key=lambda n: not self.ready(n))

    def ready(self, name: str) -> bool:
        member, model = self.names[name]
        return member.ready(model)

    def plan(self, context: str, img: Image.Image, system: str = SYSTEM, model: str = "", silence: float = LAST_SILENCE) -> Iterator[str]:
        member, real = self.names[model or self.model]
        self.asking(member)
        began, first = time.monotonic(), bool(img)  # without a picture the answer comes whole, which says nothing about speed
        try:
            for line in member.plan(context, img, system, real, silence):
                if first:
                    self.timed(service(member), time.monotonic() - began)
                    first = False
                yield line
        except ModelError as exc:
            exc.who = NAMES[service(member)]
            if exc.bad_key:
                exc.rest = 3600
                for name in self._all(member):  # none of its models will work with this key
                    member.rest(name, 3600)
            raise

    def risk(self, question: str, img: Image.Image) -> float:
        """Google has a model made for this question, so it is asked first. With no answer the user is asked."""
        problem: Exception = ModelError("No service does the safety check.")
        end = time.monotonic() + 8
        for m in sorted(self.judges, key=lambda m: not isinstance(m, Gemini)):
            try:
                return m.risk(question, img)
            except ModelError as exc:
                problem = exc
            if time.monotonic() > end:
                break
        raise problem

    def transcribe(self, wav: bytes, names: list[str] = ()) -> str:
        problem: Exception = ModelError("No service writes down speech.")
        for m in self.members:
            try:
                return m.transcribe(wav, names)
            except ModelError as exc:
                problem = exc
        raise problem

    def close(self) -> None:
        for m in self.everyone:
            m.close()


def service(member) -> str:
    return getattr(member, "service", "gemini")
