"""Keeps the list of your applications, and puts every answer with the right one.

An email is placed once. First by its thread, then by the company's name and address, then by the job. When more
than one application fits, the AI chooses from that short list, or says none of them. You can correct all of it.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable

from .applications import Reading, combine, company_of_sender, domain, match, named_in, read_application, same_company, same_role, tidy_company
from .clean import sentences
from .store import Store

NOT_READ, FOR_AI, READ = 0, 1, 2
CHATTY = 3   # with this many unrelated emails, a sender isn't only writing about your application
RESULTS = ("next", "accepted", "rejected")


class Tracker:
    def __init__(self, store: Store):
        self.store = store

    # -- reading an email -----------------------------------------------------
    def look(self, message_id: int) -> None:
        """Reads one stored email with the rules, and leaves the difficult ones for the AI."""
        with self.store.open() as db:
            mail = dict(db.execute("SELECT * FROM messages WHERE id=?", (message_id,)).fetchone())
            apps = self._all(db)
            r = self._read(db, mail, apps)
        # Emails with a one-time code never go to the AI.
        no_ai = mail["codes_hidden"] or not self.store.settings()["ai_on"]
        clear = r.sure and r.company and (r.role or match(apps, sender=mail["from_name"], addr=mail["from_addr"], subject=mail["subject"], text=mail["text"], company=r.company)[0])
        if clear or r.sure and no_ai:
            self.place(mail, r)
        elif (r.sure or r.ask_ai) and not mail["codes_hidden"]:
            self._write(message_id, r if r.sure else Reading(), "rules", FOR_AI)
        else:
            self._write(message_id, Reading(), "", READ)

    @staticmethod
    def _read(db, mail: dict, apps: list[dict]) -> Reading:
        bulk = bool(mail["bulk"])
        r = read_application(mail["subject"], mail["text"], group=mail["grp"], bulk=bulk, has_id="Your ID:" in mail["alerts"])
        if r.stage or mail["grp"] == "newsletter":
            return r
        # Nothing in the words, but it may still come from a company you applied to.
        thread, host = Tracker._thread(db, mail), domain(mail["from_addr"])
        known = [a for a in apps if a["id"] == thread or host and host in a["domains"].split()]
        # Your own college writes about many things. Only the AI can tell which of those emails is an answer.
        other = db.execute("SELECT count(*) FROM messages WHERE application_id IS NULL AND id<>? AND (from_addr LIKE ? OR from_addr LIKE ?)", (mail["id"], f"%@{host}", f"%.{host}")).fetchone()[0] if known else 0
        if known and not bulk and (thread or other < CHATTY):
            first = next((s for s in sentences(mail["text"]) if len(s.split()) >= 4), mail["subject"])
            return Reading("reply", True, first[:300], r.company or known[0]["company"], r.role)
        r.ask_ai = r.ask_ai or bool(known) or any(named_in(a["company"], mail["from_name"], mail["subject"]) for a in apps)
        return r

    def catch_up(self) -> int:
        """Reads the emails that were stored before this list existed, the oldest first, so that answers find their application."""
        with self.store.open() as db:
            ids = [r["id"] for r in db.execute("SELECT id FROM messages WHERE stage_state=? ORDER BY sent, id", (NOT_READ,))]
        for i in ids:
            self.look(i)
        if ids:
            self.store.refresh_alerts()
        return len(ids)

    # -- the AI's turn --------------------------------------------------------
    def next_for_ai(self) -> dict | None:
        """What arrived in the last day goes first, because you may be waiting for it. Older mail goes in the order it came."""
        with self.store.open() as db:
            row = db.execute("SELECT * FROM messages WHERE stage_state=? ORDER BY sent<?, sent, id LIMIT 1", (FOR_AI, time.time() - 86400)).fetchone()
            return dict(row) if row else None

    def waiting(self) -> int:
        with self.store.open() as db:
            return db.execute("SELECT count(*) FROM messages WHERE stage_state=?", (FOR_AI,)).fetchone()[0]

    def answer(self, mail: dict, followed, choose: Callable[[list[dict]], dict | None] | None = None) -> str:
        """Uses the AI's answer. Returns the stage when this email had none before."""
        with self.store.open() as db:
            r = self._read(db, mail, self._all(db))
        r = combine(r, followed, mail["from_name"], mail["text"])
        if not r.stage or not r.sure:
            self._write(mail["id"], Reading(), "ai", READ)
            return ""
        self.place(mail, r, choose, by="rules" if mail["stage"] else "ai")
        self.store.refresh_alerts()
        return "" if mail["stage"] else r.stage

    def without_ai(self) -> None:
        """The AI can't be used now. What the rules were sure about is placed anyway."""
        with self.store.open() as db:
            mails = [dict(r) for r in db.execute("SELECT * FROM messages WHERE stage_state=? AND stage<>'' ORDER BY sent", (FOR_AI,))]
        for mail in mails:
            self.place(mail, Reading(mail["stage"], True, mail["stage_quote"], mail["company"], mail["role"]))
        if mails:
            self.store.refresh_alerts()

    # -- finding the application ----------------------------------------------
    def place(self, mail: dict, r: Reading, choose: Callable[[list[dict]], dict | None] | None = None, by: str = "rules") -> int:
        """Puts an email with its application, or starts a new one."""
        with self.store.open() as db:
            apps, thread = self._all(db), self._thread(db, mail)
        app = next((a for a in apps if a["id"] == thread), None)
        if app is None:
            app, others = match(apps, sender=mail["from_name"], addr=mail["from_addr"], subject=mail["subject"], text=mail["text"], company=r.company, role=r.role)
            if app is None and others and choose:
                app, by = choose(others), "ai"
        # A new confirmation for a job you were already answered about is a new application.
        if app and r.stage == "applied" and (app["status"] in ("accepted", "rejected") or app["hidden"]) and app["updated"] < mail["sent"]:
            app = None
        company = r.company or (app["company"] if app else "") or company_of_sender(mail["from_name"], mail["from_addr"]) or mail["from_name"]
        with self.store.open() as db:
            app_id = app["id"] if app else self._new(db, company, r.role, "mail")
            self._event(db, app_id, r.stage, mail["sent"], by, mail["id"], mail["message_id"])
            host = domain(mail["from_addr"])
            # Only the company's own address is remembered, not that of a website or an agency that writes for many.
            if host and (same_company(company, company_of_sender(mail["from_name"], mail["from_addr"])) or same_company(company, host.partition(".")[0])):
                self._remember(db, app_id, host, r.role)
            else:
                self._remember(db, app_id, "", r.role)
            self._count_up(db, app_id)
            name = db.execute("SELECT company FROM applications WHERE id=?", (app_id,)).fetchone()["company"]
        self._write(mail["id"], Reading(r.stage, True, r.quote, name, r.role), by, READ, app_id)
        return app_id

    def add_sent(self, found: dict, sent: float, key: str) -> bool:
        """An application you emailed yourself. Returns False when it is already in the list."""
        with self.store.open() as db:
            if db.execute("SELECT 1 FROM application_events WHERE mail_key=?", (key,)).fetchone():
                return False
            app = next((a for a in self._all(db) if same_company(a["company"], found["company"]) and (not found["role"] or not a["role"] or same_role(a["role"], found["role"]))), None)
            app_id = app["id"] if app else self._new(db, found["company"], found["role"], "sent")
            self._event(db, app_id, "applied", sent, "sent", None, key)
            self._remember(db, app_id, found["domains"], found["role"])
            self._count_up(db, app_id)
            return app is None

    @staticmethod
    def _thread(db, mail: dict) -> int | None:
        """The application whose emails this one answers, when it is in the same thread."""
        for ref in mail["refs"].split():
            if row := db.execute("SELECT application_id FROM application_events WHERE mail_key=?", (ref,)).fetchone():
                return row["application_id"]
        return None

    # -- the list -------------------------------------------------------------
    @staticmethod
    def _all(db) -> list[dict]:
        return [dict(r) for r in db.execute("SELECT * FROM applications ORDER BY hidden, updated DESC, id DESC")]

    def list(self) -> list[dict]:
        with self.store.open() as db:
            apps = [a for a in self._all(db) if not a["hidden"]]
            events: dict[int, list[dict]] = {a["id"]: [] for a in apps}
            for e in db.execute("SELECT e.*, m.subject, m.from_name, m.from_addr, m.stage_quote, m.account_id FROM application_events e"
                                " LEFT JOIN messages m ON m.id=e.message_id ORDER BY e.at DESC, e.id DESC"):
                if e["application_id"] in events:
                    events[e["application_id"]].append({k: e[k] for k in ("message_id", "stage", "at", "by", "subject", "from_name", "from_addr", "account_id")} | {"quote": e["stage_quote"] or ""})
        return [{k: a[k] for k in ("id", "company", "role", "status", "applied", "updated", "source")} | {"events": events[a["id"]]} for a in apps]

    def add(self, company: str, role: str, applied: float) -> int:
        with self.store.open() as db:
            app_id = self._new(db, company, role, "you")
            self._event(db, app_id, "applied", applied, "added")
            self._count_up(db, app_id)
            return app_id

    def change(self, app_id: int, *, company: str | None = None, role: str | None = None, status: str | None = None, hidden: bool | None = None) -> bool:
        with self.store.open() as db:
            app = db.execute("SELECT * FROM applications WHERE id=?", (app_id,)).fetchone()
            if app is None:
                return False
            if company:
                db.execute("UPDATE applications SET company=? WHERE id=?", (tidy_company(company), app_id))
                db.execute("UPDATE messages SET company=? WHERE application_id=?", (tidy_company(company), app_id))
            if role is not None:
                db.execute("UPDATE applications SET role=? WHERE id=?", (role.strip()[:80], app_id))
            if hidden is not None:
                db.execute("UPDATE applications SET hidden=? WHERE id=?", (hidden, app_id))
            if status and status != app["status"]:
                self._event(db, app_id, status, time.time(), "you")
            self._count_up(db, app_id)
        self.store.refresh_alerts()
        return True

    def merge(self, app_id: int, into: int) -> bool:
        """Two entries turned out to be one application."""
        with self.store.open() as db:
            if app_id == into or db.execute("SELECT count(*) FROM applications WHERE id IN (?,?)", (app_id, into)).fetchone()[0] != 2:
                return False
            old, new = (db.execute("SELECT * FROM applications WHERE id=?", (i,)).fetchone() for i in (app_id, into))
            db.execute("UPDATE application_events SET application_id=? WHERE application_id=?", (into, app_id))
            db.execute("UPDATE messages SET application_id=?, company=? WHERE application_id=?", (into, new["company"], app_id))
            for host in old["domains"].split():
                self._remember(db, into, host, old["role"])
            db.execute("DELETE FROM applications WHERE id=?", (app_id,))
            self._count_up(db, into)
        self.store.refresh_alerts()
        return True

    def detach(self, message_id: int) -> bool:
        """This email isn't about your application after all."""
        with self.store.open() as db:
            mail = db.execute("SELECT application_id FROM messages WHERE id=?", (message_id,)).fetchone()
            if mail is None or mail["application_id"] is None:
                return False
            db.execute("DELETE FROM application_events WHERE message_id=?", (message_id,))
            self._count_up(db, mail["application_id"])
        self._write(message_id, Reading(), "you", READ)
        self.store.refresh_alerts()
        return True

    # -- writing --------------------------------------------------------------
    @staticmethod
    def _new(db, company: str, role: str, source: str) -> int:
        return db.execute("INSERT INTO applications(company, role, source, updated) VALUES(?,?,?,?)", (tidy_company(company), role, source, time.time())).lastrowid

    @staticmethod
    def _event(db, app_id: int, stage: str, at: float, by: str, message_id: int | None = None, key: str = "") -> None:
        if message_id:
            db.execute("DELETE FROM application_events WHERE message_id=?", (message_id,))
        # The same email can reach two of your mailboxes. It is still one event.
        if key and db.execute("SELECT 1 FROM application_events WHERE application_id=? AND mail_key=?", (app_id, key)).fetchone():
            return
        db.execute("INSERT INTO application_events(application_id, message_id, mail_key, stage, at, by) VALUES(?,?,?,?,?,?)", (app_id, message_id, key, stage, at, by))

    @staticmethod
    def _remember(db, app_id: int, host: str, role: str) -> None:
        app = db.execute("SELECT * FROM applications WHERE id=?", (app_id,)).fetchone()
        hosts = app["domains"].split()
        if host and host not in hosts:
            hosts.append(host)
        db.execute("UPDATE applications SET domains=?, role=? WHERE id=?", (" ".join(hosts), app["role"] or role, app_id))

    @staticmethod
    def _count_up(db, app_id: int) -> None:
        """Works out the status again: the latest result, or what you said yourself, and otherwise whether anybody answered."""
        events = db.execute("SELECT * FROM application_events WHERE application_id=? ORDER BY at, id", (app_id,)).fetchall()
        if not events:
            db.execute("DELETE FROM applications WHERE id=?", (app_id,))
            return
        results = [e["stage"] for e in events if e["stage"] in RESULTS or e["by"] == "you"]
        status = results[-1] if results else "reply" if any(e["stage"] == "reply" for e in events) else "applied"
        applied = min((e["at"] for e in events if e["stage"] == "applied"), default=None)
        db.execute("UPDATE applications SET status=?, applied=?, updated=? WHERE id=?", (status, applied, events[-1]["at"], app_id))

    def _write(self, message_id: int, r: Reading, by: str, state: int, app_id: int | None = None) -> None:
        with self.store.open() as db:
            db.execute("UPDATE messages SET stage=?, stage_quote=?, stage_by=?, company=?, role=?, stage_state=?, application_id=? WHERE id=?",
                       (r.stage, r.quote, by if r.stage or by == "you" else "", r.company, r.role, state, app_id, message_id))
            if r.stage:  # an email about your application never belongs with the newsletters
                db.execute("UPDATE messages SET grp='job', sure=1, sorted_by=?, reasons=? WHERE id=? AND reviewed=0 AND sorted_by<>'you' AND (sure=0 AND grp<>'test' OR grp IN ('newsletter','other'))",
                           ("ai" if by == "ai" else "rules", json.dumps(["Is about an application of yours"]), message_id))
