"""The local database. Holds cleaned text only: no attachments, codes or passwords."""

from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

from .ai import Opinion, settle
from .alerts import alert_labels
from .clean import CleanMail
from .sorter import Sorted, find_test_date

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts(
  id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, username TEXT NOT NULL, host TEXT NOT NULL, port INTEGER NOT NULL,
  uidvalidity INTEGER NOT NULL DEFAULT 0, last_uid INTEGER NOT NULL DEFAULT 0, last_checked REAL,
  paused TEXT NOT NULL DEFAULT '', sent_uidvalidity INTEGER NOT NULL DEFAULT 0, sent_uid INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS messages(
  id INTEGER PRIMARY KEY, account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
  message_id TEXT NOT NULL, from_name TEXT NOT NULL, from_addr TEXT NOT NULL, subject TEXT NOT NULL,
  sent REAL NOT NULL, text TEXT NOT NULL, preview TEXT NOT NULL, unread INTEGER NOT NULL,
  attachments TEXT NOT NULL, codes_hidden INTEGER NOT NULL,
  grp TEXT NOT NULL, sure INTEGER NOT NULL, reasons TEXT NOT NULL, wants_reply INTEGER NOT NULL,
  due REAL, due_has_time INTEGER NOT NULL, due_kind TEXT NOT NULL, due_quote TEXT NOT NULL,
  reviewed INTEGER NOT NULL DEFAULT 0, corrected_from TEXT,
  bulk INTEGER, form TEXT NOT NULL DEFAULT '', alerts TEXT NOT NULL DEFAULT '[]', sorted_by TEXT NOT NULL DEFAULT 'rules',
  ai_state INTEGER NOT NULL DEFAULT 0, ai_summary TEXT NOT NULL DEFAULT '', ai_quote TEXT NOT NULL DEFAULT '',
  ai_verified INTEGER NOT NULL DEFAULT 0, ai_group TEXT NOT NULL DEFAULT '',
  stage TEXT NOT NULL DEFAULT '', stage_quote TEXT NOT NULL DEFAULT '', stage_by TEXT NOT NULL DEFAULT '', company TEXT NOT NULL DEFAULT '',
  role TEXT NOT NULL DEFAULT '', stage_state INTEGER NOT NULL DEFAULT 0, refs TEXT NOT NULL DEFAULT '',
  application_id INTEGER REFERENCES applications(id) ON DELETE SET NULL,
  UNIQUE(account_id, message_id));
CREATE TABLE IF NOT EXISTS applications(
  id INTEGER PRIMARY KEY, company TEXT NOT NULL, role TEXT NOT NULL DEFAULT '', domains TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'applied', applied REAL, updated REAL NOT NULL, source TEXT NOT NULL, hidden INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS application_events(
  id INTEGER PRIMARY KEY, application_id INTEGER NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
  message_id INTEGER REFERENCES messages(id) ON DELETE SET NULL, mail_key TEXT NOT NULL DEFAULT '', stage TEXT NOT NULL, at REAL NOT NULL, by TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS events_key ON application_events(mail_key);
CREATE INDEX IF NOT EXISTS messages_sent ON messages(sent);
CREATE TABLE IF NOT EXISTS sender_rules(addr TEXT PRIMARY KEY, grp TEXT NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS blocked(addr TEXT PRIMARY KEY, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS keywords(word TEXT PRIMARY KEY, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS ids(id TEXT PRIMARY KEY, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS reminded(
  message_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE, stage TEXT NOT NULL, at REAL NOT NULL,
  PRIMARY KEY(message_id, stage));
CREATE TABLE IF NOT EXISTS settings(name TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS runs(
  id INTEGER PRIMARY KEY, started REAL NOT NULL, finished REAL, ok INTEGER, counts TEXT NOT NULL DEFAULT '{}',
  auto INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS steps(
  id INTEGER PRIMARY KEY, run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
  at REAL NOT NULL, stage TEXT NOT NULL, level TEXT NOT NULL, detail TEXT NOT NULL);
CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5(
  subject, from_name, from_addr, text, content='messages', content_rowid='id', tokenize="unicode61 categories 'L* N* Co M*'");
CREATE TRIGGER IF NOT EXISTS search_add AFTER INSERT ON messages BEGIN
  INSERT INTO search(rowid, subject, from_name, from_addr, text) VALUES(new.id, new.subject, new.from_name, new.from_addr, new.text);
END;
CREATE TRIGGER IF NOT EXISTS search_change AFTER UPDATE OF subject, text ON messages BEGIN
  INSERT INTO search(search, rowid, subject, from_name, from_addr, text)
  VALUES('delete', old.id, old.subject, old.from_name, old.from_addr, old.text);
  INSERT INTO search(rowid, subject, from_name, from_addr, text) VALUES(new.id, new.subject, new.from_name, new.from_addr, new.text);
END;
CREATE TRIGGER IF NOT EXISTS search_remove AFTER DELETE ON messages BEGIN
  INSERT INTO search(search, rowid, subject, from_name, from_addr, text)
  VALUES('delete', old.id, old.subject, old.from_name, old.from_addr, old.text);
END;
"""

# Columns added after the first version. Databases made before that get them on the next start.
ADDED = {
    "accounts": {"paused": "TEXT NOT NULL DEFAULT ''", "sent_uidvalidity": "INTEGER NOT NULL DEFAULT 0", "sent_uid": "INTEGER NOT NULL DEFAULT 0"},
    "messages": {
        "bulk": "INTEGER", "form": "TEXT NOT NULL DEFAULT ''", "alerts": "TEXT NOT NULL DEFAULT '[]'",
        "sorted_by": "TEXT NOT NULL DEFAULT 'rules'", "ai_state": "INTEGER NOT NULL DEFAULT 0",
        "ai_summary": "TEXT NOT NULL DEFAULT ''", "ai_quote": "TEXT NOT NULL DEFAULT ''",
        "ai_verified": "INTEGER NOT NULL DEFAULT 0", "ai_group": "TEXT NOT NULL DEFAULT ''",
        "stage": "TEXT NOT NULL DEFAULT ''", "stage_quote": "TEXT NOT NULL DEFAULT ''", "stage_by": "TEXT NOT NULL DEFAULT ''",
        "company": "TEXT NOT NULL DEFAULT ''", "role": "TEXT NOT NULL DEFAULT ''", "stage_state": "INTEGER NOT NULL DEFAULT 0",
        "refs": "TEXT NOT NULL DEFAULT ''", "application_id": "INTEGER REFERENCES applications(id) ON DELETE SET NULL"},
    "runs": {"auto": "INTEGER NOT NULL DEFAULT 0"},
}
SETTINGS = {"check_minutes": 5, "files": "forms", "notify": True, "tests": True, "apps": True, "sent": False, "remind": True, "ai_on": True, "ai_model": ""}
AI_WAITING, AI_DONE, AI_SKIPPED, AI_FAILED = 0, 1, 2, 3


class Store:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.open() as db:
            db.executescript(SCHEMA)
            for table, columns in ADDED.items():
                have = {r["name"] for r in db.execute(f"PRAGMA table_info({table})")}
                for name, kind in columns.items():
                    if name not in have:
                        db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")
                        if name == "bulk":  # read recent mail once more, to fill in what wasn't recorded before
                            db.execute("UPDATE accounts SET last_uid=0")
            db.execute("CREATE INDEX IF NOT EXISTS messages_ai ON messages(ai_state, sent)")
            db.execute("CREATE INDEX IF NOT EXISTS messages_stage ON messages(stage_state, sent)")
            if db.execute("PRAGMA user_version").fetchone()[0] < 1:
                # The first check of the AI's quotes was too strict, so the summaries that failed it get another turn.
                db.execute("UPDATE messages SET ai_state=? WHERE ai_state=? AND ai_verified=0", (AI_WAITING, AI_DONE))
                db.execute("PRAGMA user_version=1")
            if db.execute("PRAGMA user_version").fetchone()[0] < 2:
                # Tests became a category of their own and newsletters get a summary too, so recent mail is read once more.
                db.execute("UPDATE accounts SET last_uid=0")
                db.execute("UPDATE messages SET ai_state=? WHERE ai_state=? AND grp='newsletter'", (AI_WAITING, AI_SKIPPED))
                db.execute("PRAGMA user_version=2")
            db.execute("INSERT INTO search(search, rank) VALUES('secure-delete', 1)")

    @contextmanager
    def open(self) -> Iterator[sqlite3.Connection]:
        """One short-lived connection per task. Saves on success, undoes everything on an error."""
        db = sqlite3.connect(self.path, timeout=15)
        try:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("PRAGMA secure_delete = ON")  # overwrite deleted email text instead of leaving it in the file
            with db:
                yield db
        finally:
            db.close()

    # -- mailboxes ------------------------------------------------------------
    def add_account(self, email: str, username: str, host: str, port: int) -> int:
        with self.open() as db:
            db.execute("INSERT INTO accounts(email, username, host, port) VALUES(?,?,?,?) ON CONFLICT(email) DO UPDATE SET "
                       "username=excluded.username, host=excluded.host, port=excluded.port, paused=''", (email, username, host, port))
            return db.execute("SELECT id FROM accounts WHERE email=?", (email,)).fetchone()[0]

    def accounts(self) -> list[dict]:
        with self.open() as db:
            return [dict(r) for r in db.execute(
                "SELECT a.*, (SELECT count(*) FROM messages m WHERE m.account_id=a.id) AS stored FROM accounts a ORDER BY email")]

    def remove_account(self, account_id: int) -> str | None:
        with self.open() as db:
            row = db.execute("SELECT email FROM accounts WHERE id=?", (account_id,)).fetchone()
            # Applications known only from this mailbox go with it.
            db.execute("DELETE FROM applications WHERE source='mail' AND id IN (SELECT application_id FROM messages WHERE account_id=?)"
                       " AND id NOT IN (SELECT application_id FROM messages WHERE account_id<>? AND application_id IS NOT NULL)", (account_id, account_id))
            db.execute("DELETE FROM messages WHERE account_id=?", (account_id,))
            db.execute("DELETE FROM accounts WHERE id=?", (account_id,))
            return row and row["email"]

    def pause(self, account_id: int, why: str) -> None:
        """Automatic checks leave a paused mailbox alone, so a wrong password isn't tried again and again."""
        with self.open() as db:
            db.execute("UPDATE accounts SET paused=? WHERE id=?", (why, account_id))

    def set_progress(self, account_id: int, uidvalidity: int, last_uid: int) -> None:
        with self.open() as db:
            db.execute("UPDATE accounts SET uidvalidity=?, last_uid=?, last_checked=?, paused='' WHERE id=?",
                       (uidvalidity, last_uid, time.time(), account_id))

    # -- emails ---------------------------------------------------------------
    def save(self, account_id: int, mail: CleanMail, result: Sorted, unread: bool, alerts: list[str] | None = None) -> int | None:
        """Returns the new email's number, or None when it is already stored."""
        with self.open() as db:
            new = db.execute(
                "INSERT OR IGNORE INTO messages(account_id, message_id, from_name, from_addr, subject, sent, text, preview, unread,"
                " attachments, codes_hidden, grp, sure, reasons, wants_reply, due, due_has_time, due_kind, due_quote, bulk, form, alerts,"
                " sorted_by, refs) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) RETURNING id",
                (account_id, mail.message_id, mail.from_name, mail.from_addr, mail.subject, mail.sent.timestamp(), mail.text,
                 mail.preview, unread, json.dumps(mail.attachments), mail.codes_hidden, result.group, result.sure,
                 json.dumps(result.reasons), result.wants_reply, result.due.timestamp() if result.due else None,
                 result.due_has_time, result.due_kind, result.due_quote, mail.unsubscribe or mail.automated, mail.form,
                 json.dumps(alerts or []), result.by, " ".join(mail.answers))).fetchone()
            if new:
                return new["id"]
            self._read_again(db, account_id, mail, result, alerts or [])
            return None

    @staticmethod
    def _read_again(db, account_id: int, mail: CleanMail, result: Sorted, alerts: list[str]) -> None:
        """Brings a stored email up to date with the newest rules. Your own choices and the AI's stay."""
        old = db.execute("SELECT id, codes_hidden, sorted_by, corrected_from FROM messages WHERE account_id=? AND message_id=?",
                         (account_id, mail.message_id)).fetchone()
        db.execute("UPDATE messages SET bulk=?, form=?, attachments=?, alerts=? WHERE id=?",
                   (mail.unsubscribe or mail.automated, mail.form, json.dumps(mail.attachments), json.dumps(alerts), old["id"]))
        if old["codes_hidden"] > mail.codes_hidden:  # one of your IDs had been taken for a code
            db.execute("UPDATE messages SET subject=?, text=?, preview=?, codes_hidden=?, ai_state=? WHERE id=?",
                       (mail.subject, mail.text, mail.preview, mail.codes_hidden, AI_WAITING, old["id"]))
        if old["sorted_by"] == "rules" and not old["corrected_from"] or old["sorted_by"] == "ai" and result.sure:
            db.execute("UPDATE messages SET grp=?, sure=?, reasons=?, wants_reply=?, due=?, due_has_time=?, due_kind=?, due_quote=?, sorted_by=? WHERE id=?",
                       (result.group, result.sure, json.dumps(result.reasons), result.wants_reply, result.due.timestamp() if result.due else None,
                        result.due_has_time, result.due_kind, result.due_quote, result.by, old["id"]))

    def review(self, message_id: int, group: str | None, reviewed: bool) -> bool:
        with self.open() as db:
            row = db.execute("SELECT grp, corrected_from FROM messages WHERE id=?", (message_id,)).fetchone()
            if row is None:
                return False
            if group and group != row["grp"]:
                first = row["corrected_from"] or row["grp"]
                db.execute("UPDATE messages SET grp=?, corrected_from=?, sure=1, sorted_by='you' WHERE id=?",
                           (group, None if first == group else first, message_id))
            db.execute("UPDATE messages SET reviewed=? WHERE id=?", (reviewed, message_id))
            return True

    def review_many(self, ids: list[int], reviewed: bool) -> int:
        with self.open() as db:
            return db.executemany("UPDATE messages SET reviewed=? WHERE id=?", [(reviewed, i) for i in ids]).rowcount

    def delete_old(self, days: int) -> int:
        with self.open() as db:
            return db.execute("DELETE FROM messages WHERE sent < ?",
                              ((datetime.now() - timedelta(days=days)).timestamp(),)).rowcount

    def wipe(self) -> int:
        """Removes every stored email, your applications and the history of checks. Mailboxes stay connected and start afresh."""
        with self.open() as db:
            count = db.execute("DELETE FROM messages").rowcount
            db.execute("DELETE FROM applications")
            db.execute("DELETE FROM runs")
            db.execute("UPDATE accounts SET last_uid=0, uidvalidity=0, sent_uid=0, sent_uidvalidity=0, last_checked=NULL")
            return count

    # -- your rules -----------------------------------------------------------
    def sender_rules(self) -> dict[str, str]:
        with self.open() as db:
            return {r["addr"]: r["grp"] for r in db.execute("SELECT * FROM sender_rules ORDER BY addr")}

    def set_sender_rule(self, addr: str, group: str | None) -> int:
        """Adds a rule and applies it to stored emails you haven't reviewed. None removes the rule."""
        with self.open() as db:
            if group is None:
                return db.execute("DELETE FROM sender_rules WHERE addr=?", (addr,)).rowcount
            db.execute("INSERT INTO sender_rules VALUES(?,?,?) ON CONFLICT(addr) DO UPDATE SET grp=excluded.grp",
                       (addr, group, time.time()))
            return db.execute("UPDATE messages SET grp=?, sure=1, sorted_by='you', reasons=? WHERE from_addr=? AND reviewed=0",
                              (group, json.dumps(["Your rule for this sender"]), addr)).rowcount

    def blocked(self) -> list[str]:
        with self.open() as db:
            return [r["addr"] for r in db.execute("SELECT addr FROM blocked ORDER BY addr")]

    def block(self, addr: str) -> int:
        """Skips this sender (or, with "@bank.example", the whole domain) and removes what is already stored."""
        with self.open() as db:
            db.execute("INSERT OR IGNORE INTO blocked VALUES(?,?)", (addr, time.time()))
            if addr.startswith("@"):
                return db.execute("DELETE FROM messages WHERE substr(from_addr, ?) = ?", (-len(addr), addr)).rowcount
            return db.execute("DELETE FROM messages WHERE from_addr=?", (addr,)).rowcount

    def unblock(self, addr: str) -> None:
        with self.open() as db:
            db.execute("DELETE FROM blocked WHERE addr=?", (addr,))

    # -- settings and alerts --------------------------------------------------
    def settings(self) -> dict:
        with self.open() as db:
            return SETTINGS | {r["name"]: json.loads(r["value"]) for r in db.execute("SELECT * FROM settings") if r["name"] in SETTINGS}

    def set_settings(self, changes: dict) -> None:
        with self.open() as db:
            db.executemany("INSERT INTO settings VALUES(?,?) ON CONFLICT(name) DO UPDATE SET value=excluded.value",
                           [(k, json.dumps(v)) for k, v in changes.items() if k in SETTINGS])

    def keywords(self) -> list[str]:
        with self.open() as db:
            return [r["word"] for r in db.execute("SELECT word FROM keywords ORDER BY word")]

    def set_keyword(self, word: str, on: bool) -> None:
        with self.open() as db:
            if on:
                db.execute("INSERT OR IGNORE INTO keywords VALUES(?,?)", (word, time.time()))
            else:
                db.execute("DELETE FROM keywords WHERE word=?", (word,))
        self.refresh_alerts()

    def ids(self) -> list[str]:
        with self.open() as db:
            return [r["id"] for r in db.execute("SELECT id FROM ids ORDER BY id")]

    def set_id(self, value: str, on: bool) -> None:
        with self.open() as db:
            if on:
                db.execute("INSERT OR IGNORE INTO ids VALUES(?,?)", (value, time.time()))
                # Until now it could have been hidden as a one-time code, so recent mail is read once more.
                db.execute("UPDATE accounts SET last_uid=0")
            else:
                db.execute("DELETE FROM ids WHERE id=?", (value,))
        self.refresh_alerts()

    def read_once_more(self) -> None:
        """The next check reads the recent mail again, instead of only the new mail."""
        with self.open() as db:
            db.execute("UPDATE accounts SET last_uid=0")

    def set_sent_progress(self, account_id: int, uidvalidity: int, last_uid: int) -> None:
        with self.open() as db:
            db.execute("UPDATE accounts SET sent_uidvalidity=?, sent_uid=? WHERE id=?", (uidvalidity, last_uid, account_id))

    def read_sent_again(self) -> None:
        """Switching it on looks through the last months of sent mail. Applications already in the list aren't added twice."""
        with self.open() as db:
            db.execute("UPDATE accounts SET sent_uid=0")

    def refresh_alerts(self, only: int = 0) -> int:
        """Marks the emails already stored again (or only one of them), after a keyword or setting changed. Never notifies."""
        words, ids, chosen = self.keywords(), self.ids(), self.settings()
        with self.open() as db:
            count = 0
            for r in db.execute("SELECT id, subject, from_name, from_addr, text, attachments, form, grp, alerts, stage, company,"
                                " application_id IN (SELECT id FROM applications WHERE hidden=1) AS hidden FROM messages WHERE ?=0 OR id=?", (only, only)).fetchall():
                labels = alert_labels(words, chosen["files"], ids=ids, tests=chosen["tests"], subject=r["subject"], sender=f"{r['from_name']} {r['from_addr']}", text=r["text"],
                                      attachments=json.loads(r["attachments"]), form=r["form"], group=r["grp"],
                                      stage=r["stage"] if chosen["apps"] and not r["hidden"] else "", company=r["company"])
                count += bool(labels)
                if json.dumps(labels) != r["alerts"]:
                    db.execute("UPDATE messages SET alerts=? WHERE id=?", (json.dumps(labels), r["id"]))
            return count

    def alerts_of(self, message_id: int) -> list[str]:
        with self.open() as db:
            return json.loads(db.execute("SELECT alerts FROM messages WHERE id=?", (message_id,)).fetchone()["alerts"])

    # -- the AI's turn --------------------------------------------------------
    def next_for_ai(self) -> dict | None:
        """The next email that still needs a summary: the newest first, newsletters last. Codes and very short texts are passed over."""
        with self.open() as db:
            db.execute("UPDATE messages SET ai_state=? WHERE ai_state=? AND (codes_hidden>0 OR length(text)<40)",
                       (AI_SKIPPED, AI_WAITING))
            row = db.execute("SELECT * FROM messages WHERE ai_state=? ORDER BY grp='newsletter', sent DESC LIMIT 1", (AI_WAITING,)).fetchone()
            return dict(row) if row else None

    def waiting_for_ai(self) -> int:
        with self.open() as db:
            return db.execute("SELECT count(*) FROM messages WHERE ai_state=?", (AI_WAITING,)).fetchone()[0]

    def save_opinion(self, message_id: int, opinion: Opinion | None) -> str:
        """Stores the AI's answer. Returns the group when it settled an email the rules were unsure about."""
        with self.open() as db:
            if opinion is None or not opinion.summary:
                db.execute("UPDATE messages SET ai_state=? WHERE id=?", (AI_FAILED, message_id))
                return ""
            db.execute("UPDATE messages SET ai_state=?, ai_summary=?, ai_quote=?, ai_verified=?, ai_group=? WHERE id=?",
                       (AI_DONE, opinion.summary, opinion.quote, opinion.verified, opinion.group, message_id))
            row = db.execute("SELECT * FROM messages WHERE id=? AND sure=0 AND reviewed=0 AND sorted_by='rules'", (message_id,)).fetchone()
            group = row and settle(row["grp"], json.loads(row["reasons"]), bool(row["bulk"]), opinion)
            if not group:
                return ""
            db.execute("UPDATE messages SET grp=?, sure=1, sorted_by='ai', wants_reply=max(wants_reply, ?) WHERE id=?",
                       (group, group == "needs_reply", message_id))
            if group == "test":
                when, has_time, kind, quote = find_test_date(row["subject"], row["text"], datetime.fromtimestamp(row["sent"]).astimezone())
                db.execute("UPDATE messages SET due=?, due_has_time=?, due_kind=?, due_quote=? WHERE id=?",
                           (when.timestamp() if when else None, has_time, kind, quote, message_id))
        if group == "test":
            self.refresh_alerts()
        return group

    # -- reminders ------------------------------------------------------------
    def dated(self, start: float, end: float, account: int = 0) -> list[dict]:
        """Emails with a date worth a reminder. Adverts don't count, and neither do closing dates of job adverts."""
        with self.open() as db:
            return [dict(r) for r in db.execute(
                "SELECT * FROM messages WHERE due>=? AND due<? AND (?=0 OR account_id=?) AND grp<>'newsletter'"
                " AND (grp IN ('test','meeting','bill') OR due_kind='event' OR wants_reply=1 OR alerts<>'[]')"
                " AND (reviewed=0 OR due_kind='event' OR grp='test') ORDER BY due, id DESC", (start, end, account, account))]

    def reminded(self) -> set[tuple[int, str]]:
        with self.open() as db:
            return {(r["message_id"], r["stage"]) for r in db.execute("SELECT message_id, stage FROM reminded")}

    def set_reminded(self, pairs: list[tuple[int, str]]) -> None:
        with self.open() as db:
            db.executemany("INSERT OR IGNORE INTO reminded VALUES(?,?,?)", [(i, stage, time.time()) for i, stage in pairs])

    # -- history of checks ----------------------------------------------------
    def start_run(self, auto: bool = False) -> int:
        with self.open() as db:
            db.execute("DELETE FROM runs WHERE id NOT IN (SELECT id FROM runs ORDER BY id DESC LIMIT 49)")
            return db.execute("INSERT INTO runs(started, auto) VALUES(?,?)", (time.time(), auto)).lastrowid

    def last_run(self) -> int | None:
        with self.open() as db:
            return db.execute("SELECT max(id) FROM runs").fetchone()[0]

    def add_step(self, run_id: int, stage: str, level: str, detail: str) -> None:
        with self.open() as db:
            db.execute("INSERT INTO steps(run_id, at, stage, level, detail) VALUES(?,?,?,?,?)",
                       (run_id, time.time(), stage, level, detail))

    def finish_run(self, run_id: int, ok: bool, counts: dict) -> None:
        with self.open() as db:
            db.execute("UPDATE runs SET finished=?, ok=?, counts=? WHERE id=?", (time.time(), ok, json.dumps(counts), run_id))
            # Automatic checks that found nothing would soon fill the list, so only the latest of them stays.
            db.execute("DELETE FROM runs WHERE id<? AND auto=1 AND ok=1 AND json_extract(counts, '$.found')=0"
                       " AND id NOT IN (SELECT run_id FROM steps WHERE stage='alert')", (run_id,))

    def runs(self, limit: int = 20) -> list[dict]:
        with self.open() as db:
            runs = [dict(r) | {"counts": json.loads(r["counts"])}
                    for r in db.execute("SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,))]
            for run in runs:
                run["steps"] = [dict(s) for s in db.execute(
                    "SELECT at, stage, level, detail FROM steps WHERE run_id=? ORDER BY id", (run["id"],))]
            return runs
