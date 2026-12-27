"""Once a day a copy of all chats as one zip in another folder. To bring them back: unpack it into the data folder, app closed."""
from __future__ import annotations

import os
import re
import threading
import time
import traceback
import zipfile
from pathlib import Path

from store import Store

NAME = re.compile(r"sohbet-\d{4}-\d{2}-\d{2}\.zip")
KEEP = 14
LOG = "yedek-hata.log"


def files_of(store: Store) -> list[Path]:
    return [*sorted(store.chats.glob("*.json")), *sorted(p for p in store.pictures.iterdir() if p.is_file()),
            *([store.notes] if store.notes.is_file() else [])]


def back_up(store: Store, folder: Path, keep: int = KEEP, now: float | None = None) -> Path | None:
    """The new zip, or None when today already has one or there is no chat yet."""
    target = folder / time.strftime("sohbet-%Y-%m-%d.zip", time.localtime(now))
    if target.exists() or not any(store.chats.glob("*.json")):
        return None
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / "sohbet.tmp"                               # a copy cut short never looks like a finished one
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for path in files_of(store):
            try:
                with store.lock:
                    data = path.read_bytes()
            except FileNotFoundError:                         # deleted in the meantime
                continue
            z.writestr(path.relative_to(store.root).as_posix(), data)
    os.replace(tmp, target)
    for old in sorted(p for p in folder.iterdir() if NAME.fullmatch(p.name))[:-keep]:
        old.unlink(missing_ok=True)
    return target


def keep_backing_up(store: Store, folder: Path, stop: threading.Event, every: float = 3600) -> None:
    """Runs beside the app, also over midnight. A full disk or a missing drive must not disturb the chat."""
    while True:
        try:
            back_up(store, folder)
            (store.root / LOG).unlink(missing_ok=True)
        except Exception:  # noqa: BLE001 - written down, tried again later
            try:
                (store.root / LOG).write_text(traceback.format_exc(), encoding="utf-8")
            except OSError:
                pass
        if stop.wait(every):
            return
