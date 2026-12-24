"""Turns a raw email into short, plain text that is safe to store and sort.

Removed or hidden here: HTML, invisible text, quoted replies, web addresses
(they can carry sign-in tokens) and one-time codes.
"""

from __future__ import annotations

import hashlib
import re
import warnings
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email import message_from_bytes, policy
from email.message import EmailMessage
from email.utils import parseaddr, parsedate_to_datetime

from bs4 import BeautifulSoup, Comment, MarkupResemblesLocatorWarning

from .alerts import find_form, tidy_id

warnings.filterwarnings("ignore", category=MarkupResemblesLocatorWarning)

MAX_TEXT = 20_000
HIDDEN = "••••"

URL = re.compile(r"(?:https?://|www\.)([^\s/<>\"')\]]+)[^\s<>\"')\]]*", re.I)
CODE_CONTEXT = re.compile(
    r"\bOTP\b|one[- ]time|passcode|two[- ]factor|2[- ]step|\bPIN\b(?!\s*code)"
    r"|(?:verification|security|login|log[- ]in|sign[- ]in|access|authentication|confirmation|reset)\s+(?:code|pin|number)"
    r"|code\s+(?:is|:)", re.I)
CODE = re.compile(r"(?<![\w.,/₹$€£-])(?:[A-Z]{1,3}-)?(?:\d{3}[ -]\d{3}|\d{4,8}|(?=[A-Z0-9]*\d)(?=[A-Z0-9]*[A-Z])[A-Z0-9]{5,8})(?![\w/-]|[.,]\d)")
QUOTE_START = re.compile(r"^\s*On .{5,200}\bwrote:\s*$|^\s*-{2,}\s*Original Message", re.I)
OUTLOOK_FROM = re.compile(r"^\s*\*?From:\*?\s.+", re.I)
OUTLOOK_NEXT = re.compile(r"^\s*\*?(Sent|Date|To|Subject):\*?\s", re.I)
INVISIBLE = re.compile("[\u00ad\u034f\u200b\u2060\ufeff]")  # zero-width joiners stay: Indian scripts need them


@dataclass
class CleanMail:
    message_id: str
    from_name: str
    from_addr: str
    subject: str
    sent: datetime
    text: str
    preview: str
    unsubscribe: bool = False   # has a List-Unsubscribe header
    automated: bool = False     # sent by a machine, so nobody is waiting for an answer
    invite: bool = False        # carries a calendar invitation
    event_start: datetime | None = None
    codes_hidden: int = 0
    attachments: list[str] = field(default_factory=list)
    form: str = ""              # the form it carries, if any
    answers: list[str] = field(default_factory=list)  # the emails this one replies to, by their Message-ID


def clean(raw: bytes, received: datetime, more_attachments: list[str] | None = None, keep: list[str] = ()) -> CleanMail:
    msg: EmailMessage = message_from_bytes(raw, policy=policy.default)
    from_name, from_addr = _sender(msg)
    subject = " ".join(_header(msg, "Subject").split()) or "(no subject)"
    plain, html, ics, attachments = _parts(msg)
    attachments += [a for a in more_attachments or [] if a not in attachments]

    text = plain if len(plain.strip()) >= 20 or not html else html_to_text(html)
    text = _tidy(text or "")
    text = _drop_quotes(text)
    text = URL.sub(lambda m: f"[link: {m[1].lower().rstrip('.,')}]", text)
    text = _join_wrapped(text)[:MAX_TEXT]
    subject = URL.sub(lambda m: f"[link: {m[1].lower()}]", subject)
    text, subject, hidden = hide_codes(text, subject, keep)

    unsubscribe = bool(_header(msg, "List-Unsubscribe"))
    auto = _header(msg, "Auto-Submitted").lower()
    automated = (unsubscribe or (bool(auto) and auto != "no")
                 or _header(msg, "Precedence").lower() in {"bulk", "list", "junk"}
                 or bool(re.match(r"(no|do[-_.]?not)[-_.]?reply|notifications?\b|alerts?\b|newsletter|mailer|bounce",
                                  from_addr, re.I)))
    message_id = _header(msg, "Message-ID").strip() or "none-" + hashlib.sha256(
        f"{from_addr}|{_header(msg, 'Date')}|{subject}|{text[:500]}".encode()).hexdigest()[:32]
    # Links are looked at here because only their site name is kept in the text.
    form = find_form(attachments, f"{subject}\n{text}", f"{plain}\n{html}")
    return CleanMail(message_id, from_name, from_addr, subject, _sent(msg, received), text, _preview(text),
                     unsubscribe, automated, bool(ics), _event_start(ics), hidden, attachments, form,
                     re.findall(r"<[^<>\s]+>", f"{_header(msg, 'In-Reply-To')} {_header(msg, 'References')}")[-20:])


