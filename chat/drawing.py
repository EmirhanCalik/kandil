"""Draws and changes pictures on this computer with stable-diffusion.cpp. The chat model rests meanwhile: both together do not fit
in the memory of the graphics card. Nothing leaves the computer, so no permission is needed."""
from __future__ import annotations

import copy
import json
import re
import secrets
import subprocess
import threading
import time
from functools import partial
from pathlib import Path

from PIL import Image

import attachments
from engine import _popen

TOOL, EDIT = "draw__picture", "draw__edit"
SAME = "same"                                          # a changed picture keeps the shape it had
SHAPES = {"square": (1024, 1024), "wide": (1344, 768), "tall": (768, 1344)}
LIMIT = 600                                            # seconds for one picture
MAX_SEED = 2**31 - 1
AREA, SIDES = 1024 * 1024, (512, 1792)                 # of a changed picture: what the model was made for
PROGRESS = re.compile(rb"(\d+)/(\d+) - ")
NEVER = re.compile(                                     # a changed picture may show a real person
    r"\b(nud(e|es|ity|ify|ified)|naked(ness)?|undress(ed|ing)?|unclothed|topless|nsfw|porn\w*|sex(y|ual\w*)?|erotic\w*|"
    r"genital\w*|nipples?|lingerie|underwear|bikini|thong|bra|see-through|çıplak\w*)\b|"
    r"\b(without|no|remov(e|es|ed|ing)|tak(e|es|ing) off|strip(ped|ping)?( off)?) ((all|any|the|her|his|their|its) )*(\w+ )?"
    r"(cloth(es|ing)|dress|shirt|blouse|pants|trousers|skirt|swimsuit)\b", re.IGNORECASE)
SPEC = {"type": "function", "function": {
    "name": TOOL,
    "description": ("Draws a picture on this computer and shows it to the user in the chat. Takes about half a minute. Use it "
                    "when the user asks for a picture, drawing, logo, poster or photo, not for charts, tables or code. "
                    "Never draw a minor in a sexual way or a real person naked or in a sexual scene."),
    "parameters": {"type": "object", "required": ["prompt", "title"], "properties": {
        "prompt": {"type": "string", "description": "What the picture shows, in detailed English: subject, setting, style, "
                                                    "light, colours. Put words that must be readable in quotation marks, "
                                                    "in their own language."},
        "title": {"type": "string", "description": "Two to five words in the user's language."},
        "shape": {"type": "string", "enum": list(SHAPES), "description": "Default: square."},
        "seed": {"type": "integer", "description": "Only to change a picture from this chat: its seed, with the old "
                                                   "prompt and the change in it."},
        "caption": {"type": "string", "description": "One short sentence to the user in their language, shown under the "
                                                     "finished picture."},
        "more": {"type": "boolean", "description": "true when the user also asked for something that you have not done yet: "
                                                   "another picture, an explanation, a file. Else the answer ends with this "
                                                   "picture."}}}}}
EDIT_SPEC = {"type": "function", "function": {
    "name": EDIT,
    "description": ("Changes a picture of this chat, one that the user attached or one that you drew, and shows the result "
                    "to the user in the chat. The old picture stays. Use it when the user wants something "
                    "different in a picture: another background, colour, season or style, something added or taken away. "
                    "For a completely new picture use draw__picture. Never make anyone in a picture naked or sexual."),
    "parameters": {"type": "object", "required": ["change", "title"], "properties": {
        "change": {"type": "string", "description": "In English: what to change and into what, then what has to stay as it is, "
                                                    "such as \"Make the car red. Keep everything else the same.\" Put words "
                                                    "that must be readable in quotation marks, in their own language."},
        "title": SPEC["function"]["parameters"]["properties"]["title"],
        "picture": {"type": "integer"},                # its description names the pictures of the chat
        "shape": {"type": "string", "enum": list(SHAPES), "description": "Only when the user wants another shape."},
        "caption": SPEC["function"]["parameters"]["properties"]["caption"],
        "more": SPEC["function"]["parameters"]["properties"]["more"]}}}}
DRAWN = "The picture is drawn (seed {seed})"
SHOWN = DRAWN + (" and the user already sees it in this chat. Do not write a link, a file name or the seed. Say in one short "
                 "sentence what you drew and go on with what is still open.")
AGAIN = DRAWN + " once more, because the user pressed the button for it. The user sees both pictures."


