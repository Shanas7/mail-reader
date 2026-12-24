"""Works through the emails that need an AI summary, in the background, newest first."""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable

from .ai import AIError, LocalAI, Opinion
from .alerts import NEWS
from .store import Store
from .tracker import Tracker

PREFERRED = ("gemma4", "qwen3.5", "gemma3", "qwen3", "mistral", "llama3")  # tried in this order when none is chosen


def choose_model(installed: list[str], wanted: str) -> str:
    if wanted in installed:
        return wanted
    return next((m for name in PREFERRED for m in installed if m.startswith(name)), "")


class Helper:
    def __init__(self, store: Store, ai: LocalAI, tell: Callable[[list[dict]], str] | None = None):
        self.store, self.ai, self.tracker = store, ai, Tracker(store)
        self.tell = tell      # shows a notification when the AI finds a test, or an answer to an application, in a new email
        self.state = "idle"   # "off", "idle", "working" or "problem"
        self.message = ""
        self.model = ""
        self.done = self.left = 0
        self._wake = threading.Event()
        self._stop = False
        self._one = threading.Lock()  # the graphics card handles one email at a time
        self._thread: threading.Thread | None = None

    def begin(self) -> None:
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        self.wake()

    def wake(self) -> None:
        self._wake.set()

    def close(self) -> None:
        self._stop = True
        self.wake()
        if self._thread:
            self._thread.join(timeout=3)
        self.ai.close()

    def status(self) -> dict:
        return {"state": self.state, "message": self.message, "model": self.model, "done": self.done, "left": self.left}

    def _loop(self) -> None:
        while not self._stop:
            self._wake.wait()
            self._wake.clear()
            if not self._stop:
                self.work()

    def _ready(self) -> str:
        self.ai.start()
        self.model = choose_model(self.ai.models(), self.store.settings()["ai_model"])
        if not self.model:
            raise AIError("No suitable AI model is installed in Ollama.")
        return self.model

    def work(self) -> None:
        """First what may be an answer to an application, then a summary of everything that is waiting. Stops early when it is switched off."""
        self.done = self.left = 0
        self.message = ""
        self.tracker.catch_up()
        if not self.store.settings()["ai_on"]:
            self.tracker.without_ai()
            self.state = "off"
            return
        failed = settled = unverified = followed = 0
        try:
            while not self._stop and self.store.settings()["ai_on"] and ((asked := self.tracker.next_for_ai()) or (mail := self.store.next_for_ai())):
                if self.state != "working":
                    self.left, self.state = self._waiting(), "working"
                    self._ready()
                if asked:
                    stage = self._follow(asked)
                    followed += 1
                    if stage in NEWS:
                        self._tell_about(asked["id"])
                    self.left = self._waiting()
                    continue
                opinion = self._ask(mail)
                group = self.store.save_opinion(mail["id"], opinion)
                settled += bool(group)
                if group == "test" and self.store.settings()["tests"]:
                    self._tell_about(mail["id"])
                failed += not opinion.summary
                unverified += bool(opinion.summary) and not opinion.verified
                self.done += 1
                self.left = self._waiting()
            self.state = "idle" if self.store.settings()["ai_on"] else "off"
        except AIError as e:
            self.state, self.message = "problem", str(e)
            self.tracker.without_ai()
        except Exception as e:  # keep the app alive; the type only, because the message could contain email text
            self.state, self.message = "problem", f"Summaries stopped because of an unexpected problem ({type(e).__name__})."
        self._write_down(settled, unverified, failed, followed)

    def _waiting(self) -> int:
        return self.tracker.waiting() + self.store.waiting_for_ai()

    def _follow(self, mail: dict) -> str:
        """Asks what an email says about your applications, and which one it answers when that isn't clear."""
        sender = f"{mail['from_name']} <{mail['from_addr']}>"

        def choose(others: list[dict]) -> dict | None:
            place = self.ai.which(self.model, sender, mail["subject"], mail["text"], [(a["company"], a["role"]) for a in others[:12]])
            return None if place is None else others[place]

        with self._one:
            return self.tracker.answer(mail, self.ai.follow(self.model, sender, mail["subject"], mail["text"]), choose)

    def _tell_about(self, message_id: int) -> None:
        with self.store.open() as db:
            mail = dict(db.execute("SELECT * FROM messages WHERE id=?", (message_id,)).fetchone())
        alerts = json.loads(mail["alerts"])
        if self.tell and alerts and self.store.settings()["notify"] and mail["sent"] > time.time() - 86400:
            self.tell([mail | {"alerts": alerts}])

    def _write_down(self, settled: int, unverified: int, failed: int, followed: int) -> None:
        run = self.store.last_run()
        if run is None:
            return
        if self.done:
            bad = f" {unverified} didn't pass the check against the email." if unverified else ""
            bad += f" {failed} got no usable answer." if failed else ""
            self.store.add_step(run, "summarise", "info", f"{self.model} read {self.done:,} email{'' if self.done == 1 else 's'} "
                                f"and settled {settled:,} the rules were unsure about.{bad}")
        if followed:
            self.store.add_step(run, "summarise", "info", f"{self.model} read {followed:,} email{'' if followed == 1 else 's'} to follow your applications.")
        if self.state == "problem":
            self.store.add_step(run, "summarise", "problem", self.message)

    def _ask(self, mail: dict) -> Opinion:
        with self._one:
            bulk = None if mail["bulk"] is None else bool(mail["bulk"])
            return self.ai.ask(self.model, f"{mail['from_name']} <{mail['from_addr']}>", mail["subject"], mail["text"], bulk)

    def summarise_now(self, mail: dict) -> None:
        """For the button in the reader."""
        self._ready()
        self.store.save_opinion(mail["id"], self._ask(mail))
