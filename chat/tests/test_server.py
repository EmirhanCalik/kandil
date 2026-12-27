import base64
import http.client
import io
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from PIL import Image

import agent
import computer
import fake_engine
from drawing import TOOL, Painter
from engine import EngineError, Engines
from server import App, LazyHub, make_server
from store import Store
from support import ROOT, FakeHub
from test_computer import SCREEN, FakePointer
from test_files import picture


def free_port() -> int:
    s = fake_engine.serve()
    s.server_close()
    return s.server_address[1]


def engine_config(folder, port=None, command=None):
    port = port or free_port()
    return {"command": command or [sys.executable, str(ROOT / "tests" / "fake_engine.py"), str(port)],
            "url": f"http://127.0.0.1:{port}", "health": "/v1/models", "key_env": "STRATA_API_KEY",
            "log": str(Path(folder) / f"motor{port}.log"), "budget_chars": 50000, "max_tokens": 50}


EVERY = "internet files chrome computer"


class Served(unittest.TestCase):
    """The app with pretended models and tools."""

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.hub = FakeHub()
        cls.folder_hub = FakeHub("files__read_file")
        cls.desktop = FakeHub(computer.LOOK, SCREEN)
        cls.chrome = FakeHub("chrome__browser_navigate")
        cls.make_pointer = FakePointer
        cls.engines = Engines({"text": engine_config(cls.folder.name), "vision": engine_config(cls.folder.name)})
        cls.app = App(Store(cls.folder.name), cls.engines, {"internet": LazyHub(lambda: cls.hub),
                                                            "files": LazyHub(lambda: cls.folder_hub),
                                                            "computer": LazyHub(lambda: cls.desktop),
                                                            "chrome": LazyHub(lambda: cls.chrome)},
                      "Deneme", lambda stop: cls.make_pointer(stop))
        cls.server = make_server(cls.app, 0)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.app.close()
        cls.server.shutdown()
        cls.server.server_close()
        cls.folder.cleanup()

    def request(self, method, path, body=None, **headers):
        base = {"Cookie": f"sohbet={self.app.token}", "Host": f"127.0.0.1:{self.port}"}
        if body is not None:
            base["Content-Type"] = "application/json"
        base.update({k.replace("_", "-"): v for k, v in headers.items()})
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        self.addCleanup(c.close)
        c.request(method, path, json.dumps(body) if body is not None else None, {k: v for k, v in base.items() if v})
        return c.getresponse()

    def ask(self, text="selam", **more):
        r = self.request("POST", "/api/ask", {"text": text, **more})
        raw = r.read().decode()
        return (r.status, [json.loads(x) for x in raw.splitlines()] if r.status == 200 else json.loads(raw))

    def chat(self, chat_id):
        return json.loads(self.request("GET", f"/api/chats/{chat_id}").read())

    # ---- who may talk to it
    def wait_for(self, true, seconds=15):
        end = time.monotonic() + seconds
        while not true():
            self.assertLess(time.monotonic(), end, "waited too long")
            time.sleep(0.05)