def recipient(raw: bytes) -> str:
    """Who an email was sent to, for applications you sent yourself."""
    msg: EmailMessage = message_from_bytes(raw, policy=policy.default)
    try:
        first = msg["To"].addresses[0]
        return f'"{first.display_name}" <{first.addr_spec}>' if first.display_name else first.addr_spec
    except Exception:
        return _header(msg, "To")


# -- reading the message ------------------------------------------------------
def _header(msg: EmailMessage, name: str) -> str:
    try:
        return str(msg[name] or "")
    except Exception:  # the standard library can fail on badly broken headers; an empty one is fine here
        return ""


def _sender(msg: EmailMessage) -> tuple[str, str]:
    try:
        first = msg["From"].addresses[0]
        name, addr = first.display_name, first.addr_spec
    except Exception:
        name, addr = parseaddr(_header(msg, "From"))
    addr = addr.strip().lower()
    return (" ".join(name.split()) or addr or "Unknown sender"), addr


def _sent(msg: EmailMessage, received: datetime) -> datetime:
    """The mail server's arrival time, unless the email's own date is close to it."""
    try:
        sent = parsedate_to_datetime(_header(msg, "Date"))
        sent = sent if sent.tzinfo else sent.replace(tzinfo=timezone.utc)
        return sent if abs((sent - received).total_seconds()) < 3 * 86400 else received
    except (TypeError, ValueError, OverflowError):
        return received


def _parts(msg: EmailMessage) -> tuple[str, str, str, list[str]]:
    plain, html, ics, attachments = [], [], "", []
    for part in msg.walk():
        if part.is_multipart():
            continue
        kind = part.get_content_type()
        if kind == "text/calendar":
            ics = ics or _decode(part)
        elif kind.startswith("image/") and part.get_content_disposition() != "attachment":
            continue  # logos and signatures
        elif part.get_content_disposition() == "attachment" or not kind.startswith("text/"):
            attachments.append(part.get_filename() or kind)
        elif kind == "text/plain":
            plain.append(_decode(part))
        elif kind == "text/html":
            html.append(_decode(part))
    return "\n".join(plain), "\n".join(html), ics, attachments


def _decode(part: EmailMessage) -> str:
    try:
        return part.get_content()
    except Exception:  # unknown or wrong character set
        return (part.get_payload(decode=True) or b"").decode("utf-8", "replace")


def _event_start(ics: str) -> datetime | None:
    if not ics or re.search(r"^METHOD:CANCEL", ics, re.M | re.I):
        return None
    event = ics.partition("BEGIN:VEVENT")[2].replace("\r\n ", "")
    m = re.search(r"^DTSTART[^:\n]*:(\d{8})(?:T(\d{6})(Z?))?", event, re.M)
    if not m:
        return None
    try:
        when = datetime.strptime(m[1] + (m[2] or "000000"), "%Y%m%d%H%M%S")
    except ValueError:
        return None
    # A named time zone is read as local time; UTC times are converted properly.
    return when.replace(tzinfo=timezone.utc).astimezone() if m[3] else when.astimezone()


