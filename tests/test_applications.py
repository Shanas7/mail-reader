"""Following your applications: finding them, putting answers with the right one, and telling you."""

import json
import time
import unittest
from unittest import mock

from mailreader.ai import Followed, check_followed
from mailreader.applications import (combine, company_of_sender, domain, find_names, match, read_application, same_company, same_role,
                                     sent_application)
from mailreader.checker import Checker
from mailreader.demo import DEMO_PASSWORD
from mailreader.helper import Helper
from mailreader.tracker import Tracker
from tests.helpers import FakeAI, WithMailbox, raw_mail, stored

CONFIRMED = ("Thank you for applying", "Thank you for applying for the Data Analyst position at Nimbus Labs. We will read your application soon.")
REJECTED = ("Update on your application", "We regret to inform you that you were not selected for the Data Analyst position at Nimbus Labs.")
CAREERS = "Nimbus Labs Careers <careers@nimbuslabs.example>"


def read(subject, text, group="job", bulk=True, **more):
    return read_application(subject, text, group=group, bulk=bulk, **more)


class Rules(unittest.TestCase):
    def test_the_clear_cases(self):
        for stage, (subject, text) in {"applied": CONFIRMED, "rejected": REJECTED,
                                       "accepted": ("Your application", "We are pleased to offer you the position of Clerk at Harbour Foods."),
                                       "next": ("Your application", "You have been shortlisted for the Clerk role.")}.items():
            with self.subTest(stage):
                r = read(subject, text)
                self.assertEqual((r.stage, r.sure), (stage, True))

    def test_the_company_and_the_job_are_found(self):
        self.assertEqual(find_names(*CONFIRMED), ("Nimbus Labs", "Data Analyst"))
        self.assertEqual(find_names("", "Your application for the MSc in Statistics has been accepted.")[1], "MSc in Statistics")

    def test_if_you_are_not_selected_is_no_rejection(self):
        self.assertEqual(read("Thank you for applying", "Thank you for applying. If you are not selected, we will tell you.").stage, "applied")

    def test_adverts_and_other_applications_say_nothing(self):
        for subject, text in [("Congratulations!", "You have been selected for a 70% scholarship. Enrol now, offer ends tonight."),
                              ("Application status", "We regret to inform you that your loan application was not approved."),
                              ("Leave application", "Your application for leave has been accepted."),
                              ("Shortlist", "Dear students,\n\nThe students shortlisted for the next round are in the attached list.")]:
            with self.subTest(subject):
                r = read(subject, text)
                self.assertFalse(r.sure or r.ask_ai)

    def test_a_list_with_your_own_id_is_about_you(self):
        text = "Dear students,\n\nYou have been shortlisted for the interview: AB12CD34."
        self.assertFalse(read("Shortlist", text).sure)
        self.assertTrue(read("Shortlist", text, has_id=True).sure)


class Names(unittest.TestCase):
    def test_one_company_written_in_different_ways(self):
        for a, b in [("Nimbus Labs", "Nimbus Labs Pvt Ltd"), ("Nimbus Labs", "Nimbuslabs"), ("TVCS", "Tata Vistara Consulting Services"), ("Halcyon Bank", "Halcyon")]:
            self.assertTrue(same_company(a, b), (a, b))
        for a, b in [("Nimbus Labs", "Orchid Labs"), ("Bank of Kochi", "Halcyon Bank"), ("", "Nimbus")]:
            self.assertFalse(same_company(a, b), (a, b))

    def test_jobs(self):
        self.assertTrue(same_role("Machine Learning Intern", "machine learning internship"))
        self.assertFalse(same_role("Java Developer", "Backend Developer"))

    def test_the_senders_company(self):
        self.assertEqual(company_of_sender("Nimbus Labs Careers", "careers@nimbuslabs.example"), "Nimbus Labs")
        self.assertEqual(company_of_sender("Pooja Rao", "pooja@kitehill.example"), "Kitehill")
        self.assertEqual(company_of_sender("LinkedIn", "jobs@linkedin.com"), "")
        self.assertEqual((domain("hr@mail.nimbus.co.in"), domain("someone@gmail.com")), ("nimbus.co.in", ""))

    def test_another_job_at_the_same_company_is_not_a_match(self):
        apps = [{"id": 1, "company": "Riverbank", "role": "Backend Developer", "domains": ""}]
        self.assertEqual(match(apps, sender="Riverbank", addr="x@riverbank.example", subject="Java Developer", text="You were not selected for the Java Developer role.",
                               company="Riverbank", role="Java Developer"), (None, []))


