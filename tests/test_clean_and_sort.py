"""Cleaning, dates and groups."""

import unittest
from datetime import date, datetime

from mailreader.clean import HIDDEN, clean, hide_codes
from mailreader.demo import build_raw, demo_mails
from mailreader.sorter import sort_mail
from tests.helpers import NOW, raw_mail

SENT = datetime(2026, 12, 23, 10, 0).astimezone()  # a Wednesday


def tidy(**options):
    return clean(raw_mail(when=SENT, **options), SENT)


class Cleaning(unittest.TestCase):
    def test_codes_are_hidden(self):
        for text, code in [("Your one-time verification code is 482913.", "482913"), ("553201 is your OTP for a payment.", "553201"),
                           ("Enter G-771204 to sign in. Your login code: G-771204", "771204"), ("Security code: 123 456", "123 456"),
                           ("Your PIN is 4821", "4821"), ("Use the access code K7Q2ZP to continue", "K7Q2ZP")]:
            with self.subTest(text):
                out, _, count = hide_codes(text)
                self.assertNotIn(code, out)
                self.assertGreater(count, 0)

    def test_code_in_the_subject_is_hidden(self):
        mail = tidy(subject="882211 is your sign-in code", text="Enter it to continue. It lasts ten minutes.")
        self.assertNotIn("882211", mail.subject)

    def test_ordinary_numbers_stay(self):
        text = "Invoice 20933 for Rs. 1,842 is due on 5 January 2027. PIN code 682001."
        self.assertEqual(hide_codes(text), (text, "", 0))

    def test_the_year_of_a_date_is_not_a_code(self):
        for text in ("Your access code is {}. Assessment date: 28 December 2026", "Test on December 28, 2026. Access code: {}", "Access code {}, valid on 28th Dec 2026"):
            with self.subTest(text):
                self.assertEqual(hide_codes(text.format("QX7TR2M9"))[0], text.format(HIDDEN))
        self.assertNotIn("2026", hide_codes("Your access code is 2026.")[0])

    def test_web_addresses_lose_everything_but_the_site(self):
        mail = tidy(text="Reset here: https://site.example/reset?token=abc123secret and reply soon.")
        self.assertIn("[link: site.example]", mail.text)
        self.assertNotIn("abc123secret", mail.text)

    def test_html_loses_code_and_hidden_text(self):
        mail = tidy(html="<style>x{}</style><script>alert(1)</script><p>Visible words in this email.</p><div style='display: none'>secret trick</div><!-- note -->")
        self.assertEqual(mail.text, "Visible words in this email.")

    def test_quoted_reply_is_removed(self):
        mail = tidy(text="Yes, Saturday works.\n\nOn Mon, 21 Dec 2026 at 19:02, Asha <asha@friends.example>\nwrote:\n> Is Saturday fine?")
        self.assertEqual(mail.text, "Yes, Saturday works.")

    def test_malayalam_is_kept_exactly(self):
        text = "പുതുവത്സര പുസ്തകമേള ജനുവരി ആദ്യ വാരം നടക്കും. എല്ലാവർക്കും സ്വാഗതം."
        self.assertEqual(tidy(text=text).text, text)

    def test_attachments_are_named_but_not_kept(self):
        from email.message import EmailMessage
        msg = EmailMessage()
        msg["From"] = "a@b.example"
        msg.set_content("See the attached file please.")
        msg.add_attachment(b"PDFDATA", maintype="application", subtype="pdf", filename="plan.pdf")
        mail = clean(msg.as_bytes(), SENT)
        self.assertEqual(mail.attachments, ["plan.pdf"])
        self.assertNotIn("PDFDATA", mail.text)


class Dates(unittest.TestCase):
    def due(self, text, **options):
        result = sort_mail(tidy(text=text, **options))
        return result.due and result.due.date(), result

    def test_ways_of_writing_a_deadline(self):
        for text, want in {
            "Please pay by 5 January 2027.": date(2027, 1, 5), "Submit it before Jan 5th.": date(2027, 1, 5),
            "The deadline is 2026-12-30.": date(2026, 12, 30), "Return it by 05/01/2027.": date(2027, 1, 5),
            "Please send it by Friday.": date(2026, 12, 25), "It is due tomorrow.": date(2026, 12, 24),
            "Finish it by the end of the week.": date(2026, 12, 25), "Reply by 30/12/26 please.": date(2026, 12, 30),
        }.items():
            with self.subTest(text):
                self.assertEqual(self.due(text)[0], want)

    def test_impossible_or_missing_dates_are_ignored(self):
        for text in ["Please pay by 31 February 2027.", "We met on 5 January 2020.", "No dates here at all."]:
            with self.subTest(text):
                self.assertIsNone(self.due(text)[0])

    def test_the_quote_really_is_in_the_email(self):
        mail = tidy(text="Hello.\nThe form must be returned by 28 December 2026. Thanks.")
        self.assertIn(sort_mail(mail).due_quote, mail.text)

    def test_new_time_wins_over_the_old_one(self):
        day, result = self.due("Something came up on Thursday. Can we move our call to Friday at 4 pm instead?", subject="Our call")
        self.assertEqual((day, result.due.hour, result.due_kind), (date(2026, 12, 25), 16, "event"))


class Tests(unittest.TestCase):
    def test_labelled_tests_keep_their_group_and_date(self):
        from tests.labelled_tests import TUNING
        from tests.score import cleaned
        for (_, subject, _, _, group, want), mail in zip(TUNING, cleaned(TUNING)):
            with self.subTest(subject):
                r = sort_mail(mail)
                if group == "test" or r.group == "test":
                    self.assertEqual(r.group, group)
                if want != "-":
                    self.assertEqual(r.due and f"{r.due:%Y-%m-%d %H:%M}", want)

    def test_a_weekday_before_a_full_date_is_not_the_next_weekday(self):
        r = sort_mail(tidy(subject="Interview", text="Your interview is on Monday, 11 January 2027 at 9.30 am."))
        self.assertEqual(f"{r.due:%Y-%m-%d %H:%M}", "2027-01-11 09:30")


class Groups(unittest.TestCase):
    def test_practice_mailbox_is_sorted_as_expected(self):
        for uid, demo in enumerate(demo_mails(NOW), 1):
            with self.subTest(demo.subject):
                result = sort_mail(clean(build_raw(demo, uid, NOW), NOW))
                self.assertEqual((result.group, result.wants_reply), (demo.expected, demo.wants_reply))

    def test_your_rule_wins(self):
        result = sort_mail(tidy(subject="Invoice 12"), {"asha@friends.example": "other"})
        self.assertEqual((result.group, result.sure), ("other", True))

    def test_automatic_senders_never_wait_for_a_reply(self):
        self.assertFalse(sort_mail(tidy(text="Can you rate your order?", sender="no-reply@shop.example")).wants_reply)


if __name__ == "__main__":
    unittest.main()