class Api(Served):
    def test_only_the_own_window(self):
        for headers in ({"Cookie": ""}, {"Cookie": "sohbet=yanlis"}, {"Host": "evil.example"}, {"Origin": "https://evil.example"},
                        {"Origin": "null"}):
            self.assertEqual(self.request("GET", "/api/chats", **headers).status, 403, headers)
            self.assertEqual(self.request("POST", "/api/stop", {}, **headers).status, 403, headers)
        self.assertEqual(self.request("GET", "/", Cookie="").status, 403)
        self.assertEqual(self.request("POST", "/api/stop", {}, Content_Type="text/plain").status, 415)

    def test_opening_sets_the_cookie(self):
        self.assertEqual(self.request("GET", "/open?t=yanlis", Cookie="").status, 403)
        r = self.request("GET", f"/open?t={self.app.token}", Cookie="")
        self.assertEqual((r.status, r.getheader("Location")), (303, "/"))
        self.assertIn("HttpOnly; SameSite=Strict", r.getheader("Set-Cookie"))

    def test_pages_and_paths(self):
        r = self.request("GET", "/")
        self.assertEqual(r.status, 200)
        self.assertIn("default-src 'none'", r.getheader("Content-Security-Policy"))
        for bad in ("/../server.py", "/..%2fserver.py", "/..\\server.py", "/C:/Windows/win.ini", "/pictures/../x", "/yok"):
            self.assertEqual(self.request("GET", bad).status, 404, bad)

    # ---- chats
    def test_ask_then_continue_rename_delete(self):
        status, events = self.ask("birinci soru")
        self.assertEqual(status, 200)
        chat_id = events[0]["id"]
        self.assertEqual("".join(e["d"] for e in events if e["t"] == "text"), "Cevap: birinci soru (2 mesaj)")
        self.assertEqual(events[-1]["t"], "end")
        _, events = self.ask("ikinci", chat=chat_id)
        self.assertIn("(4 mesaj)", "".join(e["d"] for e in events if e["t"] == "text"))
        self.assertEqual([m["role"] for m in self.chat(chat_id)["messages"]], ["user", "assistant"] * 2)
        self.ask(chat=chat_id, again=True)
        self.assertEqual(len(self.chat(chat_id)["messages"]), 4)
        self.assertEqual(self.request("POST", "/api/rename", {"chat": chat_id, "title": "  Yeni  ad "}).status, 200)
        self.assertEqual(self.request("POST", "/api/pin", {"chat": chat_id, "on": True}).status, 200)
        self.assertTrue(json.loads(self.request("GET", "/api/chats").read())[0]["pinned"])
        self.assertEqual(self.request("POST", "/api/pin", {"chat": chat_id, "on": "evet"}).status, 400)
        self.assertEqual(self.request("POST", "/api/pin", {"chat": "yok", "on": True}).status, 404)
        self.assertEqual(self.chat(chat_id)["title"], "Yeni ad")
        self.assertEqual(self.request("POST", "/api/delete", {"chat": chat_id}).status, 200)
        self.assertEqual(self.request("GET", f"/api/chats/{chat_id}").status, 404)

    def test_bad_requests(self):
        self.assertEqual(self.ask("  ")[0], 400)
        self.assertEqual(self.ask("x", mode="hepsi")[0], 400)
        self.assertEqual(self.ask("x", mode=["internet"])[0], 400)
        for think in ("?", ["off"], {}, None):
            self.assertEqual(self.ask("x", think=think)[0], 400, think)
        self.assertEqual(self.ask("x", files=["a.txt"])[0], 400)
        self.assertEqual(self.ask("x", chat="../x")[0], 404)
        self.assertEqual(self.ask("", again=True)[0], 400)
        self.assertEqual(self.ask("x", files=[{"name": "a.xlsx", "data": "UEs="}])[0], 400)
        self.assertEqual(self.ask("x", files=[{"name": "a.txt", "data": "%%"}])[0], 400)
        self.assertEqual(self.request("POST", "/api/rename", {"chat": "x", "title": " "}).status, 400)
        self.assertFalse(self.app.busy.locked())

    def broken_model(self):
        good = self.engines.configs["text"]["url"]
        self.engines.configs["text"]["url"] = "http://127.0.0.1:9"
        self.addCleanup(self.engines.configs["text"].update, url=good)

    def test_a_failed_answer_is_kept_with_its_reason(self):
        self.ask("ısınma")
        self.broken_model()
        _, events = self.ask("selam")
        self.assertEqual([e["t"] for e in events][-2:], ["error", "end"])
        saved = self.chat(events[0]["id"])["messages"]
        self.assertEqual([m["role"] for m in saved], ["user", "assistant"])
        self.assertIn("koptu", saved[1]["error"])

    def test_writing_again_keeps_the_old_answer_when_it_fails(self):
        _, events = self.ask("selam")
        chat_id = events[0]["id"]
        before = self.chat(chat_id)["messages"]
        self.assertFalse(events[-1]["kept"])
        self.broken_model()
        _, events = self.ask(chat=chat_id, again=True)
        self.assertTrue(events[-1]["kept"])
        self.assertEqual(self.chat(chat_id)["messages"], before)

    def test_tools_that_cannot_open_are_said_and_kept(self):
        def broken():
            raise SystemExit("bozuk ayar")
        self.addCleanup(setattr, self.app, "hubs", self.app.hubs)
        self.app.hubs = {**self.app.hubs, "internet": LazyHub(broken)}
        _, events = self.ask("selam", mode="internet")
        self.assertIn("bozuk ayar", next(e["message"] for e in events if e["t"] == "error"))
        self.assertIn("bozuk ayar", self.chat(events[0]["id"])["messages"][1]["error"])

    def test_an_unexpected_fault_is_said_and_kept(self):
        def broken(*args):
            raise ZeroDivisionError("beklenmedik")
        self.addCleanup(setattr, self.app.engines, "ensure", self.app.engines.ensure)
        self.app.engines.ensure = broken
        _, events = self.ask("selam")
        self.assertEqual([e["t"] for e in events], ["chat", "error", "end"])
        self.assertIn("beklenmedik", self.chat(events[0]["id"])["messages"][1]["error"])
        self.assertIn("ZeroDivisionError", (Path(self.folder.name) / "hata.log").read_text(encoding="utf-8"))
        self.assertFalse(self.app.busy.locked())

    def test_stop_works_while_the_tools_open(self):
        class Program:
            status, last_start = "starting", 0.0

        class Slow(FakeHub):
            def wait(self, timeout):
                time.sleep(timeout)
        self.ask("ısınma")
        slow = Slow()
        slow.servers = {"a": Program()}
        hub = LazyHub(lambda: slow)
        self.addCleanup(setattr, self.app, "hubs", self.app.hubs)
        self.app.hubs = {**self.app.hubs, "internet": hub}
        got = {}
        t = threading.Thread(target=lambda: got.update(r=self.ask("selam", mode="internet")))
        t.start()
        time.sleep(0.7)
        self.assertEqual((hub.ready(), hub.status()), (False, None))
        began = time.monotonic()
        self.request("POST", "/api/stop", {})
        t.join(10)
        self.assertLess(time.monotonic() - began, 3)
        self.assertTrue(got["r"][1][-1]["stopped"])
        Program.status = "ready"                           # the programs went on opening: the next question uses them
        self.assertTrue(hub.ready())
        self.assertIs(hub.get(), slow)

    def test_stop_works_while_the_files_are_read(self):
        prepare = self.app.prepare

        def slow(body):
            self.app.stop()                                # the user presses it before the answer has begun
            return prepare(body)
        self.addCleanup(setattr, self.app, "prepare", prepare)
        self.app.prepare = slow
        _, events = self.ask("selam")
        self.assertTrue(events[-1]["stopped"])

    def test_links_open_in_the_own_browser(self):
        opened = []
        self.addCleanup(setattr, self.app, "browser", self.app.browser)
        self.app.browser = opened.append
        self.assertEqual(self.request("POST", "/api/open", {"url": "https://example.com/a?b=1"}).status, 200)
        for bad in ("file:///C:/Windows/notepad.exe", "ms-settings:", 5, None,
                    "C:\\Windows\\notepad.exe", "javascript:1", "https:", "https://a\nb"):
            self.assertEqual(self.request("POST", "/api/open", {"url": bad}).status, 400, bad)
        self.assertEqual(opened, ["https://example.com/a?b=1"])

    def test_the_last_question_can_be_changed(self):
        text = base64.b64encode(b"liste").decode()
        _, events = self.ask("birinci")
        chat_id = events[0]["id"]
        self.ask("yanlış", chat=chat_id, files=[{"name": "a.txt", "data": text}])
        self.assertEqual(self.ask("  ", chat=chat_id, edit=True, files=["a"])[0], 400)
        self.assertEqual(len(self.chat(chat_id)["messages"]), 4)
        self.assertEqual(self.ask("doğru", chat=chat_id, edit=True)[0], 200)
        saved = self.chat(chat_id)["messages"]
        self.assertEqual([m["text"] for m in saved if m["role"] == "user"], ["birinci", "doğru"])
        self.assertEqual([a["name"] for a in saved[2]["attachments"]], ["a.txt"])
        self.assertEqual(self.ask("x", edit=True)[0], 400)

    def test_search_looks_inside_the_chats(self):
        _, events = self.ask("IŞIKLI bahçe planı")
        find = lambda q: json.loads(self.request("POST", "/api/find", {"q": q}).read())      # noqa: E731
        self.assertEqual(find("ışıklı BAHÇE"), [events[0]["id"]])
        self.assertEqual((find("böyle bir şey yok"), find(" ")), ([], []))

    def test_own_wishes_are_saved(self):
        self.addCleanup(self.app.store.set_note, "")
        self.assertEqual(json.loads(self.request("GET", "/api/note").read()), {"text": ""})
        self.assertEqual(self.request("POST", "/api/note", {"text": " Kısa yaz. "}).status, 200)
        self.assertEqual(json.loads(self.request("GET", "/api/note").read()), {"text": "Kısa yaz."})
        self.assertEqual(self.request("POST", "/api/note", {"text": "x" * 5000}).status, 400)
        self.assertEqual(self.request("POST", "/api/note", {"text": 5}).status, 400)
        self.ask("selam")
        self.assertEqual(self.app.store.note(), "Kısa yaz.")

    def test_a_tool_program_that_failed_is_tried_again(self):
        class Server:
            status, last_start, starts = "failed", -1000.0, 0

            def start(self):
                self.starts += 1
        hub, bad, good = FakeHub(), Server(), Server()
        good.status = "ready"
        hub.servers = {"a": bad, "b": good}
        lazy = LazyHub(lambda: hub)
        lazy.get()
        self.assertEqual(bad.starts, 0)                    # it has only just been tried
        lazy.get()
        end = time.monotonic() + 5
        while not bad.starts and time.monotonic() < end:
            time.sleep(0.01)
        self.assertEqual((bad.starts, good.starts), (1, 0))
        bad.last_start = time.monotonic()
        lazy.get()
        time.sleep(0.05)
        self.assertEqual(bad.starts, 1)

    def test_internet_and_files_work_together(self):
        web, folder = len(self.hub.calls), len(self.folder_hub.calls)
        _, events = self.ask("ara: hava", mode="internet files")
        chat_id = events[0]["id"]
        self.assertEqual(events[0]["used"], "internet files")
        _, events = self.ask("dosya: not.txt", chat=chat_id, mode="internet files")
        self.assertEqual([e["ok"] for e in events if e["t"] == "tool_done"], [True])
        self.assertEqual((len(self.hub.calls), len(self.folder_hub.calls)), (web + 1, folder + 1))
        self.assertEqual(self.folder_hub.calls[-1], ("files__read_file", {"path": "not.txt"}))
        self.assertFalse(self.hub.closed or self.folder_hub.closed)

    def test_a_chat_remembers_all_it_could_reach(self):
        _, events = self.ask("selam", mode="computer")
        chat_id = events[0]["id"]
        for mode, used in (("files", "files computer"), ("off", "files computer"), ("internet", "internet files computer"),
                           ("chrome", EVERY), ("internet", EVERY)):
            status, events = self.ask("devam", chat=chat_id, mode=mode)
            self.assertEqual((status, events[0]["used"], self.app.store.load(chat_id)["used"]), (200, used, used))

    def test_an_older_chat_that_used_both(self):
        _, events = self.ask("selam", mode="both")                # the older name of internet and folder
        chat = self.app.store.load(events[0]["id"])
        self.assertEqual(chat["used"], "internet files")
        self.app.store.save({**chat, "used": "both"})
        self.assertEqual(self.chat(chat["id"])["used"], "internet files")
        _, events = self.ask("selam", chat=chat["id"], mode="chrome")
        self.assertEqual(events[0]["used"], "internet files chrome")

    def test_what_is_not_a_permission_is_refused(self):
        for bad in ("", "internet internet", "internet off", "internet  files", "windows", "computer,chrome", ["internet"], 5):
            self.assertEqual(self.ask("x", mode=bad)[0], 400, bad)

    def test_only_the_chosen_permission_is_open(self):
        web, folder = len(self.hub.calls), len(self.folder_hub.calls)
        self.ask("ara: x", mode="files")                       # the model takes the first tool it is given
        self.assertEqual((len(self.hub.calls), len(self.folder_hub.calls)), (web, folder + 1))

    def plan(self, *steps):
        """The model calls these tools one after the other, then it is done."""
        old = agent.stream
        self.addCleanup(setattr, agent, "stream", old)
        left, asked = list(steps), []

        def stream(cfg, key, body, cancel):
            asked.append({**body, "budget": cfg["budget_chars"]})
            if left:
                name, args = left.pop(0)
                call = {"index": 0, "id": f"c{len(left)}", "function": {"name": name, "arguments": json.dumps(args)}}
                yield {"choices": [{"delta": {"tool_calls": [call]}, "finish_reason": "tool_calls"}]}
            else:
                yield {"choices": [{"delta": {"content": "bitti"}, "finish_reason": "stop"}]}
        agent.stream = stream
        return asked

    def test_everything_together_in_one_answer(self):
        hubs = (self.hub, self.folder_hub, self.chrome, self.desktop)
        before = [len(h.calls) for h in hubs]
        asked = self.plan(("search__web_search_exa", {"query": "hava"}), ("files__read_file", {"path": "a.txt"}),
                          ("chrome__browser_navigate", {"url": "https://example.com/"}), (computer.LOOK, {}))
        made = self.pointers()
        _, events = self.ask("hepsi", mode="computer chrome files internet")      # the order does not matter
        self.assertEqual(events[0]["used"], EVERY)
        self.assertEqual([e["ok"] for e in events if e["t"] == "tool_done"], [True] * 4)
        self.assertEqual([len(h.calls) for h in hubs], [n + 1 for n in before])
        self.assertEqual([e["step"]["label"] for e in events if e["t"] == "tool"],
                         ["Web'de arıyor", "Dosyalara bakıyor", "Sayfayı açıyor", "Ekrana bakıyor"])
        self.assertEqual([bool(e.get("wait")) for e in events if e["t"] == "tool"], [False, False, True, False])
        self.assertEqual((len(made), made[0].closed), (1, True))
        self.assertEqual({t["function"]["name"] for t in asked[0]["tools"]},
                         {"search__web_search_exa", "files__read_file", "chrome__browser_navigate", computer.LOOK})
        self.assertFalse(any(h.closed for h in hubs))

    def test_a_stop_closes_only_the_program_that_moves_the_mouse(self):
        killed = []
        self.addCleanup(setattr, computer, "kill_now", computer.kill_now)
        computer.kill_now = killed.append
        self.addCleanup(setattr, self.desktop, "closed", False)
        made = self.pointers()
        got = {}
        t = threading.Thread(target=lambda: got.update(r=self.ask("yavaş", mode=EVERY)))
        t.start()
        self.wait_for(lambda: made)
        time.sleep(0.3)
        made[0].on_escape()                                       # the Esc key
        t.join(10)
        self.assertTrue(got["r"][1][-1]["stopped"])
        self.assertEqual(killed, [self.desktop])
        self.assertEqual([h.closed for h in (self.hub, self.folder_hub, self.chrome, self.desktop)], [False, False, False, True])

    def test_the_descriptions_of_the_tools_take_room_from_the_chat(self):
        asked = self.plan()
        self.ask("x")
        self.ask("x", mode="internet")
        self.addCleanup(setattr, self.hub, "openai_tools", self.hub.openai_tools)
        tool = self.hub.openai_tools()[0]
        for size in (20000, 500000):
            big = {**tool, "function": {**tool["function"], "description": "x" * size}}
            self.hub.openai_tools = lambda big=big: [big]
            self.ask("x", mode="internet")
        plain, small, large, huge = (a["budget"] for a in asked)
        self.assertEqual(plain, 50000)
        self.assertTrue(49000 < small < 50000)
        self.assertTrue(37000 < large < 38000)
        self.assertEqual(huge, 12500)                             # never nothing

    def pointers(self):
        made = []
        self.addCleanup(setattr, type(self), "make_pointer", FakePointer)
        type(self).make_pointer = staticmethod(lambda stop: made.append(FakePointer(stop)) or made[-1])
        return made

    def test_chrome_needs_its_extension(self):
        self.addCleanup(setattr, self.app, "needs", {})
        extension = Path(self.folder.name) / "eklenti"
        self.app.needs = {"chrome": str(extension)}
        status, error = self.ask("ara: https://example.com/", mode="chrome")
        self.assertEqual(status, 409)
        self.assertIn("Playwright Extension", error["error"])
        self.assertEqual(self.ask("x", mode=EVERY)[0], 409)
        self.assertEqual((self.chrome.calls, self.app.state()["missing"]), ([], ["chrome"]))
        extension.mkdir()
        self.assertEqual(self.app.state()["missing"], [])
        _, events = self.ask("ara: https://example.com/", mode="chrome")
        self.assertEqual(self.chrome.calls, [("chrome__browser_navigate", {"url": "https://example.com/"})])
        self.assertEqual(events[0]["used"], "chrome")

    def test_every_chosen_permission_must_be_installed(self):
        hubs = self.app.hubs
        self.addCleanup(setattr, self.app, "hubs", hubs)
        self.app.hubs = {"internet": hubs["internet"]}
        self.assertEqual(self.ask("x", mode="internet files")[0], 400)
        self.assertEqual(self.app.state()["modes"], ["off", "internet"])

    def test_computer_mode(self):
        made = self.pointers()
        _, events = self.ask("ara: bak", mode="computer")
        self.assertIn("Kaydet", str(self.desktop.result))
        self.assertEqual([e["step"]["label"] for e in events if e["t"] == "tool"], ["Ekrana bakıyor"])
        self.assertTrue(made[0].closed)
        saved = self.app.store.load(events[0]["id"])
        self.assertNotIn("Kaydet", json.dumps(saved["messages"][1]["trace"], ensure_ascii=False))

    def test_connected_tools_are_listed_and_really_tried(self):
        opened = []

        def make(ok=True):
            opened.append(FakeHub("search__web_search_exa", ok=ok))
            return opened[-1]

        def broken():
            raise SystemExit("bozuk ayar")
        hubs = self.app.hubs
        self.addCleanup(setattr, self.app, "hubs", hubs)
        self.app.hubs = {"internet": LazyHub(make, ["search", "gemini"]), "files": LazyHub(lambda: make(ok=False), ["search"]),
                         "computer": LazyHub(broken, ["computer"])}

        def states(method, body=None):
            groups = json.loads(self.request(method, "/api/tools", body).read())
            return {g["mode"]: [s["state"] for s in g["servers"]] for g in groups}
        self.assertEqual(states("GET"), {"internet": ["off", "off"], "files": ["off"], "computer": ["off"]})
        self.assertEqual(opened, [])                       # looking at the list starts nothing
        self.assertEqual(states("POST", {}), {"internet": ["ready", "failed"], "files": ["failed"], "computer": ["failed"]})
        self.assertEqual([h.closed for h in opened], [True, True])
        self.app.hubs["internet"].get()
        self.assertEqual(states("GET")["internet"], ["ready", "failed"])
        states("POST", {})
        self.assertFalse(self.app.hubs["internet"].get().closed)        # a running answer keeps its tools
        self.addCleanup(setattr, self.app, "needs", {})
        self.app.needs = {"computer": "C:/yok/boyle/bir/klasor"}
        self.assertEqual((states("GET")["computer"], states("POST", {})["computer"]), (["missing"], ["missing"]))

    def test_no_pointer_means_no_computer(self):
        def broken(stop):
            raise RuntimeError("açılamadı")
        self.addCleanup(setattr, type(self), "make_pointer", FakePointer)
        type(self).make_pointer = staticmethod(broken)
        before = len(self.desktop.calls)
        _, events = self.ask("ara: bak", mode="computer")
        self.assertEqual([e["t"] for e in events[-2:]], ["error", "end"])
        self.assertEqual(len(self.desktop.calls), before)

    def test_closed_internet_means_no_tools(self):
        before = len(self.hub.calls)
        _, events = self.ask("ara: hava")
        self.assertEqual(len(self.hub.calls), before)
        self.assertNotIn("tool", [e["t"] for e in events])

    def test_tool_texts_stay_out_of_the_page(self):
        _, events = self.ask("ara: hava", mode="internet")
        self.assertNotIn("trace", self.chat(events[0]["id"])["messages"][1])

    def test_file_and_picture(self):
        text = base64.b64encode("gizli içerik".encode()).decode()
        _, events = self.ask("özetle", files=[{"name": "C:\\a\\not.txt", "data": text}])
        shown = events[0]["message"]["attachments"][0]
        self.assertEqual(shown, {"kind": "text", "name": "not.txt"})
        self.assertIn("gizli içerik", "".join(e.get("d", "") for e in events))
        _, events = self.ask("", files=[{"name": "r.png", "data": base64.b64encode(picture()).decode()}])
        self.assertIn("Resim görüldü: 1", "".join(e.get("d", "") for e in events))
        self.assertEqual(self.engines.kind, "vision")
        name = events[0]["message"]["attachments"][0]["file"]
        self.assertEqual(self.request("GET", f"/pictures/{name}").getheader("Content-Type"), "image/jpeg")
        self.ask("selam")
        self.assertEqual(self.engines.kind, "text")

    def test_one_at_a_time_and_stop(self):
        got = {}
        t = threading.Thread(target=lambda: got.update(r=self.ask("yavaş")))
        t.start()
        end = time.monotonic() + 15
        while self.app.running["cancel"] is None or self.app.engines.status()["state"] != "ready":
            self.assertLess(time.monotonic(), end)
            time.sleep(0.05)
        time.sleep(0.6)
        self.assertEqual(self.ask("başka")[0], 409)
        self.request("POST", "/api/stop", {})
        t.join(10)
        events = got["r"][1]
        self.assertTrue(events[-1]["stopped"])
        saved = self.chat(events[0]["id"])["messages"][1]
        self.assertTrue(saved["stopped"] and saved["text"].startswith("parça0"))

    def test_closing_the_window_stops_the_answer(self):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        c.request("POST", "/api/ask", json.dumps({"text": "yavaş"}), {
            "Content-Type": "application/json", "Cookie": f"sohbet={self.app.token}"})
        r = c.getresponse()
        r.readline()
        r.close()
        c.close()
        end = time.monotonic() + 10
        while self.app.busy.locked():
            self.assertLess(time.monotonic(), end, "the answer kept running")
            time.sleep(0.05)

    def test_deleted_chat_stays_deleted_while_answering(self):
        got = {}
        t = threading.Thread(target=lambda: got.update(r=self.ask("yavaş")))
        t.start()
        end = time.monotonic() + 15
        while self.app.running["chat"] is None:
            self.assertLess(time.monotonic(), end)
            time.sleep(0.02)
        chat_id = self.app.running["chat"]
        self.assertEqual(self.request("POST", "/api/delete", {"chat": chat_id}).status, 200)
        t.join(10)
        self.assertEqual(self.request("GET", f"/api/chats/{chat_id}").status, 404)