# -- making it plain ----------------------------------------------------------
def html_to_text(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for node in soup.find_all(string=lambda s: isinstance(s, Comment)):
        node.extract()
    for tag in soup(["script", "style", "head", "title", "template"]):
        tag.decompose()
    for tag in soup.find_all(True):
        if tag.decomposed:
            continue
        style = str(tag.get("style") or "").replace(" ", "").lower()
        classes = " ".join(tag.get("class") or [])
        if "display:none" in style or "visibility:hidden" in style or tag.has_attr("hidden") or "gmail_quote" in classes:
            tag.decompose()
    for tag in soup.find_all("br"):
        tag.replace_with("\n")
    for tag in soup.find_all(["p", "div", "tr", "li", "h1", "h2", "h3", "h4", "table", "ul", "ol", "blockquote"]):
        tag.append("\n")
    return soup.get_text()


def _tidy(text: str) -> str:
    text = INVISIBLE.sub("", text.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " "))
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _drop_quotes(text: str) -> str:
    lines, kept = text.split("\n"), []
    for i, line in enumerate(lines):
        two = f"{line} {lines[i + 1]}" if i + 1 < len(lines) else line
        if QUOTE_START.match(line) or (line.startswith("On ") and QUOTE_START.match(two)):
            break
        if OUTLOOK_FROM.match(line) and kept and any(OUTLOOK_NEXT.match(x) for x in lines[i + 1:i + 4]):
            break
        if line in ("--", "-- ") and len(lines) - i < 15:
            break
        if not line.startswith(">"):
            kept.append(line)
    return "\n".join(kept).strip() or text


def _join_wrapped(text: str) -> str:
    """Old mail programs cut lines at about 72 characters; put those sentences back together."""
    out: list[str] = []
    for line in text.split("\n"):
        if out and len(out[-1].rpartition("\n")[2]) >= 60 and line and not re.match(r"[-*•>]|\d+[.)]\s", line):
            out[-1] += " " + line
        else:
            out.append(line)
    return "\n".join(out)


# "28 December 2026" or "December 28, 2026": the year of a date is never a code.
BEFORE_A_YEAR = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?,?\s+(\d{1,2}(st|nd|rd|th)?,?\s+)?$", re.I)


def hide_codes(text: str, subject: str = "", keep: list[str] = ()) -> tuple[str, str, int]:
    """Hides one-time codes in any text close to words such as "verification code". Your own saved IDs stay readable."""
    count = 0

    def mask(part: str, everywhere: bool) -> str:
        nonlocal count
        near = [(m.start() - 80, m.end() + 120) for m in CODE_CONTEXT.finditer(part)]

        def swap(m: re.Match) -> str:
            nonlocal count
            if tidy_id(m[0]) in keep or (re.fullmatch(r"20\d\d", m[0]) and BEFORE_A_YEAR.search(part[max(0, m.start() - 24):m.start()])):
                return m[0]
            if everywhere or any(a <= m.start() <= b for a, b in near):
                count += 1
                return HIDDEN
            return m[0]
        return CODE.sub(swap, part)

    about_codes = bool(CODE_CONTEXT.search(subject))
    # A subject about a code means a short email is about it too.
    return mask(text, about_codes and len(text) < 1500), mask(subject, about_codes), count


# -- sentences ----------------------------------------------------------------
_SPLIT = re.compile(r"(?<!Mr\.)(?<!Ms\.)(?<!Dr\.)(?<!Rs\.)(?<!No\.)(?<=[.!?])\s+(?=[^\s\d])|\n+")
_GREETING = re.compile(r"^(hi|hello|hey|dear|good (morning|afternoon|evening)|greetings)\b.{0,40}$", re.I)


def sentences(text: str) -> list[str]:
    return [s.strip() for s in _SPLIT.split(text) if s and s.strip()]


def _preview(text: str) -> str:
    body = [s for s in sentences(text) if not _GREETING.match(s)]
    line = " ".join(body[:2]) if body else text.strip()
    return line if len(line) <= 160 else line[:157].rstrip() + "..."
