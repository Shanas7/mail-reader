"""Scores how applications are followed: python -m tests.score_applications [tuning|final] [rules]"""

import hashlib
import json
import sys
import tempfile
import time
from pathlib import Path

from mailreader.ai import LocalAI
from mailreader.applications import combine, company_of_sender, match, read_application, same_company, same_role
from mailreader.sorter import sort_mail
from tests.labelled_applications import APPLICATIONS, FRESH, SAME, SAME_FRESH, TUNING
from tests.score import cleaned


class Remembering(LocalAI):
    """Asks the same question only once, so trying another rule takes seconds. The model gives the same answer to the same question anyway."""
    file = Path(tempfile.gettempdir()) / "mail-reader-score-answers.json"

    def __init__(self):
        super().__init__()
        self.answers = json.loads(self.file.read_text("utf-8")) if self.file.exists() else {}

    def _chat(self, model, messages, schema):
        key = hashlib.sha256(json.dumps([model, messages, schema]).encode()).hexdigest()
        if key not in self.answers:
            self.answers[key] = super()._chat(model, messages, schema)
            self.file.write_text(json.dumps(self.answers), "utf-8")
        return self.answers[key]


def read_all(entries):
    mails = cleaned([(s, subject, text, bulk, "job", False) for s, subject, text, bulk, *_ in entries])
    return [(m, sort_mail(m)) for m in mails]


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    final = "tuning" not in sys.argv
    entries = FRESH if final else TUNING
    if "rules" not in sys.argv:
        return with_ai(entries, SAME_FRESH if final else SAME)
    sure = right = 0
    for (*_, stage, company, role), (mail, sorted_) in zip(entries, read_all(entries)):
        r = read_application(mail.subject, mail.text, group=sorted_.group, bulk=mail.unsubscribe or mail.automated)
        got = r.stage if r.sure else ""
        sure, right = sure + r.sure, right + (r.sure and r.stage == stage)
        good = r.stage == stage if r.sure else not stage or r.ask_ai
        print(f"{'  ' if good else 'X '}{mail.subject[:38]:<39} want {stage or '-':<9} rules {r.stage or '-':<9}{'sure' if r.sure else 'ask AI' if r.ask_ai else 'no':<7} {r.company[:22]:<23}{r.role[:30]}")
    print(f"rules sure {sure}, of those right {right}, of {len(entries)}")


def with_ai(entries, same) -> None:
    ai, started = Remembering(), time.time()
    ai.start()
    model = next(a for a in [*sys.argv[1:], "mistral:latest"] if a not in ("tuning", "final"))
    right = names = named = roles = roled = asked = false = missed = 0
    try:
        for (*_, stage, company, role), (mail, sorted_) in zip(entries, read_all(entries)):
            r = read_application(mail.subject, mail.text, group=sorted_.group, bulk=mail.unsubscribe or mail.automated)
            sender, by = f"{mail.from_name} <{mail.from_addr}>", "rules"
            if r.ask_ai and not (r.sure and r.company and r.role):
                a, asked = ai.follow(model, sender, mail.subject, mail.text), asked + 1
                by = "rules+AI" if r.sure else "AI"
                r = combine(r, a, mail.from_name, mail.text)
            got = r.stage if r.sure else ""
            where = (r.company or company_of_sender(mail.from_name, mail.from_addr)) if got else ""
            right, false, missed = right + (got == stage), false + bool(got and not stage), missed + bool(stage and not got)
            if stage and got:
                named, names = named + 1, names + same_company(where, company)
                roled, roles = roled + bool(role), roles + bool(role and same_role(r.role, role))
            print(f"{'  ' if got == stage else 'X '}{mail.subject[:36]:<37} want {stage or '-':<9} got {got or '-':<9} {by:<9} {'' if not company or same_company(where, company) else 'X '}{where[:24]:<25}{r.role[:30]}")
        print(f"Right: {right} of {len(entries)}. Said to be yours but isn't: {false}. Missed: {missed}. Company right {names} of {named}, role {roles} of {roled}. AI read {asked}.")
        apps = [{"company": c, "role": r, "domains": ""} for c, r in APPLICATIONS]
        good = 0
        for (*_, want), (mail, sorted_) in zip(same, read_all([(*m[:3], False) for m in same])):
            r = read_application(mail.subject, mail.text, group=sorted_.group, bulk=False)
            sender = f"{mail.from_name} <{mail.from_addr}>"
            app, others = match(apps, sender=mail.from_name, addr=mail.from_addr, subject=mail.subject, text=mail.text, company=r.company, role=r.role)
            by = "rules"
            if not app and others:
                n, by = ai.which(model, sender, mail.subject, mail.text, [(a["company"], a["role"]) for a in others]), f"AI of {len(others)}"
                app = others[n] if n is not None else None
            got = apps.index(app) if app else None
            good += got == want
            print(f"{'  ' if got == want else 'X '}{mail.from_name[:24]:<25}{mail.subject[:30]:<31} want {want} got {got} {by}")
        print(f"Matched right: {good} of {len(same)}. {time.time() - started:.0f} seconds, {model}")
    finally:
        ai.close()


if __name__ == "__main__":
    main()
