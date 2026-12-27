"""Computer mode: the desktop tools, with the visible pointer in front of every action and an immediate stop."""
from __future__ import annotations

import ctypes
import json
import os
import re
import subprocess
import sys
import threading
from pathlib import Path

OWN = "computer__"                                     # how the names of the desktop tools start
LOOK = OWN + "Snapshot"
ROUNDS = 40
SCREEN_CHARS = 16000
SCREEN_SHARE = 0.6                                     # part of the model's memory that screen texts may fill
OLD_SCREEN = "[Eski ekran görüntüsü, artık geçerli değil. Güncel durum için Snapshot kullan.]"
LABELS = {"Snapshot": "Ekrana bakıyor", "Click": "Tıklıyor", "Type": "Yazıyor", "Scroll": "Kaydırıyor",
          "Move": "Fareyi götürüyor", "Shortcut": "Tuşa basıyor", "Wait": "Bekliyor", "App": "Uygulamaya geçiyor",
          "Clipboard": "Panoyu kullanıyor"}
ELEMENT = re.compile(r'^([^\w("\n]*)\((-?\d+),(-?\d+)\)(.*)$', re.M)
NAME = re.compile(r'"(.*?)"(?=  \[|\s*$)')
TARGET = {"type": "string", "description":
          'The name of the element and then its number, both as in the last Snapshot, for example "Kaydet #12"'}
SKIPPED = "error: not done, because the step before it failed. Look at the screen and go on from there."
PLACES = {"loc": "target", "from_loc": "from_target"}  # argument of the desktop program: argument the model sees
ABOUT = {
    "Click": "Clicks an element of the last Snapshot. button: left, right (menu) or middle. clicks: 0 = only point at it, "
             "1 = click, 2 = double click (open).",
    "Type": "Clicks an element of the last Snapshot and types text into it. clear=true removes the old text first. "
            "press_enter=true presses Enter afterwards. caret_position: start, end or idle.",
    "Scroll": "Scrolls at an element of the last Snapshot, or where the mouse is when target is left out. wheel_times: 1 is "
              "about 3-5 lines.",
    "Move": "Moves the mouse to an element of the last Snapshot. drag=true drags to it, from from_target or from where the "
            "mouse is.",
    "Snapshot": "Reads the screen as text: open windows and every button, field, link and menu with its number. Always call "
                "it first and again after the screen has changed; the numbers are new each time. use_dom=true reads the web "
                "page in the browser instead of the browser's own buttons.",
}


def number(screen: str) -> tuple[str, dict[int, tuple[tuple[int, int], str]]]:
    """Gives every element a number in place of its coordinates. The model mixes up coordinates that look alike
    and then presses the button next to the right one. The number stands behind the name, because
    the model picks a wrong number too when it has to write the number first."""
    found = {}

    def mark(m) -> str:
        name = NAME.search(m[4])
        found[len(found) + 1] = ((int(m[2]), int(m[3])), " ".join(name[1].split()) if name else "")
        end = name.end() if name else len(m[4].rstrip())
        return f"{m[1]}{m[4][:end].strip()} #{len(found)}{m[4][end:]}"

    return ELEMENT.sub(mark, screen), found


def same(said: str, name: str) -> bool:
    said, name = said.casefold().rstrip(".… "), name.casefold().rstrip(".… ")
    return said == name or said.endswith(" " + name) or (len(said) > 2 and name.startswith(said))


def tidy(messages: list[dict], limit: int) -> list[dict]:
    """Only when the screens grow too long: all but the last two become a short note. Not after every look, because
    every change of older text makes the model read the whole conversation again."""
    looks = [i for i, m in enumerate(messages) if m.get("name") == LOOK and m["content"] != OLD_SCREEN]
    if sum(len(messages[i]["content"]) for i in looks) <= limit:
        return messages
    old = set(looks[:-2])
    return [{**m, "content": OLD_SCREEN} if i in old else m for i, m in enumerate(messages)]


def forget_screens(messages: list[dict]) -> list[dict]:
    """For the saved chat: what was on the screen is of no use later and stays off the disk."""
    return [{**m, "content": OLD_SCREEN} if m.get("name") == LOOK else m for m in messages]


