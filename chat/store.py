"""Chats and pictures as plain files on this computer."""
from __future__ import annotations

import json
import os
import re
import secrets
import threading
import time
from pathlib import Path

ID = re.compile(r"[0-9a-f]{16}")
PICTURE = re.compile(r"[0-9a-f]{16}\.(?:jpg|png)")


class Store:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.chats = self.root / "sohbetler"
        self.pictures = self.root / "resimler"
        self.chats.mkdir(parents=True, exist_ok=True)
        self.pictures.mkdir(parents=True, exist_ok=True)
        self.notes = self.root / "istekler.txt"
        self.lock = threading.RLock()

    def _path(self, chat_id: str) -> Path:
        if not ID.fullmatch(chat_id or ""):
            raise KeyError(chat_id)
        return self.chats / f"{chat_id}.json"

    def new(self, title: str) -> dict:
        now = time.time()
        return {"id": secrets.token_hex(8), "title": title, "created": now, "updated": now, "used": None, "messages": []}

    def load(self, chat_id: str) -> dict:
        path = self._path(chat_id)
        with self.lock:
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except (FileNotFoundError, ValueError):
                raise KeyError(chat_id) from None

    def save(self, chat: dict, touch: bool = True) -> None:
        path = self._path(chat["id"])
        if touch:
            chat["updated"] = time.time()
        with self.lock:
            try:
                before = pictures_in(self.load(chat["id"]))
            except KeyError:
                before = set()
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(chat, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, path)
            self.drop_pictures(before - pictures_in(chat))       # of an answer that was written again

    def rename(self, chat_id: str, title: str) -> dict:
        with self.lock:
            chat = self.load(chat_id)
            chat["title"] = title
            self.save(chat, touch=False)
            return chat

    def pin(self, chat_id: str, on: bool) -> None:
        with self.lock:
            chat = self.load(chat_id)
            chat["pinned"] = on
            self.save(chat, touch=False)

    def delete(self, chat_id: str) -> None:
        with self.lock:
            chat = self.load(chat_id)
            self.drop_pictures(pictures_in(chat))
            self._path(chat_id).unlink()

    def drop_pictures(self, names) -> None:
        for name in names:
            try:
                (self.pictures / name).unlink(missing_ok=True)
            except OSError:                                   # the window is reading it: one file too many does no harm
                pass

    def list(self) -> list[dict]:
        out = []
        with self.lock:
            for path in self.chats.glob("*.json"):
                try:
                    c = json.loads(path.read_text(encoding="utf-8"))
                    out.append({k: c[k] for k in ("id", "title", "updated")} | {"pinned": c.get("pinned") is True})
                except (OSError, ValueError, KeyError, TypeError):
                    continue                                  # one damaged file must not hide the other chats
        return sorted(out, key=lambda c: (c["pinned"], c["updated"]), reverse=True)

    def find(self, wanted: str) -> list[str]:
        """The chats that contain these words, in the title, a message or the name of a file."""
        wanted, found = fold(" ".join(wanted.split())), []
        if not wanted:
            return found
        for c in self.list():
            try:
                chat = self.load(c["id"])
                texts = [chat["title"], *(t for m in chat["messages"]
                                          for t in (m.get("text") or "", *(a["name"] for a in m.get("attachments") or [])))]
                if any(wanted in fold(" ".join(t.split())) for t in texts):
                    found.append(c["id"])
            except (KeyError, TypeError, AttributeError):
                continue
        return found

    def note(self) -> str:
        """What the user wants in every chat."""
        try:
            return self.notes.read_text(encoding="utf-8").strip()
        except (OSError, ValueError):
            return ""

    def set_note(self, text: str) -> None:
        with self.lock:
            tmp = self.notes.with_suffix(".tmp")
            tmp.write_text(text.strip(), encoding="utf-8")
            os.replace(tmp, self.notes)

    def add_picture(self, data: bytes, ext: str) -> str:
        name = f"{secrets.token_hex(8)}.{ext}"
        (self.pictures / name).write_bytes(data)
        return name

    def picture(self, name: str) -> Path:
        if not PICTURE.fullmatch(name or ""):
            raise KeyError(name)
        path = self.pictures / name
        if not path.is_file():
            raise KeyError(name)
        return path


def pictures_in(chat: dict) -> set[str]:
    """Attached and drawn ones."""
    names = [a.get("file") for m in chat["messages"] for a in m.get("attachments") or []]
    names += [s.get("picture") for m in chat["messages"] for s in m.get("steps") or []]
    return {n for n in names if PICTURE.fullmatch(n or "")}


def fold(text: str) -> str:
    """Small letters the Turkish way."""
    return text.replace("İ", "i").replace("I", "ı").lower()


def title_from(text: str) -> str:
    line = " ".join((text or "").split())
    if len(line) <= 48:
        return line or "Yeni sohbet"
    return line[:48].rsplit(" ", 1)[0].rstrip(",.;:") + "…"
