"""Scores the sorting rules on the labelled emails, and how well test dates are found: python -m tests.score"""

import sys
from datetime import datetime
from email.message import EmailMessage

from mailreader.clean import clean
from mailreader.sorter import GROUPS, sort_mail
from tests import labelled_tests
from tests.labelled_mails import FRESH, TUNING


def cleaned(mails):
    now = datetime(2026, 12, 23, 10, 0).astimezone()
    for i, (sender, subject, text, bulk, _, _) in enumerate(mails):
        msg = EmailMessage()
        msg["From"], msg["Subject"], msg["Message-ID"] = sender, subject, f"<score-{i}@practice.example>"
        if bulk:
            msg["List-Unsubscribe"] = "<https://list.example/u>"
        msg.set_content(text)
        yield clean(msg.as_bytes(), now)


def results(mails):
    for (_, subject, _, _, group, reply), mail in zip(mails, cleaned(mails)):
        yield subject, group, reply, sort_mail(mail)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    report("FRESH emails (not used to improve the rules)", FRESH)
    report("TUNING emails (used to improve the rules)", TUNING)
    report_tests("FRESH test emails (not used to improve the rules)", labelled_tests.FRESH)
    report_tests("TUNING test emails (used to improve the rules)", labelled_tests.TUNING)


def report_tests(title: str, mails: list) -> None:
    groups = dates = judged = 0
    wrong = []
    for (_, subject, _, _, group, want), mail in zip(mails, cleaned(mails)):
        r = sort_mail(mail)
        got = r.due and f"{r.due:%Y-%m-%d %H:%M}" if r.due_has_time else r.due and f"{r.due:%Y-%m-%d}"
        groups += r.group == group
        if want != "-":
            judged += 1
            dates += got == want
        if r.group != group or want not in ("-", got):
            wrong.append(f"  {subject[:42]:<43} should be {group} {want}, got {r.group} {got}  {r.scores}")
    print(f"\n=== {title}\nRight group: {groups} of {len(mails)}. Right date and time: {dates} of {judged}")
    print("\n".join(wrong))


def report(title: str, mails: list) -> None:
    rows = list(results(mails))
    print(f"\n=== {title}")
    print(f"{'Group':<14}{'emails':>7}{'precision':>11}{'recall':>8}{'F1':>6}")
    f1s = []
    for key, name in GROUPS.items():
        hit = sum(g == key == r.group for _, g, _, r in rows)
        if not any(g == key for _, g, _, _ in rows):
            continue
        said, real = sum(r.group == key for *_, r in rows), sum(g == key for _, g, _, _ in rows)
        p, c = hit / said if said else 0, hit / real if real else 0
        f1s.append(2 * p * c / (p + c) if p + c else 0)
        print(f"{name:<14}{real:>7}{p:>11.2f}{c:>8.2f}{f1s[-1]:>6.2f}")
    right = sum(g == r.group for _, g, _, r in rows)
    sure = [x for x in rows if x[3].sure]
    print(f"\nRight group: {right} of {len(rows)} ({right / len(rows):.0%}), average F1 {sum(f1s) / len(f1s):.2f}")
    print(f"When it was sure: {sum(g == r.group for _, g, _, r in sure)} of {len(sure)} right. Marked unsure: {len(rows) - len(sure)}")
    asked = [x for x in rows if x[2]]
    print(f"Reply needed: found {sum(r.wants_reply for *_, r in asked)} of {len(asked)}, "
          f"false alarms {sum(r.wants_reply and not reply for _, _, reply, r in rows)}")
    print("\nWrong or missed:")
    for subject, group, reply, r in rows:
        if group != r.group or reply != r.wants_reply:
            print(f"  {subject[:42]:<43} should be {group}{' +reply' if reply else ''}, got {r.group}"
                  f"{' +reply' if r.wants_reply else ''}{'' if r.sure else ' (unsure)'}  {r.scores}")


if __name__ == "__main__":
    main()
