"""The local web server behind the chat window. Listens on 127.0.0.1 only and wants the window's secret cookie."""
from __future__ import annotations

import base64
import binascii
import hmac
import json
import mimetypes
import re
import secrets
import threading
import time
import traceback
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import agent
import attachments
import computer
import links
from drawing import EDIT, SAME, SHAPES, WithDrawing, add_again, asked_for, pictures_of
from engine import EngineError
from store import pictures_in, title_from

WEB = Path(__file__).resolve().parent / "web"
MAX_BODY = 90 * 1024 * 1024
MAX_FILES = 8
MAX_NOTE = 2000
OPENING = 45                                             # seconds the tool programs get to open
RETRY = 60                                               # seconds before a tool program that failed is tried again
# The permissions. A mode is "off" or any of them together, in this order, with spaces.
PARTS = ("internet", "files", "chrome", "computer")
TOOL_WEIGHT = 0.6                                        # descriptions are English: fewer tokens per letter than a chat
NO_EXTENSION = ("Önce günlük kullandığın Chrome'a 'Playwright Extension' eklentisini kur (Chrome Web Mağazası, Microsoft). "
                "Sonra yeniden gönder ya da Chrome anahtarını kapat.")
CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self'; img-src 'self' data:; "
       "connect-src 'self'; manifest-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("font/woff2", ".woff2")


def parts_of(mode) -> tuple[str, ...]:
    """The permissions in a mode. ValueError when it is none. "both" is the older name of internet and folder."""
    if mode in (None, "off"):
        return ()
    names = "internet files" if mode == "both" else mode
    names = names.split(" ") if isinstance(names, str) else [""]
    if len(set(names)) < len(names) or not set(names) <= set(PARTS):
        raise ValueError(mode)
    return tuple(p for p in PARTS if p in names)


