"""The shortcut that starts the mail reader when you sign in to Windows."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mailreader import startup

READ = "$s = (New-Object -ComObject WScript.Shell).CreateShortcut([Console]::In.ReadToEnd()); ConvertTo-Json @($s.TargetPath, $s.Arguments, $s.WorkingDirectory)"


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class Shortcut(unittest.TestCase):
    def test_on_and_off(self):
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {"APPDATA": home}):
            self.assertFalse(startup.turn(True))   # no such folder
            startup.folder().mkdir(parents=True)
            self.assertTrue(startup.turn(True) and startup.is_on())
            done = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", READ], input=str(startup.folder() / startup.NAME).encode(), capture_output=True)
            program, arguments, where = json.loads(done.stdout)
            self.assertEqual((Path(program).name, arguments), ("pythonw.exe", "-m mailreader --background"))
            self.assertTrue(Path(program).exists() and (Path(where) / "mailreader" / "__main__.py").exists())
            self.assertTrue(startup.turn(False) and not startup.is_on())
            self.assertTrue(startup.turn(False))


if __name__ == "__main__":
    unittest.main()
