"""The dashboard's web server. It answers only to this computer.

Three checks keep other websites open in your browser away from your mail:
the server listens on 127.0.0.1 only, it refuses requests addressed to any other
name, and every data request must carry a key that changes each time it starts.
"""

from __future__ import annotations

import json
import re
import secrets
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Literal
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, SecretStr

from . import vault
from .ai import AIError
from .alerts import tidy_id, tidy_keyword
from .applications import STAGES as RESULTS
from .checker import FIRST_CHECK_DAYS, KEEP_DAYS, STAGES, Checker
from .helper import Helper, choose_model
from .mailbox import PROVIDERS, Mailbox, MailboxError, is_microsoft, provider_for
from .planner import arrange, fit
from .sorter import GROUPS
from .store import Store

STATIC = Path(__file__).parent / "static"
PAGE = 50
DATE_DAYS = 60   # how far ahead tests and other dates are listed
HOME_DAYS = 14   # how far the home page looks back for emails, and ahead for dates
ADDRESS = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
COLUMNS = ("id, account_id, from_name, from_addr, subject, sent, preview, unread, grp, sure, reasons, wants_reply, due, due_has_time,"
           " due_kind, due_quote, reviewed, corrected_from, codes_hidden, attachments, form, alerts, sorted_by, ai_state, ai_summary,"
           " ai_quote, ai_verified, ai_group")


# What the page needs to show an email in one line, and a date.
LINE = ("id", "account_id", "also", "from_name", "subject", "sent", "line", "by_ai", "seconds", "score", "grp", "sure", "reviewed",
        "wants_reply", "due", "due_has_time", "due_kind", "due_quote", "alerts", "attachments")
DATED = ("id", "from_name", "subject", "grp", "due", "due_has_time", "due_kind", "due_quote")


class NewAccount(BaseModel):
    email: str = Field(max_length=254)
    password: SecretStr = Field(max_length=200)
    provider: str = ""
    host: str = Field("", max_length=253)
    port: int = Field(993, ge=1, le=65535)


class Review(BaseModel):
    group: str | None = None
    reviewed: bool = True


class ReviewMany(BaseModel):
    ids: list[int] = Field(max_length=2000)
    reviewed: bool = True


class SenderRule(BaseModel):
    addr: str = Field(max_length=254)
    group: str


class Keyword(BaseModel):
    word: str = Field(max_length=100)


class PersonalId(BaseModel):
    id: str = Field(max_length=60)


class NewApplication(BaseModel):
    company: str = Field(max_length=80)
    role: str = Field("", max_length=80)
    applied: date


class ChangedApplication(BaseModel):
    company: str | None = Field(None, max_length=80)
    role: str | None = Field(None, max_length=80)
    status: Literal["applied", "reply", "next", "accepted", "rejected"] | None = None
    hidden: bool | None = None


class Settings(BaseModel):
    check_minutes: Literal[0, 2, 5, 15, 30, 60] | None = None
    files: Literal["off", "forms", "files"] | None = None
    notify: bool | None = None
    tests: bool | None = None
    apps: bool | None = None
    sent: bool | None = None
    remind: bool | None = None
    startup: bool | None = None
    ai_on: bool | None = None
    ai_model: str | None = Field(None, max_length=200)


class Blocked(BaseModel):
    addr: str = Field(max_length=254)


