"""Starts the dashboard: python -m mailreader [--demo] [--background]"""

from __future__ import annotations

import argparse
import sys
import tempfile
import threading
import urllib.request
import webbrowser
from pathlib import Path

import uvicorn

from . import notify, startup, vault
from .ai import LocalAI
from .checker import AutoCheck, Checker
from .helper import Helper
from .reminders import Reminders, message_for as reminder_for
from .server import create_app
from .store import Store

HOME = Path.home() / ".mail-reader"  # outside the project, so sharing the code never shares your mail


def main() -> None:
    parser = argparse.ArgumentParser(prog="mailreader", description="A read-only mail dashboard that runs on this computer.")
    parser.add_argument("--demo", action="store_true", help="use a practice mailbox with made-up emails")
    parser.add_argument("--port", type=int, help="8030 normally, 8031 for the demo")
    parser.add_argument("--no-browser", action="store_true", help="don't open the dashboard in a browser")
    parser.add_argument("--background", action="store_true", help="run quietly, as Windows does when you sign in")
    args = parser.parse_args()
    port, browser = args.port or (8031 if args.demo else 8030), not (args.no_browser or args.background)

    if already_running(port):  # a second one would check your mail and notify you twice
        print(f"Mail reader is already running at http://127.0.0.1:{port}")
        if browser:
            webbrowser.open(f"http://127.0.0.1:{port}")
        return
    if sys.stdout is None:  # started without a window, so there is nowhere to print. Only the last start is kept.
        HOME.mkdir(exist_ok=True)
        sys.stdout = sys.stderr = open(HOME / "background.log", "w", encoding="utf-8", buffering=1)

    if args.demo:
        from .demo import COLLEGE_EMAIL, DEMO_EMAIL, DEMO_PASSWORD, start_college_server, start_demo_server
        practice, college = start_demo_server(), start_college_server()
        with tempfile.TemporaryDirectory(prefix="mail-reader-demo-", ignore_cleanup_errors=True) as folder:
            store = Store(Path(folder) / "demo.db")
            store.add_account(DEMO_EMAIL, DEMO_EMAIL, "127.0.0.1", practice.port)
            store.add_account(COLLEGE_EMAIL, COLLEGE_EMAIL, "127.0.0.1", college.port)
            store.set_settings({"check_minutes": 0})
            store.set_keyword("scholarship", True)
            store.set_id("AB12CD34", True)
            serve(store, lambda _: DEMO_PASSWORD, port, demo=True, browser=browser)
    else:
        store = Store(HOME / "mail.db")
        serve(store, vault.load, port, demo=False, browser=browser)


def already_running(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=3) as page:
            return b"<title>Mail reader</title>" in page.read(5000)
    except OSError:
        return False


def serve(store: Store, password_for, port: int, *, demo: bool, browser: bool) -> None:
    url = f"http://127.0.0.1:{port}"

    def show(title: str, body: str, link: str) -> str:
        return notify.show(f"Practice: {title}" if demo and title else title, body, link)

    def tell(found: list[dict]) -> str:
        problems = [show(*message) for message in notify.messages_for(found, url)]
        return next((p for p in problems if p), "")

    helper = Helper(store, LocalAI(), tell)
    checker = Checker(store, password_for, tell=tell, after=helper.wake)
    reminders = Reminders(store, lambda mails: show(*reminder_for(mails, url)))
    timer = AutoCheck(checker)
    store.refresh_alerts()
    helper.begin()
    timer.begin()
    reminders.begin()
    if store.accounts():
        checker.start()
    print(f"Mail reader{' (practice mailbox)' if demo else ''} is running at {url}\nPress Ctrl+C to stop it.", flush=True)
    if browser:
        threading.Timer(1.0, webbrowser.open, [url]).start()
    # No access log: it would write your searches to the terminal.
    app = create_app(store, checker, helper, demo=demo, notify=lambda title, body, path: show(title, body, url + path),
                     stop=lambda: setattr(server, "should_exit", True), startup=startup if sys.platform == "win32" and not demo else None)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", access_log=False, timeout_graceful_shutdown=5))
    try:
        server.run()
    except KeyboardInterrupt:
        pass
    finally:
        timer.close()
        reminders.close()
        helper.close()


if __name__ == "__main__":
    main()
