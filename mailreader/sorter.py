"""Sorts a cleaned email into a group with plain rules, and says why.

No AI is used here. Each rule adds points to a group and leaves a reason the
dashboard can show. When no group clearly wins, the email is marked "unsure",
and those are the ones a person (or, later, a local AI model) should look at.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from .clean import CleanMail, sentences

GROUPS = {
    "test": "Tests and assessments",
    "needs_reply": "Needs reply",
    "meeting": "Meeting",
    "job": "Job",
    "bill": "Bill",
    "newsletter": "Newsletter",
    "other": "Other",
}
NO_MATCH = "No rule matched clearly"
TIE_ORDER = ["test", "job", "meeting", "bill", "needs_reply", "newsletter"]


@dataclass
class Sorted:
    group: str
    sure: bool
    reasons: list[str]
    wants_reply: bool = False
    due: datetime | None = None
    due_has_time: bool = False
    due_kind: str = ""       # "due" (a deadline) or "event" (something happens then)
    due_quote: str = ""      # the sentence the date came from, copied from the email
    scores: dict = field(default_factory=dict)
    by: str = "rules"        # or "you", for a sender rule


# (pattern, points when it is in the subject, points when it is in the text)
WORDS: dict[str, list[tuple[str, int, int]]] = {
    "job": [
        (r"\binterview\b", 4, 3),
        (r"\b(your|job|the) application\b|\bapplying for\b|\bapplied (for|to)\b", 4, 3),
        (r"\b(recruiter|recruitment|recruiting|hiring|talent acquisition|vacancy|vacancies|job opening)\b", 3, 2),
        (r"\b(offer letter|shortlisted|candidates?|candidature|resume|curriculum vitae)\b", 3, 2),
        (r"\bjob alerts?\b|\bnew jobs?\b|\bjobs? (for you|matching|in)\b", 5, 2),
        (r"\b(positions?|roles?|job|hiring process)\b", 2, 1),
    ],
    "meeting": [
        (r"\b(meeting|stand-?up|catch[- ]?up|appointment|one-on-one|1:1)\b", 4, 3),
        (r"\b(call|sync|review session|webinar)\b", 2, 1),
        (r"\b(reschedul\w+|move (our|the|\w+day's) \w+|postpone\w*)\b", 3, 3),
        (r"\b(zoom|google meet|microsoft teams|video link|agenda)\b", 2, 2),
    ],
    "bill": [
        (r"\b(invoice|bill|overdue)\b", 4, 3),
        (r"\b(amount (due|payable)|payment (is )?due|total due|due amount|minimum due|pay by|late fee|charges for)\b", 4, 3),
        (r"\b(receipt|payment (received|confirmation|failed)|received your payment)\b", 4, 3),
        (r"\b(premium|instal?lment|EMI|statement|auto-?pay|renewal|(subscription|plan|membership) (renews|will renew|expires))\b", 3, 2),
    ],
    "newsletter": [
        (r"\b(newsletter|digest|weekly|issue \d+|edition)\b", 3, 2),
        (r"\b(sale|\d+% off|discount|deals?|offers?(?! letter)|coupon|reward)\b", 3, 2),
    ],
}
# A test counts when the subject names it, or when the text names it and also talks about taking it.
TEST = re.compile(
    r"\b(?:online|written|aptitude|coding|technical|screening|skills?|entrance|proficiency|driving|internal|unit|class|sql|python|english"
    r"|proctored|scholarship|placement)\b(?: \w+){0,2} tests?\b|\b(?:assessments?|exams?|examinations?|coding (?:round|challenge|contest)"
    r"|aptitude round|hall tickets?|admit cards?|hackerrank|hackerearth|codility|codesignal|mettl|amcat|cocubes)\b"
    r"|\btest (?:link|date|slot|window|invitation|cent(?:re|er))\b|\b(?:take|attempt|start) (?:a|the|your|this) test\b|\byour test expires\b", re.I)
TAKING_IT = re.compile(
    r"\b(?:candidate|registration|application|hall ticket|login|roll) (?:id|no|number)\b|\bproctored\b|\breporting time\b|\bhall ticket\b|\badmit card\b"
    r"|\binvited you\b|\binvited to\b|\bshortlisted\b|\b(?:scheduled|booked|confirmed|registered|held|valid|active) (?:for|on|from|till|until)\b"
    r"|\bexpires?\b|\bwithin \d+ (?:hours|days)\b|\b(?:exam|test|assessment) (?:date|time)\b|\bwe have sent you\b", re.I)
TEST_ADVERT = re.compile(r"\b(?:mock|practice|prep(?:are|aration)?|crack|free|course|enrol\w*|discount|\d+% off|join (?:now|before))\b", re.I)
ASKS = re.compile(
    r"\b(could|can|would|will) (you|we)\b|\bshall (i|we)\b|\bshould (i|we)\b|\blet me know\b|\bplease (confirm|reply|respond|send|share|"
    r"check|review|advise|complete|tell|get back)\b|\b(your|any) thoughts\b|\bwaiting (for|on) your\b|\bget back to me\b|\bRSVP\b"
    r"|\bkindly (?!note|ignore|do not)\w+|\?\s*$", re.I)
MONEY = re.compile(r"(?:₹|\bRs\.?|\bINR|\$|€|£)\s?\d", re.I)
CLOCK = re.compile(r"\b\d{1,2}(?:[:.]\d\d)?\s?(?:am|pm|a\.m\.|p\.m\.)(?!\w)|\b\d{1,2}:\d\d\b", re.I)
JOB_SITES = re.compile(r"@(?:[\w.-]*\.)?(greenhouse|lever|ashbyhq|myworkday|workday|smartrecruiters|naukri|indeed|linkedin)\.", re.I)


def sort_mail(mail: CleanMail, sender_rules: dict[str, str] | None = None) -> Sorted:
    scores = dict.fromkeys(TIE_ORDER, 0)
    reasons: dict[str, list[str]] = {g: [] for g in [*TIE_ORDER, "other"]}

    def add(group: str, points: int, why: str) -> None:
        scores[group] += points
        reasons[group].append(why)

    for group, rules in WORDS.items():
        for pattern, in_subject, in_text in rules:
            if m := re.search(pattern, mail.subject, re.I):
                add(group, in_subject, f'Subject says "{m[0].lower()}"')
            elif m := re.search(pattern, mail.text, re.I):
                add(group, in_text, f'Text says "{m[0].lower()}"')
    named = _find_test(mail, add)
    if mail.invite:
        add("meeting", 8, "Has a calendar invitation")
    if scores["meeting"] and CLOCK.search(f"{mail.subject}\n{mail.text}"):
        add("meeting", 1, "Mentions a time of day")
    if scores["bill"] and MONEY.search(f"{mail.subject}\n{mail.text}"):
        add("bill", 1, "Mentions an amount of money")
    if JOB_SITES.search(mail.from_addr):
        add("job", 3, "Sent by a job site")
    if mail.unsubscribe:
        add("newsletter", 3, "Has a mailing-list unsubscribe header")
    elif m := re.search(r"\b(view (this )?(email )?in (your )?browser|unsubscribe)\b", mail.text, re.I):
        add("newsletter", 2, f'Text says "{m[0].lower()}"')

    # A question only matters when a person asked it.
    ask = None if mail.automated or scores["newsletter"] >= 4 else next(
        (s for s in [mail.subject, *sentences(mail.text)] if ASKS.search(s)), None)
    if ask:
        add("needs_reply", 4, f'Asks you something: "{_short(ask)}"')

    ranked = sorted(TIE_ORDER, key=lambda g: (-scores[g], TIE_ORDER.index(g)))
    # The dashboard marks requests separately, so a clear topic is the more useful group.
    if ranked[0] == "needs_reply" and ranked[1] != "newsletter" and scores[ranked[1]] >= 3:
        ranked[0], ranked[1] = ranked[1], ranked[0]
    # A test named in the subject is a test, even when the rest of the email is about the job.
    if named and ranked[0] in ("job", "meeting", "needs_reply"):
        ranked.remove("test")
        ranked.insert(0, "test")
    best, second = ranked[0], ranked[1]
    if mail.codes_hidden and scores[best] < 6:
        group, sure, why = "other", True, ["Contains a one-time code, which was hidden"]
    elif scores[best] < 2:
        group, sure, why = "other", False, [NO_MATCH]
    else:
        group, why = best, reasons[best]
        # A request inside a job or meeting email is expected, so it doesn't count as doubt.
        expected = {"needs_reply", "job", "meeting"} if best == "test" else {"needs_reply"}
        rival = next(g for g in ranked[1:] if g not in expected)
        sure = scores[best] >= 4 and scores[best] - scores[rival] >= 2 and (best == "test" or scores[best] >= scores[second])
        if not sure:
            why = why + ([f"Could also be {GROUPS[rival]}"] if scores[rival] >= 2 else ["Only a weak match"])

    if own := (sender_rules or {}).get(mail.from_addr):
        group, sure, why = own, True, ["Your rule for this sender"]

    result = Sorted(group, sure, why, bool(ask), scores=scores, by="you" if own else "rules")
    if group != "newsletter":
        _add_date(result, mail)
    return result


def _find_test(mail: CleanMail, add) -> bool:
    """Adds points for an exam or assessment. Returns True when the subject itself names one."""
    subject, text = TEST.search(mail.subject), TEST.search(mail.text)
    taking = TAKING_IT.search(f"{mail.subject}\n{mail.text}")
    if not (subject or text and taking) or not taking and TEST_ADVERT.search(f"{mail.subject}\n{mail.text}"):
        return False
    if subject:
        add("test", 5, f'Subject says "{subject[0].lower()}"')
    if text:
        add("test", 3, f'Text says "{text[0].lower()}"')
    if taking:
        add("test", 3, f'Mentions "{taking[0].lower()}"')
    return bool(subject)


def _short(text: str, limit: int = 90) -> str:
    return text if len(text) <= limit else text[:limit - 3].rstrip() + "..."


# -- dates --------------------------------------------------------------------
_MONTH = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
_DAY = r"(mon|tues?|wednes|thurs?|fri|satur|sun)day"
DATE = re.compile(
    rf"(?P<iso>\b\d{{4}}-\d{{2}}-\d{{2}}\b)"
    rf"|(?P<dmy>\b\d{{1,2}}(?:st|nd|rd|th)?(?: of)?[ -]{_MONTH}\b\.?(?:,?[ -]\d{{4}})?)"
    rf"|(?P<mdy>\b{_MONTH}\.? \d{{1,2}}(?:st|nd|rd|th)?\b(?:,? \d{{4}})?)"
    rf"|(?P<num>\b\d{{1,2}}[/-]\d{{1,2}}[/-](?:\d{{4}}|\d{{2}})\b|\b\d{{1,2}}\.\d{{1,2}}\.\d{{4}}\b)"
    # A weekday right before a full date is skipped: "Monday, 11 January" means the 11th, not next Monday.
    rf"|(?P<word>\b(?:today|tonight|tomorrow|{_DAY}(?!,? (?:the )?(?:\d|{_MONTH}))|end of (?:the )?(?:day|week))\b)", re.I)
DUE_CUE = re.compile(
    r"\b(due|by|before|deadline|expir\w+|no later than|latest|last date|until|till|RSVP|on or before|closes?|returned)\b", re.I)
EVENT_CUE = re.compile(r"\b(on|for|to|this|next|at|is|scheduled|interview|appointment|call|meeting)\b", re.I)
EVENT_CUE_NO_TIME = re.compile(r"\b(scheduled|interview|appointment|call|meeting|meet)\b", re.I)


def _add_date(result: Sorted, mail: CleanMail) -> None:
    if mail.event_start:
        result.due, result.due_has_time, result.due_kind = mail.event_start, True, "event"
        result.due_quote = "From the calendar invitation"
        return
    sent = mail.sent.astimezone()
    if result.group == "test":
        result.due, result.due_has_time, result.due_kind, result.due_quote = find_test_date(mail.subject, mail.text, sent)
        return
    lines = sentences(mail.text) + [mail.subject]
    # Dates with a time of day come first: "came up on Thursday, move it to Friday at 4 pm" means Friday.
    for kind, cue, needs_clock in (("due", DUE_CUE, False), ("event", EVENT_CUE, True), ("event", EVENT_CUE_NO_TIME, False)):
        if kind == "event" and result.group not in ("meeting", "job"):
            return
        for line in lines:
            for m in DATE.finditer(line):
                if not cue.search(line[max(0, m.start() - 45):m.start()]):
                    continue
                day = _to_date(m, sent.date())
                if day is None or not -1 <= (day - sent.date()).days <= 400:
                    continue
                clock = CLOCK.search(line[m.end():m.end() + 25])
                if needs_clock and not clock:
                    continue
                result.due_kind, result.due_quote = kind, _short(line, 220)
                hour, minute = _clock(clock[0]) if clock else (0, 0)
                result.due_has_time = clock is not None
                result.due = datetime(day.year, day.month, day.day, hour, minute).astimezone()
                return


TEST_CUE = re.compile(r"\b(date|scheduled|rescheduled|held|conducted|tests?|exams?|examinations?|assessments?|round|slot|starts?|begins?|from|on|active|available"
                      r"|opens?|to|for)\b", re.I)
WITHIN = re.compile(r"\b(?:within|you have|expires in|valid for|in the next)(?: the next)? (\d{1,3}|one|two|three|four|five|seven|ten) (hours?|days?)\b", re.I)
SMALL = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "seven": 7, "ten": 10}


def find_test_date(subject: str, text: str, sent: datetime) -> tuple[datetime | None, bool, str, str]:
    """When a test takes place, or the last moment to take it: the time, whether the hour is known, the kind, and the sentence."""
    lines, last_day = sentences(text) + [subject], None
    for i, line in enumerate(lines):
        for m in DATE.finditer(line):
            day, before = _to_date(m, sent.date()), line[max(0, m.start() - 60):m.start()]
            if day is None or not 0 <= (day - sent.date()).days <= 400:
                continue
            if re.match(r"[^.]{0,30}\b(moved|postponed|rescheduled|changed|cancelled)\b", line[m.end():], re.I):
                continue  # the old date
            due, event = [max((c.end() for c in cue.finditer(before)), default=-1) for cue in (DUE_CUE, TEST_CUE)]
            if due < 0 and event < 0:
                continue
            clock = CLOCK.search(line[m.end():m.end() + 25]) or CLOCK.search(line[max(0, m.start() - 22):m.start()])
            if not clock:  # often on a line of its own: "Reporting time: 10:30 AM"
                clock = next((c for later in lines[i + 1:i + 4] if re.search(r"\btime\b", later, re.I) and (c := CLOCK.search(later))), None)
            hour, minute = _clock(clock[0]) if clock else (0, 0)
            found = (datetime(day.year, day.month, day.day, hour, minute).astimezone(), clock is not None,
                     "due" if due >= event else "event", _short(line, 220))
            if found[2] == "event":
                return found
            last_day = last_day or found
    if last_day:
        return last_day
    for line in lines:
        if m := WITHIN.search(line):
            number, hours = SMALL.get(m[1].lower()) or int(m[1]), m[2].lower().startswith("hour")
            end = sent + (timedelta(hours=number) if hours else timedelta(days=number))
            return end if hours else end.replace(hour=0, minute=0, second=0, microsecond=0), hours, "due", _short(line, 220)
    return None, False, "", ""


def _to_date(m: re.Match, sent: date) -> date | None:
    try:
        if m["iso"]:
            return date.fromisoformat(m["iso"])
        if m["num"]:
            a, b, year = (int(x) for x in re.split(r"[/.-]", m["num"]))
            day, month = (b, a) if b > 12 >= a else (a, b)  # day first, as written in India
            return date(year + 2000 if year < 100 else year, month, day)
        if text := (m["dmy"] or m["mdy"]):
            month = "jan feb mar apr may jun jul aug sep oct nov dec".split().index(re.search(_MONTH, text, re.I)[0][:3].lower()) + 1
            numbers = [int(n) for n in re.findall(r"\d+", text)]
            if len(numbers) > 1:
                return date(numbers[1], month, numbers[0])
            this_year = date(sent.year, month, numbers[0])
            return this_year if (sent - this_year).days < 60 else date(sent.year + 1, month, numbers[0])
    except ValueError:
        return None
    word = m["word"].lower()
    if word in ("today", "tonight") or word.endswith("day") and word.startswith("end of"):
        return sent
    if word == "tomorrow":
        return sent + timedelta(days=1)
    target = 4 if word.endswith("week") else ["mon", "tue", "wed", "thu", "fri", "sat", "sun"].index(word[:3])
    ahead = (target - sent.weekday()) % 7
    return sent + timedelta(days=ahead or (0 if word.endswith("week") else 7))


def _clock(text: str) -> tuple[int, int]:
    hour, minute = int(re.match(r"\d+", text)[0]), int(m[1]) if (m := re.search(r"[:.](\d\d)", text)) else 0
    if re.search(r"p\.?m", text, re.I) and hour < 12:
        hour += 12
    if re.search(r"a\.?m", text, re.I) and hour == 12:
        hour = 0
    return (hour, minute) if hour < 24 and minute < 60 else (0, 0)
