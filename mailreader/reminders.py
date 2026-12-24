"""Reminds you of tests, interviews and other dates: the evening before, and again on the day."""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from datetime import datetime, timedelta

from .store import Store


def stages(due: datetime, has_time: bool) -> list[tuple[str, datetime, datetime]]:
    """When each reminder may be shown. One that was missed because the app was closed still comes, as long as it is useful."""
    evening = (due - timedelta(days=1)).replace(hour=18, minute=0, second=0, microsecond=0)
    if has_time:
        return [("evening", evening, due - timedelta(hours=2)), ("day", due - timedelta(hours=2), due)]
    morning = due.replace(hour=8, minute=0, second=0, microsecond=0)
    return [("evening", evening, morning), ("day", morning, due.replace(hour=20, minute=0, second=0, microsecond=0))]


def waiting(mails: list[dict], already: set[tuple[int, str]], now: datetime) -> list[tuple[dict, str]]:
    """The reminders to show now. Several emails about the same date from one sender give one reminder."""
    result, seen = [], set()
    for mail in mails:
        due = datetime.fromtimestamp(mail["due"]).astimezone()
        for stage, start, end in stages(due, bool(mail["due_has_time"])):
            # An email that arrived after this point had its own notification.
            if start <= now < end and start.timestamp() >= mail["sent"] and (mail["id"], stage) not in already:
                result.append((mail, stage))
    return [(m, s) for m, s in result if not ((key := (m["from_addr"], m["due"], s)) in seen or seen.add(key))]


def when(due: float, has_time: bool, now: datetime | None = None) -> str:
    """Today, 10:30 AM / Tomorrow / Mon 28 Dec, 10:30 AM"""
    day = datetime.fromtimestamp(due)
    ahead = (day.date() - (now or datetime.now()).date()).days
    name = {0: "Today", 1: "Tomorrow"}.get(ahead, f"{day:%a} {day.day} {day:%b}")
    return name + (", " + f"{day:%I:%M %p}".lstrip("0") if has_time else "")


def message_for(mails: list[dict], base: str) -> tuple[str, str, str]:
    if len(mails) == 1:
        m = mails[0]
        ids = [a for a in m["alerts"] if a.startswith("Your ID:")]
        return f"{when(m['due'], m['due_has_time'])}: {m['subject']}", ". ".join([m["from_name"], *ids, m["due_quote"]]), f"{base}/#mail={m['id']}"
    lines = [f"{when(m['due'], m['due_has_time'])}: {m['subject']}" for m in mails[:3]]
    return f"{len(mails)} dates coming up", "; ".join(lines) + (f" and {len(mails) - 3} more" if len(mails) > 3 else ""), f"{base}/#home"


class Reminders:
    """Looks once a minute for as long as the app is open."""

    def __init__(self, store: Store, tell: Callable[[list[dict]], str]):
        self.store, self.tell = store, tell
        self._stop = threading.Event()
        self._not_before = 0.0

    def begin(self) -> None:
        threading.Thread(target=self._loop, daemon=True).start()

    def close(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        wait = 20  # gives the first check time to bring in new mail
        while not self._stop.wait(wait):
            wait = 60
            try:
                self.look(datetime.now().astimezone())
            except Exception:  # a locked database, for example; the next minute tries again
                continue

    def look(self, now: datetime) -> int:
        """Shows what is due and returns how many dates that was."""
        chosen = self.store.settings()
        if not (chosen["remind"] and chosen["notify"]) or time.monotonic() < self._not_before:
            return 0
        mails = self.store.dated((now - timedelta(days=1)).timestamp(), (now + timedelta(days=2)).timestamp())
        already = self.store.reminded()
        found = waiting(mails, already, now)
        if not found:
            return 0
        problem = self.tell([m | {"alerts": json.loads(m["alerts"])} for m, _ in found])
        run = self.store.last_run()
        if problem:
            self._not_before = time.monotonic() + 600  # not every minute while Windows refuses them
        else:
            # Emails about the same date are ticked off together.
            dates = {(m["from_addr"], m["due"], s) for m, s in found}
            self.store.set_reminded([(m["id"], s) for m in mails for s in ("evening", "day") if (m["from_addr"], m["due"], s) in dates])
        if run:
            self.store.add_step(run, "alert", "problem" if problem else "info",
                                f"Reminder for {len(found)} date{'' if len(found) == 1 else 's'}. {problem or 'Sent a Windows notification.'}")
        return len(found)
