"""Read-only connection to a mailbox.

The connection class below refuses to send any command that could change mail.
"Read-only" is therefore checked at the last step before the network, and a
mistake somewhere else in the app cannot mark, move, send or delete anything.
"""

from __future__ import annotations

import imaplib
import re
import socket
import ssl
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, timezone
from email.header import decode_header, make_header
from urllib.parse import unquote

TIMEOUT = 30          # seconds to wait for the mail server
BATCH = 25            # emails fetched per request
MAX_BYTES = 300_000   # read at most this much of each email, so big attachments are never downloaded
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


class MailboxError(Exception):
    """A connection problem, worded for the person using the app."""


class SignInRefused(MailboxError):
    """The password was wrong or has been cancelled."""


class WriteBlocked(RuntimeError):
    """Something tried to send a command that is not on the read-only list."""


class _ReadOnly:
    ALLOWED = {"CAPABILITY", "LOGIN", "LIST", "EXAMINE", "NOOP", "LOGOUT"}

    def _command(self, name, *args):
        if name == "UID":
            words = [a.decode() if isinstance(a, bytes) else str(a) for a in args]
            action = words[0].upper()
            what = " ".join(words[1:]).upper()
            ok = action == "SEARCH" or (action == "FETCH" and "BODY[" not in what and "RFC822" not in what)
            if not ok:
                raise WriteBlocked(f"Blocked: UID {action} is not on the read-only list")
        elif name not in self.ALLOWED:
            raise WriteBlocked(f"Blocked: {name} is not on the read-only list")
        return super()._command(name, *args)


class SecureMailbox(_ReadOnly, imaplib.IMAP4_SSL):
    pass


class LocalMailbox(_ReadOnly, imaplib.IMAP4):
    """Unencrypted, so only ever used for the practice server on this computer."""


@dataclass
class Provider:
    key: str
    name: str
    host: str
    domains: tuple[str, ...]
    help: str


PROVIDERS = [
    Provider("gmail", "Gmail", "imap.gmail.com", ("gmail.com", "googlemail.com"),
             "Turn on 2-Step Verification, then create an app password at myaccount.google.com/apppasswords."),
    Provider("yahoo", "Yahoo Mail", "imap.mail.yahoo.com", ("yahoo.com", "yahoo.co.in", "yahoo.in", "ymail.com"),
             "Create an app password in Yahoo's Account Security page."),
    Provider("icloud", "iCloud Mail", "imap.mail.me.com", ("icloud.com", "me.com", "mac.com"),
             "Create an app-specific password at account.apple.com, under Sign-In and Security."),
    Provider("zoho", "Zoho Mail", "imap.zoho.com", ("zoho.com", "zohomail.com"),
             "Turn on IMAP access in Zoho Mail settings. With two-factor on, create an application-specific password."),
    Provider("zoho_in", "Zoho Mail (India)", "imap.zoho.in", ("zoho.in", "zohomail.in"),
             "Turn on IMAP access in Zoho Mail settings. With two-factor on, create an application-specific password."),
    Provider("other", "Another provider", "", (),
             "Ask your provider for its IMAP server name, for example imap.example.com."),
]
MICROSOFT = ("outlook.com", "hotmail.com", "live.com", "msn.com", "outlook.in")


def provider_for(email: str) -> Provider | None:
    domain = email.rpartition("@")[2].lower()
    return next((p for p in PROVIDERS if domain in p.domains), None)


def is_microsoft(email: str) -> bool:
    return email.rpartition("@")[2].lower() in MICROSOFT


@dataclass
class Fetched:
    uid: int
    raw: bytes
    unread: bool
    received: datetime
    cut: bool = False  # longer than MAX_BYTES, so later attachments may be missing