class Refused(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


class NotStarted(RuntimeError):
    """The model or its tools could not be opened. The message is shown to the user."""


class App:
    def __init__(self, store, engines, hubs: dict, model_name: str, pointer=computer.Pointer, needs=None, painter=None):
        self.pointer = pointer
        self.needs = needs or {}                       # permission: a folder that has to exist, such as a browser extension
        self.painter = painter if painter and painter.ready() else None      # draws pictures on this computer
        self.browser = webbrowser.open                 # the user's own one, for the links in an answer
        self.store, self.engines, self.hubs, self.model_name = store, engines, hubs, model_name
        self.token = secrets.token_urlsafe(32)
        self.busy = threading.Lock()
        self.running: dict = {"chat": None, "cancel": None}
        self.warming = ("", threading.Event())         # the engine that opens in the background, and how to give it up

    def state(self) -> dict:
        return {**self.engines.status(), "model": self.model_name, "running": self.running["chat"],
                "modes": ["off", *(p for p in PARTS if p in self.hubs)],
                "missing": self.missing(), "draws": self.painter is not None,
                "edits": self.painter is not None and self.painter.edits()}

    def missing(self) -> list[str]:
        return [p for p, folder in self.needs.items() if not Path(folder).is_dir()]

    # ---------------------------------------------------------------- one question
    def prepare(self, req: dict) -> tuple[dict, str, str]:
        think = req.get("think", "normal")
        try:
            parts = parts_of(req.get("mode"))
        except ValueError:
            raise Refused(400, "Geçersiz ayar.") from None
        if not isinstance(think, str) or think not in (*agent.EFFORT, agent.AUTO):
            raise Refused(400, "Geçersiz ayar.")
        if any(p not in self.hubs for p in parts):
            raise Refused(400, "Bu özellik kurulu değil.")
        if set(parts) & set(self.missing()):
            raise Refused(409, NO_EXTENSION)
        mode = " ".join(parts) or "off"
        chat = self.load(req["chat"]) if req.get("chat") else None
        if parts and chat:                             # everything this chat could reach, also when it is stopped halfway
            had = parts_of(chat["used"])
            chat["used"] = " ".join(p for p in PARTS if p in had or p in parts)
        again, edit = req.get("again"), req.get("edit")
        if again or edit:
            if not chat:
                raise Refused(400, "Sohbet bulunamadı.")
            if again:
                self.store.save(chat)                  # still with the old answer: a new one that fails must not cost it
            while chat["messages"] and chat["messages"][-1]["role"] == "assistant":
                chat["messages"].pop()
            if not chat["messages"]:
                raise Refused(400, "Yeniden yazılacak bir cevap yok.")
        if not again:
            text = str(req.get("text") or "").strip()
            files = self._attachments(req.get("files") or [])
            if edit:
                old = chat["messages"].pop()
                files = (old.get("attachments") or []) + files
                if not chat["messages"] and chat["title"] == title_from(old.get("text")):
                    chat["title"] = title_from(text or chat["title"])
            if not text and not files:
                raise Refused(400, "Boş mesaj gönderilemez.")
            if chat is None:
                chat = self.store.new(title_from(text or files[0]["name"]))
                chat["used"] = None if mode == "off" else mode
            chat["messages"].append({"role": "user", "text": text, "attachments": files})
            self.store.save(chat)
        return chat, mode, think

    def load(self, chat_id) -> dict:
        try:
            chat = self.store.load(str(chat_id))
        except KeyError:
            raise Refused(404, "Sohbet bulunamadı. Silinmiş olabilir.") from None
        chat["used"] = " ".join(parts_of(chat.get("used"))) or None      # older chats say "both"
        return chat

    def _attachments(self, files) -> list[dict]:
        if not isinstance(files, list) or len(files) > MAX_FILES:
            raise Refused(400, f"En fazla {MAX_FILES} dosya eklenebilir.")
        ready = []
        for f in files:
            if not isinstance(f, dict):
                raise Refused(400, "Geçersiz istek.")
            name = str(f.get("name") or "dosya").replace("\\", "/").rsplit("/", 1)[-1][:120]
            try:
                data = base64.b64decode(str(f.get("data") or ""), validate=True)
                ready.append((name, attachments.read(name, data)))
            except binascii.Error:
                raise Refused(400, f"{name} okunamadı.") from None
            except attachments.BadFile as e:
                raise Refused(400, str(e)) from None
        return [{"kind": "image", "name": n, "file": self.store.add_picture(r["data"], r["ext"])} if r["kind"] == "image"
                else {"kind": "text", "name": n, "text": r["text"]} for n, r in ready]

    def run(self, chat: dict, mode: str, think: str, cancel: agent.Cancel, emit, again: bool = False) -> None:
        emit({"t": "chat", "id": chat["id"], "title": chat["title"], "used": chat["used"],
              "message": public_message(chat["messages"][-1])})
        try:
            result = self._write(chat, mode, think, cancel, emit)
        except Exception as e:  # noqa: BLE001 - whatever happens, the user must see it and the chat must stay whole
            message = str(e) if isinstance(e, NotStarted) else f"{self._unexpected(e)} Mesajı tekrar gönder."
            stopped = cancel.event.is_set()
            result = agent.blank(stopped=True) if stopped else agent.blank(error=message)
            if not stopped:
                emit({"t": "error", "message": message})
        kept = again and not (result["text"] or result["thinking"] or result["steps"])      # the old answer stays
        if not kept:
            try:
                now = self.store.load(chat["id"])      # the title may have changed; a deleted chat stays deleted
            except KeyError:
                self.store.drop_pictures(pictures_in({"messages": [result]}))
                return
            now["messages"], now["used"] = [*chat["messages"], result], chat["used"]
            self.store.save(now)
        emit({"t": "end", "stopped": result["stopped"], "cut": result["cut"], "stats": result.get("stats"), "kept": bool(kept)})

    def _unexpected(self, e: Exception) -> str:
        (self.store.root / "hata.log").write_text(traceback.format_exc(), encoding="utf-8")
        return f"Beklenmeyen bir hata oldu: {e or type(e).__name__}."

    # ---------------------------------------------------------------- one picture once more, without the chat model
    def to_redraw(self, req: dict) -> tuple[dict, tuple]:
        """-> the chat and what to draw"""
        if not self.painter:
            raise Refused(400, "Bu özellik kurulu değil.")
        shape = req.get("shape")
        if shape not in (*SHAPES, SAME):
            raise Refused(400, "Geçersiz ayar.")
        chat = self.load(req.get("chat"))
        message = answer_with(chat, req.get("picture"))
        asked = message and asked_for(message, req["picture"])
        if not asked or (asked[0] == EDIT and not self.painter.edits()):
            raise Refused(404, "Bu resim yeniden çizilemiyor. Modele yazarak iste.")
        name, args, source = asked
        return chat, (name, args if shape == SAME else {**args, "shape": shape}, source)

    def redraw(self, chat: dict, picture: str, asked: tuple, cancel: agent.Cancel, emit) -> None:
        self.warming[1].set()                          # do not wait until the chat model is open, only to close it
        name, args, source = asked
        make = partial(self.painter.edit, args, source) if name == EDIT else partial(self.painter.draw, args)
        try:
            result = make(cancel.event, lambda s: emit({"t": "progress", "text": s}))
            if result["ok"]:
                try:
                    now = self.store.load(chat["id"])  # the title may have changed; a deleted chat stays deleted
                except KeyError:
                    self.store.drop_pictures({result["picture"]})
                else:
                    step = add_again(answer_with(now, picture), name, args, result, agent.step_info(name, args))
                    self.store.save(now)
                    emit({"t": "drawn", "step": step})
            elif not cancel.event.is_set():
                emit({"t": "error", "message": "Resim çizilemedi. Tekrar dene."})
        except Exception as e:  # noqa: BLE001 - whatever happens, the user must see it
            emit({"t": "error", "message": self._unexpected(e)})
        finally:
            self._reopen(chat)
        emit({"t": "end", "stopped": cancel.event.is_set()})

    def _write(self, chat: dict, mode: str, think: str, cancel: agent.Cancel, emit) -> dict:
        kind = engine_for(chat)
        vision = kind == "vision"
        if self.warming[0] != kind:
            self.warming[1].set()                      # the other engine opens for nothing
        wake = partial(self.engines.ensure, kind, lambda s: emit({"t": "status", "text": s}),
                       cancel.event.is_set)
        try:
            cfg = wake()
        except EngineError as e:
            raise NotStarted(str(e)) from e
        parts = parts_of(mode)
        hub = JoinedHub([self.hubs[p] for p in parts]) if parts else None
        if hub is not None and not hub.ready():
            emit({"t": "status", "text": "Araçlar açılıyor"})
        try:
            tools = hub.get(cancel.event.is_set) if hub else None
        except (Exception, SystemExit) as e:  # noqa: BLE001 - whatever is wrong with the tools, the user must see it
            raise NotStarted(f"Araçlar açılamadı: {e}") from e
        if self.painter:
            tools = WithDrawing(tools, self.painter, lambda s: emit({"t": "progress", "text": s}), pictures_of(chat))
        pointer = None
        if "computer" in parts:
            try:
                pointer = self.pointer(cancel.fire)
            except (OSError, RuntimeError) as e:
                raise NotStarted(f"Windows kullanılamıyor: {e}") from e
            cancel.also(partial(computer.kill_now, self.hubs["computer"].get(cancel.event.is_set)))
            tools = computer.ComputerTools(tools, pointer)
        if tools:                                          # their descriptions take room in the model's memory too
            size = len(json.dumps(tools.openai_tools(), ensure_ascii=False))
            cfg = {**cfg, "budget_chars": max(cfg["budget_chars"] // 4, round(cfg["budget_chars"] - size * TOOL_WEIGHT))}
        share = 1 - computer.SCREEN_SHARE if pointer else 0.8 if parts else 1      # room for what the tools will bring
        budget = round(cfg["budget_chars"] * share)
        messages, cut = agent.build_messages(chat, mode, self.store, vision, budget)
        if cut:
            emit({"t": "note", "text": "Sohbet çok uzadı, en eski kısımlar modele gönderilmedi."})
        emit({"t": "status", "text": "Okuyor"})

        def awake():
            """Before the model goes on after a tool: drawing has closed it."""
            if self.engines.status()["state"] == "ready":
                return
            try:
                wake()
            except EngineError as e:
                raise agent.ModelError(str(e)) from e
            emit({"t": "status", "text": "Okuyor"})
        try:
            return agent.answer(messages, cfg, self.engines.key, tools, think, cancel, emit, awake)
        finally:
            self._reopen(chat)
            if pointer:
                pointer.close()
                if cancel.event.is_set():
                    self.hubs["computer"].close()      # its program was killed; the next question starts a new one

    def _reopen(self, chat: dict) -> None:
        """After a picture the chat model opens in the background, to be ready for the next question."""
        if self.engines.status()["state"] in ("drawing", "stopped"):
            self.warming = (engine_for(chat), threading.Event())
            threading.Thread(target=self._warm, args=self.warming, daemon=True).start()

    def _warm(self, kind: str, given_up: threading.Event) -> None:
        try:
            self.engines.ensure(kind, cancelled=given_up.is_set)
        except EngineError:
            pass                                       # the page shows the reason

    def stop(self) -> None:
        cancel = self.running["cancel"]
        if cancel:
            cancel.fire()

    def close(self) -> None:
        self.stop()
        self.engines.close()
        for hub in self.hubs.values():
            hub.close()


class LazyHub:
    """Starts the tool programs on first use: with the internet switch off none of them runs."""

    def __init__(self, make, names=()):
        self._make, self._hub, self._lock = make, None, threading.Lock()
        self._until = 0.0                              # while the programs open: when to go on without the slow ones
        self.names = list(names)

    def ready(self) -> bool:
        hub = self._hub
        if hub is not None and self._until and (time.monotonic() > self._until or not any(
                s.status in ("idle", "starting") for s in getattr(hub, "servers", {}).values())):
            self._until = 0.0
        return hub is not None and not self._until

    def get(self, stopped=lambda: False):
        """The open programs. A stop does not wait for them: they go on opening for the next question."""
        with self._lock:
            if self._hub is None:
                hub = self._make()
                hub.start()
                self._until = time.monotonic() + OPENING
                self._hub = hub
            elif self.ready():
                self._retry()
            while not self.ready():
                if stopped():
                    raise InterruptedError("Durduruldu.")
                self._hub.wait(0.2)
            return self._hub

    def _retry(self) -> None:
        """A program that did not start, for example without internet, gets another chance. Nobody waits for it: its
        tools are there for the next question."""
        for s in getattr(self._hub, "servers", {}).values():
            if s.status == "failed" and time.monotonic() - s.last_start > RETRY:
                threading.Thread(target=s.start, daemon=True).start()

    def status(self) -> dict | None:
        """None while the programs are closed or still opening."""
        hub = self._hub
        return hub.status() if hub is not None and self.ready() else None

    def probe(self) -> dict:
        """The status of the running programs, or of a second set that is started and closed only for this."""
        now = self.status()
        if now is not None:
            return now
        hub = self._make()
        try:
            hub.start()
            hub.wait(OPENING)
            return hub.status()
        finally:
            hub.close()

    def close(self) -> None:
        with self._lock:
            if self._hub is not None:
                self._hub.close()
                self._hub = None


class JoinedHub:
    """Several tool sets as one. The sets themselves stay owned, started once and closed by the app."""

    def __init__(self, parts: list[LazyHub]):
        self._parts, self._tools, self._owner = parts, [], {}

    def ready(self) -> bool:
        return all(p.ready() for p in self._parts)

    def get(self, stopped=lambda: False):
        self._tools, self._owner = [], {}
        with ThreadPoolExecutor(len(self._parts)) as pool:
            hubs = list(pool.map(lambda p: p.get(stopped), self._parts))
        for hub in hubs:
            for tool in hub.openai_tools():
                if self._owner.setdefault(tool["function"]["name"], hub) is hub:
                    self._tools.append(tool)
        return self

    def openai_tools(self) -> list[dict]:
        return self._tools

    def call(self, name: str, args: dict, cancel=None) -> dict:
        return self._owner[name].call(name, args, cancel)


def engine_for(chat: dict) -> str:
    """Only one of the two engines can look at the user's pictures."""
    return "vision" if any(a["kind"] == "image" for m in chat["messages"] for a in m.get("attachments") or []) else "text"


def answer_with(chat: dict, picture) -> dict | None:
    return next((m for m in chat["messages"] for s in m.get("steps") or [] if picture and s.get("picture") == picture), None)


def public_message(m: dict) -> dict:
    """What the page needs: no tool texts and no full file texts."""
    out = {k: v for k, v in m.items() if k not in ("trace", "attachments")}
    if m["role"] == "user":
        out["attachments"] = [{k: v for k, v in a.items() if k != "text"} for a in m.get("attachments") or []]
    return out


def web_address(url) -> bool:
    """Only these go to the user's browser: Windows would start a program for others."""
    if not isinstance(url, str) or not re.fullmatch(r"https?://[^\s\x00-\x1f\\\"<>]{1,4000}", url, re.IGNORECASE):
        return False
    try:
        return bool(urlsplit(url).hostname)
    except ValueError:
        return False


def handler_for(app: App, port: int):
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    class Handler(BaseHTTPRequestHandler):
        server_version, sys_version = "Sohbet", ""
        read_all = False                               # one request per connection reaches a refusal

        def log_message(self, *args):
            pass

        def _head(self, status: int, kind: str, length: int | None = None, extra: dict | None = None):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            if length is not None:
                self.send_header("Content-Length", str(length))
            for k, v in {"Content-Security-Policy": CSP, "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store",
                         "Referrer-Policy": "no-referrer", "Cross-Origin-Resource-Policy": "same-origin",
                         **(extra or {})}.items():
                self.send_header(k, v)
            self.end_headers()

        def _json(self, value, status: int = 200):
            data = json.dumps(value, ensure_ascii=False).encode()
            self._head(status, "application/json; charset=utf-8", len(data))
            self.wfile.write(data)

        def _file(self, path: Path):
            data = path.read_bytes()
            kind = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            if kind.startswith("text/"):
                kind += "; charset=utf-8"
            self._head(200, kind, len(data))
            self.wfile.write(data)

        def _allowed(self, post: bool) -> None:
            if self.headers.get("Host") not in hosts:
                raise Refused(403, "Bu adrese izin yok.")
            origin = self.headers.get("Origin")
            if origin is not None and origin not in {f"http://{h}" for h in hosts}:
                raise Refused(403, "Bu sayfaya izin yok.")
            if post and self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                raise Refused(415, "Geçersiz istek.")
            try:
                got = SimpleCookie(self.headers.get("Cookie") or "").get("sohbet")
            except CookieError:
                got = None
            if got is None or not hmac.compare_digest(got.value.encode(), app.token.encode()):
                raise Refused(403, "Bu pencerenin izni yok. Sohbeti masaüstündeki simgeden aç.")

        def _route(self, method: str):
            try:
                url = urlsplit(self.path)
                if method == "GET" and url.path == "/open" and self.headers.get("Host") in hosts:
                    given = (parse_qs(url.query).get("t") or [""])[0]
                    if not hmac.compare_digest(given.encode(), app.token.encode()):
                        raise Refused(403, "Bağlantının süresi dolmuş. Sohbeti masaüstündeki simgeden aç.")
                    self._head(303, "text/plain", 0, {"Location": "/", "Set-Cookie":
                                                      f"sohbet={app.token}; HttpOnly; SameSite=Strict; Path=/"})
                    return
                self._allowed(method == "POST")
                getattr(self, f"_{method.lower()}")(url.path)
            except Refused as e:
                self.close_connection = True
                if method == "POST" and not self.read_all:
                    self._skip_body()
                self._json({"error": e.message}, e.status)
            except (ConnectionError, TimeoutError):
                self.close_connection = True

        def _skip_body(self):
            """Closing with unread data would cut the connection before the window has read the reason."""
            length = self.headers.get("Content-Length") or ""
            if length.isdigit():
                self.rfile.read(min(int(length), MAX_BODY))

        def do_GET(self):
            self._route("GET")

        def do_POST(self):
            self._route("POST")

        def _get(self, path: str):
            if path == "/api/state":
                return self._json(app.state())
            if path == "/api/tools":
                return self._json(links.overview(app.hubs, missing=app.missing()))
            if path == "/api/chats":
                return self._json(app.store.list())
            if path == "/api/note":
                return self._json({"text": app.store.note()})
            if path.startswith("/api/chats/"):
                chat = app.load(path.rsplit("/", 1)[-1])
                return self._json({**chat, "messages": [public_message(m) for m in chat["messages"]]})
            if path.startswith("/pictures/"):
                try:
                    return self._file(app.store.picture(path.rsplit("/", 1)[-1]))
                except KeyError:
                    raise Refused(404, "Resim bulunamadı.") from None
            target = (WEB / (path.lstrip("/") or "index.html")).resolve()
            if not target.is_relative_to(WEB) or not target.is_file():
                raise Refused(404, "Sayfa bulunamadı.")
            return self._file(target)

        def _body(self) -> dict:
            self.read_all = True
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = -1
            if length < 0 or length > MAX_BODY:
                raise Refused(413, "Dosyalar toplamda çok büyük.")
            try:
                body = json.loads(self.rfile.read(length) or b"{}")
            except ValueError:
                body = None
            if not isinstance(body, dict):
                raise Refused(400, "Geçersiz istek.")
            return body

        def _post(self, path: str):
            body = self._body()
            if path == "/api/ask":
                return self._stream(partial(self._question, body))
            if path == "/api/redraw":
                return self._stream(partial(self._redraw, body))
            if path == "/api/stop":
                app.stop()
                return self._json({"ok": True})
            if path == "/api/tools":
                return self._json(links.overview(app.hubs, check=True, missing=app.missing()))
            if path == "/api/find":
                return self._json(app.store.find(str(body.get("q") or "")[:200]))
            if path == "/api/note":
                text = body.get("text")
                if not isinstance(text, str) or len(text) > MAX_NOTE:
                    raise Refused(400, f"En fazla {MAX_NOTE} harf yazılabilir.")
                app.store.set_note(text)
                return self._json({"ok": True})
            if path == "/api/open":
                url = body.get("url")
                if not web_address(url):
                    raise Refused(400, "Bu bağlantı açılamıyor.")
                app.browser(url)
                return self._json({"ok": True})
            if path == "/api/rename":
                title = " ".join(str(body.get("title") or "").split())[:80]
                if not title:
                    raise Refused(400, "Ad boş olamaz.")
                app.load(body.get("chat"))
                app.store.rename(body["chat"], title)
                return self._json({"ok": True, "title": title})
            if path == "/api/pin":
                if not isinstance(body.get("on"), bool):
                    raise Refused(400, "Geçersiz istek.")
                app.load(body.get("chat"))
                app.store.pin(body["chat"], body["on"])
                return self._json({"ok": True})
            if path == "/api/delete":
                app.load(body.get("chat"))
                if app.running["chat"] == body["chat"]:
                    app.stop()
                app.store.delete(body["chat"])
                return self._json({"ok": True})
            raise Refused(404, "Sayfa bulunamadı.")

        def _question(self, body: dict, cancel: agent.Cancel):
            chat, mode, think = app.prepare(body)
            return chat["id"], lambda emit: app.run(chat, mode, think, cancel, emit, bool(body.get("again")))

        def _redraw(self, body: dict, cancel: agent.Cancel):
            chat, asked = app.to_redraw(body)
            return chat["id"], lambda emit: app.redraw(chat, body["picture"], asked, cancel, emit)

        def _stream(self, prepare):
            """One job at a time. Its events go to the page as they come. prepare(cancel) -> chat id, the job"""
            if not app.busy.acquire(blocking=False):
                raise Refused(409, "Başka bir cevap yazılıyor. Bitmesini bekle veya durdur.")
            cancel = agent.Cancel()
            app.running["cancel"] = cancel             # reading big files takes time: a stop counts from here on
            try:
                app.running["chat"], job = prepare(cancel)
                self._head(200, "application/x-ndjson; charset=utf-8")
                self.close_connection = True

                def emit(event: dict):
                    try:
                        self.wfile.write(json.dumps(event, ensure_ascii=False).encode() + b"\n")
                        self.wfile.flush()
                    except OSError:
                        cancel.fire()                  # the window is gone: stop, what was written is kept

                job(emit)
            finally:
                app.running.update(chat=None, cancel=None)
                app.busy.release()

    return Handler


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False


def make_server(app: App, port: int) -> Server:
    server = Server(("127.0.0.1", port), BaseHTTPRequestHandler)
    server.RequestHandlerClass = handler_for(app, server.server_address[1])
    return server
