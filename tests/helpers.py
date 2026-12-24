import tempfile
import unittest
from datetime import datetime, timedelta
from email.message import EmailMessage
from pathlib import Path

from mailreader.ai import AIError, Followed, Opinion
from mailreader.checker import Checker
from mailreader.demo import DEMO_EMAIL, DEMO_PASSWORD, PracticeServer, StoredMail
from mailreader.store import Store

NOW = datetime.now().astimezone().replace(microsecond=0)


def raw_mail(subject="Hello", text="Just a note.", sender="Asha <asha@friends.example>", when=None, message_id=None, html=None, **headers) -> bytes:
    msg = EmailMessage()
    msg["From"], msg["Subject"], msg["Date"] = sender, subject, when or NOW
    if message_id:
        msg["Message-ID"] = message_id
    for name, value in headers.items():
        msg[name.replace("_", "-")] = value
    msg.set_content(html, subtype="html") if html else msg.set_content(text)
    return msg.as_bytes()


def stored(uid: int, raw: bytes | None = None, seen=False, days_ago=0.0) -> StoredMail:
    when = NOW - timedelta(days=days_ago)
    return StoredMail(uid, raw or raw_mail(f"Mail {uid}", when=when, message_id=f"<{uid}@test.example>"), seen, when)


class FakeAI:
    """Answers like the AI would, without a model."""

    def __init__(self, group="other", verified=True, broken=False, follows=None, chooses=None):
        self.group, self.verified, self.broken, self.asked = group, verified, broken, []
        self.follows, self.chooses, self.followed, self.lists = follows or {}, chooses, [], []

    def start(self):
        if self.broken:
            raise AIError("Ollama isn't installed on this computer.")

    def close(self):
        pass

    def models(self):
        return ["mistral:latest"]

    def ask(self, model, sender, subject, text, bulk=None):
        self.asked.append(subject)
        return Opinion(f"About {subject}", text[:30], self.group, self.verified)

    def follow(self, model, sender, subject, text):
        self.followed.append(subject)
        return self.follows.get(subject, Followed())

    def which(self, model, sender, subject, text, applications):
        self.lists.append(applications)
        return self.chooses


class WithMailbox(unittest.TestCase):
    """A fresh practice mailbox and an empty database for every test."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.db"
        self.store = Store(self.path)
        self.checker = Checker(self.store, lambda _: DEMO_PASSWORD)

    def serve(self, mails, **options) -> PracticeServer:
        server = PracticeServer(mails, **options).start()
        self.addCleanup(server.stop)
        self.store.add_account(DEMO_EMAIL, DEMO_EMAIL, "127.0.0.1", server.port)
        return server

    def rows(self, query="SELECT * FROM messages ORDER BY id"):
        with self.store.open() as db:
            return [dict(r) for r in db.execute(query)]
