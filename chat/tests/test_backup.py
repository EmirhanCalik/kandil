import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import backup
from store import Store

DAY = 86400
NOON = 1_798_300_800.0


class Backup(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.store, self.folder = Store(Path(d.name) / "veri"), Path(d.name) / "Işıklı yedek"

    def chat(self, title="Merhaba"):
        chat = self.store.new(title)
        self.store.save(chat)
        return chat

    def test_an_unpacked_copy_opens_as_before(self):
        name = self.store.add_picture(b"resim", "png")
        chat = self.store.new("Çay")
        chat["messages"] = [{"role": "user", "text": "bak", "attachments": [{"name": "a.png", "file": name}]}]
        self.store.save(chat)
        self.store.set_note("Kısa yaz")
        made = backup.back_up(self.store, self.folder)
        with zipfile.ZipFile(made) as z:
            z.extractall(self.folder / "geri")
        back = Store(self.folder / "geri")
        self.assertEqual(back.load(chat["id"]), chat)
        self.assertEqual(back.picture(name).read_bytes(), b"resim")
        self.assertEqual(back.note(), "Kısa yaz")

    def test_once_a_day(self):
        self.chat()
        self.assertIsNotNone(backup.back_up(self.store, self.folder, now=NOON))
        self.assertIsNone(backup.back_up(self.store, self.folder, now=NOON))
        self.assertIsNotNone(backup.back_up(self.store, self.folder, now=NOON + DAY))

    def test_without_a_chat_nothing_is_written(self):
        self.assertIsNone(backup.back_up(self.store, self.folder))
        self.assertFalse(self.folder.exists())

    def test_only_own_old_copies_go(self):
        self.chat()
        self.folder.mkdir()
        (self.folder / "sohbet-onemli.zip").touch()
        made = [backup.back_up(self.store, self.folder, keep=3, now=NOON + i * DAY) for i in range(5)]
        self.assertEqual({p.name for p in self.folder.iterdir()}, {"sohbet-onemli.zip", *(p.name for p in made[2:])})

    def test_a_copy_cut_short_does_not_count(self):
        self.chat()
        with mock.patch.object(backup.os, "replace", side_effect=OSError("disk dolu")), self.assertRaises(OSError):
            backup.back_up(self.store, self.folder)
        self.assertIsNotNone(backup.back_up(self.store, self.folder))

    def test_a_failure_is_written_down_and_a_good_run_clears_it(self):
        self.chat()
        stop, log = threading.Event(), self.store.root / backup.LOG
        stop.set()
        with mock.patch.object(backup, "back_up", side_effect=OSError("disk dolu")):
            backup.keep_backing_up(self.store, self.folder, stop)
        self.assertIn("disk dolu", log.read_text(encoding="utf-8"))
        backup.keep_backing_up(self.store, self.folder, stop)
        self.assertFalse(log.exists())


if __name__ == "__main__":
    unittest.main()