class AnswersOfTheAI(unittest.TestCase):
    TEXT = "Hi Asha,\n\nThe panel loved your work and we'd like you to join Brightpath as a Junior Researcher."

    def check(self, text=TEXT, subject="Good news", **changes):
        answer = {"quote": "we'd like you to join Brightpath as a Junior Researcher", "about": "reader", "stage": "accepted", "company": "Brightpath", "role": "Junior Researcher"}
        return check_followed(json.dumps(answer | changes), "Anitha <anitha@brightpath.example>", subject, text)

    def test_a_good_answer_is_used(self):
        self.assertEqual(self.check(), Followed("accepted", "we'd like you to join Brightpath as a Junior Researcher.", "Brightpath", "Junior Researcher"))

    def test_made_up_sentences_and_names_are_not(self):
        self.assertEqual(self.check(quote="We are pleased to offer you the job today").stage, "")
        self.assertEqual(self.check(company="Zincwave").company, "")
        self.assertEqual(self.check(role="Head of Research").role, "")

    def test_the_sentence_must_be_able_to_mean_it(self):
        self.assertEqual(self.check(stage="rejected").stage, "")
        self.assertEqual(self.check(text="I got the job at Brightpath! They want you to join us for dinner.", quote="I got the job at Brightpath!").stage, "")
        self.assertEqual(self.check(about="nobody").stage, "")

    def test_a_class_test_is_no_next_round(self):
        text = "The second internal test is on Friday in Room 204. Bring a pen."
        self.assertEqual(self.check(text=text, subject="Internal test", quote="The second internal test is on Friday in Room 204.", stage="next").stage, "")

    def test_a_broken_answer(self):
        self.assertEqual(check_followed("not json", "", "", "").stage, "")

    def test_the_rules_keep_the_last_word_where_they_were_sure(self):
        r = combine(read(*REJECTED), Followed("accepted", "x", "Nimbus Labs", "Data Analyst"), "HR", REJECTED[1])
        self.assertEqual(r.stage, "rejected")


