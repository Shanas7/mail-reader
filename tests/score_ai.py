"""Scores rules and the local AI together: python -m tests.score_ai [tuning|final|fresh] [model]"""

import sys
import time

from mailreader.ai import LocalAI, settle
from mailreader.sorter import sort_mail
from tests.labelled_mails import FRESH, FRESH_AI, TUNING
from tests.score import cleaned

SETS = {"tuning": TUNING, "final": FRESH_AI, "fresh": FRESH}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    name = sys.argv[1] if len(sys.argv) > 1 else "final"
    model = sys.argv[2] if len(sys.argv) > 2 else "mistral:latest"
    ai, mails = LocalAI(), SETS[name]
    ai.start()
    started, count = time.time(), dict.fromkeys(("rules", "both", "sure", "sure_right", "ai_settled", "ai_right", "verified"), 0)
    notes = []
    try:
        for (*_, group, _), mail in zip(mails, cleaned(mails)):
            r, bulk = sort_mail(mail), mail.unsubscribe or mail.automated
            o = ai.ask(model, f"{mail.from_name} <{mail.from_addr}>", mail.subject, mail.text, bulk)
            settled = None if r.sure else settle(r.group, r.reasons, bulk, o)
            final, sure = settled or r.group, r.sure or bool(settled)
            count["rules"] += r.group == group
            count["both"] += final == group
            count["sure"] += sure
            count["sure_right"] += sure and final == group
            count["ai_settled"] += bool(settled)
            count["ai_right"] += settled == group
            count["verified"] += o.verified
            notes.append(f"{'  ' if final == group else 'X '}{'?' if not sure else ' '} {mail.subject[:32]:<33} want {group:<11} got {final:<11} ai {o.group:<11}"
                         f"{'' if o.verified else ' NOT VERIFIED'} | {o.summary[:150]}")
    finally:
        ai.close()
    n = len(mails)
    print(f"{name}, {model}: {n} emails in {time.time() - started:.0f} seconds")
    print(f"Right group: rules alone {count['rules']} ({count['rules'] / n:.0%}), rules + AI {count['both']} ({count['both'] / n:.0%})")
    print(f"Settled: {count['sure']} of {n}, right in {count['sure_right']}. By the AI: {count['ai_settled']}, right in {count['ai_right']}. Left unsure: {n - count['sure']}")
    print(f"Summaries that passed the check: {count['verified']} of {n}\n" + "\n".join(notes))


if __name__ == "__main__":
    main()
