"""Fetching: nothing missed, nothing twice, and problems explained."""

import unittest

from mailreader import checker
from mailreader.demo import DEMO_EMAIL
from tests.helpers import WithMailbox, raw_mail, stored


class Checking(WithMailbox):
    def steps(self):
        return [s["detail"] for s in self.store.runs(1)[0]["steps"]]

    def test_only_new_mail_is_fetched(self):
        server = self.serve([stored(1), stored(5)])
        self.assertEqual(self.checker.run()["saved"], 2)
        self.assertEqual(self.checker.run()["fetched"], 0)
        server.mails.append(stored(6))
        self.assertEqual(self.checker.run()["fetched"], 1)
        self.assertEqual(len(self.rows()), 3)

    def test_unread_state_is_kept(self):
        self.serve([stored(1, seen=True), stored(2)])
        self.checker.run()
        self.assertEqual([r["unread"] for r in self.rows()], [0, 1])

    def test_old_mail_is_left_out_of_the_first_check(self):
        self.serve([stored(1, days_ago=45), stored(2, days_ago=3)])
        self.checker.run()
        self.assertEqual([r["subject"] for r in self.rows()], ["Mail 2"])

    def test_renumbered_mailbox_makes_no_duplicates(self):
        server = self.serve([stored(1), stored(2)])
        self.checker.run()
        server.uidvalidity, first = 2002, server.mails[0].raw
        server.mails = [stored(71, first), stored(72)]
        self.assertEqual(self.checker.run()["saved"], 1)
        self.assertEqual(len(self.rows()), 3)

    def test_first_check_is_capped_to_the_newest(self):
        limit, checker.FIRST_CHECK_MAX = checker.FIRST_CHECK_MAX, 30
        self.addCleanup(setattr, checker, "FIRST_CHECK_MAX", limit)
        self.serve([stored(n) for n in range(1, 71)])
        self.checker.run()
        self.assertEqual({r["subject"] for r in self.rows()}, {f"Mail {n}" for n in range(41, 71)})
        self.assertTrue(any("left 40 emails" in s for s in self.steps()))

    def test_empty_mailbox(self):
        self.serve([])
        self.assertEqual(self.checker.run()["saved"], 0)
        self.assertTrue(self.store.runs(1)[0]["ok"])

    def test_broken_emails_do_not_stop_the_rest(self):
        broken = [b"", b"\xff\xfe\x00garbage", b"From: \xff\xff\r\nSubject: =?utf-9?B?!!!?=\r\nDate: nonsense\r\nContent-Type: text/plain; charset=nope\r\n\r\nhi",
                  b"Content-Type: multipart/mixed\r\n\r\nno boundary"]
        self.serve([*(stored(i, raw) for i, raw in enumerate(broken, 1)), stored(9)])
        counts = self.checker.run()
        self.assertEqual(counts["fetched"], 5)
        self.assertEqual(counts["saved"] + counts["failed"], 5)
        self.assertIn("Mail 9", [r["subject"] for r in self.rows()])

    def test_blocked_senders_and_domains_are_never_stored(self):
        bank = raw_mail("Balance", sender="Bank <alerts@bank.example>")
        self.serve([stored(1, bank), stored(2, raw_mail("Hi", sender="a@notbank.example")), stored(3, raw_mail("Ad", sender="ad@shop.example"))])
        self.store.block("@bank.example")
        self.store.block("ad@shop.example")
        self.assertEqual(self.checker.run()["blocked"], 2)
        self.assertEqual([r["from_addr"] for r in self.rows()], ["a@notbank.example"])

    def test_wrong_password_is_explained_and_never_written_down(self):
        self.serve([stored(1)], password="right")
        self.checker._password_for = lambda _: "hunter2-wrong"
        self.checker.run()
        self.assertFalse(self.store.runs(1)[0]["ok"])
        self.assertTrue(any("use an app password" in s for s in self.steps()))
        self.assertNotIn(b"hunter2-wrong", self.path.read_bytes())

    def test_one_bad_mailbox_does_not_stop_the_others(self):
        self.store.add_account("a-broken@test.example", "x", "127.0.0.1", 1)
        self.serve([stored(1)])
        self.checker.run()
        self.assertEqual(len(self.rows()), 1)

    def test_dropped_connection_carries_on_where_it_stopped(self):
        server = self.serve([stored(n) for n in range(1, 61)])
        original, calls = server._fetch, []

        def drop_on_third(mails, args, send, wfile):
            calls.append(1)
            if len(calls) == 3:
                raise ConnectionResetError
            original(mails, args, send, wfile)
        server._fetch = drop_on_third
        server._server.handle_error = lambda *_: None
        self.checker.run()
        self.assertEqual(len(self.rows()), 50)
        self.checker.run()
        self.assertEqual(len(self.rows()), 60)

    def test_mail_older_than_the_limit_is_deleted_here(self):
        self.serve([stored(1)])
        self.checker.run()
        with self.store.open() as db:
            db.execute("UPDATE messages SET sent = sent - 91*86400")
        self.checker.run()
        self.assertEqual(self.rows(), [])


class Storage(WithMailbox):
    def test_deleted_text_is_really_gone_from_the_file(self):
        self.serve([stored(1, raw_mail("Note", "The zanzibarquokka secret is here.", message_id="<1@t.example>"))])
        self.checker.run()
        self.assertIn(b"zanzibarquokka", self.path.read_bytes())
        self.store.wipe()
        self.assertNotIn(b"zanzibarquokka", self.path.read_bytes())

    def test_corrections_and_sender_rules(self):
        self.serve([stored(n, raw_mail(f"M{n}", sender="Club <club@x.example>", message_id=f"<{n}@t.example>")) for n in (1, 2)])
        self.checker.run()
        a, b = self.rows()
        self.store.review(a["id"], "newsletter", True)
        self.assertEqual(self.rows()[0]["corrected_from"], "other")
        self.assertEqual(self.store.set_sender_rule("club@x.example", "newsletter"), 1)
        self.assertEqual([r["grp"] for r in self.rows()], ["newsletter", "newsletter"])
        self.store.review(a["id"], "other", True)
        self.assertIsNone(self.rows()[0]["corrected_from"])

    def test_removing_a_mailbox_removes_its_mail(self):
        self.serve([stored(1)])
        self.checker.run()
        self.assertEqual(self.store.remove_account(self.store.accounts()[0]["id"]), DEMO_EMAIL)
        self.assertEqual((self.rows(), self.store.accounts()), ([], []))


if __name__ == "__main__":
    unittest.main()