def create_app(store: Store, checker: Checker, helper: Helper, *, demo: bool = False, notify=lambda title, body, path: "",
               stop=lambda: None, startup=None) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    key = secrets.token_urlsafe(24)
    app.state.key = key

    @app.middleware("http")
    async def guard(request: Request, call_next):
        host = request.headers.get("host", "").rpartition(":")[0] or request.headers.get("host", "")
        if host not in ("127.0.0.1", "localhost"):
            return JSONResponse({"detail": "This dashboard only answers on this computer."}, 403)
        if request.url.path.startswith("/api/") and not secrets.compare_digest(
                request.headers.get("x-key", "").encode(), key.encode()):
            return JSONResponse({"detail": "The dashboard was restarted. Reload this page."}, 403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; "
            "base-uri 'none'; form-action 'none'; frame-ancestors 'self'")
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, error: RequestValidationError):
        # The standard answer repeats what was typed, which could include a password.
        return JSONResponse({"detail": "Something in that form isn't filled in correctly."}, 422)

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return (STATIC / "index.html").read_text(encoding="utf-8").replace("{{key}}", key)

    # -- what the page shows --------------------------------------------------
    @app.get("/api/setup")
    def setup() -> dict:
        return {"demo": demo, "groups": GROUPS, "results": RESULTS, "keep_days": KEEP_DAYS, "first_days": FIRST_CHECK_DAYS,
                "providers": [{"key": p.key, "name": p.name, "host": p.host, "domains": p.domains, "help": p.help}
                              for p in PROVIDERS]}

    @app.get("/api/home")
    def home(account: int = 0, minutes: int = 5) -> dict:
        """Recent email in one line each, what fits the reader's time, and the dates ahead."""
        now = datetime.now()
        today = now.replace(hour=0, minute=0, second=0, microsecond=0)
        since, until = (today - timedelta(days=HOME_DAYS)).timestamp(), (today + timedelta(days=HOME_DAYS + 1)).timestamp()
        minutes = min(max(minutes, 1), 60)
        with store.open() as db:
            rows = db.execute(f"SELECT {COLUMNS}, text FROM messages WHERE (?=0 OR account_id=?) AND reviewed=0 AND"
                              " (sent>=? OR (due>=? AND due<? AND grp<>'newsletter')) ORDER BY sent DESC, id DESC LIMIT 2000",
                              (account, account, since, today.timestamp(), until)).fetchall()
            recent = db.execute("SELECT count(*) FROM messages WHERE (?=0 OR account_id=?) AND sent>=?", (account, account, since)).fetchone()[0]
        mails = arrange([_row(r) | {"text": r["text"]} for r in rows], now)
        dates = {(m["from_addr"], m["due"]): m for m in store.dated(today.timestamp(), (today + timedelta(days=DATE_DAYS)).timestamp(), account)}
        return {"mails": [{k: m[k] for k in LINE} for m in mails], "plan": [m["id"] for m in fit(mails, minutes)],
                "dates": [{k: m[k] for k in DATED} | {"alerts": json.loads(m["alerts"])} for m in dates.values()],
                "alerts": sum(1 for m in mails if m["alerts"]), "minutes": minutes, "recent": recent, "days": HOME_DAYS}

    @app.get("/api/messages")
    def messages(view: str = "all", group: str = "", q: str = "", days: int = 30, account: int = 0, offset: int = 0) -> dict:
        start = (datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=min(max(days, 1), KEEP_DAYS) - 1))
        where, args = ["(?=0 OR account_id=?)"], [account, account]
        if view == "due":
            where.append("due>=?")
            args.append(datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
        else:
            where.append("sent>=?")
            args.append(start.timestamp())
        if view in ("reply", "unsure"):
            where.append("reviewed=0 AND " + ("wants_reply=1" if view == "reply" else "sure=0"))
        elif view == "alerts":
            where.append("alerts<>'[]'")
        elif view == "ai":
            where.append("sorted_by='ai'")
        if group in GROUPS:
            where.append("grp=?")
            args.append(group)
        if words := q.split()[:12]:
            where.append("id IN (SELECT rowid FROM search WHERE search MATCH ?)")
            args.append(" ".join('"' + w.replace('"', '""') + '"*' for w in words))
        order = "due" if view == "due" else "sent DESC"
        clause = " AND ".join(where)
        with store.open() as db:
            total = db.execute(f"SELECT count(*) FROM messages WHERE {clause}", args).fetchone()[0]
            rows = db.execute(f"SELECT {COLUMNS} FROM messages WHERE {clause} ORDER BY {order}, id DESC LIMIT ? OFFSET ?",
                              [*args, PAGE, max(offset, 0)]).fetchall()
            return {"total": total, "messages": [_row(r) for r in rows]}

    @app.get("/api/messages/{message_id}")
    def message(message_id: int) -> dict:
        with store.open() as db:
            row = db.execute(f"SELECT {COLUMNS}, text, message_id FROM messages WHERE id=?", (message_id,)).fetchone()
            account = row and db.execute("SELECT email, host FROM accounts WHERE id=?", (row["account_id"],)).fetchone()
        if row is None:
            raise HTTPException(404, "That email is no longer stored here.")
        return _row(row) | {"text": row["text"], "has_rule": row["from_addr"] in store.sender_rules(),
                            "web": webmail_link(account["host"], account["email"], row["message_id"])}

    # -- your decisions -------------------------------------------------------
    @app.post("/api/messages/{message_id}/review")
    def review(message_id: int, body: Review) -> dict:
        if body.group is not None and body.group not in GROUPS:
            raise HTTPException(422, "That group doesn't exist.")
        if not store.review(message_id, body.group, body.reviewed):
            raise HTTPException(404, "That email is no longer stored here.")
        return message(message_id)

    @app.post("/api/review")
    def review_many(body: ReviewMany) -> dict:
        """Clears a whole bundle, or brings it back. Only the dashboard's own marks change."""
        return {"changed": store.review_many(body.ids, body.reviewed)}

    @app.post("/api/messages/{message_id}/summarise")
    def summarise(message_id: int) -> dict:
        with store.open() as db:
            row = db.execute("SELECT * FROM messages WHERE id=?", (message_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "That email is no longer stored here.")
        try:
            helper.summarise_now(dict(row))
        except AIError as e:
            raise HTTPException(503, str(e)) from None
        return message(message_id)

    # -- your applications ----------------------------------------------------
    @app.get("/api/applications")
    def applications() -> dict:
        return {"applications": checker.tracker.list(), "waiting": checker.tracker.waiting(), "sent": store.settings()["sent"]}

    @app.post("/api/applications")
    def add_application(body: NewApplication) -> dict:
        if not body.company.strip():
            raise HTTPException(422, "Type the name of the company or college.")
        if body.applied > date.today():
            raise HTTPException(422, "That date is in the future.")
        noon = datetime(body.applied.year, body.applied.month, body.applied.day, 12)
        return {"id": checker.tracker.add(body.company, body.role.strip(), min(noon, datetime.now()).timestamp())}

    @app.post("/api/applications/{app_id}")
    def change_application(app_id: int, body: ChangedApplication) -> dict:
        if body.company is not None and not body.company.strip():
            raise HTTPException(422, "Type the name of the company or college.")
        if not checker.tracker.change(app_id, **body.model_dump(exclude_none=True)):
            raise HTTPException(404, "That application is no longer in the list.")
        return {}

    @app.post("/api/applications/{app_id}/merge/{into}")
    def merge_applications(app_id: int, into: int) -> dict:
        if not checker.tracker.merge(app_id, into):
            raise HTTPException(404, "That application is no longer in the list.")
        return {}

    @app.post("/api/messages/{message_id}/detach")
    def detach(message_id: int) -> dict:
        if not checker.tracker.detach(message_id):
            raise HTTPException(404, "That email isn't part of an application any more.")
        return {}

    # -- alerts, AI and other settings ----------------------------------------
    @app.get("/api/settings")
    def settings() -> dict:
        # Whether it starts with Windows is read from Windows, because it can be changed there too.
        return store.settings() | {"keywords": store.keywords(), "ids": store.ids(), "startup": startup.is_on() if startup else None}

    @app.post("/api/settings")
    def change_settings(body: Settings) -> dict:
        changes = body.model_dump(exclude_none=True)
        on = changes.pop("startup", None)
        if on is not None and not (startup and startup.turn(on)):
            raise HTTPException(503, "Windows didn't accept that change. Nothing was changed.")
        if changes.get("sent") and not store.settings()["sent"]:
            store.read_sent_again()
        store.set_settings(changes)
        if changes.keys() & {"files", "tests", "apps"}:
            store.refresh_alerts()
        if changes.get("sent"):
            checker.start()
        if changes.keys() & {"ai_on", "ai_model"}:
            helper.wake()
        return settings()

    @app.post("/api/stop")
    def stop_reader() -> dict:
        stop()
        return {"stopped": True}

    @app.post("/api/keywords")
    def add_keyword(body: Keyword) -> dict:
        word = tidy_keyword(body.word)
        if len(word) < 2:
            raise HTTPException(422, "Type a word of at least two letters.")
        if len(store.keywords()) >= 100:
            raise HTTPException(422, "That's the limit of 100 keywords. Remove one first.")
        store.set_keyword(word, True)
        with store.open() as db:
            matches = db.execute("SELECT count(*) FROM messages WHERE EXISTS (SELECT 1 FROM json_each(alerts) WHERE value=?)", (f"Keyword: {word}",)).fetchone()[0]
        return settings() | {"added": word, "matches": matches}

    @app.post("/api/keywords/remove")
    def remove_keyword(body: Keyword) -> dict:
        store.set_keyword(tidy_keyword(body.word), False)
        return settings()

    @app.post("/api/ids")
    def add_id(body: PersonalId) -> dict:
        value = tidy_id(body.id)
        if len(value) < 4 or not any(c.isdigit() for c in value):
            raise HTTPException(422, "Type your ID with at least four letters and numbers.")
        if len(store.ids()) >= 20:
            raise HTTPException(422, "That's the limit of 20 IDs. Remove one first.")
        store.set_id(value, True)
        checker.start()
        with store.open() as db:
            matches = db.execute("SELECT count(*) FROM messages WHERE EXISTS (SELECT 1 FROM json_each(alerts) WHERE value=?)", (f"Your ID: {value}",)).fetchone()[0]
        return settings() | {"added": value, "matches": matches}

    @app.post("/api/ids/remove")
    def remove_id(body: PersonalId) -> dict:
        store.set_id(tidy_id(body.id), False)
        return settings()

    @app.post("/api/notify-test")
    def notify_test() -> dict:
        if problem := notify("Mail reader", "Notifications work. This is what an alert looks like.", "/#alerts"):
            raise HTTPException(503, problem)
        return {}

    @app.get("/api/notify-problem")
    def notify_problem() -> dict:
        return {"problem": notify("", "", "")}

    @app.get("/api/ai")
    def ai_status() -> dict:
        try:
            models = helper.ai.models()
        except AIError:
            models = []
        return helper.status() | {"models": models, "chosen": choose_model(models, store.settings()["ai_model"])}

    @app.get("/api/rules")
    def rules() -> dict:
        return {"rules": store.sender_rules(), "blocked": store.blocked()}

    @app.post("/api/rules")
    def add_rule(body: SenderRule) -> dict:
        if body.group not in GROUPS:
            raise HTTPException(422, "That group doesn't exist.")
        return {"changed": store.set_sender_rule(body.addr.strip().lower(), body.group)}

    @app.post("/api/rules/remove")
    def remove_rule(body: Blocked) -> dict:
        return {"removed": store.set_sender_rule(body.addr.strip().lower(), None)}

    @app.post("/api/blocked")
    def block(body: Blocked) -> dict:
        addr = body.addr.strip().lower()
        if not ADDRESS.match(addr) and not re.match(r"^@[^@\s]+\.[^@\s]+$", addr):
            raise HTTPException(422, "Use a full address, or @ and a domain, for example @bank.example.")
        return {"removed": store.block(addr)}

    @app.post("/api/blocked/remove")
    def unblock(body: Blocked) -> dict:
        store.unblock(body.addr.strip().lower())
        return {}

    # -- mailboxes ------------------------------------------------------------
    @app.get("/api/accounts")
    def accounts() -> list[dict]:
        return [{k: a[k] for k in ("id", "email", "host", "last_checked", "stored", "paused")} for a in store.accounts()]

    @app.post("/api/accounts")
    def add_account(body: NewAccount) -> dict:
        if demo:
            raise HTTPException(400, "This is the practice version. Close it and start the real one to connect a mailbox.")
        email = body.email.strip().lower()
        if not ADDRESS.match(email):
            raise HTTPException(422, "That doesn't look like an email address.")
        if is_microsoft(email):
            raise HTTPException(422, "Outlook and Hotmail need Microsoft's own sign-in, which isn't built yet.")
        known = next((p for p in PROVIDERS if p.key == body.provider), None) or provider_for(email)
        host = (known.host if known else "") or body.host.strip().lower()
        if not re.match(r"^[a-z0-9-]+(\.[a-z0-9-]+)+$", host) or re.match(r"^[\d.]+$", host):
            raise HTTPException(422, "Type your provider's IMAP server name, for example imap.example.com.")
        password = body.password.get_secret_value().strip()
        if re.match(r"^(\w{4} ){3}\w{4}$", password):  # Google shows app passwords in four blocks
            password = password.replace(" ", "")
        if not password:
            raise HTTPException(422, "Type the app password.")
        names = [email, email.partition("@")[0]] if known and known.key == "icloud" else [email]
        for i, name in enumerate(names):
            try:
                with Mailbox(host, body.port, name, password) as box:
                    total = box.total
                break
            except MailboxError as e:
                if i == len(names) - 1 or "refused the sign-in" not in str(e):
                    raise HTTPException(400, str(e)) from None
        vault.save(email, password)
        store.add_account(email, name, host, body.port)
        checker.start()
        return {"email": email, "total": total}

    @app.delete("/api/accounts/{account_id}")
    def remove_account(account_id: int) -> dict:
        if demo:
            raise HTTPException(400, "The practice mailbox can't be removed.")
        if checker.running:
            raise HTTPException(409, "A check is running. Try again when it finishes.")
        if email := store.remove_account(account_id):
            vault.forget(email)
        return {}

    # -- checking mail --------------------------------------------------------
    @app.post("/api/check")
    def check() -> dict:
        if not store.accounts():
            raise HTTPException(400, "Connect a mailbox first.")
        return {"started": checker.start()}

    @app.get("/api/activity")
    def activity(limit: int = 20) -> dict:
        return {"running": checker.running, "stage": checker.stage, "stages": STAGES, "counts": checker.counts,
                "ai": helper.status(), "check_minutes": store.settings()["check_minutes"],
                "runs": store.runs(min(max(limit, 1), 50))}

    @app.post("/api/wipe")
    def wipe() -> dict:
        if checker.running:
            raise HTTPException(409, "A check is running. Try again when it finishes.")
        return {"removed": store.wipe()}

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


def webmail_link(host: str, email: str, message_id: str) -> str:
    """Opens one email in Gmail, where you can answer it. Other providers have no address for a single email."""
    if host != "imap.gmail.com" or message_id.startswith("none-"):
        return ""
    return f"https://mail.google.com/mail/u/?authuser={quote(email, safe='@')}#search/rfc822msgid%3A{quote(message_id.strip('<> '), safe='')}"


def _row(row) -> dict:
    keys = set(row.keys()) - {"text", "message_id"}
    return {k: row[k] for k in keys} | {k: json.loads(row[k]) for k in ("reasons", "attachments", "alerts")}
