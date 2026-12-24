"""Windows notifications, using only what comes with Windows.

What the notification says comes from emails, so it is passed as data and placed
as plain text. It is never part of the command that is run.
"""

from __future__ import annotations

import json
import subprocess
import sys

from .reminders import when

APP_ID = "MailReader"
SCRIPT = """
$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = New-Object System.Text.UTF8Encoding $false
$d = [Console]::In.ReadToEnd() | ConvertFrom-Json
$null = [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
$null = [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom, ContentType = WindowsRuntime]
$x = New-Object Windows.Data.Xml.Dom.XmlDocument
$x.LoadXml('<toast activationType=''protocol''><visual><binding template=''ToastGeneric''><text/><text/></binding></visual></toast>')
$x.DocumentElement.SetAttribute('launch', $d.url)
$t = $x.GetElementsByTagName('text')
$null = $t.Item(0).AppendChild($x.CreateTextNode($d.title))
$null = $t.Item(1).AppendChild($x.CreateTextNode($d.body))
$n = [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($d.app)
if ($d.title) { $n.Show((New-Object Windows.UI.Notifications.ToastNotification $x)) }
try { [Console]::Out.Write($n.Setting) } catch { }
""".strip()

FAILED = "Windows didn't accept the notification."
OFF = {  # Windows accepts notifications quietly even when it is set not to show them, so its setting is read too
    "DisabledForUser": "Notifications are switched off in Windows. Turn them on under Settings > System > Notifications.",
    "DisabledForApplication": "Windows has notifications from Mail reader switched off. Turn them on under Settings > System > Notifications.",
    "DisabledByGroupPolicy": "A policy on this computer blocks notifications.",
}


def _register() -> None:
    """Gives the notifications the name "Mail reader". One small entry for this Windows user only."""
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\AppUserModelId\{APP_ID}") as key:
        winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, "Mail reader")


def problem() -> str:
    """Asks Windows whether notifications would be shown, without sending one. Empty means yes."""
    return show("", "", "")


def show(title: str, body: str, url: str) -> str:
    """Shows one notification. Returns what went wrong, or nothing when it was shown."""
    if sys.platform != "win32":
        return "Notifications work only on Windows."
    data = json.dumps({"app": APP_ID, "title": title[:120], "body": body[:240], "url": url}).encode()
    try:
        _register()
        done = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", SCRIPT], input=data,
                              capture_output=True, timeout=25, creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return FAILED
    return FAILED if done.returncode else OFF.get(done.stdout.decode("utf-8", "replace").strip(), "")


# What the title says, in plain words, by the kind of alert. The first kind that fits an email is used.
SAYS = {
    "Test": ("There is a test{0}", "There is a test, no date found"),
    "Accepted": ("Good news: {0} accepted you", "Good news: an application was accepted"),
    "Next round": ("Next round at {0}", "You are through to the next round"),
    "Rejected": ("{0} rejected your application", "An application was rejected"),
    "Reply": ("{0} replied to your application", "There is a reply to your application"),
    "Your ID": ("Your ID is in a new email", ""),
    "Keyword": ("Your word \u201c{0}\u201d came in a new email", ""),
}
AT_ONCE = 3   # so many emails get a notification of their own, the rest share one


def message_for(m: dict, base: str) -> tuple[str, str, str]:
    """The title, the text and the page for one email."""
    alerts = {a.partition(": ")[0]: a.partition(": ")[2] for a in reversed(m["alerts"])}
    link = f"{base}/#mail={m['id']}"
    for kind, (named, unnamed) in SAYS.items():
        if kind in alerts:
            name = f": {when(m['due'], m['due_has_time'])}" if kind == "Test" and m.get("due") else alerts[kind]
            others = [a for a in m["alerts"] if a.partition(": ")[0] != kind or kind == "Your ID"]
            return named.format(name) if name or not unnamed else unnamed, ". ".join([m["subject"], f"From {m['from_name']}", *others]), link
    return f"{m['from_name']}: {m['subject']}", ", ".join(m["alerts"]), link


def messages_for(found: list[dict], base: str) -> list[tuple[str, str, str]]:
    """The notifications for one check. The most important emails get their own, and with many the rest share one."""
    order = list(SAYS)
    found = sorted(found, key=lambda m: (min((order.index(k) for a in m["alerts"] if (k := a.partition(": ")[0]) in SAYS), default=len(order)), m.get("due") or float("inf")))
    own = found if len(found) <= AT_ONCE + 1 else found[:AT_ONCE]
    result, rest = [message_for(m, base) for m in own], found[len(own):]
    if rest:
        more = f" and {len(rest) - 3} more" if len(rest) > 3 else ""
        result.append((f"{len(rest)} more emails match your alerts", "; ".join(m["subject"] for m in rest[:3]) + more, f"{base}/#alerts"))
    return result
