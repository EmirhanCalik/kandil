import json
import shutil
import tempfile
import unittest
from pathlib import Path

import prepare

ROOT = Path(__file__).resolve().parents[1]


class Prepare(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name) / "Işıklı klasör"
        for name in prepare.COPIES:
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / name, self.root / name)

    def test_writes_both_files_for_this_folder(self):
        self.assertEqual(prepare.prepare(self.root), ["chat/settings.json", "engine.json"])
        engine = json.loads((self.root / "engine.json").read_text(encoding="utf-8"))
        self.assertTrue(engine["exe"].startswith(self.root.as_posix()))
        self.assertNotRegex(json.dumps(engine), r"\{\w+\}")
        self.assertIn("{root}", (self.root / "chat/settings.json").read_text(encoding="utf-8"))

    def test_never_replaces_own_settings(self):
        prepare.prepare(self.root)
        (self.root / "engine.json").write_text("{}", encoding="utf-8")
        self.assertEqual(prepare.prepare(self.root), [])
        self.assertEqual((self.root / "engine.json").read_text(encoding="utf-8"), "{}")

    def test_lists_what_is_not_there_yet(self):
        prepare.prepare(self.root)
        absent = prepare.missing(self.root)
        self.assertTrue(any(f.endswith("strata-poly.exe") for f in absent))
        self.assertTrue(any(f.endswith("models/tokenizer") for f in absent))
        for f in absent:
            Path(f).parent.mkdir(parents=True, exist_ok=True)
            Path(f).touch()
        self.assertEqual(prepare.missing(self.root), [])


if __name__ == "__main__":
    unittest.main()
