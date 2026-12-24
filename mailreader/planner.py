"""Puts the emails that need you first, gives every email one line, and fits them into the time you have.

The order comes from fixed points, not from AI, so the same emails always give
the same order.
"""

from __future__ import annotations

import re
from datetime import datetime

from .clean import sentences

WORDS_A_MINUTE = 230
SHORTEST, LONGEST = 15, 240   # seconds for one email
LABELS = {"Your ID": 60, "Accepted": 60, "Next round": 55, "Keyword": 50, "Reply": 45, "Rejected": 35, "Test": 0}   # others, such as a form, count 25
CLUTTER = re.compile(r"unsubscribe|view (this|in|it)|in your browser|can'?t see|trouble (viewing|reading)|all rights reserved|^\W*\[link:|^(hi|hello|hey|dear)\b.{0,40}$", re.I)


def reading_seconds(text: str) -> int:
    """Time to read the whole email and decide, in steps of 5 seconds."""
    seconds = 8 + len(text.split()) * 60 / WORDS_A_MINUTE
    return int(min(max(5 * round(seconds / 5), SHORTEST), LONGEST))


def score(mail: dict, now: datetime) -> float:
    """How much an email needs you. 0 means nothing in it does."""
    points = sum(LABELS.get(kind, 25) for kind in {a.partition(":")[0] for a in mail["alerts"]})
    days = (datetime.fromtimestamp(mail["due"]).date() - now.date()).days if mail["due"] else None
    if mail["grp"] == "test" and (days is None or days >= 0):
        points += 45
    if mail["wants_reply"]:
        points += 40
    if days is not None and 0 <= days <= 14 and mail["grp"] != "newsletter":
        points += 45 if days <= 1 else 30 if days <= 3 else 20 if days <= 7 else 10
    if not points:
        return 0
    age = max(0.0, (now.timestamp() - mail["sent"]) / 86400)
    return points + max(0.0, 10 - age)


FILLER = re.compile(r"^(?:\w+: )?(?:the|this) (?:email|message|newsletter) (?:(?:informs|tells|notifies|reminds) [^,.]{1,30}? that |(?:states|says|mentions|announces) that )?", re.I)
READER = re.compile(r"(^|[.!?] )?\b(?:the reader|the recipient)(?:('s)|( that) their| (is|was|has|needs))?\b", re.I)
VERBS = {"is": "are", "was": "were", "has": "have", "needs": "need"}


def shorten(summary: str) -> str:
    """Drops "The email informs the reader that", so the line starts with the news and speaks to you."""
    def you(m: re.Match) -> str:
        word = "your" if m[2] else "you that your" if m[3] else f"you {VERBS[m[4].lower()]}" if m[4] else "you"
        return word if m[1] is None else m[1] + word[0].upper() + word[1:]
    short = FILLER.sub("", READER.sub(you, summary))
    return short[:1].upper() + short[1:]


def one_line(mail: dict) -> tuple[str, bool]:
    """The AI's summary when it passed the check, otherwise the first real sentence of the email. Says which one it is."""
    if mail["ai_verified"] and mail["ai_summary"]:
        return shorten(mail["ai_summary"]), True
    for sentence in sentences(mail["text"]):
        if len(re.findall(r"[^\W\d_]{2,}", sentence)) >= 4 and not CLUTTER.search(sentence) and sentence.lower() != mail["subject"].lower():
            return " ".join(sentence.split())[:220], False
    if mail["text"].strip():
        return mail["preview"], False
    return (f"No text, only a file: {mail['attachments'][0]}" if mail["attachments"] else "This email has no text."), False


def join_copies(mails: list[dict]) -> list[dict]:
    """The same email in two mailboxes is shown once. `also` holds the other copies."""
    first: dict[tuple, dict] = {}
    result = []
    for mail in mails:
        key = (mail["from_addr"], mail["subject"], mail["text"])
        twin = first.get(key)
        if twin and mail["account_id"] not in [twin["account_id"], *(c["account_id"] for c in twin["also"])]:
            twin["also"].append({"id": mail["id"], "account_id": mail["account_id"]})
            twin["wants_reply"] = twin["wants_reply"] or mail["wants_reply"]
            continue
        mail["also"] = []
        first.setdefault(key, mail)
        result.append(mail)
    return result


def arrange(mails: list[dict], now: datetime) -> list[dict]:
    """Every email once, with its line, reading time and score. What needs you comes first."""
    mails = join_copies(mails)
    for mail in mails:
        mail["seconds"], mail["score"] = reading_seconds(mail["text"]), score(mail, now)
        mail["line"], mail["by_ai"] = one_line(mail)
    return sorted(mails, key=lambda m: (-m["score"], -m["sent"], -m["id"]))


def fit(mails: list[dict], minutes: int) -> list[dict]:
    """The most important emails that fit in the time you have."""
    plan, left = [], minutes * 60
    for mail in mails:
        # The most important email is always in, even when it alone takes longer than you have.
        if mail["score"] and (mail["seconds"] <= left or not plan):
            plan.append(mail)
            left -= mail["seconds"]
    return plan
