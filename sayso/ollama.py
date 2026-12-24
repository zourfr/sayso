"""Ollama: models that run on this PC. No key, no limits, and nothing Sayso sends them leaves the PC.

Ollama's own API, read on 24 December 2026: https://docs.ollama.com/openapi.yaml
"""
from __future__ import annotations

import json
import os
import re
from typing import Iterator

import httpx
from PIL import Image

from .commands import whole_lines
from .model import LAST_SILENCE, RISK, SYSTEM, Gemini, ModelError, _resting, _told, jpeg
from .services import _ROOM, _shorter

# Only ever this PC, also when OLLAMA_HOST names another one: Settings says that nothing leaves it.
_PORT = re.search(r":(\d{1,5})/?$", os.environ.get("OLLAMA_HOST", ""))
BASE = f"http://127.0.0.1:{_PORT[1] if _PORT else 11434}"
KEY = "ollama"  # it has none, this stands in for it
GOOD = "qwen3.5:4b"  # reads pictures and fits on most graphics cards
_CONTEXT = 8192  # tokens. Ollama's own 4096 is too few for the instructions, a picture and the controls
_LOADING = 90  # seconds. The first request of a while loads the model from the disk
_GONE = "Ollama isn't running on this PC. Open the Ollama app, then try again."
_think: dict[str, object] = {}  # what to send so that a model thinks as little as it can, None for nothing


def _show(http: httpx.Client, name: str) -> list[str]:
    """What a model can do. Notes on the way how to keep it from thinking long."""
    r = http.post(f"{BASE}/api/show", json={"model": name}, timeout=10)
    r.raise_for_status()
    told = r.json()
    can, offered = told.get("capabilities") or [], (told.get("thinking") or {}).get("values")
    if offered is None:  # before Ollama said which ways there are
        offered = [False] if "thinking" in can else []
    _think[name] = next((v for v in (False, "none", "minimal", "low") if v in offered), None)
    return can


def catalog() -> list[dict]:
    """The models that are on this PC: name, size in GB, and whether each can see pictures. Raises ModelError when Ollama isn't there."""
    found = []
    try:
        with httpx.Client(verify=False, trust_env=False, timeout=httpx.Timeout(10, connect=3)) as http:  # plain http on this PC
            r = http.get(f"{BASE}/api/tags")
            r.raise_for_status()
            for m in r.json()["models"][:30]:
                if m.get("remote_host") or m.get("remote_model"):
                    continue  # it runs at ollama.com, not here
                can = _show(http, m["name"])
                if "completion" in can:
                    found.append({"name": m["name"], "size": round(m.get("size", 0) / 1e9, 1), "sees": "vision" in can})
    except httpx.TransportError:
        raise ModelError(_GONE, rest=60) from None
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        raise ModelError("Ollama gave an answer I don't understand. Update Ollama, then try again.", rest=600) from None
    for told in (_resting, _told):  # it runs, so what went wrong before does not count any more
        for k in [k for k in told if k[0] == BASE]:
            del told[k]
    return found