class Following(WithMailbox):
    """Emails arrive in a practice mailbox, the way they do for real."""

    def setUp(self):
        super().setUp()
        self.told = []
        self.checker = Checker(self.store, lambda _: DEMO_PASSWORD, tell=lambda found: self.told.append(found) or "")
        self.tracker = Tracker(self.store)
        self.uid = 1

    def begin(self, *mails, **ai):
        """The first check brings in old mail, which is no news."""
        self.server = self.serve([stored(1)])
        self.ai = FakeAI(**ai)
        self.helper = Helper(self.store, self.ai, lambda found: self.told.append(found) or "")
        self.checker.run()
        for mail in mails:
            self.arrive(*mail)

    def arrive(self, subject, text, sender=CAREERS, days_ago=0.0, **headers):
        self.uid += 1
        when = stored(0, days_ago=days_ago).when
        self.server.mails.append(stored(self.uid, raw_mail(subject, text, sender, when, f"<{self.uid}@test.example>", **headers), days_ago=days_ago))
        self.checker.run()
        self.helper.work()

    def apps(self):
        return [(a["company"], a["role"], a["status"], len(a["events"])) for a in self.tracker.list()]

    def test_a_confirmation_adds_the_application_without_a_notification(self):
        self.begin(CONFIRMED)
        self.assertEqual(self.apps(), [("Nimbus Labs", "Data Analyst", "applied", 1)])
        self.assertEqual(self.told, [])

    def test_a_rejection_from_another_address_finds_its_application_and_tells_you(self):
        self.begin(CONFIRMED, (*REJECTED, "Talent Desk <no-reply@hirepath.example>"))
        self.assertEqual(self.apps(), [("Nimbus Labs", "Data Analyst", "rejected", 2)])
        self.assertEqual([m["alerts"] for found in self.told for m in found], [["Rejected: Nimbus Labs"]])

    def test_an_answer_only_the_ai_understands(self):
        subject, text = "Good news", "The panel loved your work and we'd like you to join Nimbus Labs as a Data Analyst."
        self.begin(CONFIRMED, (subject, text, "Anitha <anitha@mailbox.example>"),
                   follows={subject: Followed("accepted", text, "Nimbus Labs", "Data Analyst")})
        self.assertEqual(self.apps(), [("Nimbus Labs", "Data Analyst", "accepted", 2)])
        self.assertEqual(self.told[-1][0]["alerts"], ["Accepted: Nimbus Labs"])
        self.assertEqual(self.rows("SELECT grp, stage_by FROM messages WHERE subject='Good news'"), [{"grp": "job", "stage_by": "ai"}])

    def test_the_ai_chooses_when_only_the_job_is_named(self):
        subject, text = "Data Analyst", "Our client read your application for the Data Analyst position. Unfortunately they have chosen another candidate."
        self.begin(CONFIRMED, (subject, text, "Kiran <kiran@staffwell.example>"), chooses=0, follows={subject: Followed("rejected", text, "", "Data Analyst")})
        self.assertEqual(self.ai.lists, [[("Nimbus Labs", "Data Analyst")]])
        self.assertEqual(self.apps(), [("Nimbus Labs", "Data Analyst", "rejected", 2)])

    def test_a_message_from_the_company_is_a_reply_whatever_it_says(self):
        self.begin(CONFIRMED, ("Tomorrow", "Hello Asha, are you there around four in the afternoon?", "Rekha <rekha@nimbuslabs.example>"))
        self.assertEqual(self.apps(), [("Nimbus Labs", "Data Analyst", "reply", 2)])
        self.assertEqual(self.told[-1][0]["alerts"], ["Reply: Nimbus Labs"])

    def test_your_own_college_writes_about_many_things(self):
        notices = [(f"Notice {i}", "The library closes at five in the afternoon this week.", "Office <office@riverside.example>") for i in range(3)]
        self.begin(*notices, ("Your application", "Thank you for applying for the MSc in Statistics at Riverside.", "Riverside Admissions <admissions@riverside.example>"),
                   ("Water supply", "There will be no water on Sunday morning.", "Hostel <hostel@riverside.example>"))
        self.assertEqual(self.apps(), [("Riverside", "MSc in Statistics", "applied", 1)])
        self.assertIn("Water supply", self.ai.followed)

    def test_an_invitation_with_an_access_code_is_followed_without_the_ai(self):
        subject = "Online assessment for your application"
        self.begin(CONFIRMED, (subject, "Nimbus Labs has invited you to an online assessment. Your access code is QX7TR2M9.", "SkillCheck <no-reply@skillcheck.example>"))
        self.assertEqual(self.apps(), [("Nimbus Labs", "Data Analyst", "next", 2)])
        self.assertNotIn(subject, self.ai.followed)

    def test_the_same_thread_is_enough(self):
        self.begin(CONFIRMED, ("Re: hello", "Hello Asha, are you there around four in the afternoon?", "Rekha <rekha@mailbox.example>", 0.0))
        self.assertEqual(self.apps()[0][3], 1)
        self.arrive("Re: hello again", "Hello Asha, shall we say four in the afternoon then?", "Rekha <rekha@mailbox.example>", In_Reply_To="<2@test.example>")
        self.assertEqual(self.apps(), [("Nimbus Labs", "Data Analyst", "reply", 2)])

    def test_two_jobs_at_one_company_stay_apart(self):
        self.begin(CONFIRMED, ("Thank you for applying", "Thank you for applying for the Machine Learning Engineer position at Nimbus Labs."), REJECTED)
        self.assertEqual({a[1]: a[2] for a in self.apps()}, {"Data Analyst": "rejected", "Machine Learning Engineer": "applied"})

    def test_applying_again_after_a_no_starts_a_new_one(self):
        self.begin((*CONFIRMED, CAREERS, 20), (*REJECTED, CAREERS, 10), CONFIRMED)
        self.assertEqual([a[2] for a in self.apps()], ["applied", "rejected"])

    def test_an_answer_without_a_known_application_starts_the_list(self):
        self.begin(REJECTED)
        self.assertEqual(self.apps(), [("Nimbus Labs", "Data Analyst", "rejected", 1)])

    def test_without_ai_the_clear_cases_still_work(self):
        self.store.set_settings({"ai_on": False})
        self.begin(("Your application", "We regret to inform you that you were not selected.", "Kitehill HR <hr@kitehill.example>"))
        self.assertEqual(self.apps(), [("Kitehill", "", "rejected", 1)])
        self.assertEqual(self.ai.followed, [])

    def test_when_ollama_is_missing_the_clear_cases_still_work(self):
        self.begin(("Your application", "We regret to inform you that you were not selected.", "Kitehill HR <hr@kitehill.example>"), broken=True)
        self.assertEqual(self.apps(), [("Kitehill", "", "rejected", 1)])

    def test_old_mail_fills_the_list_in_silence(self):
        self.serve([stored(1, raw_mail(*CONFIRMED, CAREERS, message_id="<a@x>"), days_ago=9), stored(2, raw_mail(*REJECTED, CAREERS, message_id="<b@x>"), days_ago=2)])
        self.checker.run()
        self.assertEqual(self.tracker.list(), [])
        Helper(self.store, FakeAI(), lambda found: self.told.append(found) or "").work()
        self.assertEqual([a[2:] for a in self.apps()], [("rejected", 2)])
        self.assertEqual(self.told, [])

    def test_the_switch_turns_the_notifications_off_but_keeps_the_list(self):
        self.store.set_settings({"apps": False})
        self.begin(CONFIRMED, REJECTED)
        self.assertEqual((self.told, self.apps()[0][2]), ([], "rejected"))

    def test_codes_are_never_given_to_the_ai(self):
        self.begin(("Your application code", "Your verification code is 482913. Use it to open your application at Nimbus Labs."))
        self.assertNotIn("Your application code", self.ai.followed)
        self.assertEqual(self.tracker.list(), [])

    # -- your corrections
    def test_you_can_change_rename_merge_and_remove(self):
        self.begin(CONFIRMED, ("Thank you for applying", "Thank you for applying for the Machine Learning Engineer position at Nimbus Labs."))
        one, two = (a["id"] for a in self.tracker.list())
        self.assertTrue(self.tracker.change(one, status="accepted", company="Nimbus", role="ML Engineer"))
        self.assertEqual(self.apps()[0], ("Nimbus", "ML Engineer", "accepted", 2))
        self.assertTrue(self.tracker.merge(two, one))
        self.assertEqual(self.apps(), [("Nimbus", "ML Engineer", "accepted", 3)])
        self.assertTrue(self.tracker.change(one, hidden=True))
        self.assertEqual(self.apps(), [])
        self.assertFalse(self.tracker.change(999, status="reply") or self.tracker.merge(one, one))

    def test_a_removed_application_stays_away_and_silent(self):
        self.begin(CONFIRMED)
        self.tracker.change(self.tracker.list()[0]["id"], hidden=True)
        self.arrive(*REJECTED)
        self.assertEqual((self.told, self.apps()), ([], []))

    def test_an_email_that_isnt_about_it_can_be_taken_out(self):
        self.begin(CONFIRMED, REJECTED)
        wrong = self.rows("SELECT id FROM messages WHERE stage='rejected'")[0]["id"]
        self.assertTrue(self.tracker.detach(wrong))
        self.assertEqual(self.apps(), [("Nimbus Labs", "Data Analyst", "applied", 1)])
        self.assertEqual(self.store.alerts_of(wrong), [])
        self.helper.work()
        self.assertEqual(self.apps()[0][3], 1)

    def test_the_dates_stay_when_the_emails_are_deleted(self):
        self.begin((*CONFIRMED, CAREERS, 100), REJECTED)
        self.checker.run()
        self.assertEqual(len(self.rows("SELECT id FROM messages WHERE stage='applied'")), 0)
        app = self.tracker.list()[0]
        self.assertEqual([(e["stage"], e["subject"]) for e in app["events"]], [("rejected", REJECTED[0]), ("applied", None)])

    def test_an_application_added_by_hand_gets_its_answers(self):
        self.begin()
        self.tracker.add("Nimbus Labs", "Data Analyst", time.time() - 86400)
        self.assertEqual(self.apps(), [("Nimbus Labs", "Data Analyst", "applied", 1)])
        self.arrive(*REJECTED)
        self.assertEqual(self.apps(), [("Nimbus Labs", "Data Analyst", "rejected", 2)])

    def test_removing_a_mailbox_or_everything_takes_the_list_along(self):
        self.begin(CONFIRMED)
        self.store.remove_account(self.store.accounts()[0]["id"])
        self.assertEqual(self.tracker.list(), [])
        self.tracker.add("Kitehill", "", time.time())
        self.store.wipe()
        self.assertEqual(self.tracker.list(), [])


