"""The order of the emails, their one line, and what fits the time you have."""

import unittest
from datetime import datetime, timedelta

from mailreader.planner import LONGEST, SHORTEST, arrange, fit, one_line, reading_seconds, score, shorten

NOW = datetime(2026, 12, 23, 12)


def mail(number, words=100, **changes):
    return {"id": number, "account_id": 1, "from_addr": "a@b.example", "subject": f"Mail {number}", "text": "word " * words, "alerts": [],
            "wants_reply": 0, "due": None, "grp": "other", "sure": 1, "sent": (NOW - timedelta(days=2)).timestamp(),
            "ai_verified": 0, "ai_summary": "", "preview": "First lines", "attachments": []} | changes


def due(days):
    return (NOW + timedelta(days=days)).timestamp()


class Planner(unittest.TestCase):
    def test_reading_time(self):
        self.assertEqual(reading_seconds("word " * 230), 70)
        self.assertEqual(reading_seconds(""), SHORTEST)
        self.assertEqual(reading_seconds("word " * 9000), LONGEST)

    def test_order(self):
        own, test, keyword, reply, soon, form, far = (
            mail(1, alerts=["Your ID: AB12"]), mail(2, grp="test", due=due(2), alerts=["Test"]), mail(3, alerts=["Keyword: exam"]), mail(4, wants_reply=1),
            mail(5, due=due(3)), mail(6, alerts=["Form: a.pdf"]), mail(7, due=due(12)))
        self.assertEqual([m["id"] for m in arrange([far, form, soon, reply, keyword, own, test], NOW)], [2, 1, 3, 4, 5, 6, 7])

    def test_what_does_not_need_you_scores_nothing(self):
        for nothing in (mail(1), mail(2, due=due(-1)), mail(3, due=due(20)), mail(4, due=due(1), grp="newsletter"), mail(5, grp="test", due=due(-1), alerts=["Test"])):
            with self.subTest(nothing["id"]):
                self.assertEqual(score(nothing, NOW), 0)
        self.assertTrue(score(mail(6, grp="test"), NOW))

    def plan(self, mails, minutes=2):
        return [m["id"] for m in fit(arrange(mails, NOW), minutes)]

    def test_the_plan_fits_the_time_and_smaller_ones_fill_the_gap(self):
        self.assertEqual(self.plan([mail(1, 300, alerts=["Keyword: x"]), mail(2, 600, wants_reply=1), mail(3, 50, due=due(12)), mail(4, 10)]), [1, 3])

    def test_the_most_important_email_is_never_left_out(self):
        self.assertEqual(self.plan([mail(1, 2000, alerts=["Keyword: x"]), mail(2, 10, wants_reply=1)]), [1])

    def test_the_same_email_in_two_mailboxes_is_shown_once(self):
        same = dict(subject="Hello", wants_reply=1)
        mails = arrange([mail(1, **same), mail(2, account_id=2, **same), mail(3, **same), mail(4, 90, account_id=2, **same)], NOW)
        self.assertEqual({m["id"]: [c["id"] for c in m["also"]] for m in mails}, {1: [2], 3: [], 4: []})

    def test_the_line_starts_with_the_news(self):
        for long, short in (("The email informs the reader that the scholarship opens today.", "The scholarship opens today."),
                            ("The email informs students that hall tickets are ready.", "Hall tickets are ready."),
                            ("The email asks the reader to complete a short exercise.", "Asks you to complete a short exercise."),
                            ("This message confirms the reader's slot.", "Confirms your slot."),
                            ("Newsletter: The email provides a list of courses.", "Provides a list of courses."),
                            ("Data roles are open. The reader is asked to register.", "Data roles are open. You are asked to register."),
                            ("Bill: The email informs the reader that their bill is due.", "Your bill is due."),
                            ("The reader has a slot on Monday.", "You have a slot on Monday."),
                            ("Priya asks to move the call.", "Priya asks to move the call."), ("", "")):
            with self.subTest(long):
                self.assertEqual(shorten(long), short)

    def test_every_email_gets_a_line(self):
        text = "Hi Asha,\nView this email in your browser\n[link: x.example]\nYour parcel has left the store. It comes on Friday."
        self.assertEqual(one_line(mail(1, text=text)), ("Your parcel has left the store.", False))
        self.assertEqual(one_line(mail(1, text=text, ai_summary="Parcel comes Friday.", ai_verified=1)), ("Parcel comes Friday.", True))
        self.assertEqual(one_line(mail(1, text=text, ai_summary="Made up.", ai_verified=0))[1], False)
        self.assertEqual(one_line(mail(1, text="Ok")), ("First lines", False))
        self.assertEqual(one_line(mail(1, text="", attachments=["Marks.pdf"]))[0], "No text, only a file: Marks.pdf")


if __name__ == "__main__":
    unittest.main()