class Pointer:
    """The pointer program. Without it computer mode does not start: the user must see it work and have Esc."""

    def __init__(self, on_escape, command: list[str] | None = None):
        self._arrived, self._ready, self._ended = threading.Event(), threading.Event(), False
        self.proc = subprocess.Popen(command or [sys.executable, "-X", "utf8", str(Path(__file__).with_name("pointer.py"))],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                     encoding="utf-8", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self._on_escape = on_escape
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()
        if not self._ready.wait(10) or self._ended:
            self.close()
            raise RuntimeError("Ekrandaki işaretçi açılamadı.")

    def _read(self) -> None:
        for line in self.proc.stdout:
            word = line.strip()
            if word == "ready":
                self._ready.set()
            elif word == "at":
                self._arrived.set()
            elif word == "esc":
                self._on_escape()
        self._ended = True
        self._ready.set()
        self._arrived.set()

    def alive(self) -> bool:
        return not self._ended

    def show(self, text: str, place=None, press: bool = False) -> None:
        """Returns when the pointer has arrived."""
        order = {"text": text, "press": press}
        if place:
            order.update(x=place[0], y=place[1])
        self._arrived.clear()
        try:
            self.proc.stdin.write(json.dumps(order) + "\n")
            self.proc.stdin.flush()
        except (OSError, ValueError):
            return
        self._arrived.wait(2)

    def close(self) -> None:
        try:
            self.proc.stdin.close()
            self.proc.wait(2)
        except (OSError, subprocess.TimeoutExpired):
            self.proc.kill()
            self.proc.wait(5)
        self._reader.join(5)
        self.proc.stdout.close()


class ComputerTools:
    """The tool hub as the agent sees it, with the pointer going first. Other tools in the same hub go straight through."""

    def __init__(self, hub, pointer):
        self.hub, self.pointer, self.found = hub, pointer, {}

    def openai_tools(self) -> list[dict]:
        tools = []
        for t in self.hub.openai_tools():
            f = t["function"]
            if not f["name"].startswith(OWN):
                tools.append(t)
                continue
            schema = dict(f.get("parameters") or {})
            if "properties" in schema:
                schema["properties"] = {PLACES.get(k, k): TARGET if k in PLACES else v for k, v in schema["properties"].items()}
            about = ABOUT.get(f["name"].split("__", 1)[-1], f.get("description", ""))
            tools.append({**t, "function": {**f, "description": about, "parameters": schema}})
        return tools

    def find(self, target) -> tuple[tuple[int, int], str]:
        """The place and name of "Kaydet #12". Both must fit: a slip becomes an error, not a wrong click."""
        m = re.match(r'(.*?)\s*#\s*(\d+)\W*$', str(target), re.S)
        said, no = (m[1], int(m[2])) if m else (str(target), None)
        quoted = NAME.search(said)
        said = " ".join((quoted[1] if quoted else said).split()).strip('"')
        right = [n for n, (_, name) in self.found.items() if said and name.casefold() == said.casefold()]
        if no is None and len(right) == 1:
            no = right[0]
        hint = f'"{said[:80]}" is {" or ".join(f"#{n}" for n in right[:5])}' if right else "Take a new Snapshot"
        if no not in self.found:
            raise ValueError(f'"{str(target)[:80]}" is not an element of the last Snapshot, write name and number. {hint}')
        place, name = self.found[no]
        if name and not said:
            raise ValueError(f'write the name too: "{name} #{no}" if that is the one you mean')
        if name and not same(said, name):
            raise ValueError(f'#{no} is "{name}", not "{said[:80]}". {hint}')
        return place, name

    def describe(self, name: str, args: dict) -> dict:
        tool = name.split("__", 1)[-1]
        label = "Sürükleyip bırakıyor" if tool == "Move" and str(args.get("drag")).lower() == "true" else LABELS.get(tool, tool)
        try:
            target = self.find(args["target"])[1]
        except (KeyError, ValueError):
            target = str(args.get("target") or "")
        if tool == "Type":
            detail = f"{args.get('text', '')}" + (f" ({target})" if target else "")
        elif tool == "Wait":
            detail = f"{args.get('duration', '')} saniye"
        elif tool == "Clipboard":
            detail = "yazıyor" if args.get("mode") == "set" else "okuyor"
        else:
            detail = str(args.get("shortcut") or args.get("name") or target or "")
        return {"label": label, "site": "", "detail": detail[:200]}

    def call(self, name: str, args: dict, cancel=None) -> dict:
        if not name.startswith(OWN):
            return self.hub.call(name, args, cancel)
        if not self.pointer.alive():                   # nobody could see or stop it any more
            return {"ok": False, "text": "error: the pointer on the screen has gone, computer control is closed"}
        places = {}
        try:
            if any(k in args for k in PLACES):
                raise ValueError("coordinates are not accepted, give target")
            for own, seen in PLACES.items():
                if args.get(seen) not in (None, ""):
                    places[own] = self.find(args[seen])[0]
        except ValueError as e:
            return {"ok": False, "text": f"error: {e}. Nothing was done."}
        about = self.describe(name, args)
        tool = name.split("__", 1)[-1]
        short = about["detail"] if tool in ("Click", "Shortcut", "App") else ""
        if "from_loc" in places:
            self.pointer.show(about["label"], places["from_loc"])
        self.pointer.show(": ".join(x for x in (about["label"], short) if x), places.get("loc"), tool in ("Click", "Type"))
        if cancel is not None and cancel.is_set():
            return {"ok": False, "text": "error: stopped by the user"}
        rest = {k: v for k, v in args.items() if k not in PLACES.values()}
        r = self.hub.call(name, {**rest, **{k: list(v) for k, v in places.items()}}, cancel)
        if name == LOOK and r["ok"]:
            text, self.found = number(r["text"])
            r = {**r, "text": text}
        return r


def kill_now(hub) -> None:
    """Ends the desktop program at once, also in the middle of typing, and lets go of keys it was holding."""
    for server in getattr(hub, "servers", {}).values():
        proc = getattr(server.transport, "proc", None)
        if proc is not None and proc.poll() is None:
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, timeout=10,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    release_keys()


def release_keys() -> None:
    if os.name != "nt":
        return
    user32 = ctypes.windll.user32
    for key in (0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0x5B, 0x5C):      # shift, ctrl, alt and Windows, left and right
        if user32.GetAsyncKeyState(key) & 0x8000:
            user32.keybd_event(key, 0, 2, 0)
    if user32.GetAsyncKeyState(1) & 0x8000:
        user32.mouse_event(4, 0, 0, 0, 0)