class SentMail(WithMailbox):
    APPLICATION = ("Application for Junior Clerk", "Dear sir,\n\nPlease find attached my resume.")

    def test_what_counts_as_an_application(self):
        found = sent_application(*self.APPLICATION, ["Asha_Resume.pdf"], '"Harbour Foods HR" <hr@harbourfoods.example>')
        self.assertEqual(found, {"company": "Harbour Foods", "role": "Junior Clerk", "domains": "harbourfoods.example"})
        self.assertIsNone(sent_application("Photos", "Here are the photos of the trip.", ["trip.jpg"], "friend@mailbox.example"))
        self.assertIsNone(sent_application("Re: Application for Junior Clerk", "Thank you!", [], "hr@harbourfoods.example"))
        self.assertIsNone(sent_application("Leave application", "I am applying for leave on Monday.", [], "boss@northlake.example"))

    def send(self):
        server = self.serve([stored(1)])
        server.sent = [stored(7, raw_mail(*self.APPLICATION, "Me <me@mailbox.example>", message_id="<mine@x>", To="Harbour Foods HR <hr@harbourfoods.example>"), days_ago=40),
                       stored(8, raw_mail("Photos", "Here are the photos of the trip.", "Me <me@mailbox.example>", To="friend@mailbox.example"))]
        return server

    def test_it_is_off_until_you_switch_it_on(self):
        server = self.send()
        self.checker.run()
        self.assertFalse([c for c in server.commands if "Sent" in c or c.startswith("LIST")])
        self.assertEqual(Tracker(self.store).list(), [])

    def test_a_sent_email_that_cannot_be_read_is_reported(self):
        self.send()
        self.store.set_settings({"sent": True})
        with mock.patch("mailreader.checker.recipient", side_effect=ValueError):
            self.checker.run()
        steps = self.rows("SELECT level, detail FROM steps WHERE detail LIKE '%sent email%'")
        self.assertEqual([s["level"] for s in steps], ["info", "problem"])
        self.assertTrue(steps[1]["detail"].startswith("2 sent emails couldn't be read"))
        self.store.read_sent_again()
        self.checker.run()
        self.checker.run()
        self.assertEqual(len(Tracker(self.store).list()), 1)

    def test_applications_are_added_and_nothing_else_is_kept(self):
        server = self.send()
        self.store.set_settings({"sent": True})
        self.checker.run()
        self.checker.run()
        self.assertEqual([(a["company"], a["role"], a["status"], len(a["events"])) for a in Tracker(self.store).list()], [("Harbour Foods", "Junior Clerk", "applied", 1)])
        self.assertEqual(len(self.rows()), 1)
        self.assertNotIn(b"photos of the trip", self.path.read_bytes())
        server.mails.append(stored(9, raw_mail("Hello", "Can you come by on Monday around ten?", "Meena <meena@harbourfoods.example>", message_id="<z@x>")))
        self.checker.run()
        self.assertEqual(Tracker(self.store).list()[0]["status"], "reply")


if __name__ == "__main__":
    unittest.main()
