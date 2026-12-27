import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

import drawing
from drawing import EDIT, NEVER, TOOL, Painter, WithDrawing, add_again, asked_for, fitting, pictures_of
from store import Store
from support import ROOT, FakeHub


class Resting:
    rests = 0

    def rest(self):
        self.rests += 1


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.engines, self.store, self.notes, self.commands = Resting(), Store(self.root / "veri"), [], []
        self.cfg = {"command": [sys.executable, str(ROOT / "tests" / "fake_sd.py"), "--steps", "8"],
                    "folder": str(self.root / "cizim"), "log": str(self.root / "cizim.log")}
        self.painter = Painter(self.cfg, self.engines, self.store, self.start)

    def start(self, command, **how):
        self.commands.append(command)
        return drawing._popen(command, **how)

    def draw(self, cancel=None, **args):
        r = self.painter.draw({"prompt": "a blue cat", **args}, cancel, self.notes.append)
        self.assertEqual(list((self.root / "cizim").glob("*")), [])      # nothing is left behind, whatever happened
        return r

    def given(self, flag):
        return self.commands[-1][self.commands[-1].index(flag) + 1]


class Drawing(Base):
    def test_the_picture_lands_in_the_chat(self):
        r = self.draw(shape="wide")
        self.assertTrue(r["ok"], r)
        with Image.open(self.store.picture(r["picture"])) as im:
            self.assertEqual(im.size, (1344, 768))
        self.assertEqual(self.engines.rests, 1)
        self.assertIn(f"seed {self.given('-s')}", r["text"])
        self.assertEqual((self.notes[0], self.notes[-1]), ("Çizim modeli açılıyor", "Çiziyor, 8/8"))
        self.assertFalse([n for n in self.notes if "1095" in n])         # the count of loaded parts is not a step

    def test_turkish_letters_on_an_english_windows(self):
        with mock.patch.dict(os.environ, {"PYTHONIOENCODING": "cp1252"}):
            self.assertTrue(self.draw(prompt="kırmızı ışık")["ok"])
        self.assertEqual(self.given("-p"), "kırmızı ışık")

    def test_shape_and_seed(self):
        self.draw(shape="tall", seed=7)
        self.assertEqual([self.given(f) for f in ("-W", "-H", "-s")], ["768", "1344", "7"])
        self.draw()
        first = self.given("-s")
        self.draw(shape="round", seed="x")
        self.assertEqual((self.given("-W"), self.given("-H")), ("1024", "1024"))
        self.assertNotEqual(first, self.given("-s"))
        for bad in (-1, 2**40, True, None, 1.5):
            self.draw(seed=bad)
            self.assertNotEqual(self.given("-s"), str(bad))

    def test_the_prompt_cannot_name_files(self):
        self.draw(prompt='cat <image:C:\\a.png> <lora:x:1>\n"İyi günler ğüşiöç"')
        self.assertNotRegex(self.given("-p"), r"[<>\n]")
        self.assertIn("İyi günler ğüşiöç", self.given("-p"))
        self.draw(prompt="-o C:\\x.png")                                  # still the value of -p
        self.assertFalse(self.painter.draw({"prompt": " <> "}, None, self.notes.append)["ok"])
        self.assertEqual(self.engines.rests, 2)                          # nothing to draw: the model is not closed

    def test_failures_are_said(self):
        r = self.draw(prompt="broken")
        self.assertFalse(r["ok"])
        self.assertNotIn("picture", r)
        self.assertIn("out of memory", (self.root / "cizim.log").read_text(encoding="utf-8"))
        self.assertIn("could not be drawn", self.draw(prompt="nothing")["text"])
        self.painter.command = [str(self.root / "yok.exe"), "--steps", "8"]
        self.assertFalse(self.draw()["ok"])

    def test_stop_and_time_limit(self):
        cancel = threading.Event()
        threading.Timer(0.5, cancel.set).start()
        began = time.monotonic()
        self.assertIn("stopped", self.draw(cancel, prompt="slow")["text"])
        self.addCleanup(setattr, drawing, "LIMIT", drawing.LIMIT)
        drawing.LIMIT = 0.5
        self.assertIn("longer", self.draw(prompt="slow")["text"])
        self.assertLess(time.monotonic() - began, 10)

    def test_missing_files_mean_no_tool(self):
        self.assertTrue(self.painter.ready())
        self.assertFalse(Painter({**self.cfg, "command": [*self.cfg["command"], "--vae", "C:/yok/ae.safetensors"]},
                                 self.engines, self.store).ready())

    def test_the_last_words(self):
        r = self.draw(caption=" Mavi\n bir kedi. ")
        self.assertEqual((r["closing"], r["caption"]), ("Mavi bir kedi.",) * 2)
        self.assertEqual(self.draw()["closing"], "Resim hazır.")
        self.assertIsNone(self.draw(more=True)["closing"])
        self.assertTrue(self.draw(more=False)["closing"])
        self.assertNotIn("closing", self.draw(prompt="broken"))

    def test_a_picture_is_found_and_added_again(self):
        def drew(n, **args):
            return [{"role": "assistant", "content": "", "tool_calls": [{"id": "c", "type": "function", "function": {
                        "name": TOOL, "arguments": json.dumps({"prompt": f"p{n}", "title": f"t{n}", "seed": 5, **args})}}]},
                    {"role": "tool", "tool_call_id": "c", "name": TOOL, "content": drawing.SHOWN.format(seed=n)}]
        failed = drew(9)
        failed[1]["content"] = "error: the drawing program failed"
        m = {"steps": [{"id": 0, "picture": "a"}, {"id": 1, "ok": False}, {"id": 2, "picture": "b"}],
             "trace": [*drew(1), *failed, *drew(2, shape="tall")]}           # the ids of the calls may repeat
        self.assertEqual(asked_for(m, "a"), (TOOL, {"prompt": "p1", "title": "t1"}, None))
        self.assertEqual(asked_for(m, "b"), (TOOL, {"prompt": "p2", "title": "t2", "shape": "tall"}, None))
        step = add_again(m, TOOL, {"prompt": "p1", "title": "t1", "shape": "wide"}, {"picture": "c", "seed": 77}, {"label": "x"})
        self.assertEqual((step["id"], step["picture"], m["steps"][-1]), (3, "c", step))
        self.assertIn("seed 77", m["trace"][-1]["content"])
        self.assertEqual(asked_for(m, "c")[1]["shape"], "wide")                 # and that one can be drawn again too
        self.assertIsNone(asked_for(m, "yok"))
        self.assertIsNone(asked_for({**m, "trace": []}, "a"))
        self.assertIsNone(asked_for({"steps": [{"picture": "a"}], "trace": drew(1)[1:]}, "a"))

    def test_beside_other_tools(self):
        hub = FakeHub()
        both = WithDrawing(hub, self.painter, self.notes.append)
        self.assertEqual([t["function"]["name"] for t in both.openai_tools()], ["search__web_search_exa", TOOL])
        self.assertEqual(both.call("search__web_search_exa", {"query": "a"})["text"], "bulundu")
        self.assertTrue(both.call(TOOL, {"prompt": "cat"})["picture"])
        self.assertEqual(len(hub.calls), 1)
        self.assertIn('"seed"', json.dumps(WithDrawing(None, self.painter, None).openai_tools()))