class Pictures(Served):
    def painter(self):
        root = Path(self.folder.name)
        painter = Painter({"command": [sys.executable, str(ROOT / "tests" / "fake_sd.py"), "--steps", "8"],
                           "edit": [sys.executable, str(ROOT / "tests" / "fake_sd.py"), "--steps", "4"],
                           "folder": str(root / "cizim"), "log": str(root / "cizim.log")}, self.app.engines, self.app.store)
        self.addCleanup(setattr, self.app, "painter", None)
        self.app.painter = painter

    def test_a_picture_is_drawn_without_any_permission(self):
        self.assertFalse(self.app.state()["draws"])
        self.painter()
        self.assertTrue(self.app.state()["draws"])
        _, events = self.ask("çiz: mavi kedi")
        kinds = [e["t"] for e in events]
        done = next(e for e in events if e["t"] == "tool_done")
        self.assertTrue(done["ok"])
        self.assertEqual(self.request("GET", f"/pictures/{done['picture']}").status, 200)
        self.assertIn("progress", kinds)
        self.assertNotIn("status", kinds[kinds.index("tool_done"):])       # nobody waits for the chat model
        answer = self.chat(events[0]["id"])["messages"][1]
        self.assertEqual(answer["text"], "Bir resim çizdim.")
        self.assertEqual((answer["steps"][0]["detail"], answer["steps"][0]["picture"]), ("mavi kedi", done["picture"]))
        self.wait_for(lambda: self.app.state()["state"] == "ready")        # it opens in the background
        _, events = self.ask("sonra", chat=events[0]["id"])
        self.assertIn("(6 mesaj)", self.chat(events[0]["id"])["messages"][3]["text"])

    def test_the_model_goes_on_when_something_is_left(self):
        self.painter()
        _, events = self.ask("çiz: kedi devam")
        kinds = [e["t"] for e in events]
        self.assertIn("Model açılıyor", " ".join(e["text"] for e in events[kinds.index("tool_done"):] if e["t"] == "status"))
        self.assertIn("Araç dedi ki", self.chat(events[0]["id"])["messages"][1]["text"])

    def redraw(self, chat, picture, shape="wide"):
        r = self.request("POST", "/api/redraw", {"chat": chat["id"], "picture": picture, "shape": shape})
        raw = r.read().decode()
        return [json.loads(x) for x in raw.splitlines()] if r.status == 200 else r.status

    def test_a_picture_is_drawn_once_more(self):
        self.painter()
        _, events = self.ask("çiz: mavi kedi")
        chat = self.chat(events[0]["id"])
        first = chat["messages"][1]["steps"][0]["picture"]
        began = time.monotonic()
        events = self.redraw(chat, first)                      # at once: the chat model has just begun to open
        self.assertLess(time.monotonic() - began, 8)
        self.assertEqual(events[-1], {"t": "end", "stopped": False})
        step = next(e["step"] for e in events if e["t"] == "drawn")
        self.assertEqual((step["detail"], step["ok"]), ("mavi kedi", True))
        chat = self.chat(chat["id"])
        self.assertEqual([s["picture"] for s in chat["messages"][1]["steps"]], [first, step["picture"]])
        self.assertEqual(chat["messages"][1]["text"], "Bir resim çizdim.")
        for name in (first, step["picture"]):
            self.assertEqual(self.request("GET", f"/pictures/{name}").status, 200)
        self.wait_for(lambda: self.app.state()["state"] == "ready")
        self.assertIn("(8 mesaj)", self.chat(self.ask("bak", chat=chat["id"])[1][0]["id"])["messages"][3]["text"])

    def test_a_redraw_that_does_not_work(self):
        self.painter()
        chat = self.chat(self.ask("çiz: kedi")[1][0]["id"])
        first = chat["messages"][1]["steps"][0]["picture"]
        self.assertEqual([self.redraw(chat, first, "round"), self.redraw(chat, None), self.redraw({"id": "yok"}, first),
                          self.redraw(self.chat(self.ask("selam")[1][0]["id"]), first)], [400, 404, 404, 404])
        painter = self.app.painter
        self.addCleanup(setattr, painter, "draw", painter.draw)
        draw, painter.draw = painter.draw, lambda args, *rest: draw({**args, "prompt": "broken"}, *rest)
        self.assertIn("çizilemedi", self.redraw(chat, first)[-2]["message"])
        self.assertEqual(len(self.chat(chat["id"])["messages"][1]["steps"]), 1)

        painter.draw = lambda args, *rest: draw({**args, "prompt": "slow"}, *rest)
        got = {}
        t = threading.Thread(target=lambda: got.update(r=self.redraw(chat, first)))
        t.start()
        self.wait_for(lambda: self.app.state()["running"] == chat["id"] and self.app.state()["state"] == "drawing")
        self.assertEqual(self.request("POST", "/api/ask", {"text": "a"}).status, 409)
        self.request("POST", "/api/stop", {})
        t.join(10)
        self.assertEqual(got["r"][-1], {"t": "end", "stopped": True})
        self.assertFalse([e for e in got["r"] if e["t"] == "error"])

        def gone(args, *rest):
            self.app.store.delete(chat["id"])
            got["kept"] = draw(args, *rest)
            return got["kept"]
        painter.draw = gone
        self.redraw(chat, first)
        self.assertEqual(self.request("GET", f"/pictures/{got['kept']['picture']}").status, 404)
        self.app.painter = None
        self.assertEqual(self.redraw(chat, first), 400)

    def test_a_photo_is_changed_and_changed_again(self):
        self.assertFalse(self.app.state()["edits"])
        self.painter()
        self.assertTrue(self.app.state()["edits"])
        out = io.BytesIO()
        Image.new("RGB", (900, 600), "red").save(out, "PNG")
        photo = {"name": "araba.png", "data": base64.b64encode(out.getvalue()).decode()}
        _, events = self.ask("düzenle: make it blue", files=[photo])
        chat = self.chat(events[0]["id"])
        mine = chat["messages"][0]["attachments"][0]["file"]
        done = next(e for e in events if e["t"] == "tool_done")
        self.assertEqual((done["ok"], done["source"]), (True, mine))
        step = chat["messages"][1]["steps"][0]
        self.assertEqual((step["label"], step["source"], chat["messages"][1]["text"]),
                         ("Resmi değiştiriyor", mine, "Resmi değiştirdim."))
        events = self.redraw(chat, step["picture"], "same")
        again = next(e["step"] for e in events if e["t"] == "drawn")
        self.assertEqual(again["source"], mine)
        self.assertEqual(len(self.chat(chat["id"])["messages"][1]["steps"]), 2)
        _, events = self.ask("düzenle: make it green", chat=chat["id"])          # the last picture
        self.assertEqual(next(e for e in events if e["t"] == "tool_done")["source"], again["picture"])
        _, events = self.ask("düzenle: make it green no 1", chat=chat["id"])
        self.assertEqual(next(e for e in events if e["t"] == "tool_done")["source"], mine)
        self.assertEqual(self.request("GET", f"/pictures/{mine}").status, 200)
        self.app.painter.edit_command = []                                      # the second model was deleted
        self.assertEqual(self.redraw(chat, step["picture"], "same"), 404)

    def test_the_model_comes_back_after_a_stop_while_drawing(self):
        self.painter()
        got = {}
        t = threading.Thread(target=lambda: got.update(r=self.ask("çiz: slow")))
        t.start()
        self.wait_for(lambda: self.app.state()["state"] == "drawing")
        time.sleep(0.3)
        self.request("POST", "/api/stop", {})
        t.join(10)
        self.assertTrue(got["r"][1][-1]["stopped"])
        self.assertFalse([e for e in got["r"][1] if e["t"] == "error"])
        self.wait_for(lambda: self.app.state()["state"] == "ready")

    def test_drawing_is_there_with_every_permission(self):
        self.painter()
        seen = []
        self.addCleanup(setattr, agent, "answer", agent.answer)

        def look(messages, cfg, key, tools, *rest):
            seen.append([t["function"]["name"] for t in tools.openai_tools()])
            return agent.blank()
        agent.answer = look
        for mode in ("off", "internet", "computer", "chrome", EVERY):
            self.ask("selam", mode=mode)
        self.assertEqual([TOOL in names for names in seen], [True] * 5)

    def test_a_picture_is_drawn_while_everything_is_on(self):
        self.painter()
        _, events = self.ask("çiz: kedi", mode=EVERY)
        self.assertTrue(next(e for e in events if e["t"] == "tool_done")["picture"])
        self.assertEqual(self.chat(events[0]["id"])["messages"][1]["text"], "Bir resim çizdim.")

    def test_a_model_that_does_not_come_back_is_said(self):
        self.painter()
        rest = self.app.engines.rest

        def broken():
            rest()
            self.app.engines.configs = {**configs, "text": {**configs["text"], "command": ["yok.exe"]}}
        configs = self.app.engines.configs
        self.addCleanup(setattr, self.app.engines, "configs", configs)
        self.addCleanup(self.app.engines.__dict__.pop, "rest", None)
        self.app.engines.rest = broken
        _, events = self.ask("çiz: kedi devam")
        self.assertIn("başlatılamadı", next(e["message"] for e in events if e["t"] == "error"))
        self.assertTrue(self.chat(events[0]["id"])["messages"][1]["steps"][0]["picture"])      # the picture stays


