"""Joins the interface (ui/, a separate process) to the agent, the microphone, the key and the settings."""
from __future__ import annotations

import ctypes
import json
import logging
import queue
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

from . import extras  # first: it loads the do_ files
from . import blanks, choices, complete, day, direct, do_facts, do_files, do_windows, early, edits, going, instant, known as about, message, names, opening, orders, plans, pointed, safety, settings, snip, tongues, undo, updates, voicecheck, vault, voice, watched, winio
from .board import Board
from .commands import Command, describe, parse, verb_of
from .agent import EVERY, Agent, Interrupted, Plan, Stopped
from .plans import Plans
from .watch import Watch, away, study
from .do_desk import CLIPS
from .quiet import Quiet
from .model import HEARING, MODELS, Gemini, Heard, ModelError
from .history import History
from .keys import Keys
from .memory import Memory, command
from .reminders import Reminders
from .ollama import GOOD, Ollama, catalog
from .services import NOKEY, Chat, Team, check_address, service_of

MEANT_SECONDS = 180  # how long "no, I meant ..." is about the last task
GO_ON_SECONDS = 5  # the mouse has to lie still this long before a task that waited for it goes on by itself
LATER = re.compile(r"(?:and |ok(?:ay)?,? )?(?:(?:after|once) (?:this|that|it)(?:'s| is)?(?: done| finished)?|(?:when|once|after) you(?:'re| are) (?:done|finished|ready)(?: with (?:this|that|it))?|afterwards|next(?=\s*[,:]))\s*(?P<comma>[,:])?\s*(?P<todo>.+)", re.I | re.S)
NEXT = re.compile(r"(?:please )?(?:next|(?:do|start|go on with|continue with) the next(?: one| task)?)", re.I)
NO_NEXT = re.compile(r"(?:please )?(?:clear|empty|forget|drop|cancel) (?:the )?(?:line|line-?up|waiting list|rest|next (?:one|task))", re.I)
SAME = re.compile(r"(?:please |now |and )*(?:(?:do )?(?:the )?same(?: thing)?(?: again)?|(?:do (?:that|it|this) )?(?:again|once more))\s*,?\s*(?:(?P<but>but)\s+(?P<any>.+)|(?P<how>(?:for|with|in|on|to|at|from|about|as)\s+.+))", re.I | re.S)
HOW_IS_IT = re.compile(r"(?:how(?:'s| is) (?:it|sayso) (?:going|doing)(?: so far)?|how (?:well|good) (?:are you|is sayso)(?: doing)?|(?:show )?(?:my |the )?(?:task )?(?:statistics|stats))", re.I)
REMEMBER_SECONDS = 900  # how long "it" can still mean the last task
PAUSE_SECONDS = 600
TURBO_SECONDS = 3600  # then it is Auto again
AGAIN = re.compile(r"(?:please )?(?:do|run|repeat) (?:that|it|this)(?: again| once more)?|(?:once more|one more time|again)", re.I)

# Shown once after an update, with the version it belongs to.
NEWS = "1.4.1", ("Sayso 1.4.1 lets you choose the model\n\n"
                 "Settings > Connectors: open one and press Model. The list has only the models you can use, and Sayso checks that by itself.\n\n"
                 "ChatGPT on Fast now stays with small models, so your plan lasts longer.")
ABOUT_UPDATES = re.compile(r"(?:please |can you |could you )*(?:(?:update|upgrade) (?:sayso|yourself)(?: now)?|(?:check|look) for (?:(?:a |an |any )?(?:new(?:er)? )?sayso (?:updates?|versions?)"
                           r"|(?:a |an |any )?(?:new(?:er)? )?(?:updates?|versions?) (?:for|of|to) (?:sayso|yourself))|is (?:there|sayso) (?:(?:a |an |any )?(?:new(?:er)? )?(?:sayso )?(?:update|version)"
                           r"(?: (?:for|of|to) (?:sayso|you))|up to date))(?: please)?", re.I)
ABOUT_VERSION = re.compile(r"(?:what|which)(?: version of sayso (?:is this|do i have|am i (?:on|using))|(?:'s| is)? (?:your|sayso'?s?) version|(?: sayso)? version are you)", re.I)

NO_MIC = ("I can't use the microphone. Check that one is plugged in, and in Windows Settings > "
          "Privacy & security > Microphone, let desktop apps use it.")
NO_SOUND = ("None of your microphones is sending sound. Check that yours isn't muted, and in Windows Settings > "
            "Privacy & security > Microphone, let desktop apps use it.")
CHOSEN_SILENT = "“{}” is sending no sound. Check that it isn't muted, or choose another microphone in Settings."
CHECK_SECONDS = 4  # how long the check-up listens
NOT_WRITTEN = "I couldn't turn that into text. Try again, or type it."
# How agent.py begins when it gave up. Only used while the agent does not say itself whether it succeeded.
GAVE_UP = ("I stopped", "I couldn't", "I kept", "That was a long lesson", "That was a preview")
DO_AGAIN = "Do this once more, with a change: "
NOT_SAVED = "I couldn't save the key on this PC. Try again."
WRONG = "Something went wrong and I stopped. Try again."

LOG = logging.getLogger("sayso")
LOG.addHandler(logging.NullHandler())
_secrets: set[str] = set()  # never written to the log, whatever an error message quotes


def open_log(folder: Path) -> None:
    """log.txt, to explain afterwards what happened. Two files of 100 KB, so it never grows."""
    folder.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(folder / "log.txt", maxBytes=100_000, backupCount=1,
                                  encoding="utf-8", errors="replace")
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    LOG.addHandler(handler)
    LOG.setLevel(logging.INFO)


def scrub(text: str) -> str:
    for secret in [k for k in _secrets if len(k) >= 8]:  # keys are long
        text = text.replace(secret, "<key>")
    return re.sub(r"(?:AIza|gsk_|sk-or-)[\w-]{20,}", "<key>", text)


def note(text: str, trace: bool = False) -> None:
    if trace:
        text += "\n" + traceback.format_exc().rstrip()
    LOG.info("%s", scrub(text))


def redact(entry: str) -> str:
    """A line for the log. What Sayso types appears only as its length."""
    if " REJECTED: " in entry:
        line, _, why = entry.rpartition(" REJECTED: ")
        return f"a reply line of {len(line)} characters was rejected: {why}"
    if entry.startswith(("type ", "draw ")):
        return re.sub(r'"(.*)"', lambda m: f"<{len(m[1])} characters>", entry, flags=re.S)
    if verb_of(entry) in extras.ACTIONS:
        return re.sub(r'"((?:[^"\\]|\\.)*)"', lambda m: f"<{len(m[1])} characters>", entry.split(" -> (data")[0])
    if entry.startswith("the user saw and approved"):
        return "the user saw and approved the previewed steps"
    if entry.startswith("(those steps are carried out"):  # quotes the model's sentence, which can quote typed text
        return "done was checked against a new screenshot"
    return re.sub(r"^(Type|Typing|(?:Put|Change) .* on the screen:) “(.*)”.*", lambda m: f"{m[1]} <{len(m[2])} characters>", entry, flags=re.S)