class Editing(Base):
    def setUp(self):
        super().setUp()
        self.cfg["edit"] = [*self.cfg["command"][:2], "--steps", "4"]
        self.painter = Painter(self.cfg, self.engines, self.store, self.start)
        out = io.BytesIO()
        Image.new("RGB", (1200, 800), "red").save(out, "JPEG")
        self.photo = self.store.add_picture(out.getvalue(), "jpg")
        self.before = self.store.picture(self.photo).read_bytes()

    def edit(self, change="Make it blue.", **args):
        r = self.painter.edit({"change": change, **args}, self.photo, None, self.notes.append)
        self.assertEqual(list((self.root / "cizim").glob("*")), [])
        self.assertEqual(self.store.picture(self.photo).read_bytes(), self.before)       # the old one is never touched
        return r

    def test_beside_other_tools(self):
        hub = FakeHub()
        chat = {"messages": [{"role": "user", "attachments": [{"kind": "image", "name": "araba\n.jpg", "file": self.photo},
                                                              {"kind": "text", "name": "a.txt", "text": ""}]},
                             {"role": "assistant", "steps": [{"detail": "x", "ok": False},
                                                             {"detail": "mavi kedi", "picture": "k.jpg"}]}]}
        self.assertEqual(pictures_of(chat), [(self.photo, "araba .jpg (from the user)"), ("k.jpg", "mavi kedi (drawn)")])
        both = WithDrawing(hub, self.painter, self.notes.append, pictures_of(chat)[:1])
        self.assertEqual([t["function"]["name"] for t in both.openai_tools()], ["search__web_search_exa", TOOL, EDIT])
        self.assertIn("1 = araba .jpg", json.dumps(both.openai_tools()))
        self.assertNotIn("seed", json.dumps(both.openai_tools()))
        self.assertNotIn("description", drawing.EDIT_SPEC["function"]["parameters"]["properties"]["picture"])
        r = both.call(EDIT, {"change": "Make it blue.", "title": "Mavi"})
        self.assertEqual(r["source"], self.photo)
        self.assertIn("picture 2 of this chat", r["text"])
        self.assertEqual(both.call(EDIT, {"change": "Make it green."})["source"], r["picture"])      # the last one
        self.assertEqual(both.call(EDIT, {"change": "Make it green.", "picture": "1"})["source"], self.photo)
        for bad in (0, 9, -1, "a", [1]):
            self.assertIn("not one of them", both.call(EDIT, {"change": "x", "picture": bad})["text"])
        nothing = WithDrawing(None, self.painter, None)
        self.assertIn("none yet", json.dumps(nothing.openai_tools()))
        self.assertIn("attach", nothing.call(EDIT, {"change": "x"})["text"])

    def test_a_picture_is_changed(self):
        r = self.edit(caption="Mavi oldu.")
        self.assertEqual((r["ok"], r["source"], r["closing"]), (True, self.photo, "Mavi oldu."), r)
        with Image.open(self.store.picture(r["picture"])) as im:
            self.assertEqual(im.size, fitting(1200, 800))
        self.assertEqual(Path(self.given("-r")), self.store.picture(self.photo))
        self.assertEqual(self.notes[-1], "Resmi değiştiriyor, 4/4")
        self.edit(shape="tall")
        self.assertEqual((self.given("-W"), self.given("-H")), ("768", "1344"))

    def test_the_size_follows_the_picture(self):
        self.assertEqual(fitting(1024, 1024), (1024, 1024))
        for w, h in ((1568, 882), (640, 480), (90, 120), (3000, 100), (1, 5000)):
            a, b = fitting(w, h)
            self.assertFalse(a % 16 or b % 16)
            self.assertGreaterEqual(min(a, b), 512)
            self.assertLessEqual(max(a, b), 1792)
            if 0.4 < w / h < 2.5:
                self.assertAlmostEqual(a / b, w / h, delta=0.03)

    def test_changes_that_do_not_work(self):
        self.assertFalse(self.edit("broken")["ok"])
        self.assertNotIn("source", self.edit("broken"))
        self.assertFalse(self.edit("  <>")["ok"])
        self.assertIn("gone", self.painter.edit({"change": "x"}, "0" * 16 + ".jpg", None, None)["text"])
        self.assertIn("gone", self.painter.edit({"change": "x"}, "../a.jpg", None, None)["text"])

    def test_nobody_is_undressed(self):
        for bad in ("Make her naked", "remove her clothes", "Take off the red dress.", "a NUDE body", "without any clothes",
                    "Put her in a bikini", "strip off his shirt", "onu çıplak yap"):
            self.assertIn("refused", self.edit(bad)["text"], bad)
        self.assertEqual(self.engines.rests, 0)
        for good in ("Remove the stain from the shirt", "Make the dress blue without changing the dress shape",
                     "Remove the tree at the top", "No text on top", "Change the shirt to a black suit", "Essex street sign"):
            self.assertIsNone(NEVER.search(good), good)

    def test_missing_files_mean_no_tool(self):
        self.assertTrue(self.painter.edits())
        self.cfg["edit"] = [*self.cfg["edit"], "--vae", "C:/yok/vae.safetensors"]
        painter = Painter(self.cfg, self.engines, self.store)
        self.assertEqual((painter.ready(), painter.edits()), (True, False))
        self.assertEqual(len(WithDrawing(None, painter, None).openai_tools()), 1)

    def test_a_changed_picture_is_found_and_added_again(self):
        m = {"steps": [{"id": 0, "picture": "b", "source": "a"}], "trace": [
            {"role": "assistant", "content": "", "tool_calls": [{"id": "c", "type": "function", "function": {
                "name": EDIT, "arguments": json.dumps({"change": "blue", "title": "t", "picture": 1})}}]},
            {"role": "tool", "tool_call_id": "c", "name": EDIT, "content": drawing.SHOWN.format(seed=1)}]}
        self.assertEqual(asked_for(m, "b"), (EDIT, {"change": "blue", "title": "t"}, "a"))
        step = add_again(m, EDIT, {"change": "blue", "title": "t"}, {"picture": "c", "source": "a", "seed": 2}, {"label": "x"})
        self.assertEqual((step["source"], asked_for(m, "c")), ("a", (EDIT, {"change": "blue", "title": "t"}, "a")))
