"""Starts the mail reader by itself when you sign in to Windows, without a window.

It is one shortcut in your own Startup folder. Windows lists it too, under
Settings > Apps > Startup, and removing the shortcut is all it takes to undo it.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

NAME = "Mail reader.lnk"
PROJECT = Path(__file__).resolve().parents[1]
SCRIPT = """
$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = New-Object System.Text.UTF8Encoding $false
$d = [Console]::In.ReadToEnd() | ConvertFrom-Json
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($d.link)
$s.TargetPath = $d.program
$s.Arguments = '-m mailreader --background'
$s.WorkingDirectory = $d.folder
$s.Description = 'Mail reader: checks your mail and reminds you of dates'
$s.Save()
""".strip()


def folder() -> Path:
    return Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs/Startup"


def is_on() -> bool:
    return (folder() / NAME).exists()


def turn(on: bool) -> bool:
    """Adds or removes the shortcut. Returns whether that worked."""
    link = folder() / NAME
    try:
        if not on:
            link.unlink(missing_ok=True)
            return True
        # pythonw is Python without a window.
        data = {"link": str(link), "program": str(Path(sys.executable).with_name("pythonw.exe")), "folder": str(PROJECT)}
        done = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", SCRIPT], input=json.dumps(data).encode(),
                              capture_output=True, timeout=25, creationflags=subprocess.CREATE_NO_WINDOW)
        return done.returncode == 0 and link.exists()
    except (OSError, subprocess.SubprocessError):
        return False
