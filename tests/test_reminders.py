"""Reminders for tests and other dates."""

import unittest
from datetime import datetime, timedelta

from mailreader.reminders import Reminders, message_for, waiting, when
from tests.helpers import NOW, WithMailbox, raw_mail, stored

DAY = datetime(2026, 12, 28).astimezone()
SOON = (NOW + timedelta(days=5)).replace(hour=0, minute=0, second=0)  # for emails that go through a real check


def mail(number=1, hour=10, minute=30, has_time=1, sent=None, **changes):
    due = DAY.replace(hour=hour, minute=minute) if has_time else DAY
    return {"id": number, "from_addr": "hr@nimbus.example", "from_name": "Nimbus", "subject": f"Assessment {number}", "due": due.timestamp(),
            "due_has_time": has_time, "due_quote": "It is on 28 December.", "alerts": [], "sent": (sent or DAY - timedelta(days=4)).timestamp()} | changes


class Timing(unittest.TestCase):
    def stages(self, now, already=(), **changes):
        return [s for _, s in waiting([mail(**changes)], set(already), now)]

    def test_the_evening_before_and_two_hours_before(self):
        evening = DAY - timedelta(hours=6)
        self.assertEqual(self.stages(evening - timedelta(minutes=1)), [])
        self.assertEqual(self.stages(evening), ["evening"])
        self.assertEqual(self.stages(evening, already=[(1, "evening")]), [])
        self.assertEqual(self.stages(DAY.replace(hour=8, minute=29)), ["evening"])   # the app was closed in the evening
        self.assertEqual(self.stages(DAY.replace(hour=8, minute=30)), ["day"])
        self.assertEqual(self.stages(DAY.replace(hour=10, minute=30)), [])

    def test_without_a_time_the_second_one_comes_in_the_morning(self):
        self.assertEqual(self.stages(DAY.replace(hour=7), has_time=0), ["evening"])
        self.assertEqual(self.stages(DAY.replace(hour=8), has_time=0), ["day"])
        self.assertEqual(self.stages(DAY.replace(hour=20), has_time=0), [])

    def test_an_email_that_just_arrived_is_not_repeated(self):
        late = DAY - timedelta(hours=3)
        self.assertEqual(self.stages(DAY - timedelta(hours=2), sent=late), [])
        self.assertEqual(self.stages(DAY.replace(hour=9), sent=late), ["day"])

    def test_two_emails_about_one_date_give_one_reminder(self):
        now = DAY.replace(hour=9)
        self.assertEqual(len(waiting([mail(1), mail(2), mail(3, from_addr="other@x.example")], set(), now)), 2)

    def test_words(self):
        now = datetime(2026, 12, 27, 19)
        self.assertEqual([when(mail()["due"], True, now), when(mail()["due"], False, DAY.replace(tzinfo=None)), when(mail()["due"], True, datetime(2026, 12, 23))],
                         ["Tomorrow, 10:30 AM", "Today", "Mon 28 Dec, 10:30 AM"])
        title, body, url = message_for([mail(alerts=["Test", "Your ID: AB12CD34"])], "http://x")
        self.assertTrue(title.endswith("10:30 AM: Assessment 1"))
        self.assertEqual((body, url), ("Nimbus. Your ID: AB12CD34. It is on 28 December.", "http://x/#mail=1"))
        self.assertEqual(message_for([mail(1), mail(2)], "http://x")[0], "2 dates coming up")


class Sending(WithMailbox):
    def setUp(self):
        super().setUp()
        self.told, self.problem = [], ""
        self.reminders = Reminders(self.store, lambda mails: self.told.append([m["subject"] for m in mails]) or self.problem)
        text = "The {} is on " + f"{SOON.day} {SOON:%B %Y} at 10:30 am."
        self.serve([stored(1, raw_mail("Online assessment", text.format("assessment"), message_id="<1@t.example>")),
                    stored(2, raw_mail("Sale: learn to pass any exam", "50% off. " + text.format("sale"), message_id="<2@t.example>", List_Unsubscribe="<https://x.example>"))])
        self.checker.run()
        self.morning = SOON.replace(hour=9)

    def test_once_and_only_for_real_dates(self):
        self.assertEqual([self.reminders.look(self.morning) for _ in range(3)], [1, 0, 0])
        self.assertEqual(self.told, [["Online assessment"]])
        self.assertIn("Sent a Windows notification", self.store.runs()[0]["steps"][-1]["detail"])

    def test_a_read_test_still_gets_a_reminder(self):
        self.store.review_many([r["id"] for r in self.rows()], True)
        self.assertEqual(self.reminders.look(self.morning), 1)

    def test_switched_off(self):
        self.store.set_settings({"remind": False})
        self.assertEqual(self.reminders.look(self.morning), 0)

    def test_a_hidden_notification_is_tried_again_later(self):
        self.problem = "Notifications are switched off in Windows."
        self.assertEqual([self.reminders.look(self.morning), self.reminders.look(self.morning)], [1, 0])
        self.problem, self.reminders._not_before = "", 0
        self.assertEqual(self.reminders.look(self.morning), 1)


if __name__ == "__main__":
    unittest.main()
