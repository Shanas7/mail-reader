"""Keywords, forms, notifications and several mailboxes."""

import json
import subprocess
import sys
import time
import unittest
from datetime import timedelta
from email.message import EmailMessage
from unittest import mock

from mailreader import mailbox, notify
from mailreader.alerts import find_form, id_hits, keyword_hits, tidy_id
from mailreader.checker import AutoCheck, Checker
from mailreader.demo import COLLEGE_EMAIL, DEMO_PASSWORD, PracticeServer, start_college_server
from tests.helpers import NOW, WithMailbox, raw_mail, stored


def with_file(name, text="See the file.", subject="Papers", size=100, message_id="<f@test.example>", second=None):
    msg = EmailMessage()
    msg["From"], msg["Subject"], msg["Date"], msg["Message-ID"] = "Office <office@college.example>", subject, NOW, message_id
    msg.set_content(text)
    msg.add_attachment(b"x" * size, maintype="application", subtype="pdf", filename=name)
    if second:
        msg.add_attachment(b"y", maintype="application", subtype="pdf", filename=second)
    return msg.as_bytes()


class Finding(unittest.TestCase):
    def test_keywords_match_whole_words(self):
        self.assertEqual(keyword_hits(["form", "exam results"], "Information platform", "The Exam\nresults are out"), ["exam results"])
        for word, text, found in (("interview", "Two interviews today", 1), ("exam", "an example", 0), ("exam", "the exam's date", 1), ("class", "classes start", 1),
                                  ("follow up", "a follow-up call", 1), ("follow-up", "follow up", 1), ("form", "forming a team", 0), ("offer letter", "offer your letter", 0)):
            with self.subTest(word=word, text=text):
                self.assertEqual(len(keyword_hits([word], text)), found)
        self.assertEqual(keyword_hits(["c++", "50%"], "Learn C++ now", "save 50%"), ["c++", "50%"])
        self.assertEqual(keyword_hits(["പുസ്തക"], "പുതുവത്സര പുസ്തകമേള"), ["പുസ്തക"])

    def test_your_id_is_found_however_it_is_written(self):
        self.assertEqual(tidy_id(" ab12-cd 34 "), "AB12CD34")
        for text in ("Candidate ID: AB12CD34.", "ab12cd34", "AB12-CD34", "AB12 CD34", "Admit_Card_AB12CD34.pdf", "(AB12CD34)"):
            with self.subTest(text):
                self.assertEqual(id_hits(["AB12CD34"], text), ["AB12CD34"])
        for text in ("AB12CD345", "XAB12CD34", "AB12 and CD34", "AB12CD"):
            with self.subTest(text):
                self.assertEqual(id_hits(["AB12CD34"], text), [])

    def test_forms(self):
        for expected, args in {
            "Admission_Form.pdf": (["photo.jpg", "Admission_Form.pdf"], "", ""), "KYC-details.docx": (["KYC-details.docx"], "", ""),
            "Annexure 2.pdf": (["Annexure 2.pdf"], "Please fill in the attached form.", ""),
            "Google Form": ([], "", '<a href="https://docs.google.com/forms/d/e/1/viewform">here</a>'),
            "Microsoft Form": ([], "", "https://forms.office.com/r/abc"),
            "a link to a form": ([], "Fill out the registration form here: [link: college.example]", ""),
        }.items():
            with self.subTest(expected):
                self.assertEqual(find_form(*args), expected)
        for args in ([["information.pdf"], "", ""], [["invoice.pdf"], "Your invoice.", ""], [[], "We perform on every platform.", ""],
                     [[], "", "https://docs.google.com/document/d/1"], [["form.exe"], "", ""]):
            with self.subTest(args):
                self.assertEqual(find_form(*args), "")