class Mailbox:
    """One signed-in, read-only session. Use as a context manager."""

    def __init__(self, host: str, port: int, username: str, password: str, folder: str = "INBOX"):
        self.host, self.port, self.username, self.folder = host, port, username, folder
        self._password = password
        self._conn: _ReadOnly | None = None
        self.uidvalidity = 0
        self.total = 0

    def __enter__(self) -> "Mailbox":
        try:
            if self.host == "127.0.0.1":
                self._conn = LocalMailbox(self.host, self.port, timeout=TIMEOUT)
            else:
                self._conn = SecureMailbox(self.host, self.port, ssl_context=ssl.create_default_context(),
                                           timeout=TIMEOUT)
        except ssl.SSLError as e:
            raise MailboxError(f"Couldn't make a safe, encrypted connection to {self.host}. Nothing was sent.") from e
        except socket.gaierror as e:
            raise MailboxError(f"Couldn't find the server {self.host}. Check the name and your internet connection.") from e
        except (TimeoutError, OSError, imaplib.IMAP4.error) as e:
            raise MailboxError(f"{self.host} didn't answer. Check your internet connection and try again.") from e
        try:
            self._conn.login(self.username, self._password)
        except UnicodeEncodeError as e:
            self._quit()
            raise MailboxError("The password has a character mail servers don't accept. Copy the app password again.") from e
        except imaplib.IMAP4.abort as e:
            self._quit()
            raise MailboxError(f"{self.host} closed the connection. Try again in a minute.") from e
        except imaplib.IMAP4.error as e:
            self._quit()
            raise SignInRefused("The mail server refused the sign-in. Check the address, and use an app password, "
                                "not your normal password.") from e
        except OSError as e:
            self._quit()
            raise MailboxError(f"The connection to {self.host} dropped while signing in. Try again.") from e
        finally:
            self._password = ""
        try:
            self.open(self.folder)
        except MailboxError:
            self._quit()
            raise
        return self

    def open(self, folder: str) -> None:
        """Opens a folder for reading only."""
        self.folder = folder
        try:
            status, data = self._conn.select('"' + folder.replace("\\", "\\\\").replace('"', '\\"') + '"', readonly=True)
            if status != "OK":
                raise MailboxError(f"Couldn't open the folder {folder}.")
            self.total = int(data[0] or 0)
            self.uidvalidity = int((self._conn.response("UIDVALIDITY")[1] or [b"0"])[0] or 0)
        except (OSError, imaplib.IMAP4.error) as e:
            raise MailboxError(f"Signed in, but couldn't open the folder {folder}.") from e

    def sent_folder(self) -> str:
        """The name of the folder with sent mail, which differs per provider and language. The server marks it."""
        try:
            status, data = self._conn.list()
        except (OSError, imaplib.IMAP4.error) as e:
            raise MailboxError("The connection dropped while looking for your sent mail. Try again.") from e
        for line in data if status == "OK" else []:
            m = re.match(rb'\((?=[^)]*\\Sent\b)[^)]*\) (?:"[^"]*"|NIL) (?:"((?:[^"\\]|\\.)*)"|(\S+))\s*$', line if isinstance(line, bytes) else b"", re.I)
            if m:
                return re.sub(r"\\(.)", r"\1", m[1].decode("ascii", "replace")) if m[1] is not None else m[2].decode("ascii", "replace")
        return ""

    def __exit__(self, *exc) -> None:
        self._quit()

    def _quit(self) -> None:
        if self._conn is not None:
            try:
                self._conn.logout()
            except (OSError, imaplib.IMAP4.error):
                pass
            self._conn = None

    def uids_since(self, day: date) -> list[int]:
        return self._search(f"SINCE {day.day:02d}-{MONTHS[day.month - 1]}-{day.year}")

    def uids_after(self, uid: int) -> list[int]:
        # Servers answer "n:*" with the newest email even when nothing is newer, so filter again.
        return [u for u in self._search(f"UID {uid + 1}:*") if u > uid]

    def _search(self, query: str) -> list[int]:
        try:
            status, data = self._conn.uid("SEARCH", None, query)
        except (OSError, imaplib.IMAP4.error) as e:
            raise MailboxError("The connection dropped while looking for new mail. Try again.") from e
        if status != "OK":
            raise MailboxError("The mail server couldn't search the mailbox. Try again.")
        return sorted(int(n) for n in (data[0] or b"").split())

    def fetch(self, uids: list[int]) -> Iterator[list[Fetched]]:
        """Yields emails in batches, oldest first. PEEK keeps unread mail unread."""
        for start in range(0, len(uids), BATCH):
            chunk = uids[start:start + BATCH]
            try:
                status, data = self._conn.uid("FETCH", ",".join(map(str, chunk)),
                                              f"(UID FLAGS INTERNALDATE BODY.PEEK[]<0.{MAX_BYTES}>)")
            except (OSError, imaplib.IMAP4.error) as e:
                raise MailboxError("The connection dropped while fetching. What arrived so far is saved.") from e
            if status != "OK":
                raise MailboxError("The mail server stopped sending emails. What arrived so far is saved.")
            yield sorted(_parse_fetch(data), key=lambda m: m.uid)

    def attachment_names(self, uid: int) -> list[str]:
        """Asks the server for the list of files in one long email, without downloading them."""
        try:
            status, data = self._conn.uid("FETCH", str(uid), "(BODYSTRUCTURE)")
        except (OSError, imaplib.IMAP4.error):
            return []  # only a nicety: the email itself has already arrived
        if status != "OK":
            return []
        text = b" ".join(b" ".join(d) if isinstance(d, tuple) else d for d in data if d).decode("utf-8", "replace")
        names = re.findall(r'"(?:file)?name\*?" "((?:[^"\\]|\\.)+)"', text, re.I)
        return list(dict.fromkeys(_decode_name(n) for n in names))


def _parse_fetch(data: list) -> list[Fetched]:
    found = []
    for i, item in enumerate(data):
        if not isinstance(item, tuple):
            continue
        # Some servers put FLAGS or UID after the email body, so read both sides.
        after = data[i + 1] if i + 1 < len(data) and isinstance(data[i + 1], bytes) else b""
        meta = item[0] + b" " + after
        uid = re.search(rb"UID (\d+)", meta)
        if not uid:
            continue
        flags = re.search(rb"FLAGS \(([^)]*)\)", meta)
        stamp = re.search(rb'INTERNALDATE "([^"]+)"', meta)
        found.append(Fetched(int(uid[1]), item[1], b"\\seen" not in (flags[1].lower() if flags else b""),
                             _internal_date(stamp[1].decode() if stamp else ""), len(item[1]) >= MAX_BYTES))
    return found


def _decode_name(name: str) -> str:
    name = re.sub(r"\\(.)", r"\1", name)
    if m := re.match(r"(?i)(utf-8|iso-8859-1|windows-1252)'[^']*'(.+)", name):
        return unquote(m[2], m[1], "replace")
    try:
        return str(make_header(decode_header(name)))
    except (LookupError, ValueError):
        return name


def _internal_date(text: str) -> datetime:
    m = re.match(r"\s*(\d{1,2})-(\w{3})-(\d{4}) (\d\d):(\d\d):(\d\d) ([+-]\d{4})", text)
    if not m or m[2].title() not in MONTHS:
        return datetime.now(timezone.utc)
    month = MONTHS.index(m[2].title()) + 1
    return datetime.strptime(f"{m[3]}-{month:02d}-{int(m[1]):02d} {m[4]}:{m[5]}:{m[6]} {m[7]}", "%Y-%m-%d %H:%M:%S %z")
