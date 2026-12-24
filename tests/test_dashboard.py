"""The dashboard's web server: what it shows, and who it answers."""

import json
import threading
import time
import unittest
import urllib.error
import urllib.request

import uvicorn

from mailreader.__main__ import already_running
from mailreader.demo import start_demo_server, DEMO_EMAIL
from mailreader.helper import Helper
from mailreader.server import create_app, webmail_link
from tests.helpers import FakeAI, WithMailbox


class FakeWindows:
    on, works = False, True

    def is_on(self):
        return self.on

    def turn(self, on):
        if self.works:
            self.on = on
        return self.works


class Dashboard(WithMailbox):
    demo = False

    def setUp(self):
        super().setUp()
        mailbox = start_demo_server()
        self.addCleanup(mailbox.stop)
        self.store.add_account(DEMO_EMAIL, DEMO_EMAIL, "127.0.0.1", mailbox.port)
        self.checker.run()
        self.shown, self.notify_problem, self.startup = [], "", FakeWindows()
        self.helper = Helper(self.store, FakeAI())
        app = create_app(self.store, self.checker, self.helper, notify=lambda *a: self.shown.append(a) or self.notify_problem,
                         stop=lambda: setattr(self.web, "should_exit", True), startup=self.startup)
        self.key = app.state.key
        self.web = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="error"))
        threading.Thread(target=self.web.run, daemon=True).start()
        self.addCleanup(setattr, self.web, "should_exit", True)
        until = time.time() + 10
        while not self.web.started and time.time() < until:
            time.sleep(0.02)
        self.port = self.web.servers[0].sockets[0].getsockname()[1]

    def call(self, path, body=None, method=None, **headers):
        headers = {"X-Key": self.key, "Content-Type": "application/json"} | {k.replace("_", "-"): v for k, v in headers.items()}
        request = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", json.dumps(body).encode() if body is not None else None, headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=10) as r:
                text = r.read().decode()
                return r.status, json.loads(text) if "json" in r.headers["Content-Type"] else text
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()

    def test_other_websites_are_refused(self):
        self.assertEqual(self.call("/api/messages", X_Key="wrong")[0], 403)
        self.assertEqual(self.call("/", Host="evil.example")[0], 403)
        self.assertEqual(self.call("/api/messages", Host="evil.example:8030")[0], 403)
        self.assertEqual(self.call("/api/messages")[0], 200)

    def needs(self):
        return [m for m in self.call("/api/home")[1]["mails"] if m["score"]]

    def test_home_shows_every_recent_email_once_with_a_line(self):
        home = self.call("/api/home?minutes=2")[1]
        self.assertEqual(len(home["mails"]), len({m["id"] for m in home["mails"]}))
        self.assertEqual(len(home["mails"]), home["recent"])
        self.assertTrue(all(m["line"].strip() for m in home["mails"]))
        plan = [m for m in home["mails"] if m["id"] in home["plan"]]
        self.assertLessEqual(sum(m["seconds"] for m in plan), 120)
        self.assertTrue(0 < len(plan) < len(self.needs()) < len(home["mails"]))

    def test_dates_are_listed_soonest_first_without_adverts(self):
        dates = self.call("/api/home")[1]["dates"]
        self.assertEqual([m["due"] for m in dates], sorted(m["due"] for m in dates))
        self.assertIn("test", [m["grp"] for m in dates])
        self.assertNotIn("newsletter", [m["grp"] for m in dates])

    def test_starting_with_windows_is_read_from_windows(self):
        self.assertFalse(self.call("/api/settings")[1]["startup"])
        self.assertTrue(self.call("/api/settings", {"startup": True})[1]["startup"])
        self.startup.works = False
        self.assertEqual(self.call("/api/settings", {"startup": False})[0], 503)
        self.assertTrue(self.call("/api/settings")[1]["startup"])

    def test_stop_needs_the_page_and_really_stops(self):
        self.assertTrue(already_running(self.port))
        self.assertEqual(self.call("/api/stop", {}, X_Key="wrong")[0], 403)
        self.assertFalse(self.web.should_exit)
        self.assertEqual(self.call("/api/stop", {})[0], 200)
        until = time.time() + 5
        while already_running(self.port) and time.time() < until:
            time.sleep(0.05)
        self.assertFalse(already_running(self.port))

    def test_your_id(self):
        saved = self.call("/api/ids", {"id": " ab12-cd34 "})[1]
        self.assertEqual((saved["ids"], saved["added"], saved["matches"]), (["AB12CD34"], "AB12CD34", 1))
        self.assertIn("Your ID: AB12CD34", self.needs()[0]["alerts"])
        self.assertEqual(self.call("/api/ids", {"id": "abc"})[0], 422)
        self.assertEqual(self.call("/api/ids", {"id": "my name"})[0], 422)
        self.assertEqual(self.call("/api/ids/remove", {"id": "AB12CD34"})[1]["ids"], [])
        self.assertEqual(self.shown, [])

    def test_a_keyword_goes_to_the_front(self):
        self.call("/api/keywords", {"word": "report"})
        self.assertIn("Keyword: report", self.needs()[0]["alerts"])

    def test_old_alerts_leave_the_home_page_but_stay_in_mail(self):
        self.call("/api/settings", {"tests": False})
        self.call("/api/keywords", {"word": "shipped"})
        self.assertEqual(self.call("/api/home")[1]["alerts"], 1)
        with self.store.open() as db:
            db.execute("UPDATE messages SET sent=sent-20*86400 WHERE alerts<>'[]'")
        self.assertEqual(self.call("/api/home")[1]["alerts"], 0)
        self.assertEqual(self.call("/api/messages?view=alerts&days=90")[1]["total"], 1)

    def test_done_takes_emails_off_the_home_page_and_undo_brings_them_back(self):
        before = [m["id"] for m in self.call("/api/home")[1]["mails"]]
        self.assertEqual(self.call("/api/review", {"ids": before[:5]})[1]["changed"], 5)
        self.assertEqual([m["id"] for m in self.call("/api/home")[1]["mails"]], before[5:])
        self.call("/api/review", {"ids": before[:5], "reviewed": False})
        self.assertEqual([m["id"] for m in self.call("/api/home")[1]["mails"]], before)
        self.assertEqual(self.call("/api/review", {"ids": ["x"]})[0], 422)

    def test_gmail_link_is_built_safely(self):
        link = webmail_link("imap.gmail.com", "me+a@gmail.com", "<a&b#c/'\"<x>@mail.example>")
        self.assertEqual(link, "https://mail.google.com/mail/u/?authuser=me%2Ba@gmail.com#search/rfc822msgid%3Aa%26b%23c%2F%27%22%3Cx%3E%40mail.example")
        self.assertEqual(webmail_link("imap.mail.yahoo.com", "me@yahoo.com", "<a@b>"), "")
        self.assertEqual(webmail_link("imap.gmail.com", "me@gmail.com", "none-12ab"), "")
        self.assertEqual(self.call(f"/api/messages/{self.needs()[0]['id']}")[1]["web"], "")

    def test_search(self):
        find = lambda q: [m["subject"] for m in self.call("/api/messages?q=" + urllib.request.quote(q))[1]["messages"]]
        self.assertEqual(find("electric"), ["Your electricity bill for December"])
        self.assertEqual(find("പുസ്തകമേള"), ["പുതുവത്സര പുസ്തകമേള"])
        self.assertEqual(find("482913"), [])
        for odd in ['"', "* OR 1", "NEAR(", "a'; DROP TABLE messages;--"]:
            with self.subTest(odd):
                self.assertEqual(self.call("/api/messages?q=" + urllib.request.quote(odd))[0], 200)

    def test_correct_an_email_and_make_a_rule(self):
        mail = self.call("/api/messages?q=shipped")[1]["messages"][0]
        status, after = self.call(f"/api/messages/{mail['id']}/review", {"group": "bill", "reviewed": True})
        self.assertEqual((status, after["grp"], after["corrected_from"], after["reviewed"]), (200, "bill", "other", 1))
        self.assertEqual(self.call(f"/api/messages/{mail['id']}/review", {"group": "nonsense"})[0], 422)
        self.assertEqual(self.call("/api/rules", {"addr": mail["from_addr"], "group": "bill"})[0], 200)
        self.assertEqual(self.call("/api/rules")[1]["rules"], {mail["from_addr"]: "bill"})

    def test_password_is_never_repeated_back(self):
        for body in [{"password": "s3cret-typed"}, {"email": "a@hotmail.com", "password": "s3cret-typed"},
                     {"email": "a@b.example", "password": "s3cret-typed", "provider": "other", "host": "127.0.0.1"},
                     {"email": "a@b.example", "password": ["s3cret-typed"]}]:
            with self.subTest(body.get("email")):
                status, text = self.call("/api/accounts", body)
                self.assertEqual(status, 422)
                self.assertNotIn("s3cret-typed", str(text))

    def test_keywords_mark_stored_mail_without_notifying(self):
        self.call("/api/settings", {"tests": False})
        self.assertEqual(self.call("/api/home")[1]["alerts"], 0)
        saved = self.call("/api/keywords", {"word": "  Electricity "})[1]
        self.assertEqual((saved["keywords"], saved["added"], saved["matches"]), (["electricity"], "electricity", 1))
        self.assertEqual(self.call("/api/home")[1]["alerts"], 1)
        self.assertEqual(self.call("/api/messages?view=alerts")[1]["messages"][0]["alerts"], ["Keyword: electricity"])
        self.assertEqual(self.shown, [])
        self.assertEqual(self.call("/api/keywords/remove", {"word": "electricity"})[1]["keywords"], [])
        self.assertEqual(self.call("/api/home")[1]["alerts"], 0)
        self.assertEqual(self.call("/api/keywords", {"word": "zebra"})[1]["matches"], 0)
        self.assertEqual(self.call("/api/keywords", {"word": " "})[0], 422)

    def test_settings_are_kept_and_checked(self):
        self.assertEqual(self.call("/api/settings", {"check_minutes": 15, "files": "files"})[1]["check_minutes"], 15)
        self.assertEqual(self.call("/api/settings")[1]["files"], "files")
        for bad in ({"check_minutes": 1}, {"files": "everything"}):
            with self.subTest(bad):
                self.assertEqual(self.call("/api/settings", bad)[0], 422)

    def test_notification_button(self):
        self.assertEqual(self.call("/api/notify-test", {})[0], 200)
        self.assertEqual(len(self.shown), 1)
        self.notify_problem = "Notifications are switched off in Windows."
        status, body = self.call("/api/notify-test", {})
        self.assertEqual((status, json.loads(body)["detail"]), (503, self.notify_problem))

    def test_summarise_button(self):
        mail = self.call("/api/messages?q=shipped")[1]["messages"][0]
        after = self.call(f"/api/messages/{mail['id']}/summarise", {})[1]
        self.assertTrue(after["ai_summary"])
        self.assertEqual(self.call("/api/messages/99999/summarise", {})[0], 404)

    def test_outlook_is_explained(self):
        self.assertIn("Microsoft", self.call("/api/accounts", {"email": "a@outlook.com", "password": "x"})[1])

    def test_the_list_can_be_read_added_to_and_corrected(self):
        self.helper.work()
        first = self.call("/api/applications")[1]
        self.assertFalse(first["sent"])
        self.assertIn(("Nimbus Labs", "Data Analyst", "applied"), [(a["company"], a["role"], a["status"]) for a in first["applications"]])
        for bad in ({"company": " ", "applied": "2026-01-05"}, {"company": "Kitehill", "applied": "2999-01-01"}, {"company": "Kitehill", "applied": "soon"}):
            self.assertEqual(self.call("/api/applications", bad)[0], 422)
        new = self.call("/api/applications", {"company": "Kitehill", "role": "Designer", "applied": "2026-01-05"})[1]["id"]
        self.assertEqual(self.call(f"/api/applications/{new}", {"status": "accepted"})[0], 200)
        self.assertEqual(self.call(f"/api/applications/{new}", {"status": "maybe"})[0], 422)
        other = next(a for a in first["applications"] if a["company"] == "Nimbus Labs")
        self.assertEqual(self.call(f"/api/messages/{other['events'][0]['message_id']}/detach", {})[0], 200)
        self.assertEqual(self.call(f"/api/applications/{other['id']}", {"hidden": True})[0], 404)
        tidewater = next(a["id"] for a in first["applications"] if a["company"].startswith("Tidewater"))
        self.assertEqual(self.call(f"/api/applications/{tidewater}/merge/{new}", {})[0], 200)
        self.assertEqual(self.call(f"/api/applications/{tidewater}/merge/{new}", {})[0], 404)
        self.call(f"/api/applications/{new}", {"hidden": True})
        self.assertNotIn("Kitehill", [a["company"] for a in self.call("/api/applications")[1]["applications"]])

    def test_reading_sent_mail_starts_when_you_switch_it_on(self):
        self.assertFalse(self.call("/api/settings")[1]["sent"])
        self.assertTrue(self.call("/api/settings", {"sent": True})[1]["sent"])


if __name__ == "__main__":
    unittest.main()