class Interface:
    """The windows, in Windows' own WPF. One JSON message per line each way."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc = subprocess.Popen(
            winio.helper("ui"), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            encoding="utf-8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW)
        winio.OURS.add(self._proc.pid)

    def send(self, t: str, **more) -> None:
        with self._lock:
            try:
                self._proc.stdin.write(json.dumps({"t": t, **more}) + "\n")
                self._proc.stdin.flush()
            except (OSError, ValueError):
                pass  # it has closed; the main loop is about to notice

    def messages(self):
        for line in self._proc.stdout:
            if line.startswith("{"):
                try:
                    yield json.loads(line)
                except ValueError:
                    note("The window sent a line that could not be read.")

    def close(self) -> str:
        """Closes the windows and returns what went wrong in them, if anything."""
        self.send("quit")
        try:
            return self._proc.communicate(timeout=5)[1].strip()  # it says goodbye first
        except (subprocess.TimeoutExpired, ValueError, OSError):
            self._proc.kill()
            return ""


class App:
    def __init__(self, ui=None, saved: settings.Settings | None = None) -> None:
        opening.step(1)
        self.ui = ui or Interface()
        opening.step(2)
        self.saved = settings.Settings() if saved is None else saved
        self.board = Board(self.ui.send, self.saved)
        self.keys = Keys(self.saved)
        self.reminders = Reminders(self.saved, self._ring, self.lists)
        self.plans = Plans(self.saved, self._ring, lambda id: self.ui.send("remind_close", id=id), self._run_plan, self.lists, self.reminders,
                           open_apps=self._open_apps)
        self.watch = Watch(self._read_window, lambda text, when: self._ring({"id": secrets.token_hex(4), "text": text, "when": when, "routine": ""}), self.reminders.watch_downloads)
        self.planner = None  # the thread that works through a plan
        self.away = self.unasked = False  # nobody is there to say yes; a yes was missing
        self.watched: watched.Watched | None = None  # it has a reader of its own, so it is only made when it is needed
        self.release: dict | None = None  # a newer version, once GitHub told of one
        self.update: dict = {}  # what the window last heard about it
        self.no_update = threading.Event()  # ends the download
        self.leaving: Path | None = None  # the installer that takes over when Sayso has ended
        self.later: list[str] = []  # what the user wants after the task that is running
        self.outcomes: list[tuple[str, bool]] | None = None  # while a plan runs: what each step said, and whether it went well
        self.memory = Memory(self.saved)
        self.history = History(self.saved.file.parent, lambda: self.saved["history"])
        self.turbo = 0.0  # until when; never saved, so a restart ends it
        self.filled = "", "", False  # the last routine with blanks: its name as asked, what it became, and whether a blank was for a secret
        self.joining: threading.Event | None = None  # ends the ChatGPT sign-in that is going on in the browser
        self.did: list[str] = []  # the steps of this task, as the user sees them
        _secrets.update(self.keys.secret.values())
        # The message loop, the task and the keys each have a thread. This guards who is busy.
        self.lock = threading.RLock()
        self.last = ""  # the last task as the user said it, for "do that again"
        self.running: list[str] = []  # the apps that are open, when the user began to speak
        self.near: list[str] = []  # names in the window in front, for the speech model
        self.tongue = ""  # the language that was just spoken
        self.unsure = False  # words in another language wait for the user's look, and the task has not had them
        self.numbers: list[dict] = []  # the controls that show a number now
        self.doubt: tuple[str, str] | None = None  # a word that was heard, and the app or person that was perhaps meant
        self.asked: tuple[str, str, str] | None = None  # the same while the user is asked, with the whole sentence
        self.heard = self.voiced = ""  # what was just heard; the last request, when it was spoken
        self.back = False  # whether the last task can be taken back
        self.ended = float("-inf")  # when it ended
        self.rows: list[str] = []  # what the list of chats showed
        self.ready = voice.Ready()
        self.spot: tuple[tuple[int, int], float] | None = None  # where the mouse was when they began to speak
        self.dictating, self.dictated = False, (0, 0.0)  # and the window and time of the last one
        self.over = 0  # the window that was in front when Sayso was opened
        self.unshown: tuple[str, str, bool, bool, str, bool] | None = None  # a task that ended while the user was speaking
        self.logged = 0  # history lines already in the log
        self._esc_was, self._last_esc, self._release = False, 0.0, False
        self.controls = winio.Controls()
        self.stop = threading.Event()
        self.mic = threading.Event()  # the microphone button was pressed
        self.talking = self.pointed = False
        self.busy = self.closing = False
        self.agent: Agent | None = None
        self.model: Gemini | None = None
        self.answer: queue.Queue | None = None
        self.resume: queue.Queue = queue.Queue()  # what the user says after a pause; "" just continues
        self.steps: list[str] = []
        self.plan: Plan | None = None
        self.past: list[tuple[float, str]] = []
        self.setup: dict | None = None  # a setup file that waits for a yes
        self.opened = ""  # the app that opened while the user was still speaking
        self.who = ""  # who writes the next steps, as last shown
        self.shown = threading.Event()  # the windows are there
        self.checking = threading.Event()  # the check-up is using the microphone

    def run(self) -> None:
        for watch in (self._watch_keys, self._watch_clock):
            threading.Thread(target=watch, daemon=True).start()
        ready = asked = False
        try:
            for m in self.ui.messages():
                ready = True
                if m.get("t") == "quit":
                    asked = True
                    break
                try:
                    self.on(m)
                except Exception:  # one bad message must not close Sayso
                    note(f"Error while handling the message {str(m.get('t'))[:20]!r}", trace=True)
        finally:
            self.closing = True
            self.halt()
            self.controls.close()
            problem = self.ui.close()
            if problem:
                note(f"The window reported: {problem[-2000:]}")
            if self.leaving:
                try:
                    updates.install(self.leaving)
                except OSError:
                    note("The installer could not be started", trace=True)
                    subprocess.Popen(winio.helper("closed"))
            elif ready and not asked and settings.installed():
                subprocess.Popen(winio.helper("closed"))  # the windows ended by themselves, so nothing else can say it
        if not ready:
            raise RuntimeError(f"Sayso's window could not open.\n{problem}")

    def on(self, m: dict) -> None:
        kind = m["t"]
        if kind == "ready":
            opening.done()
            can_autostart = settings.installed()
            self.ui.send("init", version=NEWS[0], key=bool(self.keys), quiet="--background" in sys.argv, **{**self.saved, **self._lists(), "mode": self.mode()},
                         can_autostart=can_autostart, autostart=can_autostart and settings.starts_with_windows())
            self.board.restore()
            self.shown.set()
            self.plans.started()
            if self.saved["clips"]:
                CLIPS.start()
            threading.Thread(target=self._look_for_update, daemon=True).start()
            if "--background" not in sys.argv and self.saved["seen"] != NEWS[0]:
                self.saved.set("seen", NEWS[0])
                if self.keys:  # for a new user everything is new
                    self.result(NEWS[1], ok=True)
        elif kind == "board":
            self.board.on(m)
        elif kind == "key":
            threading.Thread(target=self._try_key, args=(m["key"],), daemon=True).start()
        elif kind == "set":
            if m["name"] == "autostart":
                settings.start_with_windows(m["value"])
            else:
                if m["name"] == "mode":
                    self.permit(m["value"])
                    return
                self.saved.set(m["name"], m["value"])
                if m["name"] == "clips":
                    (CLIPS.start if m["value"] else CLIPS.stop)()
                if m["name"] in ("teach", "learn"):
                    self.lists()  # which ones need no AI
        elif kind == "mics":
            self.ui.send("mics", names=voice.microphones(), chosen=self.saved["mic"])
        elif kind == "services":
            self.services()
            if self.keys.of("ollama"):
                threading.Thread(target=self._look_local, daemon=True).start()
        elif kind == "connect":
            threading.Thread(target=self._connect, args=(m["service"],), daemon=True).start()
        elif kind == "connect_stop":
            if self.joining:
                self.joining.set()
        elif kind == "test":
            threading.Thread(target=self._test, args=(m["service"],), daemon=True).start()
        elif kind == "key_add":
            threading.Thread(target=self._try_key, args=(m["key"], m["service"], m.get("base", ""), m.get("model", "")), daemon=True).start()
        elif kind == "models":  # a card was opened, or the user wants its list made anew
            threading.Thread(target=self._look_models, args=(m["of"], bool(m.get("again"))), daemon=True).start()
        elif kind == "choose":
            threading.Thread(target=self._choose, args=(m["of"], " ".join(m["model"].split())), daemon=True).start()
        elif kind == "key_name":
            self.keys.rename(m["id"], m["name"])
        elif kind == "job":
            self.keys.set_job(m["service"], m["job"], m["on"])
        elif kind == "fastest":
            self.keys.fastest_first()
            self.services()
        elif kind in ("key_move", "key_remove", "service_move"):
            if kind == "key_remove":
                self.keys.remove(m["id"])
                if m["id"] == "chatgpt":
                    threading.Thread(target=self.keys.login.sign_out, daemon=True).start()  # tells OpenAI too
            else:
                (self.keys.move if kind == "key_move" else self.keys.move_service)(m["id"], m["by"])
            self.services()
        elif kind == "routine":
            if m.get("remove"):
                self.saved.remove_routine(m["name"])
                for r in [r for r in self.saved["reminders"] if r["routine"] == m["name"]]:
                    self.reminders.remove(r["id"])  # it has nothing left to start
            else:
                self.saved.add_routine(m["name"], m["task"])
            self.lists()
        elif kind == "disallow":
            self.saved.set("allowed", [a for a in self.saved["allowed"] if a["shown"] != m["shown"]])
            self.lists()
        elif kind == "update":
            what = m["do"]
            if what == "look":
                self._ask_for_update()
            elif what == "stop":
                self.no_update.set()
            elif what == "page" and self.release:
                webbrowser.open(self.release["url"])
            elif what == "get" and self.release:
                if not self._can_update():
                    webbrowser.open(self.release["url"])
                elif self.update.get("s") != "loading":  # not twice for two clicks
                    self.no_update.clear()
                    self._tell_update("loading", show=True)
                    threading.Thread(target=self._get_update, daemon=True).start()
            elif what == "install" and self.release:
                self._install_update()
        elif kind == "history":
            if m.get("remove"):
                self.history.remove(m["remove"])
            elif m.get("clear"):
                self.history.clear()
            self.ui.send("history", list=self.history.search(m.get("words", "")), words=m.get("words", ""))
        elif kind == "reminder" and m["id"].startswith("plan"):
            if m["what"] == "remove":
                self.plans.remove(m["id"])
            elif m["what"] == "edit":
                self.ui.send("fill", text=self.plans.as_words(m["id"]))
            elif m["what"] in ("pause", "resume"):
                self.plans.pause(m["id"], m["what"] == "pause")
            else:
                self.plans.answer(m["id"], m["what"])
        elif kind == "reminder":
            if m["what"] == "remove":
                self.reminders.remove(m["id"])
            else:
                self.reminders.answer(m["id"], m["what"])
        elif kind == "checkup":
            threading.Thread(target=self._checkup, daemon=True).start()
        elif kind == "voice_check":
            threading.Thread(target=self._voice_check, daemon=True).start()
        elif kind == "voice_stop":
            self.checking.clear()
        elif kind == "run":
            self._learn_names(m.get("fixed", ""), m["task"])
            self.start(m["task"], m["mode"], m.get("follow", False), m.get("fresh", False), m.get("values"))
        elif kind == "typing":
            how, text = self._foresee(m["text"])
            self.ui.send("foresee", text=text, how=how, words=m["text"], rest=self._rest_of(m["text"]))
        elif kind == "snip":
            threading.Thread(target=self._snipped, args=(m["box"],), daemon=True).start()
        elif kind == "snip_drop":
            self.snip = None
        elif kind == "opened":
            self.over = int(m["window"])
            threading.Thread(target=self._selection, args=(self.over,), daemon=True).start()
        elif kind == "unlearn":
            self.memory.forget()
            self.lists()
        elif kind == "continue":
            text = m.get("text", "")
            self._learn_names(m.get("fixed", ""), text)
            # What it heard wrong it may already be doing. After a look at another language nothing was done yet.
            self.resume.put(f"You misheard me. I said: {text}" if m.get("fixed") and text and not self.unsure else text)
            self.unsure = False
        elif kind == "fix" and self.agent:
            self.agent.hold.set()
        elif kind == "trust":
            self.saved.set("trusted", sorted({*self.saved["trusted"], m["language"]}))
        elif kind == "next" and self.agent:
            self.agent.next.set()
        elif kind == "hush":
            self.hushed = True
        elif kind == "going":
            self.ui.send("going", **going.report(self.saved["runs"], NEWS[0]))
        elif kind == "going_clear":
            self.saved.set("runs", [])
            self.ui.send("going", **going.report([], NEWS[0]))
        elif kind == "pair":
            two = snip.pair(*self.pair) if self.pair else []
            self.ui.send("pair", before=two[0] if two else "", after=two[1] if two else "")
        elif kind == "stop":
            self.halt()
        elif kind == "mic":
            self.mic.set()
        elif kind == "answer" and self.answer:
            self.answer.put("always" if m.get("always") else "rest" if m.get("rest") else m["yes"])

    # -- how much Sayso may do by itself
    def mode(self) -> str:
        return "turbo" if time.monotonic() < self.turbo else self.saved["mode"]

    def permit(self, mode: str) -> None:
        """Turbo only ever comes from a press in Sayso's own window, never from words: those can be misheard, or come from a video.
        "off" ends it, and the mode from before is back."""
        self.turbo = time.monotonic() + TURBO_SECONDS if mode == "turbo" else 0.0
        if mode not in ("turbo", "off"):
            self.saved.set("mode", mode)
        self._calm(self.agent)
        note(f"permission mode: {mode}")
        self._tell_mode()
        self.lists()

    def _calm(self, agent: Agent | None) -> None:
        """A task that is running loses Turbo as well."""
        if agent and agent.ask == "never" and self.mode() != "turbo":
            agent.ask = "always" if self.saved["mode"] == "always" else "auto"

    def _tell_mode(self) -> None:
        left = max(0, self.turbo - time.monotonic())
        self.ui.send("mode", mode=self.mode(), teach=self.saved["teach"], way=self.saved["way"], until=f"{datetime.fromtimestamp(time.time() + left):%H:%M}" if left else "")

    def _switch(self, words: str) -> str:
        """"Switch to Plan". Returns what to say, or "" when it is about something else."""
        if not (to := instant.mode_in(words)):
            return ""
        if to == "turbo":
            return "Turbo can only be turned on by hand, so a misheard word can't do it. Click the mode in the bar."
        if to.startswith("teach"):
            self.saved.set("teach", to == "teach")
            self._tell_mode()
            self.lists()
            return "I'll show you how, and you do the clicking." if to == "teach" else "I'll do the work myself again."
        if to in ("hands", "alongside"):
            self.saved.set("teach", False)
            self.saved.set("way", to)
            self._tell_mode()
            self.lists()
            return "I'll work alongside you now, without your mouse." if to == "alongside" else "I'll use your mouse and keyboard now."
        if self.saved["teach"]:
            self.saved.set("teach", False)
        self.permit("off" if to == "turbo off" else to)
        return f"I'm in {instant.MODES[self.mode()]} now."

    def _allow(self, entry: dict) -> None:
        self.saved.set("allowed", [*(a for a in self.saved["allowed"] if a["shown"] != entry["shown"]), entry][-100:])
        self.lists()

    def _try_key(self, key: str, service: str = "", base: str = "", own: str = "") -> None:
        """A new key is tried before it is kept. `service`: where the user pasted it in the settings, "" at the first start."""
        bad = lambda text: self.ui.send("add_bad", service=service, text=text) if service else self.ui.send("key_bad", text=text)
        if not (key.isascii() and key.isprintable()):
            bad("That doesn't look like a key. Copy it again.")
            return
        _secrets.add(key)
        model, problem = None, WRONG
        try:
            of = service_of(key, service)
            if of == "custom":
                base, key = check_address(base), key or NOKEY
            model = Gemini(key, MODELS["Smart"]) if of == "gemini" else Chat(of, key, own_model=own, base=base)
            model.check()
            problem = NOT_SAVED
            self.keys.add(of, key, base, own)
        except (ModelError, ValueError) as exc:
            note(f"The key was not accepted: {exc}")
            bad(str(exc))
        except Exception:
            note("The key could not be checked or saved", trace=True)
            bad(problem)
        else:
            self.services(added=True)
            if not service:
                self.ui.send("key_ok")
        finally:
            if model:
                model.close()

    def _connect(self, service: str) -> None:
        """ChatGPT: the user signs in on OpenAI's own page, in their browser. Ollama and LM Studio: looks for them on this PC."""
        try:
            if service == "chatgpt":
                if self.joining:
                    self.joining.set()  # an older try that nobody waits for any more
                mine = self.joining = threading.Event()
                self.keys.login.sign_in(webbrowser.open, mine)
            elif service == "lmstudio":
                server = Chat("lmstudio", NOKEY)
                try:
                    server.check()
                finally:
                    server.close()
            else:
                self._look_local(tell=False)
                if self.keys.local is None:
                    raise ModelError("I can't find Ollama on this PC. Install it or open it, then try again.")
                seeing = [m["name"] for m in self.keys.local if m["sees"]]
                if not seeing:
                    raise ModelError(f"Ollama has no model that can see pictures yet. Get one with this command: ollama pull {GOOD}")
                if self.saved["local_model"] not in seeing:
                    self.saved.set("local_model", seeing[0])
            self.keys.connect(service)
        except ModelError as exc:
            note(f"{service} was not connected: {exc}")
            self.ui.send("add_bad", service=service, text=str(exc))
        except Exception:
            note(f"{service} could not be connected", trace=True)
            self.ui.send("add_bad", service=service, text=WRONG)
        else:
            self.services(added=True)

    def _look_local(self, tell: bool = True) -> None:
        was = self.keys.local, self.keys.looked
        try:
            self.keys.local = catalog()
        except ModelError as exc:
            note(f"Ollama: {exc}")
            self.keys.local = None
        self.keys.looked = True
        if tell and was != (self.keys.local, True):
            self.services()

    def _look_models(self, of: str, again: bool = False) -> None:
        """Finds out which models a service has for the user, when it is time or `again` when they ask. Free, except for a word from each of Google's and Groq's."""
        if of == "ollama":
            self._look_local()
            return
        k, what = self.keys.holder(of), "all" if again else self.keys.due(of)
        if not k or not what or of in self.keys.looking:
            return
        self.keys.looking.add(of)
        self.keys.said.pop(of, None)
        self.services()
        made = []

        def make():
            made.append(self._member(k))
            return made[-1]

        try:
            found = choices.usable(k["service"], make, self.keys.models(of) if what == "busy" else ())
            if not found:
                raise ModelError(f"{self.keys.label(k['id'])} has no model that Sayso can use now.")
            self.keys.keep_found(of, found, what == "busy")
        except ModelError as exc:
            note(f"The models of {k['service']}: {exc}")
            self.keys.said[of] = str(exc)
        except Exception:
            note(f"The models of {k['service']} could not be listed", trace=True)
            self.keys.said[of] = WRONG
        finally:
            self.keys.asked[of] = time.monotonic()
            self.keys.looking.discard(of)
            self.keys.count(k["id"], sum(m.calls for m in made))
            self.services()

    def _choose(self, of: str, model: str) -> None:
        """Another model for a service, or "" to let Sayso choose. One that didn't answer yet is tried first, with one word."""
        k = self.keys.holder(of)
        if not k:
            return
        known = next((m for m in self.keys.models(of) if m["name"] == model), None)
        self.keys.said.pop(of, None)
        self.keys.trying[of] = model
        verdict, said = "yes", ""
        try:
            if model and not settings.MODEL.fullmatch(model):
                verdict, said = "no", "That isn't the name of a model."
            elif model and of != "ollama" and not (k["service"] in choices.TRIED and known and not known["busy"]):
                self.services()
                member = self._member(k)
                try:
                    verdict, said = choices.attempt(member, model)
                finally:
                    member.close()
                    self.keys.count(k["id"], member.calls)
            if self.keys.trying.get(of) != model:
                return  # another one was picked meanwhile
            if verdict != "no":
                self.keys.choose(of, model)
        except Exception:
            note(f"The model of {k['service']} could not be changed", trace=True)
            verdict, said = "no", WRONG
        if self.keys.trying.get(of) != model:
            return
        title = known["title"] if known else model
        if verdict == "no":
            note(f"{model} was not taken for {k['service']}: {said}")
            self.keys.said[of] = f"{title} can't be used. {re.split(' (?:Choose|Change|Switch) ', said)[0]}"
        elif verdict == "busy":
            self.keys.said[of] = f"{title} is chosen, but it couldn't be tried yet. {said}"
        del self.keys.trying[of]
        self.services()

    def _test(self, service: str) -> None:
        """Asks a service whether it would answer. Uses up nothing of a limit, except for one word from ChatGPT."""
        for k in self.keys.of(service):
            try:
                if service == "ollama":  # costs nothing here, so it really answers, and the user sees how quick this PC is
                    self._look_local(tell=False)
                    began, model = time.monotonic(), self._member(k)
                    try:
                        "".join(model.plan("Say ok.", None, "Answer with one word."))
                    finally:
                        model.close()
                    said = f"answered in {time.monotonic() - began:.1f} s"
                else:
                    began = time.monotonic()
                    self._try_kept(k)
                    said = f"answered in {time.monotonic() - began:.1f} s" if service == "chatgpt" else "key accepted"
            except (ModelError, ValueError) as exc:
                said = str(exc)
            except Exception:
                note(f"Error while testing {service}", trace=True)
                said = WRONG
            self.keys.tried[k["id"]] = said, time.monotonic()
        self.services()

    def _member(self, k: dict, model: str = ""):
        """Who answers for a key. `model`: the one of Google's to use."""
        key, level, own = self.keys.secret[k["id"]], self.saved["model"], self.keys.own(k)
        if k["service"] == "gemini":
            return Gemini(key, model or own or MODELS[level])
        if k["service"] == "chatgpt":
            from .chatgpt import ChatGPT
            return ChatGPT(self.keys.login, level, own)
        if k["service"] == "ollama":
            return Ollama(own)
        return Chat(k["service"], key, level, own, k.get("base", ""))

    def _team(self, job: str) -> Team:
        """Everyone who does this job, in the user's order, with each of their keys."""
        made: dict[str, Gemini | Chat] = {}

        def who(job: str) -> list:
            for service in self.keys.doing(job):
                for k in self.keys.of(service):
                    if k["id"] not in made:
                        made[k["id"]] = self._member(k, HEARING if job == "speech" else "")
                        made[k["id"]].key_id = k["id"]
                    yield made[k["id"]]

        members = list(who(job))
        if not members:
            what = {"teach": "teach", "speech": "write down speech"}.get(job, "do tasks")
            raise ModelError(f"No connector is set to {what}. Choose one in Settings, under Connectors.")
        team = Team(members, [] if job == "speech" else list(who("safety")))
        team.timed = self.keys.timed
        return team

    def _count(self, team) -> None:
        for member in getattr(team, "everyone", ()):
            self.keys.count(getattr(member, "key_id", ""), member.calls)

    def _asking(self, member) -> None:
        name = self.keys.label(getattr(member, "key_id", ""))
        if name != self.who:
            self.who = name
            self.ui.send("who", name=name)

    def services(self, added: bool = False) -> None:
        self.ui.send("services", list=self.keys.shown(), key=bool(self.keys), added=added, fastest=self.keys.can_be_faster())

    # -- what the interface shows
    def lists(self) -> None:
        self.ui.send("lists", **self._lists())

    def _lists(self) -> dict:
        """`quick`: the ones that need no AI."""
        recent, names = self.saved["recent"], [r["name"] for r in self.saved["routines"]]
        quick = [t for t in (*names, *recent) if self._foresee(self.saved.routine(t) or t)[0] not in ("", "routine")]
        return {"routines": self.saved["routines"], "recent": recent, "reminders": [*self.reminders.shown(), *self.plans.shown()], "quick": quick, "learned": len(self.saved["learned"]),
                "allowed": [a["shown"] for a in self.saved["allowed"]]}

    def _foresee(self, words: str) -> tuple[str, str]:
        """How a request would be done without the AI, "pc" or "memory", or "answer" with the answer itself. Two empty ones when the AI has to read it."""
        words = self._in_english(words.strip())
        if self.snip or self.saved["teach"] or self.mode() not in ("auto", "turbo") or not words:
            return "", ""
        if undo.asked(words):
            return "pc", f"Take back {undo.about()}"
        try:
            if (found := blanks.find(self.saved["routines"], words)) and found[1] and not found[2]:
                return "routine", blanks.fill(found[0]["task"], found[1])
            if known := self.memory.find(words):
                steps = [describe(c := command(s), s.get("on", ["", ""])[1]) for s in known["steps"]]
                return "memory", ", then ".join([steps[0], *(s[:1].lower() + s[1:] for s in steps[1:3])]) + (f" and {len(steps) - 3} more" if len(steps) > 3 else "")
            if now := self._instant(words, "this window"):
                if not now.lines:
                    return "answer", now.say
                return "pc", now.say if now.lines[0].startswith("draw") else describe(parse(now.lines[0]))
            if app := early.only_opens(words, self.controls.known_apps()) if self.saved["early"] else None:
                return "pc", f"Open {app[0]}"
        except Exception:  # only a hint
            note("Error while looking ahead", trace=True)
        return "", ""

    def _rest_of(self, words: str) -> str:
        """What the bar offers to add with Tab."""
        if self.snip:  # the words are about the picture
            return ""
        try:
            own = [*(r["name"] for r in self.saved["routines"]), *self.saved["recent"], *self.history.often()]
            return complete.rest(words, own, [a[0] for a in self.controls.known_apps()])
        except Exception:  # only a hint
            note("Error while finishing a sentence", trace=True)
            return ""

    # -- a part of the screen
    snip = None  # the picture, until something was asked about it

    def _snipped(self, box: list[int]) -> None:
        """The user drew a box. The picture stays in memory, and goes to the AI only with a question."""
        self.snip = None
        left, top, right, bottom = map(int, box)
        if right - left < 8 or bottom - top < 8:
            self.ui.send("snipped", picture="")
            return
        never, front = self.saved["never"], self.over
        winio.hide = lambda exe, title: bool(safety.barred(never, exe, title))
        try:
            exe = winio.window_exe(front) if front else ""
            if never.strip() and exe in safety._BROWSERS:
                url = next((e.get("value") or "" for e in self.controls.of(front) if e["role"] == "Edit" and safety.ADDRESS_BAR.search(e["name"])), "")
                if safety.barred(never, exe, winio.window_title(front), url):
                    self.result("That site is on your list of things I never touch, so I took no picture of it.")
                    return
            img = winio.screenshot((left, top, right, bottom))
            self.snip = img
            self.ui.send("snipped", picture=snip.thumbnail(img))
        except Exception:
            note("Error while taking a part of the screen", trace=True)
            self.result("I couldn't take that picture. Try again.")

    def _about(self, agent: Agent, img, task: str) -> str:
        """One question about the picture, and one request for it."""
        self.model = agent.model = self._team("tasks")
        self.model.asking = self._asking
        agent.img, agent.look = snip.sized(img), lambda *a, **k: None  # it looks at the picture, never at the screen
        agent.log("status", "Reading it" if task in (snip.COPY, snip.TRANSLATE) else "Looking at it")
        text = snip.answer(list(agent.think(lambda: snip.request(task, self.saved["language"], agent.standing), snip.SYSTEM)))
        agent.guard_stop()
        if not text:
            return "I see no text in that box." if task in (snip.COPY, snip.TRANSLATE) else "I got no answer. Try again."
        agent.ok = True
        if task == snip.COPY:
            do_files.clipboard_write(text)
            return "Copied:\n" + text
        return text

    # -- the day
    def _day(self, agent: Agent, task: str) -> str:
        if when := day.recap(task):
            agent.ok = True
            if not self.saved["history"]:
                return "Past tasks are turned off in Settings > Memory, so I can't tell."
            return day.summary(self.history.search("", 500), when, datetime.now())
        if not day.brief(task):
            return ""
        place, weather = day.home(self.saved["facts"]), ""
        if place:
            agent.log("status", "Looking at your day")
            try:
                weather = "\n".join(do_facts._weather_run(parse(f"weather {instant._quoted(place)}"), agent).splitlines()[:2])
            except (ValueError, OSError):
                weather = "I couldn't get the weather."
        planned = self.plans._listed("today")
        missed = self.plans.missed() if any(not r["seen"] for r in self.saved["ran"]) else ""
        use = shutil.disk_usage(Path.home().anchor)
        agent.ok = True
        return day.briefing(datetime.now(), weather, "" if planned.startswith("Nothing is planned") else planned, missed, (use.free, use.total), place)

    # -- a message to somebody
    def _message(self, agent: Agent, steps: str, want: message.Message | None) -> str:
        """Finds the chat, makes sure it is the right one, types, and sends like anybody would: with the usual question."""
        from . import do_windows  # here, as it needs extras.py first
        if not want:
            return ""
        names = message.names(want.app)
        front = winio.window_exe(winio.foreground())
        app = next((n for n in names if do_windows.is_open(n)), "") or next((a[0] for n in names for a in self.controls.known_apps() if a[0].casefold() == n.casefold()), "")
        if not want.app:  # the chat app in front, or the only one that is open
            open_ = [(kind, n) for kind, all_ in message.APPS.items() for n in all_ if do_windows.is_open(n)]
            kinds = {kind for kind, _ in open_}
            app = next((n for kind, n in open_ if kind in front.casefold()), "") or (open_[0][1] if len(kinds) == 1 else "")
        if not app:
            return ""
        kind = next(k for k, all_ in message.APPS.items() if app.casefold() in [n.casefold() for n in all_] or want.app.startswith(k))
        text = want.text
        if want.language:
            self.model = agent.model = self._team("tasks")
            self.model.asking = self._asking
            agent.log("status", "Translating")
            text = edits.tidy("".join(agent.think(lambda: edits.request("translate", text, want.language, ""), edits.SYSTEM, see=False)), text)
            agent.guard_stop()
            if not text:
                return ""
        if want.who:
            said = agent.at_once(steps, [f"open {instant._quoted(app)}"], "ok")
            if agent.refused or not said:
                return said
        elif kind not in front.casefold():
            return ""  # “them” is only clear in the chat in front
        try:
            jump = message.JUMP.get(kind, "")
            there = self._chat(agent, steps, want.who, jump) if want.who else self._open_chat(agent)
            if want.who and not there and not agent.refused and (like := self._sounds_like(agent, want.who)):
                there = self._chat(agent, steps, like, jump)
            if agent.refused:
                return agent.refused[0]
            if there and want.who and self.saved["names"] and self.saved["history"]:
                self._know(self._open_chat(agent) or there)  # heard right the next time
            if there and not text:
                agent.ok = True
                return f"The chat with {there} is open."
            if there:
                agent.named, agent.sending = ("type",), True
                right = lambda: bool(agent.focused) and message.shows(there, winio.window_title(agent.hwnd), agent.focused["name"])
                said = agent.at_once(steps, lambda: [f"type {instant._quoted(text)}", "press enter"] if right() else [], f"Sent to {there}: “{text}”")
                if said:
                    return said
        finally:
            agent.named, agent.sending = None, False
        agent.ok = False
        agent.history.append(f"(“{app}” is open. {'The chat with ' + there + ' is open too.' if there else 'I could not find the chat with ' + (want.who or 'them') + '.'}{' The text to send is: ' + text if text else ''}{'. It is typed into the box already, but not sent' if agent.did and agent.did[-1][0].verb == 'type' and agent.did[-1][0].text == text else ''})")
        return ""

    def _sounds_like(self, agent: Agent, who: str) -> str:
        """Somebody in the list of chats, or written to before, whose name sounds like this one. The user says whether it is them."""
        rows = [r for r in self.rows if "direct message" in r.casefold()] or self.rows
        have = {names.key(a[0]) for a in self.controls.known_apps()}
        people = [n for n in (*map(message.person, rows), *names.split(self.saved["words"])) if 1 < len(n) <= 40 and names.key(n) not in have]
        r, name = names.nearest(who, list(dict.fromkeys(people)))
        if r < 0.5 or name.casefold() == who.casefold() or not self.confirm(f"Open the chat with {name}", f"I can't find “{who}”, and {name} sounds like it"):
            return ""
        if self.saved["names"]:
            self._know(name, who)
        return name

    def _open_chat(self, agent: Agent) -> str:
        """Who the chat in front is with, when its box to type in has the keyboard."""
        agent.look()
        f = agent.focused
        return message.other(f["name"]) if f and f["role"] in ("Edit", "Document") and not f["password"] and not agent.private else ""

    def _chat(self, agent: Agent, steps: str, who: str, jump: str) -> str:
        """Opens the chat with `who` and gives back the name it has there, or "" when it is not certainly the right one."""
        def rows() -> list[dict]:
            agent.look()
            return [e for e in agent.items if e["role"] in direct._ROWS and not re.search(r"\b(?:server|channel|category)\b", e["name"], re.I)] if not agent.private else []

        def field() -> str:
            f = agent.focused
            return f["name"] if f and f["role"] in ("Edit", "Document") and not f["password"] else ""

        def go(items: list[dict]) -> str:
            n, _ = direct.find(who, items, agent.screen)
            if not n:
                return ""
            row = items[n - 1]
            name = message.person(row["name"])
            agent.named = agent.ident(row)
            if not agent.at_once(steps, lambda: [f"click #{i}" for i, e in enumerate(agent.items, 1) if agent.ident(e) == agent.ident(row)][:1], "ok") or agent.refused:
                return ""
            for _ in range(8):
                if agent.stop.wait(0.25):
                    raise Stopped("Stopped.")
                agent.look()
                if field() and message.shows(name, winio.window_title(agent.hwnd), field()):
                    return name
            return ""
        first = rows()
        self.rows = [e["name"] for e in first]
        if field() and message.shows(who, winio.window_title(agent.hwnd), field()):
            return who  # it is open already
        if there := go([e for e in first if re.search(r"direct message", e["name"], re.I)] if jump == "ctrl+k" and any("direct message" in e["name"].casefold() for e in first) else first if not jump else []):
            return there
        if not jump or agent.refused:
            return ""
        agent.named = ("type",)
        if not agent.at_once(steps, [f"press {jump}"], "ok") or agent.refused or agent.stop.wait(0.5):
            return ""
        before = {agent.ident(e) for e in first}
        if not agent.at_once(steps, [f"type {instant._quoted(who)}"], "ok") or agent.refused:
            return ""
        for _ in range(6):
            if agent.stop.wait(0.35):
                raise Stopped("Stopped.")
            if new := [e for e in rows() if agent.ident(e) not in before]:
                if there := go(new):
                    return there
                break
        agent.at_once(steps, ["press esc"], "ok")
        return ""

    def _instant(self, words: str, front: str = "") -> instant.Now | None:
        return instant.read(words, datetime.now(), lambda: front or self._title(), set(self.board.items), self.controls.known_apps)

    @staticmethod
    def _title() -> str:
        hwnd = winio.foreground()
        return "" if winio.is_ours(hwnd) else winio.window_title(hwnd)

    # -- names, so that they are heard right
    def _expected(self) -> list[str]:
        """Names in the window in front. It is read while the user speaks, and only what the user lets Sayso see."""
        hwnd = winio.foreground()
        hwnd = self.over if winio.is_ours(hwnd) else hwnd
        title, exe = winio.window_title(hwnd), winio.window_exe(hwnd)
        if not hwnd or safety.sealed(exe, title) or safety.barred(self.saved["never"], exe, title):
            return []
        items = self.agent.items if self.agent and hasattr(self.agent, "items") else self.controls.of(hwnd)
        url = next((e.get("value") or "" for e in items if e["role"] == "Edit" and safety.ADDRESS_BAR.search(e["name"])), "")
        if safety.barred(self.saved["never"], exe, title, url) or safety.money(exe, title, url):
            return []
        return names.on_screen(title, items)

    def _look_for_names(self) -> None:
        try:
            self.running = orders.open_names([a[0] for a in self.controls.known_apps()])
            names.known()
            self.near = self._expected()
        except Exception:  # only a help
            note("The names on the screen could not be read", trace=True)

    def _written_down(self, team, wav: bytes, first: bool = True) -> str:
        """The words, with the names in them put right. `first`: this is how the sentence begins."""
        if not self.saved["names"]:
            return team.transcribe(wav)
        try:
            apps = [a[0] for a in self.controls.known_apps()]
        except Exception:
            apps = []
        mine, taught = names.split(self.saved["words"]), names.taught(self.saved["words"])
        text = team.transcribe(wav, names.hints([*mine, *self.running], self.near, apps))
        language = getattr(text, "language", "")
        try:
            english, order = language in ("", "English"), not self.dictating
            right = names.fix(text, mine, [*self.near, *apps], english, order, taught)
            if english and order and right:
                right = orders.begun(right, [*self.running, *apps]) if first else right
                right, doubt = orders.apps_meant(right, apps, self.running, taught)
                have = {names.key(a) for a in apps}
                right, who = orders.people_meant(right, [n for n in mine if names.key(n) not in have], taught, not doubt)
                self.doubt = self.doubt or doubt or who
        except Exception:
            note("The names could not be checked", trace=True)
            return text
        if right != text:
            note(f"names put right: {text} -> {right}")
        return Heard(right, language)

    def _ask_name(self, said: str, during: bool) -> None:
        """The words with the app or person that was probably meant. Enter goes on."""
        heard, name = self.doubt
        self.asked = heard, name, said
        self.ui.send("check_words", text=said, language="", heard=heard, name=name, during=during)

    def _learn_names(self, old: str, new: str) -> None:
        """A name the user put right by hand is known from now on."""
        asked, self.asked = self.asked, None
        if not new or not self.saved["names"]:
            return
        if asked:  # "Did you mean Claude?"
            heard, name, said = asked
            if new.strip() == said.strip():
                self._know(name, heard)
            for was, now in names.swapped(said, new):
                if names.key(was) == names.key(name):
                    self._know(now, "" if names.key(now) == names.key(heard) else heard)  # what it heard was right: no more questions about it
            return
        for heard, name in names.corrected(old, new) if old else ():
            self._know(name, heard)

    def _know(self, name: str, heard: str = "") -> bool:
        """Keeps a name in My words, and what is heard instead of it as "glow = Claude". Whether that is new."""
        words = self.saved["words"]
        mine = names.split(words)
        try:
            apps = [a[0] for a in self.controls.known_apps()]
        except Exception:
            apps = []
        if heard and not orders.teachable(heard, name, [*mine, *apps]):
            heard = ""
        if re.search(r"[=,;\n]", name) or len(names.key(name)) < 2 or (names.taught(words).get(names.key(heard)) == name if heard else name in mine):
            return False
        lines = [line for line in words.splitlines() if line.strip() and not (heard and names.key(heard) in names.taught(line))]
        text = "\n".join([*lines, f"{heard} = {name}" if heard else name])
        if len(text) > 4000:
            return False
        self.saved.set("words", text)
        self.ui.send("words", text=text)
        note(f"learned: {heard} = {name}" if heard else f"learned: {name}")
        return True

    def _another_language(self, text: str) -> str:
        """The language to warn about: another than English, which the user has not said is fine."""
        tongue = self.tongue
        if not text or tongue in ("", "English", tongues.NAMES.get(self.saved["second"]), *self.saved["trusted"]) or all(map(names.known().plain, re.findall(r"[^\W_]+", text))):
            return ""  # one English word can sound like any language
        return tongue

    def _selection(self, hwnd: int) -> None:
        """Whether text is selected in the window the user came from. It stays on this PC until they press one of the buttons."""
        text = ""
        try:
            title, exe = winio.window_title(hwnd), winio.window_exe(hwnd)
            if hwnd and not self.busy and not winio.is_ours(hwnd) and not safety.sealed(exe, title) and not safety.barred(self.saved["never"], exe, title):
                text = " ".join(self.controls.selected_text(hwnd, edits.MOST).split())
        except Exception:
            note("The selection could not be read", trace=True)
        self.ui.send("picked", text=text[:160] if len(text) > 1 else "", language=self.saved["language"])
        self.controls.apps()  # so that "open ..." is known while they type

    def working(self, text: str) -> None:
        with self.lock:  # never on top of "listening"
            if not self.talking:
                self.ui.send("state", s="working", text=text)

    def result(self, text: str, task: str = "", preview: bool = False, ok: bool = False, how: str = "", back: bool = False) -> None:
        """`back`: there is something to undo. `ok` only when the task really got somewhere; the face cheers for that and nothing else.

        `how`: "pc" or "memory" when no AI was asked what to do, "learned" when none will be next time, "text" for the selected text."""
        if self.outcomes is not None:
            self.outcomes.append((text, ok))
        self.ui.send("result", text=text, task=task, preview=preview, ok=ok, how=how, undo=back, pair=bool(self.pair and task))

    def log(self, kind: str, text: str) -> None:
        self._log_history()
        note(f"{kind}: {redact(text)[:200]}")
        if kind == "skipped":
            return
        # A previewed step is approved as shown, so none of it may be cut off.
        text = " ".join(text.split())[:None if kind == "plan" else 120]
        if kind == "plan":
            self.steps.append(text)
            self.stop.wait(0.8)  # long enough to see where the pointer is
        elif kind == "blocked":
            self.ui.send("step", text=text, skipped=True)
            self.working("Skipped: " + text)
            self.stop.wait(0.8)
        else:
            if kind == "act":
                self.did.append(text)
                self.ui.send("step", text=text, skipped=False)
            self.working(text)

    def _log_history(self) -> None:
        """Each command with its outcome, as the agent noted it."""
        if self.agent:
            new = self.agent.history[self.logged:]
            self.logged += len(new)
            for entry in new:
                note("  " + redact(entry)[:300])

    def point(self, x: int, y: int, label: str, look: str = "click", around: list[int] | None = None) -> None:
        self.pointed = True
        self.ui.send("point", x=x, y=y, label=" ".join(label.split())[:80], look=look, around=around)

    def teach(self, text: str) -> None:
        while self.talking and not self.stop.is_set():  # the next step waits until they have spoken
            time.sleep(0.05)
        if not self.pointed:
            self.ui.send("unpoint")  # this step has no place, so the last one must not stay marked
        self.pointed = False
        self.ui.send("teach", text=text)

    def confirm(self, action: str, why: str, entry: dict | None = None, patience: int = 60) -> bool | str:
        """Called from the task thread. No answer in a minute counts as no. With an `entry` the user can also say "always".

        Raises Interrupted when the user starts to speak: they are not saying no, they want to change something.
        """
        if self.stop.is_set():
            return False
        if self.away:
            self.unasked = True
            return False
        self.answer = answer = queue.Queue()
        try:
            if not (self.agent and self.agent.hold.is_set()):
                self.working("Waiting for you")
                self.ui.send("ask", action=action, why=f"I'm asking because {why}.", always=entry["shown"] if entry and why != EVERY else "", rest=why == EVERY)
            for _ in range(patience * 10):
                if self.agent and self.agent.hold.is_set():
                    raise Interrupted
                if self.stop.is_set():
                    return False
                try:
                    return answer.get(timeout=0.1)
                except queue.Empty:
                    pass
            self.unasked = True
            return False
        finally:
            self.answer = None
            self.ui.send("ask_close")

    # -- waiting for the user
    pair = None  # the screen before and after the last task, in memory only
    hushed = False  # the user wants it to wait, however still the mouse lies

    def _waiting(self, left: int, midway: bool = False, again: bool = False) -> None:
        """Why nothing happens, on the screen. `left`: the seconds until it goes on by itself, 0 when the user has to say so."""
        self.ui.send("waiting", left=left, later=self.later, again=again, text="You took over in the middle of a step. Check what is there, then press Continue." if midway else "You moved the mouse, so I'm waiting.")

    def _put_off(self, words: str) -> bool:
        """"After this, message Sam" while a task runs: it waits for its turn."""
        m = LATER.fullmatch(words.strip(" .!")) if self.outcomes is None else None
        if not m or not (m["comma"] or orders._VERBS.match(m["todo"])):
            return False
        if len(self.later) >= 5:
            self.log("status", "Five tasks are waiting already")
        else:
            self.later.append(" ".join(m["todo"].split()))
            self.log("status", f"After this: {self.later[-1]}")
        self.stop.wait(1.2)  # long enough to read
        return True

    def pause(self) -> str:
        """Called from the task thread after the user took the mouse or began to speak.

        Only the mouse was moved, and now it lies still: then it goes on by itself, after a countdown the user can stop."""
        self._log_history()
        agent, self.hushed = self.agent, False
        spoken = not agent or agent.hold.is_set()
        calm = not spoken and not agent.midway
        spot, front, still, told = agent.hands.cursor() if calm else (0, 0), winio.foreground(), time.monotonic(), None
        winio.pressed()  # what came before does not count
        with self.lock:
            if not self.talking and self.resume.empty():
                self.ui.send("state", s="paused")
                if not spoken:
                    self._waiting(GO_ON_SECONDS if calm else 0, agent.midway)
        changes: list[str] = []
        for tick in range(1, PAUSE_SECONDS * 10 + 1):
            if self.stop.is_set():
                return ""
            try:
                changes.append(self.resume.get(timeout=0.1))
            except queue.Empty:
                if calm:
                    now = agent.hands.cursor()
                    if self.hushed or self.talking or agent.hold.is_set() or winio.pressed() or winio.foreground() != front:
                        calm = False  # they are doing something, so it is theirs until they say so
                        if not self.talking:
                            self._waiting(0, agent.midway)
                        continue
                    if now != spot:
                        spot, still = now, time.monotonic()
                    left = GO_ON_SECONDS - int(time.monotonic() - still)
                    if left <= 0:
                        self.working("Going on")
                        return ""
                    if left != told:
                        told = left
                        self._waiting(left)
                elif not spoken and tick % 600 == 300 and not self.talking:  # after half a minute, then every minute
                    self._waiting(0, agent.midway, True)
                continue
            calm = False
            self.working("Going on")
            time.sleep(0.25)  # the interface is giving the keyboard back
            changes.append(self._said())
            if not self.talking:  # still speaking: wait for the rest of it
                change = " ".join(filter(None, changes))
                return "" if self._put_off(change) else change
        raise Stopped("I stopped because you took over and 10 minutes went by. Ask me again when you're ready.")

    def _said(self) -> str:
        """Everything said or typed that no task has taken yet."""
        words = []
        while not self.resume.empty():
            words.append(self.resume.get_nowait())
        return " ".join(filter(None, words))

    # -- reminders
    def _ring(self, r: dict) -> None:
        note(f"a reminder rings: {len(r['text'])} characters")
        self.ui.send("remind", **{k: r[k] for k in ("id", "text", "when", "routine")})

    def _watch_clock(self) -> None:
        self.shown.wait()
        while not self.closing:
            try:
                self.reminders.tick()
                self.plans.tick()
                if not self.busy:
                    self.watch.tick()
                if self.turbo and time.monotonic() >= self.turbo:
                    self.permit("off")
            except Exception:
                note("Error in the reminders", trace=True)
            time.sleep(1)

    # -- learning by watching
    def _watching(self, task: str) -> bool:
        words, name = watched.split_name(task)
        active = bool(self.watched and self.watched.active)
        kind = watched.asked(words, active)
        if not active:
            if kind != "start":
                return False
            if self.busy:
                self.result("I'm still busy with the last task.")
                return True
            self.working("Getting ready to watch")
            self.watched = self.watched or watched.Watched(winio.Controls())
            self.watched.start(ready=lambda: self.result("I'm watching your clicks. Do it once, then say “done”, or “forget it”.", ok=True))
        elif kind == "cancel":
            self.watched.cancel()
            self.result("Forgotten. Nothing was saved.", ok=True)
        elif kind == "stop":
            if steps := self.watched.stop():
                threading.Thread(target=self._keep_watched, args=(steps, name, self.watched.left_out), daemon=True).start()
            else:
                self.result("I saw nothing I could repeat.")
        else:
            self.result("I'm still watching. Say “done” or “forget it” first.")
        return True

    def _keep_watched(self, steps: list[str], name: str, left: int) -> None:
        self.stop.clear()
        name, task = name or watched.name_of(steps, [r["name"] for r in self.saved["routines"]]), watched.as_task(steps)
        more = f". I left out {left} click{'s' * (left != 1)} on things without a name" if left else ""
        if self.confirm(task, f"this becomes the routine “{name}”{more}", patience=300):
            self.saved.add_routine(name, task)
            self.lists()
            self.result(f"Saved “{name}”. Say its name to run it.", ok=True)
        else:
            self.result("I didn't save it.", ok=True)

    # -- plans
    def _read_window(self, hwnd: int) -> str | None:
        """The text of a window that is watched, None when it is gone or private."""
        title, exe = winio.window_title(hwnd), winio.window_exe(hwnd)
        if not title or safety.sealed(exe, title) or safety.barred(self.saved["never"], exe, title):
            return None
        return self.controls.page_text(hwnd, 20000)

    def _known(self, task: str) -> str:
        """What the user wants kept for good, their own words for things, and the file that carries it to another PC."""
        setup, self.setup = self.setup, None
        if setup and re.fullmatch(r"(?:yes[, ]*)?(?:load|add|take) (?:it|them|that)|yes|ok", task.strip(" .!").casefold()):
            say = about.load(self.saved, setup)
            self.ui.send("init", version=NEWS[0], key=bool(self.keys), quiet=True, **{**self.saved, **self._lists(), "mode": self.mode()}, can_autostart=settings.installed(),
                         autostart=settings.installed() and settings.starts_with_windows())
            return say
        if about.loads(task):
            if not (found := about.newest()):
                return "I found no “Sayso setup” file in your Documents folder. On the other PC, say “save my setup” and copy the file here."
            self.setup = found[1]
            return f"“{found[0].name}” holds {about.holds(found[1])}. It only adds, nothing of yours is replaced. Say “load it” to go on."
        front = winio.foreground()
        say = about.talk(task, self.saved, winio.window_exe(self.over if winio.is_ours(front) and self.over else front))
        if say:
            self.lists()
        return say

    def _habit(self, task: str) -> str:
        """Offered once for each thing they do at the same time on many days."""
        want = task.casefold().strip(" .!?")
        if self.outcomes is not None or want in self.saved["offered"] or any(want in " ".join(p["steps"]).casefold() for p in self.saved["plans"]):
            return ""
        if not (when := self.history.habit(task, datetime.now())):
            return ""
        self.saved.set("offered", [*self.saved["offered"], want][-60:])
        return f"\n\nYou often do this around now. Say “do that {when}” and I'll do it by myself."

    def _extras(self, task: str) -> str:
        """What is asked about Sayso's own helpers: a watch, a list for later, the practice window."""
        front = winio.foreground()
        front = self.over if winio.is_ours(front) else front
        if re.fullmatch(r"(?:please )?(?:open|show)(?: me)? (?:the )?practice window[.!]?", task.strip(), re.I):
            self.ui.send("practice")
            return "The practice window is open. Nothing in it is saved or sent."
        if ABOUT_VERSION.fullmatch(task.strip(" .!?")):
            return f"This is Sayso {NEWS[0]}."
        if say := self.watch.asked(task, front, winio.window_title(front).rpartition(" - ")[2][:40] or "that window"):
            return say
        if (todo := away(task)) and (steps := plans.steps_of(todo)):
            if not self._run_plan({"id": "", "steps": steps, "away": True}):
                return "I can't start that now. Try again when I'm done with this task."
            return f"OK, I'll work through {'these ' + str(len(steps)) + ' things' if len(steps) > 1 else 'it'} without your mouse. What needs a yes waits for you."
        return ""

    # -- a newer version
    def _tell_update(self, s: str, text: str = "", show: bool = False, v: float = 0) -> None:
        """`s`: looking, none, failed, new, loading or ready. `show` opens the card; new and ready always do."""
        r = self.release or {"version": "", "notes": "", "file": None}
        self.update = {"s": s, "have": NEWS[0], "version": r["version"], "notes": r["notes"], "text": text, "v": round(v, 3), "can": self._can_update(),
                       "size": f"{r['file']['size'] / 1e6:.0f} MB" if r["file"] else ""}
        self.ui.send("update", show=show, **self.update)

    def _can_update(self) -> bool:
        """Only the installed app can be replaced, and only by a file that can be checked."""
        return bool(settings.installed() and self.release and self.release["file"])

    def _update_file(self) -> Path:
        return updates.where(self.saved.file.parent, self.release["version"])

    def _when_free(self) -> bool:
        """Waits for the end of a task, so the card does not take its place. False when Sayso ends."""
        while (self.busy or self.outcomes is not None) and not self.closing:
            time.sleep(0.3)
        return not self.closing

    def _ask_for_update(self) -> None:
        if self.update.get("s") in ("looking", "loading"):
            self.ui.send("update", show=True, **self.update)  # it is at it already
            return
        self._tell_update("looking", show=True)
        threading.Thread(target=self._look_for_update, args=(True,), daemon=True).start()

    def _look_for_update(self, asked: bool = False) -> None:
        tried, text = self.saved["updating"], ""
        if not asked:
            if tried:
                self.saved.set("updating", "")
            updates.tidy(self.saved.file.parent, NEWS[0])
            if updates.newer(tried, NEWS[0]):
                text = f"The update to {tried} didn't finish. Sayso is unchanged."
            elif not self.keys or not updates.due(self.saved["looked"]):  # who has just begun has enough to read
                return
        self.saved.set("looked", date.today().isoformat())
        try:
            self.release = updates.check(NEWS[0])
        except updates.Failed as exc:
            if asked or text:
                self._tell_update("failed", f"{text} {exc}".strip(), show=True)
            return
        if not self.release:
            if asked:
                self._tell_update("none")
        elif asked or self._when_free():
            there = self._can_update() and updates.good(self._update_file(), self.release["file"])
            self._tell_update("ready" if there else "new", text)

    def _get_update(self) -> None:
        last = [0.0]

        def progress(v: float) -> None:
            if time.monotonic() - last[0] > 0.15:
                last[0] = time.monotonic()
                self._tell_update("loading", v=v)
        try:
            done = updates.fetch(self.release["file"], self._update_file(), progress, self.no_update)
        except updates.Failed as exc:
            note(f"The update could not be downloaded: {exc}")
            if self._when_free():
                self._tell_update("new", str(exc))
            return
        if self._when_free():
            self._tell_update("ready" if done else "new")

    def _install_update(self) -> None:
        with self.lock:
            if self.busy or self.outcomes is not None:
                self._tell_update("ready", "I'm still working on something. Try again when it's done.")
                return
            if not updates.good(self._update_file(), self.release["file"]):  # it lay on the disk for a while
                self._tell_update("new", "The download is gone or was changed. Get it again.")
                return
            self.saved.set("updating", self.release["version"])
            self.leaving = self._update_file()
        note(f"Updating to {self.release['version']}")
        self.ui.send("restart")

    def _open_apps(self) -> set[str]:
        from .do_windows import _windows  # here, as that module needs extras.py to be there first
        return {w.exe.casefold() for w in _windows()}

    def _run_plan(self, plan: dict) -> bool:
        """Starts a plan, unless something else is going on."""
        with self.lock:
            if self.busy or self.outcomes is not None:
                return False
            self.outcomes, self.away = [], plan.get("away", False)
            self.stop.clear()
        threading.Thread(target=self._plan_steps, args=(plan,), daemon=True).start()
        return True

    def _plan_steps(self, plan: dict) -> None:
        """One step after the other. One that fails holds up nobody: what needs its result was planned as a part of it."""
        self.planner = threading.current_thread()
        went, failed, steps = [], [], plan["steps"]
        try:
            for step in steps:
                note(f"plan: {redact(step)[:120]}")
                if m := re.match(r"remind me (?:to |that |about )?(.+)", step, re.I):
                    self._ring({"id": secrets.token_hex(4), "text": m[1], "when": plans.clock(plans.now()), "routine": ""})
                    went.append(step)
                    continue
                before, self.unasked = len(self.outcomes), False
                while len(self.outcomes) == before and not self.closing:
                    if not self.busy:
                        self.start(step, self.mode())
                    time.sleep(0.1)
                    while self.busy and not self.closing:  # its result comes with the end of it
                        time.sleep(0.1)
                    if len(self.outcomes) == before:
                        self.outcomes.append(("Something is missing for that, so I left it out.", False))
                if self.stop.is_set() or self.closing:
                    failed.append((step, "you stopped it, so I left the rest too"))
                    break
                text, ok = self.outcomes[-1]
                if self.unasked:
                    self.plans.hold(step)
                    failed.append((step, "it needs your yes, so it waits on a card"))
                else:
                    went.append(step) if ok else failed.append((step, text))
        except Exception:
            note("Error in a plan", trace=True)
            failed.append((steps[min(len(went) + len(failed), len(steps) - 1)], WRONG))
        finally:
            last = self.outcomes[-1][0] if self.outcomes else ""
            self.outcomes, self.away = None, False
        if failed:
            text = ("Done: " + plans.in_a_row(went) + ".\n" if went else "") + "\n".join(f"Didn't work: {step}. {why}" for step, why in failed)
        else:
            text = last if len(steps) == 1 and last else "All done: " + plans.in_a_row(went) + "."
        self.plans.happened(text)
        if len(steps) > 1 or failed:
            self.result(text, ok=not failed)

    # -- the check-up
    def _checkup(self) -> None:
        """Tries every part for real, so that a problem has a name and a place."""
        def row(id: str, name: str, state: str, text: str) -> None:
            if state != "run":
                note(f"check-up, {name}: {state}, {text}")
            self.ui.send("check", id=id, name=name, state=state, text=text)

        def attempt(id: str, name: str, what) -> None:
            row(id, name, "run", "")
            try:
                row(id, name, "ok", what())
            except (ModelError, ValueError) as exc:
                row(id, name, "bad", str(exc))
            except OSError:
                row(id, name, "bad", NO_MIC if id == "mic" else WRONG)
            except Exception:
                note(f"Error in the check-up of {name}", trace=True)
                row(id, name, "bad", WRONG)

        for k in list(self.saved["keys"]):
            attempt(k["id"], self.keys.label(k["id"]), lambda: self._try_kept(k) or "Works")
        if not self.keys:
            row("keys", "Connectors", "bad", "Nothing is connected yet. Add something under Connectors.")
        attempt("apps", "Start menu", lambda: f"{len(self.controls.apps())} apps found")
        attempt("mic", "Microphone", self._try_microphone)
        self.ui.send("checked")

    def _try_kept(self, k: dict) -> None:
        model = self._member(k)
        try:
            model.check()
        finally:
            model.close()

    def _try_microphone(self) -> str:
        with self.lock:
            if self.busy:
                raise ValueError("I'm busy with a task. Check again when it's done.")
            self.busy = True
            self.checking.set()
        self.ui.send("check", id="mic", name="Microphone", state="run", text="Say something now")
        mic, sound = voice.Microphone(self.saved["mic"]), b""
        try:
            mic.start()
            end = time.monotonic() + CHECK_SECONDS
            while time.monotonic() < end and self.checking.is_set() and not self.closing:
                time.sleep(0.05)
                piece = mic.read()
                sound += piece
                self.ui.send("check_level", v=min(1.0, voice.loudness(piece) / 6000))
            sound += mic.stop()
        finally:
            with self.lock:
                self.busy = False
            done = self.checking.is_set()
            self.checking.clear()
        if not done:
            raise ValueError("Stopped, because a task began.")
        loudest = max((voice.loudness(sound[i:i + 3200]) for i in range(0, len(sound), 3200)), default=0)
        if loudest < voice.SILENT:
            raise ValueError(CHOSEN_SILENT.format(mic.name) if mic.name and mic.name == self.saved["mic"] else NO_SOUND)
        self.ui.send("check", id="mic", name="Microphone", state="run", text="Writing it down")
        team = self._team("speech")
        try:
            said = team.transcribe(voice.to_wav(sound))
        finally:
            self._count(team)
            team.close()
        return f"{mic.name}: I heard “{said[:80]}”" if said else f"{mic.name} sends sound, but I heard no words. Speak up, or come closer."

    def _voice_check(self) -> None:
        """The user reads ten sentences. Names that are heard wrong are learned, and another microphone is suggested when it hears them better."""
        with self.lock:
            if self.busy:
                self.ui.send("voice_done", text="I'm busy with a task. Try again when it's done.", mic="")
                return
            self.busy = True
            self.checking.set()
        text, better, missed = "", "", 0
        team = pool = None
        mic, others = voice.Microphone(self.saved["mic"]), None

        def write(n: int, line: str, own: list[str], sound: bytes) -> tuple[str, list]:
            self.doubt = None
            got = self._written_down(team, voice.to_wav(sound))
            how, lessons = voicecheck.judge(line, own, str(got), self.doubt)
            self.doubt = None
            new = [(heard, name) for heard, name in lessons if self.saved["names"] and self._know(name, heard)
                   and names.taught(self.saved["words"]).get(names.key(heard)) == name]
            says = {"right": "", "nothing": "I heard no words"}.get(how, f"I heard “{got}”")
            if new:
                says = "Learned: " + ", ".join(f"“{heard}” means {name}" for heard, name in new)
            self.ui.send("voice_mark", n=n, state="ok" if how == "right" or new else "bad", text=says)
            return how, new

        try:
            self.ready.close()
            apps = [a[0] for a in self.controls.known_apps()]
            used = [n for n in dict.fromkeys([*orders.open_names(apps), *(a for a in apps if any(names.key(a) in names.key(r) for r in self.saved["recent"]))]) if n != "Sayso"]
            have = {names.key(a) for a in apps}
            lines = voicecheck.sentences(used, [n for n in names.split(self.saved["words"]) if names.key(n) not in have][::-1])
            self.near, self.running = [], list(dict.fromkeys(n for _, own in lines for n in own))
            team, pool, jobs = self._team("speech"), ThreadPoolExecutor(1), []
            for member in team.members:
                member.orders = list(self.running)
            mic.start()
            for n, (line, own) in enumerate(lines, 1):
                self.ui.send("voice_line", n=n, of=len(lines), text=line)
                phrases, began, sound, whole = voice.Phrases(0.8), time.monotonic(), b"", b""
                while self.checking.is_set() and not self.closing and not sound:
                    time.sleep(0.05)
                    piece = mic.read()
                    if n == 1:
                        whole += piece
                        if mic.name and not others:
                            others = voice.Others(mic.name)
                        elif others:
                            others.read()
                    sound = phrases.feed(piece)
                    self.ui.send("check_level", v=min(1.0, phrases.level / 6000))
                    waited = time.monotonic() - began
                    if waited > (20 if phrases.silence or phrases._spoken else 10):
                        sound = phrases.rest()
                        break
                if n == 1 and others:
                    mine = voice.clearness(whole)
                    better = max(((v, name) for name, v in others.stop().items() if v > max(mine * 1.5, 3)), default=(0, ""))[1]
                    note(f"voice check: {mic.name} {mine:.1f}, better: {better or 'none'}")
                if not self.checking.is_set() or self.closing:
                    break
                missed = 0 if sound else missed + 1
                if sound:
                    jobs.append(pool.submit(write, n, line, own, sound))
                else:
                    self.ui.send("voice_mark", n=n, state="bad", text="I heard nothing")
                if missed == 2:
                    break
                if failed := next((j.exception() for j in jobs if j.done() and j.exception()), None):
                    raise failed
            stopped = not self.checking.is_set()
            while not stopped and not all(j.done() for j in jobs):
                time.sleep(0.05)
                stopped = not self.checking.is_set()
            done = [job.result() for job in jobs if job.done()]  # in the order they were read
            right, learned = sum(how == "right" for how, _ in done), [x for _, new in done for x in new]
            text = ("" if stopped and not done else NO_SOUND if missed == 2 and not done else
                    f"{right} of {len(lines) if not stopped and missed < 2 else len(done)} were right."
                    + (f" I learned {len(learned)} name{'s' * (len(learned) != 1)}. You can see and change them under My words." if learned else "")
                    + (" I stopped, because I heard nothing twice." if missed == 2 else ""))
            if better:
                text += f" {better} hears you more clearly than {mic.name}."
        except ModelError as exc:
            text = str(exc)
        except OSError:
            text = NO_MIC
        except Exception:
            note("Error in the voice check", trace=True)
            text = WRONG
        finally:
            for one in (others, mic):
                try:
                    if one and getattr(one, "_open", None) is not None:
                        one.stop()
                except OSError:
                    pass
            if pool:
                pool.shutdown(wait=False, cancel_futures=True)
            if team:
                self._count(team)
                team.close()
            with self.lock:
                self.busy = False
            self.checking.clear()
            self.ui.send("voice_done", text=text.strip(), mic=better)

    # -- tasks
    def _named(self, find, words: str) -> tuple[str, str] | None:
        """An app that may be opened without asking a model, found by early.py."""
        try:
            app = find(words, self.controls.apps()) if self.saved["early"] else None
            if app and safety.check(Command("open", text=app[0]), None, None, "", never=self.saved["never"])[0] == safety.ALLOW:
                return app
        except Exception:  # only a shortcut: the usual way still works
            note("Error while looking for the app that was named", trace=True)
        return None

    def _open_early(self, words: str) -> None:
        """The app a sentence starts with opens at the first pause. Everything else waits until the user has finished."""
        if self.opened or self.agent or self.snip or self.saved["teach"] or self.mode() not in ("auto", "turbo"):
            return
        if app := self._named(early.app_to_open, words):
            there = do_windows.already(app[0])
            if there and (there.exe in safety._WRITING or safety.barred(self.saved["never"], there.exe, there.title)):
                return  # whether it needs a new page is not known before the sentence ends
            self.opened = app[0]
            if there and do_windows._front(there.hwnd):
                note(f"brought to the front while the user was speaking: {app[0]}")
                return
            note(f"opened while the user was speaking: {app[0]}")
            winio.launch_app(app[1])

    def _filled(self, task: str, values: dict | None) -> str | None:
        """What to do: the routine behind these words, with its blanks filled. None: some are missing, and the window asks for them."""
        found = blanks.find(self.saved["routines"], task)
        if not found and blanks.names(task):
            found = {"name": task, "task": task}, {}, blanks.names(task)  # typed with blanks, to try it before saving it
        if not found:
            return task
        routine, known, missing = found
        known = {**known, **{k: v for k, v in (values or {}).items() if k in missing and v.strip()}}
        if missing := [name for name in missing if name not in known]:
            self.ui.send("state", s="ready")
            self.ui.send("blanks", task=task, names=missing)
            return None
        self.filled = task, blanks.fill(routine["task"], known), any(safety.secret_name(n) for n in known)
        return self.filled[1]

    def start(self, task: str, mode: str, follow: bool = False, fresh: bool = False, values: dict | None = None) -> None:
        if self.outcomes is not None and threading.current_thread() is not self.planner:
            self.ui.send("result", text="I'm working through a plan. Stop it first, or wait until it's done.", task="", preview=False, ok=False, how="", undo=False)
            return
        if not self.snip and self._watching(task):
            return
        if not self.busy and re.fullmatch(r"(?:please )?(?:check|test) my voice|(?:open |start )?(?:the |a )?voice (?:check|test)", task.strip(" .!"), re.I):
            self.ui.send("state", s="ready")
            self.ui.send("voice_open")
            return
        if not self.busy and ABOUT_UPDATES.fullmatch(task.strip(" .!?")):
            self.ui.send("state", s="ready")
            self._ask_for_update()
            return
        if snip.asked(task) and not self.busy:
            self.ui.send("state", s="ready")  # the bar thinks a task began
            self.ui.send("snip")
            return
        if not self.busy and not self.snip and self.outcomes is None:
            words = task.strip(" .!?")
            if HOW_IS_IT.fullmatch(words):
                self.ui.send("state", s="ready")
                self.ui.send("going", **going.report(self.saved["runs"], NEWS[0]))
                return
            if self.later and NO_NEXT.fullmatch(words):
                self.later.clear()
                self.result("Nothing is waiting any more.", ok=True)
                return
            if self.later and NEXT.fullmatch(words):
                task = self.later.pop(0)
            elif m := LATER.fullmatch(words):  # nothing is running, so it is its turn now
                task = m["todo"] if m["comma"] or orders._VERBS.match(m["todo"]) else task
        spoken = bool(task) and task == self.heard
        redo = None if self.busy or follow or self.snip or self.outcomes is not None else self._meant(task)
        if redo:
            task = redo
        twist = None if redo or self.busy or follow or self.snip or self.outcomes is not None else self._same_but(task)
        if twist:
            task = twist
        asks = not self.busy and not follow and self.outcomes is None and not self.snip  # with a picture, all words are about it
        if not self.busy and not self.snip and (say := self._switch(task)):
            self.result(say, ok=True)
            return
        if not self.snip and CLIPS.on and (copied := instant.copied(task)):  # shown to the user, and kept out of the past tasks and of what the AI gets
            self.result(copied, ok=True)
            return
        if asks and (say := self._known(task)):
            self.result(say, ok=True)
            return
        if asks and (say := self.plans.talk(task, self.last)):
            self.result(say, ok=True)
            return
        if asks and (say := self._extras(task)):
            self.result(say, ok=True)
            return
        if mode == "turbo" and self.mode() != "turbo":
            mode = self.mode()  # it ran out a moment ago
        if not self.snip and self.last and AGAIN.fullmatch(task.strip(" .!")):
            task = self.last
        if self.snip:
            steps, follow, fresh = task, False, False
        elif (follow or fresh) and self.filled[0] == task:
            steps = self.filled[1]  # the same as in the preview, blanks included
        elif (steps := self._filled(task, values)) is None:
            self.opened = ""  # the user may cancel, and then it says nothing about the next task
            return
        if self.checking.is_set():  # a task comes before the check-up of the microphone
            self.checking.clear()
            while self.busy:
                time.sleep(0.02)
        with self.lock:
            if self.busy:
                note("A task was not started: still busy with the last one.")
                return
            self.busy = True
            self.stop.clear()
            self.steps, self.did, self.logged, self.unshown, self.who = [], [], 0, None, ""
            self.unsure = False
            self._said()  # left over from before
            takes, self.back = bool(redo) and self.back, False
        if not self.snip and not edits.job_of(task) and not undo.asked(task) and self.outcomes is None:  # next time something else is selected
            self.last = task
            self.voiced = task if spoken else ""
            if not task.startswith(DO_AGAIN):
                self.saved.remember(task)
                self.lists()
        threading.Thread(target=self._work, args=(task, mode, follow, fresh, steps, takes), daemon=True).start()

    def _same_but(self, said: str) -> str:
        """"Same again, but for Mira": the last request with that change. A model works out what can't be put in its place here."""
        m = SAME.fullmatch(said.strip(" .!")) if self.last else None
        if not m:
            return ""
        how = " ".join((m["any"] or m["how"]).split())
        if part := re.fullmatch(r"(?:this time )?(?:for|with|to|at)\s+(.+?)(?:\s+(?:this time|instead))?", how, re.I):
            try:
                apps = [a[0] for a in self.controls.known_apps()]
            except Exception:
                apps = []
            if (found := orders.instead(self.last, f"i meant {part[1]}", [*apps, *names.split(self.saved["words"])])) and found[1]:
                return found[0]
        last = self.last.removeprefix(DO_AGAIN)
        return f"{DO_AGAIN}{last[:600]}\nThis time: {how}"

    def _meant(self, said: str) -> str:
        """"No, I meant Brave" right after a request is that request again, with Brave."""
        if not self.last or time.monotonic() - self.ended > MEANT_SECONDS:
            return ""
        try:
            apps = [a[0] for a in self.controls.known_apps()]
        except Exception:
            apps = []
        if not (found := orders.instead(self.last, said, [*apps, *names.split(self.saved["words"])])):
            return ""
        task, heard, name = found
        if heard and self.saved["names"] and self.last == self.voiced and names._alike(names.sound(heard), names.sound(name)) >= 0.4 and not any(map(str.isdigit, name)):
            self._know(name, heard)  # it was misheard, and not only changed
        note(f"meant: {task}")
        return task

    def before(self) -> str:
        self.past = [p for p in self.past if time.monotonic() - p[0] < REMEMBER_SECONDS][-4:]
        return "\n".join(p[1] for p in self.past)

    def _alone(self, agent: Agent, steps: str, opened: str) -> str:
        """What needs no model at all. "" for everything else."""
        steps = self._in_english(steps)
        if said := self._pointed(agent, steps) or self._day(agent, steps) or self._message(agent, steps, message.wanted(steps)) or self._direct(agent, steps) or self._message(agent, steps, message.chat(steps)):
            return said
        if self.memory.find(steps):
            return ""  # the user has shown how they want it
        if now := self._instant(steps):
            return agent.at_once(steps, now.lines, now.say)
        app = self._named(early.only_opens, steps)
        if app and app[0] == opened:
            agent.ok = True
            return f"I opened {opened}."
        if app:
            return agent.open_only(steps, app[0])
        if steps.startswith(DO_AGAIN):
            return ""
        if not opened and (first := instant.lead(steps, datetime.now(), self._title, set(self.board.items), self.controls.known_apps)):
            said = agent.at_once(steps, first[0].lines, first[0].say or "Done.")
            if agent.refused:
                return said
            agent.ok = False
            if agent.did:
                agent.history.append(f"(the first part of the task is done, what is left: {first[1][:200]})")
                return self._alone_too(agent, first[0].lines, first[1])
        return ""

    def _in_english(self, words: str) -> str:
        """A quick action in the user's other language, in English. Anything else as it is."""
        plain = tongues.english(words, self.saved["second"]) if self.saved["second"] else ""
        return plain or words

    def _alone_too(self, agent: Agent, lines: list[str], rest: str) -> str:
        """"Open Notepad and type hello": the second part needs no model either, once the app is there."""
        rest = re.sub(r"^(?:also|then)\s+", "", rest, flags=re.I)
        want, text = message.wanted(rest), direct.typed(rest)
        if agent.along or not (want or text or direct.click(rest)):
            return ""
        winio.wait_until_still(self.stop)
        app = re.findall(r'^open "([^":]+)"$', "\n".join(lines), re.M)
        if text and app and getattr(do_windows.already(re.sub(r"^new\s+", "", app[-1], flags=re.I)), "hwnd", 0) != winio.foreground():
            return ""  # another window is in front, and the text must not land there
        return self._message(agent, rest, want) or self._direct(agent, rest)

    def _direct(self, agent: Agent, steps: str) -> str:
        """A click on what the user names, and text they give word by word."""
        want, text = direct.click(steps), direct.typed(steps)

        def there() -> list[str]:
            if agent.private:
                return []
            if want and (hit := direct.find(want[0], agent.items, agent.screen))[0]:
                n = hit[0]
                agent.named = agent.ident(agent.items[n - 1]) if hit[1] else None
                return [f"click #{n}{want[1]}"]
            if text and agent.focused and (agent.focused["role"] in ("Edit", "ComboBox") or agent.focused["role"] == "Document" and agent.exe in safety._WRITING) and not agent.focused["password"]:
                agent.named, agent.sending = ("type",), text[1]
                return [f"type {instant._quoted(text[0])}", *["press enter"] * text[1]]
            return []
        if not want and not text:
            return ""
        before = len(agent.did)
        said = agent.at_once(steps, there, f"Clicked “{want[0]}”." if want else "Typed and sent." if text[1] else "Typed.")
        agent.named, agent.sending = None, False  # what a model does from here on is its own idea
        if len(agent.did) > before or agent.refused:
            return said
        agent.ok = False
        return ""

    def _pointed(self, agent: Agent, steps: str) -> str:
        """Clicks by number, and on what the mouse points at."""
        on, self.numbers = self.numbers, []
        if on:
            self.ui.send("numbers", list=[])
        if want := pointed.wants(steps):
            agent.ok = True
            if want == "hide":
                return "The numbers are gone."
            agent.look()
            if agent.private:
                agent.ok = False
                return "I leave that window alone, so it gets no numbers."
            self.numbers = pointed.numbered(agent.items, agent.screen)
            self.ui.send("numbers", list=[[n, e["x"], e["y"]] for n, e in enumerate(self.numbers, 1)])
            agent.ok = bool(self.numbers)
            return "Say a number, like 7 or “double-click 7”." if self.numbers else "I can't find any buttons in this window."
        n, how = pointed.number(steps) if on else (0, "")
        if n:
            if n > len(on):
                return f"The numbers only go up to {len(on)}. Say “show numbers” to see them again."
            gone = lambda: [f"click #{k}{how}"] if (k := pointed.again(on[n - 1], agent.items)) else []
            said = agent.at_once(steps, gone, "")
            return said if agent.did or agent.refused else "That one has moved or gone. Say “show numbers” again."
        if agent.pointing and (how := pointed.this(steps)) is not None:
            def here() -> list[str]:
                (x, y), (left, top, right, bottom) = agent.pointing, agent.screen
                return [f"click {(x - left) * 1000 // (right - left)} {(y - top) * 1000 // (bottom - top)}{how}"] if left <= x < right and top <= y < bottom else []
            return agent.at_once(steps, here, "")
        return ""

    def _undo(self, mode: str) -> tuple[str, bool]:
        """Takes back the last task, and whether that went well."""
        if mode == "always" and not self.confirm(f"Take back the last task: {undo.about()}", "you want to be asked every time"):
            return "I took nothing back.", False
        self.working("Taking it back")
        text = undo.take_back()
        return text, text.startswith("Taken back")

    def _edit(self, agent: Agent, steps: str) -> str:
        """A request about the selected text needs that text only, no screenshot."""
        if not (job := edits.job_of(steps)):
            return ""
        what, language = job
        if language and language != self.saved["language"]:
            self.saved.set("language", language)  # what the Translate button offers from now on
        return agent.edit(what, language)

    def _work(self, task: str, mode: str, follow: bool = False, fresh: bool = False, steps: str = "", takes: bool = False) -> None:
        """Asks as little as possible: first what the PC can do alone, then what is known already, then the model.

        `fresh`: the way it is known is not what the user wants, so it is forgotten and planned again. `takes`: the last task was a misunderstanding, so it is taken back first."""
        time.sleep(0.25)  # the interface is giving the keyboard back to the user's app
        previewed, agent, ok, how = False, None, False, ""
        back = False  # whether this task can be undone
        began, self.pair = time.monotonic(), None
        acts = mode not in ("plan", "teach")
        opened, self.opened = self.opened, ""
        picture, self.snip = self.snip, None
        steps = steps or task if picture else study(task) or steps or self.saved.routine(task) or task
        try:
            note(f"task ({mode}): {steps}")
            self.agent = agent = Agent(
                None, self.controls, act=acts, stop=self.stop, log=self.log, confirm=self.confirm,
                point=self.point, move_away=lambda x: self.ui.send("away", x=x), pause=self.pause,
                teach=self.teach, before=self.before(),
                standing=about.told(self.saved), never=self.saved["never"], board=self.board, reminders=self.reminders,
                ask={"always": "always", "turbo": "never"}.get(mode, "auto"), allowed=self.saved["allowed"], allow=self._allow,
                follow=self.plan if follow and self.plan and self.plan.task == steps else None)
            agent.app_notes, agent.plans = self.saved["app_notes"], self.plans
            agent.ui = self.ui
            spot, self.spot = self.spot, None
            if spot and time.monotonic() - spot[1] < 60 and pointed.about(steps) | (pointed.this(steps) is not None):
                agent.pointing = spot[0]
            if acts and (self.away or self.saved["way"] == "alongside"):
                front = winio.foreground()
                agent.hands = agent.along = Quiet(self.stop, self.controls, self.over if winio.is_ours(front) and self.over else front)
            self._calm(agent)  # it may have been switched off a moment ago
            self.plan = None
            if takes and acts:
                note(self._undo(mode)[0])
            alone, text = acts and not follow, ""
            if picture:
                text, alone = self._about(agent, picture, steps), False
            elif acts and undo.asked(steps):
                text, agent.ok = self._undo(mode)
                how, alone = "pc", False
            else:
                undo.begin()
            if text:
                pass
            elif fresh:
                self.memory.forget(steps)
            elif alone and (text := self._alone(agent, steps, opened)):
                how = "pc"
            elif not acts and not follow and (now := self._instant(steps)) and now.say and not now.lines:
                text, agent.ok, how = now.say, True, "pc"  # an answer is no lesson
            if not text:
                self.model = agent.model = self._team("teach" if mode == "teach" else "tasks")
                self.model.asking = self._asking
                note(f"asking {self.model.model}")
                if opened:
                    agent.browser = opened if opened.casefold() in winio._BROWSERS else ""
                    agent.history.append(f'open "{opened}" (done while the user was still speaking)')
                if alone and (text := self._edit(agent, steps)):
                    how = "text"
                elif alone and not opened and (known := self.memory.find(steps)):
                    if text := agent.recall(steps, known):
                        how = "memory"
                    if not agent.ok:
                        self.memory.forget(steps)  # it no longer works like that; the next good run is kept instead
            text = text or (agent.lesson(steps) if mode == "teach" else agent.run(steps))
            if self.steps:
                previewed, self.plan = True, agent.plan
                self.plan.words = self.steps
                text = "I'd start like this. Nothing was touched.\n" + "\n".join(self.steps)
            said = getattr(agent, "ok", None)
            ok = previewed or (not text.startswith(GAVE_UP) if said is None else bool(said))
            ok = ok and not agent.refused and not self.stop.is_set()
            if ok and alone and not how and not opened and self.memory.learn(steps, text, agent):
                how = "learned"
        except (Stopped, ModelError, winio.Blocked) as exc:
            text, how = str(exc), ""
            note(f"stopped: {text}")
        except Exception:
            text = WRONG
            if not self.stop.is_set():  # stopping closes the connection under a reply, which is no fault
                note("Error during the task", trace=True)
        finally:
            self.ended = time.monotonic()
            back = self.back = undo.end([d[0].verb for d in getattr(agent, "did", [])])
            if self.model:
                self.model.close()
                self._count(self.model)
        self._log_history()
        took = time.monotonic() - began
        if agent and acts and not previewed:
            if self.saved["history"] and self.outcomes is None:
                end = "stopped" if self.stop.is_set() else "done" if ok else "asked" if agent.question else "failed"
                self.saved.set("runs", going.add(self.saved["runs"], NEWS[0], end, took - agent.answering, getattr(self.model, "calls", 0), agent.lost, agent.rested))
            self._keep_pair(agent)
        note(f"task ended{' (stopped)' if self.stop.is_set() else ''}, "
             f"{getattr(self.model, 'calls', 0)} requests, {took:.0f} s")
        if agent and not previewed:
            did = "; ".join(agent.history[-8:])
            self.past.append((time.monotonic(), f"Task: {agent.wanted(steps)}\nDone: {did or 'nothing'}\nSaid: {text}"))
        if agent and agent.refused:
            text += "\n\nI skipped:\n" + "\n".join(agent.refused)
        if agent and not previewed and not picture and not self.stop.is_set() and not edits.job_of(steps) and not (
                self.filled[2] and self.filled[1] == steps):  # selected text and secrets stay out of it
            self.history.add(steps, text, self.did, ok, how)
            if ok and steps == task:
                text += self._habit(task)
        with self.lock:
            self.agent = self.model = None
            self.ui.send("unpoint", look="" if previewed or self.stop.is_set() else "done" if ok else "stuck")
            if self.talking:  # the thread that is listening ends the task and shows this
                self.unshown = None if self.stop.is_set() else (text, task, previewed, ok, how, back)
                return
            self.busy = False
            if self.stop.is_set():
                self.ui.send("state", s="ready")
                dropped, self.later[:] = "; ".join(self.later), []
                if (back or dropped) and not self.closing:
                    self.result("Stopped." + " Some things were changed already." * back + f"\nThis was waiting and is dropped too: {dropped}" * bool(dropped), back=back)
                return
            if how == "learned":
                self.lists()
            goes_on = bool(self.later) and ok and self.outcomes is None
            if self.later and not goes_on and self.outcomes is None:
                text += f"\n\nStill waiting: {'; '.join(self.later)}. Say “next” to start it, or “clear the line”."
            self.result(text, task, previewed, ok, how, back)
            if goes_on:
                threading.Thread(target=self._start_next, daemon=True).start()
            if more := self._said():
                self.ui.send("task", text=more)  # said just as the task ended, so it is the next one

    def _start_next(self) -> None:
        time.sleep(2)  # the answer stays long enough to be read
        with self.lock:
            if self.busy or self.closing or not self.later:
                return
            todo = self.later.pop(0)
        self.ui.send("task", text=todo)

    def _keep_pair(self, agent: Agent) -> None:
        """The screen before and after, so the user can see what a task changed."""
        if not agent.first or not agent.did or agent.along or self.stop.is_set():
            return
        try:
            (before, screen), agent.first = agent.first, None
            agent.look(read=bool(self.saved["never"].strip()))  # what is never touched is black in it
            if agent.screen == screen:
                self.pair = snip.small(before), snip.small(agent.img)
        except Exception:  # only a picture
            note("Error while keeping the picture", trace=True)

    def halt(self) -> None:
        self.stop.set()
        model = self.model
        if model:
            model.close()  # ends a reply that is still arriving

    # -- voice and keys
    def _watch_keys(self) -> None:
        """Esc twice stops; the talk key held, or the microphone button, records."""
        while not self.closing:
            time.sleep(0.02)
            try:
                self.ready.keep(self.saved["mic_ready"] and bool(self.keys), self.saved["mic"])
                self._keys()
            except Exception:  # this thread must live on, or the keys stop working
                note("Error while watching the keys", trace=True)
                time.sleep(1)
        self.ready.close()

    _typed_out = False  # not again until the key has been let go

    def _esc_twice(self) -> None:
        agent = self.agent
        esc = winio.key_down("esc") and not (agent and agent.hands.pressing_esc)
        if esc and not self._esc_was:
            now = time.monotonic()
            if now - self._last_esc < 1:
                note("Esc twice: stop")
                self.halt()
            self._last_esc = now
        self._esc_was = esc

    def _keys(self) -> None:
        self._esc_twice()
        key, button = winio.key_down(self.saved["talk_key"]), self.mic.is_set()
        self.mic.clear()
        if not key:
            self._release = False
        if ((key and not self._release) or button) and self.keys and not self.answer and (self.agent or not self.busy):
            self._listen(held=not button)
        self._dictate()

    def _dictate(self) -> None:
        """A second key writes what is said into the text box they are in. No task, and no AI but the one that writes down speech."""
        name = self.saved["dictate_key"]
        if name in ("off", self.saved["talk_key"]) or not winio.key_down(name):
            self._typed_out = False
            return
        hwnd = winio.foreground()
        if self._typed_out or not self.keys or self.answer or winio.is_ours(hwnd):
            return
        with self.lock:
            if self.busy or self.agent:
                return
            self.busy = self.talking = self.dictating = self._typed_out = True
            self.stop.clear()
        said, problem = "", WRONG
        try:
            if safety.sealed(winio.window_exe(hwnd), winio.window_title(hwnd)):
                problem = "I don't type into password managers."
            else:
                said, problem = self._record(True)
                if said and not self.stop.is_set():
                    if winio.foreground() != hwnd:
                        said, problem = "", f"You went to another window, so I typed nothing. You said: {said}"
                    else:
                        near = self.dictated[0] == hwnd and time.monotonic() - self.dictated[1] < 60
                        winio.Hands(self.stop).type(" " * near + " ".join(said.split()))
                        self.dictated, problem = (hwnd, time.monotonic()), ""
        except OSError:
            problem = NO_MIC
        except Exception:
            note("Error while dictating", trace=True)
        finally:
            with self.lock:
                self.busy = self.talking = self.dictating = False
                self._said()
            self._release = False
            self.ui.send("state", s="ready")
            if problem and not self.stop.is_set():
                self.result(problem)

    def _listen(self, held: bool) -> None:
        """One go at speaking. It always ends in _heard, so nothing is left waiting for it."""
        with self.lock:
            agent = self.agent
            if agent:
                agent.hold.set()
            elif self.busy:
                return  # a task is just starting
            else:
                self.busy = True
                self.stop.clear()
            self.talking = True
        self.spot = winio.Hands(self.stop).cursor(), time.monotonic()
        said, problem = "", WRONG
        try:
            said, problem = self._record(held)
        except OSError:
            self._release = True  # not again until the key has been let go
            note("The microphone failed", trace=True)
            problem = NO_MIC
        except Exception:
            self._release = True
            note("Error while listening", trace=True)
        finally:
            self._heard(agent, said, problem)

    def _record(self, held: bool) -> tuple[str, str]:
        """Records until the key is let go or the button is pressed again. Words appear at each pause.

        Returns the words, or what to tell the user when there are none. Both empty means cancelled.
        """
        key = self.saved["dictate_key" if self.dictating else "talk_key"]
        asked = time.monotonic()
        mic, phrases, words = self.ready.take(), voice.Phrases(), []
        if not mic:
            mic = voice.Microphone(self.saved["mic"])
            mic.start()
        self.near, self.running, self.tongue, self.doubt, self.asked = [], [], "", None, None
        if self.saved["names"]:
            threading.Thread(target=self._look_for_names, daemon=True).start()
        began, loudest = time.monotonic(), 0.0
        patience = float("inf") if self.saved["quiet_after"] == "never" else float(self.saved["quiet_after"])
        hearing, pool, jobs, dropped = None, ThreadPoolExecutor(1), [], threading.Event()

        def write(sound: bytes) -> None:
            nonlocal hearing
            # Made here: building it takes a moment, which must not count as time the key was held.
            hearing = hearing or self._team("speech")
            for member in hearing.members:
                member.orders = None if self.dictating else list(self.running)
            text = self._written_down(hearing, voice.to_wav(sound), not words)
            if text and not dropped.is_set():
                self.tongue = getattr(text, "language", "") or self.tongue
                words.append(text)
                self.ui.send("heard", text=" ".join(words))
                if not self.dictating and not self.doubt:
                    self._open_early(" ".join(words))

        try:
            try:
                listening = 0.0
                while not self.closing and not self.stop.is_set():
                    time.sleep(0.05)
                    self._esc_twice()
                    sound = mic.read()
                    if not listening and (mic.awake or time.monotonic() - asked > 0.8):  # not before it hears: the first word would be lost
                        listening = time.monotonic() - asked
                        self.ui.send("state", s="listening")
                    loudest = max(loudest, voice.loudness(sound))
                    phrase = phrases.feed(sound)
                    if phrase:
                        jobs.append(pool.submit(write, phrase))
                    self.ui.send("level", v=min(1.0, phrases.level / 6000))
                    if (self.mic.is_set() or (not held and phrases.silence >= patience) or (held and not winio.key_down(key))
                            or time.monotonic() - began > 90):
                        break
                lasted = time.monotonic() - began
                # People let go of the key while the last word is still on its way.
                while held and phrases.level > 220 and phrases.silence < 0.1 and time.monotonic() - began - lasted < 0.3 and not self.stop.is_set():
                    time.sleep(0.05)
                    if phrase := phrases.feed(mic.read()):
                        jobs.append(pool.submit(write, phrase))
                self._release = held and winio.key_down(key)  # it ended some other way
            finally:
                self.mic.clear()
                tail = mic.stop()
            loudest = max(loudest, voice.loudness(tail))
            problem = "I didn't hear anything. Try again."
            if lasted < 0.4:
                problem = ("Hold the key while you speak, then let go." if held else
                           "That was too short. Press the microphone, speak, then press Stop.")
            else:
                note(f"microphone: {mic.name}, loudest {loudest:.0f}, on after {listening * 1000:.0f} ms")
                if lasted >= 1 and loudest < voice.SILENT:
                    problem = CHOSEN_SILENT.format(mic.name) if mic.name and mic.name == self.saved["mic"] else NO_SOUND
                    note("The microphone sent no sound")
                if not self.stop.is_set():
                    for sound in (phrases.feed(tail), phrases.rest()):
                        if sound:
                            jobs.append(pool.submit(write, sound))
            if not self.stop.is_set() and not all(job.done() for job in jobs):
                self.ui.send("state", s="working", text="Transcribing…")
            # Writing down can take a while, and Esc twice or Stop must still work.
            while not all(job.done() for job in jobs):
                time.sleep(0.05)
                self._esc_twice()
                if self.mic.is_set() or self.stop.is_set():
                    self.mic.clear()
                    return "", ""
            for job in jobs:
                try:
                    job.result()
                except ModelError as exc:
                    note(f"Speech was not written down: {exc}")
                    return "", str(exc)  # half a sentence can mean something else
                except Exception:
                    note("Speech was not written down", trace=True)
                    return "", NOT_WRITTEN
            return " ".join(words), problem
        finally:
            dropped.set()
            pool.shutdown(wait=False, cancel_futures=True)
            if hearing:
                hearing.close()
                self._count(hearing)

    def _heard(self, agent: Agent | None, said: str, problem: str) -> None:
        if said:
            note(f"heard: {said}")
            self.heard = said
        with self.lock:
            self.talking = False
            if agent and self.agent is agent:  # the task is still going
                if self.stop.is_set():
                    return
                if said and (tongue := self._another_language(said)):
                    self.unsure = True
                    self.ui.send("check_words", text=said, language=tongue, during=True)
                elif said and self.doubt:
                    self.unsure = True
                    self._ask_name(said, True)
                elif said:
                    self.ui.send("spoken", text=said)
                    self.resume.put(said)
                    self.working("Going on")
                else:
                    self.ui.send("state", s="paused", text=problem)
                return
            self.busy = False
            unshown, self.unshown = self.unshown, None
            said = " ".join(filter(None, (self._said(), said)))
            if self.stop.is_set():
                self.ui.send("state", s="ready")
            elif said and (tongue := self._another_language(said)):
                self.ui.send("check_words", text=said, language=tongue, during=False)
            elif said and self.doubt:
                self._ask_name(said, False)
            elif said:
                self.ui.send("spoken", text=said)
                self.ui.send("task", text=said)  # the interface starts it with the current settings
            elif unshown:
                self.result(*unshown)
            elif problem:
                self.result(problem)
            else:
                self.ui.send("state", s="ready")


def main() -> None:
    try:
        try:
            open_log(settings.FOLDER)
        except OSError:
            pass  # no log is no reason not to start
        note("Sayso started")
        App().run()
    except Exception:
        opening.step(4)
        # There is no console to print to, so the trace goes to a file and the user gets told.
        note("Sayso had to close", trace=True)
        report = settings.FOLDER / "crash.txt"
        try:
            settings.FOLDER.mkdir(parents=True, exist_ok=True)
            report.write_text(scrub(traceback.format_exc()), encoding="utf-8")
        except OSError:
            pass
        ctypes.windll.user32.MessageBoxW(
            0, f"Sayso had to close. Open it again from the Start menu.\n\nDetails are saved in {report}",
            "Sayso", 0x10)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
