"""Settings file, hotkey parsing and bug reports. No windows are opened."""
import json
import time
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import midway
import settings


class Settings(unittest.TestCase):
    def test_first_run_writes_defaults(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "Midway" / "settings.json"
            loaded, problem = settings.load(path)
            self.assertEqual(problem, "")
            self.assertEqual(loaded, settings.DEFAULTS)
            self.assertEqual(json.loads(path.read_text()), settings.DEFAULTS)

    def test_user_values_merge_over_defaults(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            path.write_text(json.dumps({"hotkeys": {"start": "Ctrl+Shift+F9", "unknown": "F1"},
                                        "pictures_in_recordings": True}))
            loaded, problem = settings.load(path)
            self.assertEqual(problem, "")
            self.assertEqual(loaded["hotkeys"]["start"], "Ctrl+Shift+F9")
            self.assertEqual(loaded["hotkeys"]["stop_hide"], "F7")
            self.assertNotIn("unknown", loaded["hotkeys"])
            self.assertTrue(loaded["pictures_in_recordings"])

    def test_bad_file_falls_back_with_a_message(self):
        with TemporaryDirectory() as tmp:
            for text in ("{not json", json.dumps({"hotkeys": {"start": "Hyper+F8"}}),
                         json.dumps({"hotkeys": {"start": "F7"}})):
                path = Path(tmp) / "settings.json"
                path.write_text(text)
                loaded, problem = settings.load(path)
                self.assertEqual(loaded, settings.DEFAULTS)
                self.assertIn("settings.json not used", problem)

    def test_parse_key(self):
        self.assertEqual(settings.parse_key("F8"), (0, 0x77))
        self.assertEqual(settings.parse_key("ctrl + shift + f10"), (0x6, 0x79))
        self.assertEqual(settings.parse_key("Alt+K"), (0x1, ord("K")))
        self.assertEqual(settings.parse_key("Numpad5"), (0, 0x65))
        self.assertEqual(settings.parse_key("Home"), (0, 0x24))
        for bad in ("F25", "Ctrl+", "Super+F1", "Enter"):
            with self.assertRaises(ValueError):
                settings.parse_key(bad)

    def test_default_hotkeys_match_the_old_keys(self):
        keys = settings.hotkeys(settings.DEFAULTS)
        self.assertEqual(keys, {n: (0, 0x6F+n) for n in (5, 6, 7, 8)})
        self.assertEqual(settings.names(settings.DEFAULTS), {5: "F5", 6: "F6", 7: "F7", 8: "F8"})


class BugReport(unittest.TestCase):
    def test_report_has_log_settings_and_this_sessions_round(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "tracker.log").write_text("log line")
            (folder / "settings.json").write_text("{}")
            old = folder / "round-20200101-000000.npz"
            old.write_bytes(b"old")
            new = folder / "round-20990101-000000.npz"
            new.write_bytes(b"new")
            import os
            os.utime(old, (0, 0))
            with patch.object(midway, "STARTED", time.time() - 60):
                path = midway.bug_report(folder)
            with zipfile.ZipFile(path) as zf:
                names = set(zf.namelist())
                self.assertEqual(names, {"system.txt", "tracker.log", "settings.json", new.name})
                self.assertIn(f"Midway {midway.VERSION}", zf.read("system.txt").decode())


if __name__ == "__main__":
    unittest.main()