class Notifying(WithMailbox):
    def setUp(self):
        super().setUp()
        self.told, self.problem = [], ""
        self.checker = Checker(self.store, lambda _: DEMO_PASSWORD, tell=lambda found: self.told.append(found) or self.problem)

    def test_new_match_notifies_once_and_old_mail_never_does(self):
        self.store.set_keyword("scholarship", True)
        server = self.serve([stored(1, raw_mail("Scholarship list", message_id="<1@t.example>"))])
        self.checker.run()
        self.assertEqual(self.told, [])
        self.assertEqual(json.loads(self.rows()[0]["alerts"]), ["Keyword: scholarship"])
        server.mails += [stored(2, raw_mail("Scholarship open", message_id="<2@t.example>")), stored(3, raw_mail("Lunch", message_id="<3@t.example>")),
                         stored(4, with_file("Hostel_Form.pdf", message_id="<4@t.example>"))]
        self.checker.run(auto=True)
        self.checker.run(auto=True)
        self.assertEqual([[m["subject"] for m in found] for found in self.told], [["Scholarship open", "Papers"]])
        self.assertEqual(self.told[0][1]["alerts"], ["Form: Hostel_Form.pdf"])

    def test_a_notification_windows_hides_is_not_called_sent(self):
        server = self.serve([stored(1)])
        self.checker.run()
        self.problem = notify.OFF["DisabledForUser"]
        server.mails.append(stored(2, with_file("Form.pdf", message_id="<2@t.example>")))
        self.checker.run()
        step = next(s for s in self.store.runs()[0]["steps"] if s["stage"] == "alert")
        self.assertEqual((step["level"], "switched off in Windows" in step["detail"], "Sent" in step["detail"]), ("problem", True, False))

    def test_choices_are_respected(self):
        server = self.serve([stored(1)])
        self.checker.run()
        self.store.set_settings({"files": "off"})
        server.mails.append(stored(2, with_file("Form.pdf", message_id="<2@t.example>")))
        self.checker.run()
        self.assertEqual(self.told, [])
        self.store.set_settings({"files": "files"})
        server.mails.append(stored(3, with_file("notes.pdf", message_id="<3@t.example>")))
        self.checker.run()
        self.assertEqual(self.told[0][0]["alerts"], ["Attachment: notes.pdf"])
        self.store.set_settings({"notify": False})
        server.mails.append(stored(4, with_file("Form.pdf", message_id="<4@t.example>")))
        self.checker.run()
        self.assertEqual(len(self.told), 1)

    def test_forms_in_newsletters_are_left_out(self):
        server = self.serve([stored(1)])
        self.checker.run()
        server.mails.append(stored(2, raw_mail("Weekly digest: 50% sale", "Survey: https://forms.gle/x", message_id="<2@t.example>", List_Unsubscribe="<https://x.example>")))
        self.checker.run()
        self.assertEqual((self.rows()[1]["grp"], self.told), ("newsletter", []))

    def test_file_after_a_large_attachment_is_still_found(self):
        server = self.serve([stored(1)])
        self.checker.run()
        server.mails.append(stored(2, with_file("photos.pdf", size=mailbox.MAX_BYTES * 2, second="Consent form.pdf", message_id="<2@t.example>")))
        self.checker.run()
        self.assertEqual(self.told[0][0]["alerts"], ["Form: Consent form.pdf"])

    def test_mail_stored_by_the_first_version_gets_its_label_quietly(self):
        self.serve([stored(1, with_file("Form.pdf"))])
        self.checker.run()
        with self.store.open() as db:  # as it looks right after the upgrade
            db.execute("UPDATE messages SET bulk=NULL, form='', alerts='[]'")
            db.execute("UPDATE accounts SET last_uid=0")
        self.checker.run()
        self.assertEqual((self.rows()[0]["alerts"], self.told), ('["Form: Form.pdf"]', []))

    def test_a_test_with_your_id_notifies_with_its_date(self):
        self.store.set_id("AB12CD34", True)
        server = self.serve([stored(1)])
        self.checker.run()
        day = NOW + timedelta(days=5)
        server.mails.append(stored(2, raw_mail("Online assessment", f"Your access code is QX7TR2M9. Candidate ID: AB12CD34\nAssessment date: {day:%d-%m-%Y}\nTime: 10:30 AM",
                                               sender="Nimbus <hr@nimbus.example>", message_id="<2@t.example>")))
        self.checker.run(auto=True)
        mail = self.told[0][0]
        self.assertEqual(mail["alerts"], ["Your ID: AB12CD34", "Test"])
        title, body, _ = notify.message_for(mail, "http://x")
        self.assertEqual((title, body), (f"There is a test: {day:%a} {day.day} {day:%b}, 10:30 AM", "Online assessment. From Nimbus. Your ID: AB12CD34"))
        text = self.rows()[1]["text"]
        self.assertIn("AB12CD34", text)          # your ID stays readable
        self.assertNotIn("QX7TR2M9", text)       # the access code doesn't

    def test_an_id_added_later_is_found_in_mail_that_was_already_stored(self):
        self.serve([stored(1, raw_mail("Your slot", "Your access code and ID: AB12CD34. The coding test is on 30 March.", message_id="<1@t.example>"))])
        self.checker.run()
        self.assertNotIn("AB12CD34", self.rows()[0]["text"])  # taken for a code
        self.store.set_id("AB12CD34", True)
        self.checker.run()
        row = self.rows()[0]
        self.assertIn("AB12CD34", row["text"])
        self.assertIn("Your ID: AB12CD34", json.loads(row["alerts"]))
        with self.store.open() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM search WHERE search MATCH 'AB12CD34'").fetchone()[0], 1)
        self.assertEqual(self.told, [])

    def test_new_mail_still_notifies_while_recent_mail_is_read_once_more(self):
        server = self.serve([stored(1), stored(2, days_ago=3)])
        self.checker.run()
        self.store.set_id("AB12CD34", True)
        server.mails += [stored(3, raw_mail("Your exam", "The exam is on Monday.", message_id="<3@t.example>"), days_ago=-0.01),
                         stored(4, raw_mail("An old exam", "The exam was hard.", message_id="<4@t.example>"), days_ago=2)]
        self.checker.run(auto=True)
        self.assertEqual([[m["subject"] for m in t] for t in self.told], [["Your exam"]])

    def test_an_id_added_during_a_check_is_used_for_all_recent_mail_in_the_next_one(self):
        server = self.serve([stored(1, raw_mail("Your slot", "Your access code and ID: AB12CD34. See you soon.", message_id="<1@t.example>"))])
        save = self.store.save
        def add_in_between(*args):
            self.store.set_id("AB12CD34", True)
            return save(*args)
        with mock.patch.object(self.store, "save", add_in_between):
            self.checker.run()
        self.assertNotIn("AB12CD34", self.rows()[0]["text"])
        self.checker.run()
        self.assertIn("AB12CD34", self.rows()[0]["text"])
        before = len(server.commands)
        self.checker.run()
        self.assertFalse(any("SINCE" in str(c).upper() for c in server.commands[before:]))  # only once

    def test_test_alerts_can_be_switched_off(self):
        server = self.serve([stored(1)])
        self.checker.run()
        self.store.set_settings({"tests": False})
        server.mails.append(stored(2, raw_mail("Your exam on Monday", "The exam is at 10 am.", message_id="<2@t.example>")))
        self.checker.run()
        self.assertEqual((self.rows()[1]["grp"], self.told), ("test", []))

    def test_two_mailboxes(self):
        first = self.serve([stored(1)])
        college = start_college_server()
        self.addCleanup(college.stop)
        self.store.add_account(COLLEGE_EMAIL, COLLEGE_EMAIL, "127.0.0.1", college.port)
        self.checker.run()
        self.assertEqual({a["email"]: a["stored"] for a in self.store.accounts()}, {"demo@practice.example": 1, COLLEGE_EMAIL: 5})
        same = raw_mail("Exam form", "Fill in the form: https://forms.gle/x", message_id="<same@t.example>")
        first.mails.append(stored(2, same))
        college.mails.append(stored(900, same))
        self.checker.run()
        self.assertEqual(len(self.rows("SELECT * FROM messages WHERE subject='Exam form'")), 2)
        self.assertEqual([m["subject"] for m in self.told[0]].count("Exam form"), 1)
        gone = next(a["id"] for a in self.store.accounts() if a["email"] == COLLEGE_EMAIL)
        self.store.remove_account(gone)
        self.assertEqual({r["account_id"] for r in self.rows()}, {self.store.accounts()[0]["id"]})

    def test_refused_password_is_not_tried_again_automatically(self):
        server = self.serve([stored(1)], password="changed")
        self.checker.run(auto=True)
        self.assertTrue(self.store.accounts()[0]["paused"])
        before = len(server.commands)
        self.checker.run(auto=True)
        self.assertEqual(len(server.commands), before)
        server.password = DEMO_PASSWORD
        self.checker.run()
        self.assertEqual(self.store.accounts()[0]["paused"], "")

    def test_quiet_checks_do_not_fill_the_history(self):
        self.serve([stored(1)])
        self.checker.run()
        for _ in range(4):
            self.checker.run(auto=True)
        self.assertEqual(len(self.store.runs(50)), 2)

    def test_automatic_check_timing(self):
        self.serve([stored(1)])
        timer, now = AutoCheck(self.checker), self.checker.last_finished
        self.assertFalse(timer.due(now + 299))
        self.assertTrue(timer.due(now + 300))
        self.store.set_settings({"check_minutes": 0})
        self.assertFalse(timer.due(now + 99999))