class Engine(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.folder = folder.name

    def engines(self, **configs):
        e = Engines(configs)
        self.addCleanup(e.close)
        return e

    def test_switch_closes_the_other_one(self):
        e = self.engines(text=engine_config(self.folder), vision=engine_config(self.folder))
        e.ensure("text")
        first = e.proc
        e.ensure("text")
        self.assertIs(e.proc, first)
        e.ensure("vision")
        self.assertIsNotNone(first.poll())
        last = e.proc
        e.close()
        self.assertIsNotNone(last.poll())
        with self.assertRaises(EngineError):
            e.ensure("text")

    def test_crash_is_noticed_and_repaired(self):
        e = self.engines(text=engine_config(self.folder))
        e.ensure("text")
        e.proc.kill()
        e.proc.wait()
        self.assertEqual(e.status()["state"], "failed")
        e.ensure("text")
        self.assertEqual(e.status()["state"], "ready")

    def test_failures_explain_themselves(self):
        e = self.engines(text=engine_config(self.folder, command=[sys.executable, "-c", "raise SystemExit(3)"]),
                         vision=engine_config(self.folder, command=["C:/yok/yok.exe"]))
        with self.assertRaisesRegex(EngineError, "açılamadı"):
            e.ensure("text")
        with self.assertRaisesRegex(EngineError, "başlatılamadı"):
            e.ensure("vision")

    def test_foreign_program_on_the_port(self):
        other = fake_engine.serve()
        threading.Thread(target=other.serve_forever, daemon=True).start()
        self.addCleanup(other.server_close)
        self.addCleanup(other.shutdown)
        e = self.engines(text=engine_config(self.folder, port=other.server_address[1]))
        with self.assertRaisesRegex(EngineError, "dolu"):
            e.ensure("text")

    def test_waiting_can_be_cancelled(self):
        e = self.engines(text=engine_config(self.folder, command=[sys.executable, "-c", "import time; time.sleep(60)"]))
        began = time.monotonic()
        with self.assertRaisesRegex(EngineError, "Durduruldu"):
            e.ensure("text", cancelled=lambda: time.monotonic() - began > 0.5)
        self.assertLess(time.monotonic() - began, 10)
