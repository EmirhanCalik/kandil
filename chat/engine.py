"""Starts, watches and stops the model programs. Only one runs at a time: both together do not fit in memory."""
from __future__ import annotations

import os
import secrets
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

import psutil

START_LIMIT = 240


class EngineError(RuntimeError):
    """The message is shown to the user as it is."""


class Engines:
    def __init__(self, configs: dict, start=None):
        self.configs = configs
        self.key = secrets.token_hex(24)          # other programs and web pages cannot use the model without it
        self.lock = threading.Lock()
        self.proc: subprocess.Popen | None = None
        self.kind: str | None = None
        self.state = "stopped"                    # stopped | loading | ready | failed | drawing
        self.error = ""
        self.closed = False
        self._start = start or _popen

    def status(self) -> dict:
        if self.state == "ready" and (self.proc is None or self.proc.poll() is not None):
            self.state, self.error = "failed", "Model kapandı. Yeni bir mesaj gönderince yeniden açılır."
        return {"state": self.state, "kind": self.kind, "error": self.error}

    def ensure(self, kind: str, note=lambda text: None, cancelled=lambda: False) -> dict:
        opening = ("Resim okuyan model açılıyor, yaklaşık 15 saniye" if kind == "vision" else
                   "Model açılıyor, yaklaşık 20 saniye")
        if not self.lock.acquire(blocking=False):      # it is being opened already, after a picture was drawn
            note(opening)
            while not self.lock.acquire(timeout=0.2):
                if cancelled():
                    raise EngineError("Durduruldu.")
        try:
            if self.closed:
                raise EngineError("Uygulama kapanıyor.")
            if cancelled():
                raise EngineError("Durduruldu.")
            if self.kind == kind and self.status()["state"] == "ready":
                return self.configs[kind]
            note(opening)
            self._stop()
            cfg = self.configs[kind]
            if _answers(cfg["url"] + cfg["health"]):
                return self._fail("Modelin kullandığı bağlantı noktası dolu. Açık kalan başka bir model penceresini kapat.")
            self.kind, self.state, self.error = kind, "loading", ""
            log = Path(cfg["log"])
            log.parent.mkdir(parents=True, exist_ok=True)
            with open(log, "wb") as out:
                try:
                    self.proc = self._start(cfg["command"], cwd=cfg.get("cwd"), stdin=subprocess.DEVNULL, stdout=out,
                                            stderr=subprocess.STDOUT, env={**os.environ, cfg["key_env"]: self.key},
                                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                except OSError as e:
                    return self._fail(f"Model programı başlatılamadı: {e}")
            end = time.monotonic() + START_LIMIT
            while time.monotonic() < end:
                if self.closed or cancelled():
                    self._stop()
                    raise EngineError("Durduruldu.")
                if self.proc.poll() is not None:
                    return self._fail(f"Model açılamadı. Ayrıntı: {log}")
                if _answers(cfg["url"] + cfg["health"], self.key):
                    self.state = "ready"
                    return cfg
                time.sleep(0.4)
            self._stop()
            return self._fail(f"Model {START_LIMIT} saniyede açılmadı. Ayrıntı: {log}")
        finally:
            self.lock.release()

    def rest(self) -> None:
        """Gives the memory free for the drawing program; the next `ensure` opens the model again."""
        with self.lock:
            self._stop()
            self.state = "drawing"

    def _fail(self, message: str):
        self.state, self.error = "failed", message
        raise EngineError(message)

    def _stop(self) -> None:
        proc, self.proc = self.proc, None
        self.state, self.kind = "stopped", None
        if proc is None or proc.poll() is not None:
            return
        try:
            parent = psutil.Process(proc.pid)
            family = [*parent.children(recursive=True), parent]
        except psutil.NoSuchProcess:
            return
        for p in family:
            try:
                p.kill()
            except psutil.NoSuchProcess:
                pass
        psutil.wait_procs(family, timeout=20)
        proc.poll()                                   # lets Python forget the ended program

    def close(self) -> None:
        self.closed = True
        with self.lock:
            self._stop()


def _popen(args, **kw):
    try:
        from serve.winjob import start_contained  # Windows ends the model if this program is killed
    except ImportError:
        return subprocess.Popen(args, **kw)
    return start_contained(args, **kw)


def _answers(url: str, key: str = "") -> bool:
    parts = urlsplit(url)
    try:
        socket.create_connection((parts.hostname, parts.port), timeout=0.3).close()   # Windows needs 2 s to refuse
    except OSError:
        return False
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}"} if key else {})
    try:
        with urllib.request.urlopen(req, timeout=2) as r:
            return r.status == 200
    except urllib.error.HTTPError as e:
        return not key and e.code in (401, 403)       # something is there, only not ours
    except (OSError, ValueError):
        return False