class Windows(unittest.TestCase):
    def test_words(self):
        mail = {"id": 7, "from_name": "Office", "subject": "Form", "alerts": ["Form: a.pdf", "Keyword: fee"]}
        self.assertEqual(notify.message_for(mail, "http://x"), ("Your word \u201cfee\u201d came in a new email", "Form. From Office. Form: a.pdf", "http://x/#mail=7"))
        self.assertEqual(notify.message_for(mail | {"alerts": ["Form: a.pdf"]}, "http://x")[:2], ("Office: Form", "Form: a.pdf"))
        for alert, title in {"Accepted: Nimbus Labs": "Good news: Nimbus Labs accepted you", "Rejected: Nimbus Labs": "Nimbus Labs rejected your application",
                             "Next round: Nimbus Labs": "Next round at Nimbus Labs", "Reply: Nimbus Labs": "Nimbus Labs replied to your application",
                             "Reply": "There is a reply to your application", "Your ID: AB12CD34": "Your ID is in a new email"}.items():
            self.assertEqual(notify.message_for(mail | {"alerts": [alert]}, "http://x")[0], title)

    def test_each_important_email_gets_its_own_and_many_share_one(self):
        mail = {"id": 7, "from_name": "Office", "subject": "Form", "alerts": ["Form: a.pdf"]}
        self.assertEqual(len(notify.messages_for([mail] * 4, "http://x")), 4)
        found = notify.messages_for([mail] * 6 + [mail | {"alerts": ["Rejected: Nimbus Labs"]}], "http://x")
        self.assertEqual([len(found), found[0][0]], [4, "Nimbus Labs rejected your application"])
        self.assertEqual(found[-1], ("4 more emails match your alerts", "Form; Form; Form and 1 more", "http://x/#alerts"))

    def test_a_test_date_never_hides_behind_a_number(self):
        form = {"id": 7, "from_name": "Office", "subject": "Form", "alerts": ["Form: a.pdf"]}
        test = {"id": 8, "from_name": "Nimbus", "subject": "Assessment", "alerts": ["Your ID: AB12CD34", "Test"], "due": (NOW + timedelta(days=9)).timestamp(), "due_has_time": 0}
        later = test | {"id": 9, "subject": "Round two", "due": (NOW + timedelta(days=12)).timestamp()}
        day, day2 = NOW + timedelta(days=9), NOW + timedelta(days=12)
        found = notify.messages_for([form, later, test, *({**form, "id": i} for i in range(10, 14))], "http://x")
        self.assertEqual([title for title, _, _ in found[:2]], [f"There is a test: {day:%a} {day.day} {day:%b}", f"There is a test: {day2:%a} {day2.day} {day2:%b}"])
        self.assertEqual(found[0][1:], ("Assessment. From Nimbus. Your ID: AB12CD34", "http://x/#mail=8"))

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_email_text_never_becomes_part_of_the_command(self):
        nasty = "'); Start-Process calc; ('$(whoami)`\"<text>"
        with mock.patch.object(notify, "_register"), mock.patch.object(subprocess, "run", return_value=mock.Mock(returncode=0, stdout=b"Enabled")) as run:
            self.assertEqual(notify.show(nasty, nasty, "http://x"), "")
        self.assertNotIn("calc", " ".join(run.call_args.args[0]))
        self.assertEqual(json.loads(run.call_args.kwargs["input"])["title"], nasty)

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_windows_settings_are_reported(self):
        for code, said, expected in ((0, b"Enabled", ""), (0, b"", ""), (0, b"DisabledForUser", notify.OFF["DisabledForUser"]), (1, b"", notify.FAILED)):
            with self.subTest(said), mock.patch.object(notify, "_register"), \
                    mock.patch.object(subprocess, "run", return_value=mock.Mock(returncode=code, stdout=said)):
                self.assertEqual(notify.show("a", "b", "c"), expected)


if __name__ == "__main__":
    unittest.main()
