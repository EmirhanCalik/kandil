import json
import subprocess
import sys
import threading
import time
import types
import unittest

import agent
import computer
import fake_engine
import pointer
from support import ROOT, FakeHub
from test_agent import Base

FAKE = [sys.executable, str(ROOT / "tests" / "fake_pointer.py")]
SCREEN = '''UI Tree:
desktop
└── window "Not Defteri"
    ├── (120,40) button "Kaydet"  [action: click]
    ├── (300,200) edit ""  [action: fill]  [focused]
    └── (-15,90) edit "Metin alanı"  [action: fill]'''


class FakePointer:
    def __init__(self, on_escape=None):
        self.shown, self.on_escape, self.closed = [], on_escape, False

    def alive(self):
        return not self.closed

    def show(self, text, place=None, press=False):
        self.shown.append((text, place, press))

    def close(self):
        self.closed = True


class Tools(unittest.TestCase):
    def setUp(self):
        self.hub, self.pointer = FakeHub(computer.LOOK, SCREEN), FakePointer()
        self.tools = computer.ComputerTools(self.hub, self.pointer)

    def test_numbers_take_the_place_of_coordinates(self):
        text, found = computer.number(SCREEN + '\n    ├── (7,8) düğme "Adı "tırnaklı" olan"  [action: click]\n(12,30) metin')
        self.assertEqual(found, {1: ((120, 40), "Kaydet"), 2: ((300, 200), ""), 3: ((-15, 90), "Metin alanı"),
                                 4: ((7, 8), 'Adı "tırnaklı" olan'), 5: ((12, 30), "")})
        self.assertIn('├── button "Kaydet" #1  [action: click]', text)
        self.assertNotRegex(text, r"\(-?\d+,")

    def test_the_model_sees_target_and_no_coordinates(self):
        spec = {"name": "computer__Move", "description": "at [x, y]", "parameters": {
            "type": "object", "properties": {"loc": {}, "from_loc": {}, "drag": {"type": "boolean"}}}}
        self.hub.openai_tools = lambda: [{"type": "function", "function": spec}]
        got = self.tools.openai_tools()[0]["function"]
        self.assertEqual(list(got["parameters"]["properties"]), ["target", "from_target", "drag"])
        self.assertNotIn("[x, y]", got["description"])
        self.assertIn("loc", spec["parameters"]["properties"])

    def test_two_elements_with_one_name_need_the_number(self):
        self.hub.call = lambda *a: {"ok": True, "text": '(1,1) link "Aç"\n(2,2) link "Aç"'}
        self.tools.call(computer.LOOK, {})
        self.assertEqual(self.tools.find("Aç #2"), ((2, 2), "Aç"))
        with self.assertRaisesRegex(ValueError, '"Aç" is #1 or #2'):
            self.tools.find("Aç")

    def test_number_and_name_must_fit(self):
        self.tools.call(computer.LOOK, {})
        for target in ("Kaydet #1", "kaydet", 'button "Kaydet" #1', "Kay… #1", "button Kaydet # 1", "#2", 'edit "" #2'):
            self.assertTrue(self.tools.call("computer__Click", {"target": target})["ok"], target)
        self.assertEqual([a for _, a in self.hub.calls[1:]], [{"loc": [120, 40]}] * 5 + [{"loc": [300, 200]}] * 2)
        done, shown = len(self.hub.calls), len(self.pointer.shown)
        for args, why in (({"target": "Kaydet #3"}, '#3 is "Metin alanı", not "Kaydet". "Kaydet" is #1.'),
                          ({"target": "#1"}, "name"),
                          ({"target": "Kaydet #9"}, "not an element"), ({"target": "Sil"}, "Take a new Snapshot"),
                          ({"loc": [120, 40]}, "coordinates"), ({"target": [120, 40]}, "not an element")):
            r = self.tools.call("computer__Click", args)
            self.assertFalse(r["ok"])
            self.assertIn(why, r["text"])
        self.assertEqual((len(self.hub.calls), len(self.pointer.shown)), (done, shown))

    def test_pointer_goes_first_and_names_the_element(self):
        self.tools.call(computer.LOOK, {})
        self.tools.call("computer__Click", {"target": "Kaydet #1"})
        self.assertEqual(self.pointer.shown, [("Ekrana bakıyor", None, False), ("Tıklıyor: Kaydet", (120, 40), True)])
        self.assertEqual(self.tools.describe("computer__Click", {"target": "Kay #1"})["detail"], "Kaydet")
        self.assertEqual(self.tools.describe("computer__Type", {"target": "Metin alanı #3", "text": "selam"})["detail"],
                         "selam (Metin alanı)")

    def test_other_steps(self):
        for name, args, label, detail in (("Shortcut", {"shortcut": "ctrl+s"}, "Tuşa basıyor", "ctrl+s"),
                                          ("App", {"name": "notepad"}, "Uygulamaya geçiyor", "notepad"),
                                          ("Wait", {"duration": 2}, "Bekliyor", "2 saniye"),
                                          ("Clipboard", {"mode": "get"}, "Panoyu kullanıyor", "okuyor"),
                                          ("Move", {"drag": "true"}, "Sürükleyip bırakıyor", ""),
                                          ("Yeni", {}, "Yeni", "")):
            got = self.tools.describe("computer__" + name, args)
            self.assertEqual((got["label"], got["detail"]), (label, detail))
        self.tools.call(computer.LOOK, {})
        self.tools.call("computer__Move", {"target": "Metin alanı #3", "from_target": "Kaydet #1", "drag": True})
        self.assertEqual([p for _, p, _ in self.pointer.shown], [None, (120, 40), (-15, 90)])
        self.assertEqual(self.hub.calls[-1][1], {"drag": True, "loc": [-15, 90], "from_loc": [120, 40]})

    def test_nothing_happens_without_the_pointer_or_after_stop(self):
        stop = threading.Event()
        stop.set()
        self.assertFalse(self.tools.call("computer__Click", {}, stop)["ok"])
        self.pointer.close()
        self.assertFalse(self.tools.call("computer__Click", {})["ok"])
        self.assertEqual(self.hub.calls, [])

    def test_old_screens_become_short(self):
        look = [{"role": "tool", "name": computer.LOOK, "content": str(i) * 1000} for i in range(4)]
        other = {"role": "tool", "name": "computer__Click", "content": "c" * 9000}
        self.assertEqual(computer.tidy([*look, other], 5000), [*look, other])
        short = computer.tidy([*look, other], 3000)
        self.assertEqual([len(m["content"]) for m in short[2:]], [1000, 1000, 9000])
        self.assertEqual({m["content"] for m in short[:2]}, {computer.OLD_SCREEN})
        self.assertEqual({m["content"] for m in computer.forget_screens(look)}, {computer.OLD_SCREEN})


