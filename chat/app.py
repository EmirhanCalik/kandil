"""Opens the chat: local server, model and window. Closing the window ends everything and frees the memory.

    pythonw app.py              the desktop shortcut runs this
    python app.py --no-window   server only, prints the address to open (for tests)
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
from functools import partial
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(ROOT / "src" / "terminal")]
if sys.stdout is None:                                 # pythonw has no console
    sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")

from backup import keep_backing_up  # noqa: E402
from computer import Pointer  # noqa: E402
from drawing import Painter  # noqa: E402
from engine import EngineError, Engines  # noqa: E402
from links import names_in  # noqa: E402
from server import App, LazyHub, make_server  # noqa: E402
from store import Store  # noqa: E402

BROWSERS = [r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"]


def fill(text: str, **more) -> str:
    """Puts this computer's folders into a settings or tool file: {root}, {home}, {local} and what the caller adds."""
    places = {"root": ROOT, "home": Path.home(), "local": os.environ.get("LOCALAPPDATA", ROOT), **more}
    for name, place in places.items():
        text = text.replace("{" + name + "}", Path(place).as_posix())
    return text


def load_settings(path: Path) -> dict:
    if not path.is_file():
        raise RuntimeError(f"{path.name} yok. Önce tools/prepare.py programını çalıştır.")
    return json.loads(fill(path.read_text(encoding="utf-8")))


def load_tools(path: str, folder: str) -> dict:
    """The servers of a tool file, with the folders they work in made ready."""
    servers = json.loads(fill(Path(path).read_text(encoding="utf-8"), folder=folder))["mcpServers"]
    for place in [folder, *(s["cwd"] for s in servers.values() if s.get("cwd"))]:
        Path(place).mkdir(parents=True, exist_ok=True)
    return servers


def make_hub(path: str, folder: str):
    from serve.mcp import hub_from_config
    return hub_from_config({"mcpServers": load_tools(path, folder)})


def open_window(url: str, profile: Path) -> subprocess.Popen:
    exe = next((b for b in BROWSERS if Path(b).is_file()), None)
    if exe is None:
        raise RuntimeError("Chrome veya Edge bulunamadı.")
    return subprocess.Popen([exe, f"--app={url}", f"--user-data-dir={profile}", "--window-size=1180,820", "--no-first-run",
                             "--no-default-browser-check", "--disable-sync", "--disable-background-networking",
                             "--disable-component-update", "--disable-domain-reliability", "--disable-extensions",
                             "--disable-features=Translate,OptimizationHints,MediaRouter"])


def wait_closed(process, profile: Path, grace: float = 10.0) -> None:
    """Waits until the window is really gone. The first Chrome process can hand over to another one and end at once
    (restart without administrator rights, or a window of this profile still open), so its end alone means nothing.
    Chrome keeps `lockfile` in the profile as long as it runs; Windows removes it even after a crash."""
    lock = profile / "lockfile"
    process.wait()
    end = time.monotonic() + grace
    while not lock.exists() and time.monotonic() < end:
        time.sleep(0.1)
    while lock.exists():
        time.sleep(0.3)


def message_box(text: str) -> None:
    if os.name == "nt":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "Kandil", 0x30)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--settings", default=str(HERE / "settings.json"))
    ap.add_argument("--no-window", action="store_true")
    a = ap.parse_args()
    cfg = load_settings(Path(a.settings))
    data = Path(cfg["data"])
    store = Store(data)
    address = data / "acik.json"
    try:
        running = json.loads(address.read_text(encoding="utf-8"))
        with urllib.request.urlopen(running["url"], timeout=3) as r:
            alive = r.status == 200
    except (OSError, ValueError, KeyError):
        alive = False
    if alive:                                          # already open: only bring up a window
        if not a.no_window:
            open_window(running["url"], data / "pencere")
        return 0
    engines = Engines(cfg["engines"])
    folder = cfg.get("folder") or str(data / "klasor")
    hubs = {k: LazyHub(lambda p=p: make_hub(p, folder), names_in(p)) for k, p in cfg.get("tools", {}).items()}
    app = App(store, engines, hubs, cfg["model_name"], partial(Pointer, command=cfg.get("pointer")),
              cfg.get("needs"), Painter(cfg["drawing"], engines, store) if cfg.get("drawing") else None)
    server = make_server(app, cfg["port"])
    url = f"http://127.0.0.1:{server.server_address[1]}/open?t={app.token}"
    address.write_text(json.dumps({"url": url}), encoding="utf-8")
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def warm():
        try:
            engines.ensure("text")
        except EngineError:
            pass                                       # the page shows the reason

    threading.Thread(target=warm, daemon=True).start()
    done = threading.Event()
    if cfg.get("backup"):
        threading.Thread(target=keep_backing_up, args=(store, Path(cfg["backup"]), done), daemon=True).start()
    try:
        if a.no_window:
            print(url, flush=True)
            threading.Event().wait()
        else:
            began = time.monotonic()
            window = open_window(url, data / "pencere")
            window.wait()
            # a process that lived for a while was the window itself; only a very short one can have handed over
            wait_closed(window, data / "pencere", grace=10.0 if time.monotonic() - began < 15 else 0.0)
    except KeyboardInterrupt:
        pass
    finally:
        done.set()
        address.unlink(missing_ok=True)
        app.close()
        server.shutdown()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # noqa: BLE001 - without a console the user would see nothing at all
        (ROOT / "data" / "sohbet").mkdir(parents=True, exist_ok=True)
        (ROOT / "data" / "sohbet" / "hata.log").write_text(traceback.format_exc(), encoding="utf-8")
        if "--no-window" in sys.argv:
            raise
        message_box(f"Sohbet açılamadı: {e}")
        sys.exit(1)
