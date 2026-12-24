"""Finds the emails you asked to be told about: your IDs, tests, keywords, and forms to fill in."""

from __future__ import annotations

import re

FORM_SITES = {
    "Google Form": r"forms\.gle/|docs\.google\.com/forms/",
    "Microsoft Form": r"forms\.office\.com/|forms\.microsoft\.com/|forms\.cloud\.microsoft/",
    "Zoho Form": r"forms\.zoho(?:public)?\.\w+/|zfrmz\.\w+/",
    "Typeform": r"[\w-]+\.typeform\.com/",
    "Jotform": r"(?:www\.|form\.)?jotform\.com/",
    "SurveyMonkey form": r"(?:www\.)?surveymonkey\.com/r/",
    "Tally form": r"tally\.so/r/",
}
DOCUMENT = re.compile(r"\.(pdf|docx?|xlsx?|odt|ods|rtf)$", re.I)
FORM_NAME = re.compile(
    r"(?<![a-z])(forms?|application|registration|admission|enrol\w*|declaration|consent|nomination|questionnaire|survey|kyc"
    r"|affidavit|undertaking)(?![a-z])", re.I)
FORM_TEXT = re.compile(
    r"\b(fill(ing)? (in|out|up)?|complete|submit|sign|return)\b[^.\n]{0,60}\bforms?\b"
    r"|\bforms?\b[^.\n]{0,30}\b(is |are )?(attached|enclosed|below)\b|\b(attached|enclosed)\b[^.\n]{0,40}\bforms?\b", re.I)


# An answer to an application of yours. A plain confirmation is no news.
NEWS = {"accepted": "Accepted", "next": "Next round", "reply": "Reply", "rejected": "Rejected"}


def find_form(attachments: list[str], text: str, addresses: str) -> str:
    """Names the form an email carries, or returns "". Looks at file names and links; files are never opened."""
    for name, pattern in FORM_SITES.items():
        if re.search(r"https?://(?:" + pattern + ")", addresses, re.I):
            return name
    documents = [a for a in attachments if DOCUMENT.search(a)]
    if named := next((a for a in documents if FORM_NAME.search(a)), None):
        return named
    if FORM_TEXT.search(text):
        if documents:
            return documents[0]
        if "[link: " in text or re.search(r"https?://", addresses):
            return "a link to a form"
    return ""


def tidy_keyword(word: str) -> str:
    return " ".join(word.split()).strip(" ,;").lower()


def keyword_hits(keywords: list[str], *fields: str) -> list[str]:
    """Whole words and their plurals for English ("form" matches "forms", not "information"); any match for other scripts."""
    text = " ".join("\n".join(fields).lower().split())
    hits = []
    for word in keywords:
        if word.isascii():
            phrase = r"[\s-]+".join(re.escape(w) for w in re.split(r"[\s-]+", word) if w) or re.escape(word)
            found = re.search(r"(?<!\w)" + phrase + r"(?:['\u2019]?s|es)?(?!\w)", text)
        else:
            found = word in text
        if found:
            hits.append(word)
    return hits


def tidy_id(text: str) -> str:
    """Candidate, registration and roll numbers are compared without spaces, dashes or slashes."""
    return re.sub(r"[\W_]", "", text).upper()


def id_hits(ids: list[str], *fields: str) -> list[str]:
    """Finds "AB12CD34" also when it is written as "ab12-cd34" or is part of a file name."""
    text = "\n".join(fields)
    return [i for i in ids if re.search(r"(?<![^\W_])" + r"[ \-_/.]?".join(map(re.escape, i)) + r"(?![^\W_])", text, re.I)]


def alert_labels(keywords: list[str], files: str, *, subject: str, sender: str, text: str, attachments: list[str],
                 form: str, group: str, ids: list[str] = (), tests: bool = True, stage: str = "", company: str = "") -> list[str]:
    """Why this email deserves a notification. `files` is "off", "forms" or "files"."""
    labels = [f"Your ID: {i}" for i in id_hits(ids, subject, text, *attachments)]
    if stage in NEWS:
        labels.append(f"{NEWS[stage]}: {company}" if company else NEWS[stage])
    if tests and group == "test":
        labels.append("Test")
    labels += [f"Keyword: {w}" for w in keyword_hits(keywords, subject, sender, text, *attachments)]
    if form and files != "off" and group != "newsletter":
        labels.append(f"Form: {form}")
    elif attachments and files == "files" and group != "newsletter":
        labels.append(f"Attachment: {attachments[0]}")
    return labels