class Ollama:
    """The same methods as Gemini and Chat, so the agent does not know the difference."""

    service, cut = "ollama", False

    def __init__(self, model: str) -> None:
        self.model, self.models, self.calls = model, (model,), 0
        self._who = (BASE, hash(KEY))
        self.http = httpx.Client(verify=False, trust_env=False)

    rest, ready, _failed, close, _whole = Gemini.rest, Gemini.ready, Gemini._failed, Gemini.close, Gemini._whole

    def lineup(self, model: str = "") -> list[str]:
        return [self.model]

    def check(self) -> None:
        if self.model not in [m["name"] for m in catalog() if m["sees"]]:
            raise ModelError("Choose a model for Ollama in Settings, under Connectors.")

    def _problem(self, status: int) -> ModelError:
        if status == 404:
            return ModelError(f"Ollama doesn't have {self.model} any more. Choose another model in Settings, under Connectors.", rest=600)
        if status == 503:
            return ModelError("Ollama is busy with something else. Wait a minute, then try again.", 5, rest=20)
        return ModelError(f"Ollama couldn't run {self.model}. It may be too big for this PC, so try a smaller one.", rest=120)

    def _body(self, text: str, img: Image.Image | None, system: str, most: int, room: int = _CONTEXT) -> dict:
        if self.model not in _think:
            _show(self.http, self.model)
        think = _think[self.model]
        return {"model": self.model, "keep_alive": "15m", **({} if think is None else {"think": think}),
                "options": {"temperature": 0.2, "num_ctx": room, "num_predict": most},
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": text, **({"images": [jpeg(img, 1280)]} if img else {})}]}

    def plan(self, context: str, img: Image.Image, system: str = SYSTEM, model: str = "", silence: float = LAST_SILENCE) -> Iterator[str]:
        """Yields each command line as soon as the model has finished writing it. Without a picture: the whole answer, as it is."""
        words = self._words(context, img, system)
        return whole_lines(words) if img else self._whole(words)

    def _words(self, context: str, img: Image.Image | None, system: str) -> Iterator[str]:
        """The reply in pieces. A line the length limit cut off is not something the model meant, so it is left out."""
        self.cut, held, finish = False, "", ""
        self.calls += 1
        most = 900 if img else 800 + len(context) // 2
        room = _CONTEXT if img or len(context) + len(system) < 12000 else 4 * _CONTEXT  # a long text must not lose its start
        try:
            body = self._body(_shorter(context, _ROOM) if img else context, img, system, most, room)
            with self.http.stream("POST", f"{BASE}/api/chat", json=body, timeout=httpx.Timeout(20, connect=3, read=_LOADING)) as r:
                if r.status_code != 200:
                    raise self._failed(self.model, self._problem(r.status_code))
                for raw in r.iter_lines():
                    if not raw.strip():
                        continue
                    data = json.loads(raw)
                    if data.get("error"):
                        raise self._failed(self.model, self._problem(500))
                    held += (data.get("message") or {}).get("content") or ""
                    if data.get("done"):
                        finish = data.get("done_reason") or "stop"
                    done, line, held = held.rpartition("\n")
                    if line:
                        yield done + line
        except httpx.ConnectError:
            raise self._failed(self.model, ModelError(_GONE, rest=60)) from None
        except httpx.HTTPStatusError as exc:
            raise self._failed(self.model, self._problem(exc.response.status_code)) from None
        except (httpx.HTTPError, ValueError, AttributeError, TypeError):
            raise self._failed(self.model, self._problem(500)) from None
        self.cut = finish != "stop"
        if held.strip() and not self.cut:
            yield held

    def risk(self, question: str, img: Image.Image) -> float:
        """0 to 1: how likely this action is hard to undo. Raises when there is no usable answer, then the user is asked."""
        if not self.ready(self.model):
            raise ModelError("The safety check is busy.")
        self.calls += 1
        try:
            body = self._body(f'{question}\n\nAnswer only with JSON: {{"risk": 0.0}} with a number from 0 (surely not) to 1 (surely).', img, RISK, 60)
            body["options"]["temperature"] = 0
            body.update(stream=False, format={"type": "object", "properties": {"risk": {"type": "number"}}, "required": ["risk"]})
            r = self.http.post(f"{BASE}/api/chat", json=body, timeout=httpx.Timeout(15, connect=3))
            r.raise_for_status()
        except httpx.HTTPError:
            raise ModelError("The safety check did not answer.") from None
        value = json.loads(r.json()["message"]["content"])["risk"]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
            raise ValueError("risk out of range")
        return float(value)

    def transcribe(self, wav: bytes) -> str:
        raise ModelError("Ollama doesn't write down speech for Sayso. Choose Google or Groq for speech in Settings.", rest=3600)