class Answer(Base):
    def test_full_round(self):
        tools = computer.ComputerTools(FakeHub(computer.LOOK, SCREEN + "x" * 20000), FakePointer())
        r = self.ask("ara: http://192.168.1.1", tools)
        self.assertTrue(r["steps"][0]["ok"])                   # the user's own computer: no address is closed
        self.assertEqual(r["steps"][0]["label"], "Ekrana bakıyor")
        self.assertEqual(r["trace"][1]["content"], computer.OLD_SCREEN)
        sent = fake_engine.Handler.seen[-1]["messages"][-1]["content"]
        self.assertTrue(computer.SCREEN_CHARS < len(sent) < computer.SCREEN_CHARS + 100)

    def test_after_a_failed_step_the_rest_of_the_batch_is_not_done(self):
        def step(i, target):
            args = json.dumps({"target": target})
            return {"index": i, "id": f"c{i}", "function": {"name": "computer__Click", "arguments": args}}

        batch = [step(0, "Kaydet #1"), step(1, "Kaydet #3"), step(2, "Kaydet #1"), step(3, "Kaydet #1")]
        old, fake_engine.plan = fake_engine.plan, lambda body: (
            ([(0, {"content": "bitti"})], "stop") if body["messages"][-1]["role"] == "tool"
            else ([(0, {"tool_calls": batch})], "tool_calls"))
        self.addCleanup(setattr, fake_engine, "plan", old)
        hub = FakeHub("computer__Click", "tamam")
        tools = computer.ComputerTools(hub, FakePointer())
        tools.found = computer.number(SCREEN)[1]
        r = self.ask("x", tools)
        self.assertEqual((r["text"], len(hub.calls), [s["ok"] for s in r["steps"]]), ("bitti", 1, [True, False]))
        self.assertEqual([m["content"] for m in r["trace"] if m["role"] == "tool"][2:], [computer.SKIPPED] * 2)

    def test_other_tools_beside_the_desktop(self):
        """They keep their own rules: closed addresses, their own words, and no pointer."""
        def step(i, name, **args):
            return {"index": i, "id": f"c{i}", "function": {"name": name, "arguments": json.dumps(args)}}

        class Two(FakeHub):
            def openai_tools(self):
                return [t for name in ("fetch__fetch", "computer__Click") for t in FakeHub(name).openai_tools()]

        batch = [step(0, "fetch__fetch", url="https://8.8.8.8/"), step(1, "fetch__fetch", url="http://192.168.1.1/"),
                 step(2, "computer__Click", target="Kaydet #1"), step(3, "fetch__fetch", url="https://8.8.4.4/")]
        old, fake_engine.plan = fake_engine.plan, lambda body: (
            ([(0, {"content": "bitti"})], "stop") if body["messages"][-1]["role"] == "tool"
            else ([(0, {"tool_calls": batch})], "tool_calls"))
        self.addCleanup(setattr, fake_engine, "plan", old)
        hub, pointer = Two(result="a" * 20000), FakePointer()
        tools = computer.ComputerTools(hub, pointer)
        self.assertEqual([t["function"]["description"] for t in tools.openai_tools()], ["", computer.ABOUT["Click"]])
        tools.found = computer.number(SCREEN)[1]
        r = self.ask("x", tools)
        self.assertEqual([(s["label"], s["site"], s["ok"]) for s in r["steps"]],
                         [("Sayfayı okuyor", "8.8.8.8", True), ("Sayfayı okuyor", "192.168.1.1", False),
                          ("Sayfayı okuyor", "8.8.4.4", True)])
        said = [m["content"] for m in r["trace"] if m["role"] == "tool"]
        self.assertTrue(len(said[0]) < computer.SCREEN_CHARS)
        self.assertEqual((said[2], len(hub.calls), pointer.shown), (computer.SKIPPED, 2, []))      # no click after a failed step

    def test_the_other_tools_do_not_need_the_pointer(self):
        pointer = FakePointer()
        pointer.alive = lambda: False
        tools = computer.ComputerTools(FakeHub("fetch__fetch"), pointer)
        self.assertTrue(tools.call("fetch__fetch", {})["ok"])
        self.assertFalse(tools.call(computer.LOOK, {})["ok"])

    def test_more_rounds_than_other_tools(self):
        old, fake_engine.plan = fake_engine.plan, lambda body: (
            [(0, {"tool_calls": [{"index": 0, "id": "x", "function": {"name": computer.LOOK, "arguments": "{}"}}]})],
            "tool_calls") if body.get("tools") else ([(0, {"content": "bitti"})], "stop")
        self.addCleanup(setattr, fake_engine, "plan", old)
        hub = FakeHub(computer.LOOK, SCREEN)
        self.assertEqual(self.ask("x", computer.ComputerTools(hub, FakePointer()))["text"], "bitti")
        self.assertEqual(len(hub.calls), computer.ROUNDS)