class Painter:
    def __init__(self, cfg: dict, engines, store, start=_popen):
        self.command, self.folder, self.log = cfg["command"], Path(cfg["folder"]), Path(cfg["log"])
        self.edit_command = cfg.get("edit") or []
        self.engines, self.store, self._start = engines, store, start

    def ready(self) -> bool:
        """The program and its models are there."""
        return _all_there(self.command)

    def edits(self) -> bool:
        return bool(self.edit_command) and _all_there(self.edit_command)

    def draw(self, args: dict, cancel, note) -> dict:
        size = SHAPES.get(str(args.get("shape")), SHAPES["square"])
        return self._make(self.command, args.get("prompt"), size, args, cancel, note)

    def edit(self, args: dict, source: str, cancel, note) -> dict:
        """`source` is the stored picture to change. It stays as it is."""
        change = str(args.get("change") or "")
        if NEVER.search(change):
            return _failed("error: refused, this program does not make people in pictures naked or sexual. Tell the user.")
        try:
            path = self.store.picture(source)
            with Image.open(path) as im:
                size = SHAPES.get(str(args.get("shape"))) or fitting(*im.size)
        except (KeyError, OSError):
            return _failed("error: that picture is gone")
        result = self._make([*self.edit_command, "-r", str(path)], change, size, args, cancel, note, "Resmi değiştiriyor")
        return {**result, "source": source} if result["ok"] else result

    def _make(self, command: list[str], prompt, size: tuple[int, int], args: dict, cancel, note, doing="Çiziyor") -> dict:
        prompt = " ".join(re.sub(r"[<>\x00]", " ", str(prompt or "")).split())[:4000]              # <...> loads files
        if not prompt:
            return _failed("error: the description is empty")
        width, height = size
        steps = int(command[command.index("--steps") + 1])
        seed = args.get("seed")
        if not isinstance(seed, int) or isinstance(seed, bool) or not 0 <= seed <= MAX_SEED:
            seed = secrets.randbelow(MAX_SEED)
        self.folder.mkdir(parents=True, exist_ok=True)
        out = self.folder / f"{secrets.token_hex(8)}.png"
        note("Çizim modeli açılıyor")
        self.engines.rest()
        try:
            problem = self._run([*command, "-p", prompt, "-W", str(width), "-H", str(height), "-s", str(seed),
                                 "-o", str(out)], cancel, partial(self._listen, steps, doing, note))
            if problem:
                return _failed(problem)
            picture = attachments.read(out.name, out.read_bytes())
            file = self.store.add_picture(picture["data"], picture["ext"])
        except (OSError, attachments.BadFile) as e:
            return _failed(f"error: the picture could not be drawn: {e}")
        finally:
            out.unlink(missing_ok=True)
        caption = " ".join(str(args.get("caption") or "").split())[:300] or "Resim hazır."
        return {"ok": True, "text": SHOWN.format(seed=seed), "picture": file, "seed": seed,
                "closing": None if args.get("more") in (True, "true") else caption, "caption": caption}

    def _run(self, command: list[str], cancel, listen) -> str:
        """Empty when it went well, else what the model is told."""
        proc = self._start(command, cwd=str(self.folder), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        said = bytearray()
        reader = threading.Thread(target=listen, args=(proc.stdout, said), daemon=True)
        reader.start()
        end = time.monotonic() + LIMIT
        problem = ""
        while proc.poll() is None:
            if cancel is not None and cancel.is_set():
                problem = "error: stopped by the user"
            elif time.monotonic() > end:
                problem = f"error: the drawing took longer than {LIMIT // 60} minutes"
            if problem:
                proc.kill()
                break
            time.sleep(0.1)
        proc.wait(20)
        reader.join(5)
        if not problem and proc.returncode:
            self.log.write_bytes(bytes(said[-20000:]))
            problem = "error: the drawing program failed. Tell the user that it did not work and do not try again."
        return problem

    def _listen(self, steps: int, doing: str, note, pipe, said: bytearray) -> None:
        """The program rewrites its progress line without ending it, so this reads pieces, not lines."""
        shown = 0
        with pipe:
            while piece := pipe.read1(4096):
                said += piece
                for step, of in PROGRESS.findall(said[-300:]):
                    if int(of) == steps and int(step) > shown:      # loading the model counts other things
                        shown = int(step)
                        note(f"{doing}, {shown}/{steps}")


def _all_there(command: list[str]) -> bool:
    return all(Path(c).is_file() for c in command if re.search(r"\.(exe|py|gguf|safetensors)$", c))


def fitting(width: int, height: int) -> tuple[int, int]:
    """The same proportions in the size the model draws best."""
    scale = (AREA / (width * height)) ** 0.5
    return tuple(min(max(round(side * scale / 16) * 16, SIDES[0]), SIDES[1]) for side in (width, height))


def pictures_of(chat: dict) -> list[tuple[str, str]]:
    """All pictures of the chat from the top: the file, and what the model is told about it."""
    out = []
    for m in chat["messages"]:
        out += [(a["file"], f"{_short(a['name'])} (from the user)") for a in m.get("attachments") or [] if a["kind"] == "image"]
        out += [(s["picture"], f"{_short(s['detail'])} (drawn)") for s in m.get("steps") or [] if s.get("picture")]
    return out


def _short(name: str) -> str:
    return " ".join(str(name).split())[:60]


def asked_for(message: dict, picture: str) -> tuple[str, dict, str | None] | None:
    """What the model wrote when it drew this picture: tool, arguments, and the picture it changed, if any.
    None when that is not in the chat any more."""
    calls, found = {}, []
    for m in message.get("trace") or []:
        for c in m.get("tool_calls") or []:
            calls[c["id"]] = (c["function"]["name"], c["function"]["arguments"])
        if m["role"] == "tool" and m.get("name") in (TOOL, EDIT) and m["content"].startswith(DRAWN.split("{")[0]):
            found.append(calls.get(m["tool_call_id"]))
    shown = [s for s in message.get("steps") or [] if s.get("picture")]
    at = next((i for i, s in enumerate(shown) if s["picture"] == picture), None)
    if at is None or len(shown) != len(found) or not found[at]:
        return None
    name, args = found[at][0], json.loads(found[at][1])
    return name, {k: args[k] for k in ("prompt", "change", "title", "shape") if k in args}, shown[at].get("source")


def add_again(message: dict, name: str, args: dict, result: dict, step: dict) -> dict:
    """Puts a picture that the user had drawn once more into the answer, for the page and for the model. -> the step"""
    step = {"id": len(message["steps"]), **step, "ok": True, **{k: result[k] for k in ("picture", "source") if k in result}}
    call = f"again_{step['id']}"
    message["steps"].append(step)
    message["trace"] += [
        {"role": "assistant", "content": "", "tool_calls": [{"id": call, "type": "function", "function": {
            "name": name, "arguments": json.dumps(args, ensure_ascii=False)}}]},
        {"role": "tool", "tool_call_id": call, "name": name, "content": AGAIN.format(seed=result["seed"])}]
    return step


def _failed(text: str) -> dict:
    return {"ok": False, "text": text}


class WithDrawing:
    """The other tools of an answer, if there are any, and the drawing tools. `pictures` = pictures_of the chat."""

    def __init__(self, hub, painter: Painter, note, pictures=()):
        self._hub, self._painter, self._note, self._pictures = hub, painter, note, list(pictures)

    def openai_tools(self) -> list[dict]:
        own = [copy.deepcopy(SPEC)]
        if self._painter.edits():
            del own[0]["function"]["parameters"]["properties"]["seed"]         # changing a picture is the other one's work
            named = "; ".join(f"{i} = {about}" for i, (_, about) in enumerate(self._pictures, 1))
            edit = copy.deepcopy(EDIT_SPEC)
            edit["function"]["parameters"]["properties"]["picture"]["description"] = (
                f"Which one, by number. Default: the last. The pictures of this chat: {named or 'none yet'}.")
            own.append(edit)
        return [*(self._hub.openai_tools() if self._hub else []), *own]

    def call(self, name: str, args: dict, cancel=None) -> dict:
        if name not in (TOOL, EDIT):
            return self._hub.call(name, args, cancel)
        if name == TOOL:
            result = self._painter.draw(args, cancel, self._note)
        else:
            source = self._chosen(args.get("picture"))
            if source is None:
                return _failed(f"error: there are {len(self._pictures)} pictures in this chat, that number is not one of them. "
                               "If there is none, ask the user to attach it with the paperclip.")
            result = self._painter.edit(args, source, cancel, self._note)
        if result["ok"]:                               # the next step may change this one
            self._pictures.append((result["picture"], f"{_short(args.get('title') or '')} (drawn)"))
            result["text"] += f" It is picture {len(self._pictures)} of this chat."
        return result

    def _chosen(self, number) -> str | None:
        try:
            i = len(self._pictures) if number is None else int(number)
        except (TypeError, ValueError):
            return None
        return self._pictures[i - 1][0] if 1 <= i <= len(self._pictures) else None
