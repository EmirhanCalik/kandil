import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock
from pathlib import Path

import app


def short_process():
    return subprocess.Popen([sys.executable, "-c", ""])


class Links(unittest.TestCase):
    def test_every_configured_server_is_described(self):
        import links
        names = [n for f in (app.ROOT / "mcp").glob("*.json") for n in links.names_in(f)]
        self.assertGreater(len(names), 5)
        self.assertEqual([n for n in names if n not in links.ABOUT], [])


class OwnChrome(unittest.TestCase):
    def test_asks_before_it_connects_and_has_no_dangerous_tools(self):
        server = json.loads((app.ROOT / "mcp" / "chrome.json").read_text(encoding="utf-8"))["mcpServers"]["chrome"]
        self.assertIn("--extension", server["args"])                   # only the tabs the user allows
        self.assertNotIn("EXTENSION_TOKEN", json.dumps(server))        # a token would skip Chrome's question
        self.assertEqual(server["args"][server["args"].index("--client-name") + 1], "Kandil")   # on the approval page
        allowed = set(server["args"][server["args"].index("--allow") + 1].split(","))
        self.assertIn("browser_navigate", allowed)
        dangerous = ("evaluate", "run_code", "upload", "drop", "network")
        self.assertEqual([t for t in allowed if any(w in t for w in dangerous)], [])

    def test_settings_name_the_extension_folder(self):
        needs = app.load_settings(app.HERE / "settings.example.json")["needs"]["chrome"]
        self.assertTrue(needs.endswith("/Extensions/mmlmfjhmonkocbjadbfplnigmagldckm"))
        self.assertNotIn("{", needs)


class Places(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)

    def test_every_tool_file_works_from_any_folder(self):
        for f in (app.ROOT / "mcp").glob("*.json"):
            with self.subTest(f.name), unittest.mock.patch.object(app, "ROOT", self.dir):
                servers = app.load_tools(str(f), (self.dir / "Işıklı klasör").as_posix())
                text = json.dumps(servers, ensure_ascii=False)
                for name in ("{root}", "{home}", "{local}", "{folder}"):
                    self.assertNotIn(name, text)
                self.assertTrue(all(Path(s["cwd"]).is_dir() for s in servers.values() if "cwd" in s))

    def test_the_file_tools_only_get_the_chosen_folder(self):
        folder = self.dir / "Işıklı klasör"
        servers = app.load_tools(str(app.ROOT / "mcp" / "files.json"), str(folder))
        self.assertEqual(servers["files"]["args"][-1], folder.as_posix())
        self.assertTrue(folder.is_dir())

    def test_missing_settings_say_what_to_do(self):
        with self.assertRaisesRegex(RuntimeError, "prepare.py"):
            app.load_settings(self.dir / "settings.json")


class WaitClosed(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.profile = Path(d.name)
        self.lock = self.profile / "lockfile"

    def waited(self, **kw):
        t = time.monotonic()
        app.wait_closed(short_process(), self.profile, **kw)
        return time.monotonic() - t

    def test_waits_for_the_window_that_took_over(self):
        self.lock.touch()
        threading.Timer(1.5, self.lock.unlink).start()
        self.assertGreater(self.waited(), 1.2)

    def test_waits_when_the_second_window_starts_late(self):
        threading.Timer(0.8, self.lock.touch).start()
        threading.Timer(2.0, self.lock.unlink).start()
        self.assertGreater(self.waited(grace=5), 1.7)

    def test_ends_when_no_window_comes(self):
        self.assertLess(self.waited(grace=0.3), 3)

    def test_ends_at_once_after_a_normal_close(self):
        self.assertLess(self.waited(grace=0.0), 2)


if __name__ == "__main__":
    unittest.main()