class PointerProgram(unittest.TestCase):
    def test_talks_and_reports_escape(self):
        esc = threading.Event()
        p = computer.Pointer(esc.set, FAKE)
        began = time.monotonic()
        p.show("Tıklıyor", (5, 5), True)
        self.assertLess(time.monotonic() - began, 1.5)
        self.assertFalse(esc.is_set())
        p.show("ESC")
        self.assertTrue(esc.wait(3))
        p.close()
        self.assertFalse(p.alive())

    def test_refuses_when_it_cannot_start(self):
        with self.assertRaisesRegex(RuntimeError, "işaretçi"):
            computer.Pointer(print, [sys.executable, "-c", "raise SystemExit(1)"])

    def test_stop_ends_a_running_tool_at_once(self):
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        hub = types.SimpleNamespace(servers={"computer": types.SimpleNamespace(transport=types.SimpleNamespace(proc=proc))})
        cancel = agent.Cancel()
        cancel.also(lambda: computer.kill_now(hub))
        began = time.monotonic()
        cancel.fire()
        cancel.fire()
        proc.wait(5)
        self.assertLess(time.monotonic() - began, 5)

    def test_late_action_still_runs(self):
        cancel, done = agent.Cancel(), []
        cancel.fire()
        cancel.also(lambda: done.append(1))
        self.assertEqual(done, [1])

    def test_way_and_pictures(self):
        self.assertEqual(pointer.path((0, 0), (100, 50), 0), (0, 0))
        x, y = pointer.path((0, 0), (100, 50), 2)
        self.assertAlmostEqual(x, 100)
        self.assertAlmostEqual(y, 50)
        self.assertLess(pointer.travel_time(5000), 0.7)
        im, (x, y) = pointer.pointer_picture(1.5, "Tıklıyor: " + "çok uzun bir ad " * 9)
        self.assertLess(im.width, 700)
        self.assertEqual(im.getpixel((x + 4, y + 12))[:3], pointer.COLOR)
        self.assertEqual(im.getpixel((0, 0))[3], 0)
        self.assertEqual(pointer.edge_pictures(300, 200, 1)[1][0].size, (300, 9))

    def test_only_the_real_escape_key_stops(self):
        self.assertTrue(pointer.is_real_escape(0x1B, 0, True))
        self.assertFalse(pointer.is_real_escape(0x1B, 0x10, True))     # sent by a program
        self.assertFalse(pointer.is_real_escape(0x1B, 0, False))
        self.assertFalse(pointer.is_real_escape(0x41, 0, True))
