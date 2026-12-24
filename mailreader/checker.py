"""Runs one check of every mailbox: connect, fetch, clean, sort, save.

Each stage writes down what it did, in words. The dashboard shows those notes
live, so it is always clear what is going on.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from datetime import date, timedelta

from .alerts import alert_labels
from .applications import sent_application
from .clean import clean, recipient
from .mailbox import Mailbox, MailboxError, SignInRefused
from .sorter import sort_mail
from .store import Store
from .tracker import Tracker

FIRST_CHECK_DAYS = 30    # how far back the first check of a mailbox goes
FIRST_CHECK_MAX = 2000   # and at most this many emails
SENT_MAX = 500           # sent emails read when you switch that on
KEEP_DAYS = 90           # stored emails older than this are deleted from this computer
STAGES = ["connect", "fetch", "clean", "sort", "save"]
EMPTY = {"found": 0, "fetched": 0, "blocked": 0, "codes": 0, "sorted": 0, "unsure": 0, "saved": 0, "failed": 0, "expired": 0,
         "alerts": 0, "applications": 0}


class Checker:
    def __init__(self, store: Store, password_for: Callable[[str], str | None], *,
                 tell: Callable[[list[dict]], str] | None = None, after: Callable[[], None] | None = None):
        self.store = store
        self.tracker = Tracker(store)
        self.tell = tell      # shows a notification for the emails that match your alerts
        self.after = after    # runs when a check is over; the AI helper starts here
        self.last_finished = time.monotonic()
        self._alerts: list[dict] = []
        self._password_for = password_for
        self._lock = threading.Lock()
        self.running = False
        self.stage = ""
        self.counts = dict(EMPTY)

    def start(self, auto: bool = False) -> bool:
        """Starts a check in the background. Returns False when one is already running."""
        if not self._lock.acquire(blocking=False):
            return False
        self.running, self.stage, self.counts = True, "connect", dict(EMPTY)
        threading.Thread(target=self._run_and_release, args=(auto,), daemon=True).start()
        return True

    def run(self, auto: bool = False) -> dict:
        """Runs a check and waits for it."""
        with self._lock:
            self.running, self.stage, self.counts = True, "connect", dict(EMPTY)
            self._run(auto)
            return self.counts

    def _run_and_release(self, auto: bool) -> None:
        try:
            self._run(auto)
        finally:
            self._lock.release()

    def _run(self, auto: bool) -> None:
        run = self.store.start_run(auto)
        ok, ids = True, set(self.store.ids())
        self._alerts = []
        try:
            for account in self.store.accounts():
                if auto and account["paused"]:
                    continue
                try:
                    self._check(run, account)
                except MailboxError as e:
                    ok = False
                    self.store.add_step(run, self.stage, "problem", f"{account['email']}: {e}")
                    if isinstance(e, SignInRefused):
                        self.store.pause(account["id"], str(e))
            self.counts["expired"] = self.store.delete_old(KEEP_DAYS)
            if self.counts["expired"]:
                self._note(run, "save", f"Deleted {_n(self.counts['expired'])} older than {KEEP_DAYS} days from this computer.")
            self._notify(run)
        except Exception as e:
            ok = False
            # The type only: the message could contain part of an email.
            self.store.add_step(run, self.stage, "problem", f"Unexpected problem ({type(e).__name__}). The check stopped early.")
            raise
        finally:
            if set(self.store.ids()) - ids:  # an ID was added during this check, so part of the mail was read without it
                self.store.read_once_more()
            self.store.finish_run(run, ok, self.counts)
            self.running, self.stage = False, ""
            self.last_finished = time.monotonic()
            if self.after:
                self.after()

    def _notify(self, run: int) -> None:
        # The same email can reach two of your mailboxes; one notification is enough.
        found = list({a["message_id"]: a for a in self._alerts}.values())
        if not found:
            return
        self.counts["alerts"] = len(found)
        what = f"{_n(len(found))} matched your alerts."
        if not self.tell or not self.store.settings()["notify"]:
            self._note(run, "alert", f"{what} Notifications are switched off.")
        elif problem := self.tell(found):
            self.store.add_step(run, "alert", "problem", f"{what} {problem}")
        else:
            self._note(run, "alert", f"{what} Sent a Windows notification.")

    def _note(self, run: int, stage: str, detail: str) -> None:
        self.stage = stage
        self.store.add_step(run, stage, "info", detail)

    def _check(self, run: int, account: dict) -> None:
        self.stage = "connect"
        password = self._password_for(account["email"])
        if not password:
            raise MailboxError("No password is saved for this mailbox. Remove it and connect it again.")
        with Mailbox(account["host"], account["port"], account["username"], password) as box:
            self._note(run, "connect", f"Opened {account['email']} read-only. Inbox holds {_n(box.total)}.")
            first = account["last_uid"] == 0 or account["uidvalidity"] != box.uidvalidity
            again = first and account["stored"] > 0
            if first:
                uids = box.uids_since(date.today() - timedelta(days=FIRST_CHECK_DAYS))
                skipped = max(0, len(uids) - FIRST_CHECK_MAX)
                uids = uids[-FIRST_CHECK_MAX:]
                extra = f" Took the newest {FIRST_CHECK_MAX} and left {_n(skipped)}." if skipped else ""
                self._note(run, "fetch", f"{'Reading recent mail once more' if again else 'First check'}: found {_n(len(uids) + skipped)} from the last {FIRST_CHECK_DAYS} days.{extra}")
            else:
                uids = box.uids_after(account["last_uid"])
                self._note(run, "fetch", f"Found {_n(len(uids), 'new email')} since the last check.")
            self.counts["found"] += len(uids)
            before = dict(self.counts)
            # The first check of a mailbox brings in old mail, which is no news. When recent mail is
            # read once more, only what arrived since the last check is, give or take two minutes.
            news_from = 0 if not first else account["last_checked"] - 120 if again and account["last_checked"] else float("inf")
            self._work_through(account, box, uids, 0 if first else account["last_uid"], news_from)
            if first:  # emails stored by an older version may just have had their forms filled in
                self.store.refresh_alerts()
            if self.store.settings()["sent"]:
                self._check_sent(run, account, box)
        if uids:
            got = {k: self.counts[k] - before[k] for k in self.counts}
            self._note(run, "clean", f"Cleaned {_n(got['fetched'] - got['blocked'] - got['failed'])}. Hid {_n(got['codes'], 'one-time code')}, "
                                     f"skipped {got['blocked']} from blocked senders.")
            self._note(run, "sort", f"Sorted {_n(got['sorted'])}. {got['unsure']} unsure, for you to check.")
            again = got["sorted"] - got["saved"]
            self._note(run, "save", f"Saved {_n(got['saved'])} on this computer." + (f" {again} were already here." if again else ""))
            if got["failed"]:
                self.store.add_step(run, "clean", "problem", f"{_n(got['failed'])} couldn't be read and were skipped.")

    def _check_sent(self, run: int, account: dict, box: Mailbox) -> None:
        """Looks in your sent mail for applications. Keeps the company, the job and the date, and nothing else."""
        folder = box.sent_folder()
        if not folder:
            return
        box.open(folder)
        first = account["sent_uid"] == 0 or account["sent_uidvalidity"] != box.uidvalidity
        uids = box.uids_since(date.today() - timedelta(days=KEEP_DAYS))[-SENT_MAX:] if first else box.uids_after(account["sent_uid"])
        last, added, failed = 0 if first else account["sent_uid"], 0, 0
        for batch in box.fetch(uids):
            for item in batch:
                last = max(last, item.uid)
                try:
                    mail = clean(item.raw, item.received, box.attachment_names(item.uid) if item.cut else None)
                    found = sent_application(mail.subject, mail.text, mail.attachments, recipient(item.raw))
                    added += bool(found) and self.tracker.add_sent(found, mail.sent.timestamp(), mail.message_id)
                except Exception:  # one broken email must not stop the rest
                    failed += 1
            self.store.set_sent_progress(account["id"], box.uidvalidity, last)
        self.counts["applications"] += added
        if uids:
            self.store.add_step(run, "save", "info", f"Looked at {_n(len(uids), 'sent email')} for applications and added {added}. The emails themselves weren't kept.")
        if failed:
            self.store.add_step(run, "save", "problem", f"{_n(failed, 'sent email')} couldn't be read and {'was' if failed == 1 else 'were'} skipped.")

    def _work_through(self, account: dict, box: Mailbox, uids: list[int], last: int, news_from: float) -> None:
        rules, blocked = self.store.sender_rules(), set(self.store.blocked())
        keywords, ids, chosen = self.store.keywords(), self.store.ids(), self.store.settings()
        for batch in box.fetch(uids):
            for item in batch:
                last = max(last, item.uid)
                self.counts["fetched"] += 1
                self.stage = "clean"
                try:
                    mail = clean(item.raw, item.received, box.attachment_names(item.uid) if item.cut else None, ids)
                    if mail.from_addr in blocked or "@" + mail.from_addr.rpartition("@")[2] in blocked:
                        self.counts["blocked"] += 1
                        continue
                    self.stage = "sort"
                    result = sort_mail(mail, rules)
                    labels = alert_labels(keywords, chosen["files"], ids=ids, tests=chosen["tests"], subject=mail.subject, sender=f"{mail.from_name} {mail.from_addr}",
                                          text=mail.text, attachments=mail.attachments, form=mail.form, group=result.group)
                except Exception:  # one broken email must not stop the rest
                    self.counts["failed"] += 1
                    continue
                self.counts["codes"] += mail.codes_hidden
                self.counts["sorted"] += 1
                self.counts["unsure"] += not result.sure
                self.stage = "save"
                new = self.store.save(account["id"], mail, result, item.unread, labels)
                self.counts["saved"] += new is not None
                if new is not None and item.received.timestamp() >= news_from:  # older mail is read in the background
                    self.tracker.look(new)
                    self.store.refresh_alerts(new)
                    labels = self.store.alerts_of(new)
                if new is not None and labels and item.received.timestamp() >= news_from:
                    self._alerts.append({"id": new, "message_id": mail.message_id, "from_name": mail.from_name,
                                         "subject": mail.subject, "alerts": labels, "due": result.due and result.due.timestamp(),
                                         "due_has_time": result.due_has_time})
            # Remember progress after every batch, so a dropped connection carries on from here.
            self.store.set_progress(account["id"], box.uidvalidity, last)
        if not uids:
            self.store.set_progress(account["id"], box.uidvalidity, last)


class AutoCheck:
    """Starts a check every few minutes for as long as the app is open."""

    def __init__(self, checker: Checker):
        self.checker = checker
        self._stop = threading.Event()

    def begin(self) -> None:
        threading.Thread(target=self._loop, daemon=True).start()

    def close(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.wait(5):
            if self.due(time.monotonic()):
                self.checker.start(auto=True)

    def due(self, now: float) -> bool:
        minutes = self.checker.store.settings()["check_minutes"]
        waited = now - self.checker.last_finished
        return bool(minutes) and not self.checker.running and waited >= minutes * 60 and bool(self.checker.store.accounts())


def _n(count: int, noun: str = "email") -> str:
    return f"{count:,} {noun}{'' if count == 1 else 's'}"
