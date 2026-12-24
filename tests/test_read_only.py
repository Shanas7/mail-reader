"""The promise that matters most: the mailbox is never changed."""

import re
import unittest

from mailreader.demo import DEMO_EMAIL, DEMO_PASSWORD, start_demo_server
from mailreader.mailbox import Mailbox, WriteBlocked
from tests.helpers import WithMailbox, stored

SAFE = re.compile(r'^(CAPABILITY|LOGIN <hidden>|EXAMINE "INBOX"|EXAMINE "\[Practice\]/Sent Mail"|LIST "" \*|LOGOUT|UID SEARCH .+|UID FETCH [\d,]+ \(UID FLAGS INTERNALDATE BODY\.PEEK\[\]<0\.\d+>\)|UID FETCH \d+ \(BODYSTRUCTURE\))$')


class ReadOnly(WithMailbox):
    def test_full_use_sends_only_reading_commands(self):
        server = start_demo_server()
        self.addCleanup(server.stop)
        self.store.add_account(DEMO_EMAIL, DEMO_EMAIL, "127.0.0.1", server.port)
        self.checker.run()
        first = self.rows()[0]
        self.store.review(first["id"], "bill", True)
        self.store.set_sender_rule(first["from_addr"], "bill")
        self.store.block("promo@quickwin.example")
        self.checker.run()
        self.store.wipe()
        self.store.set_settings({"sent": True})
        self.checker.run()
        self.assertGreater(len(server.commands), 12)
        self.assertTrue(any("Sent Mail" in c for c in server.commands))
        for command in server.commands:
            self.assertRegex(command, SAFE)

    def test_every_changing_command_is_refused_before_it_is_sent(self):
        server = self.serve([stored(1)])
        with Mailbox("127.0.0.1", server.port, DEMO_EMAIL, DEMO_PASSWORD) as box:
            before = len(server.commands)
            c = box._conn
            attempts = {
                "mark read": lambda: c.uid("STORE", "1", "+FLAGS", r"(\Seen)"), "store": lambda: c.store("1", "+FLAGS", r"(\Deleted)"),
                "expunge": c.expunge, "move": lambda: c.uid("MOVE", "1", "Trash"), "copy": lambda: c.uid("COPY", "1", "Trash"),
                "append": lambda: c.append("INBOX", None, None, b"x"), "delete folder": lambda: c.delete("INBOX"),
                "create folder": lambda: c.create("New"), "rename": lambda: c.rename("A", "B"),
                "open for writing": lambda: c.select("INBOX"), "fetch that marks read": lambda: c.uid("FETCH", "1", "(BODY[])"),
                "old fetch": lambda: c.uid("FETCH", "1", "(RFC822)"), "plain fetch": lambda: c.fetch("1", "(BODY[])"),
            }
            for name, attempt in attempts.items():
                with self.subTest(name), self.assertRaises(WriteBlocked):
                    attempt()
            self.assertEqual(len(server.commands), before)


if __name__ == "__main__":
    unittest.main()
