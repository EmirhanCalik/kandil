"""What the page's list of connected tools shows: every tool server, what it is for and whether it answers."""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ABOUT = {     # server name in the tool files: title, what it does, where the requests go
    "search": ("Exa", "Web'de arama yapar.", "exa.ai"),
    "gemini": ("Google Gemini", "YouTube videolarını izler ve özetler.", "google.com"),
    "fetch": ("Fetch", "Verilen adresteki yazıyı okur.", ""),
    "browser": ("Playwright", "Ayrı bir Chrome açar, hesaplarını görmez.", ""),
    "context7": ("Context7", "Güncel programlama belgelerine bakar.", "context7.com"),
    "files": ("Filesystem", "Kandil klasöründeki dosyaları okur ve yazar.", ""),
    "chrome": ("Playwright Extension", "Kendi Chrome'unda, açık hesaplarınla iş yapar.", ""),
    "computer": ("Windows MCP", "Fareyi, klavyeyi ve ekranı kullanır.", ""),
}


def names_in(path) -> list[str]:
    return list(json.loads(Path(path).read_text(encoding="utf-8"))["mcpServers"])


def _row(name: str, found: dict | None) -> dict:
    title, about, site = ABOUT.get(name, (name, "", ""))
    row = {"name": name, "title": title, "about": about, "site": site, "state": "off", "tools": 0}
    if found is not None:
        row["tools"] = len(found.get("tools") or [])
        good = found.get("status") == "ready" and row["tools"]
        row["state"] = "ready" if good else "failed"
    return row


def overview(hubs: dict, check: bool = False, missing=()) -> list[dict]:
    """[{mode, servers}]. With `check` every server is really started once; what was closed is closed again.
    `missing`: permissions whose browser extension is not installed; their server answers but could not do anything."""
    def one(item):
        mode, hub = item
        if mode in missing:
            return {"mode": mode, "servers": [{**_row(n, None), "state": "missing"} for n in hub.names]}
        try:
            status = hub.probe() if check else hub.status()
            found = {s["name"]: s for s in status["servers"]} if status else None
        except (Exception, SystemExit):  # noqa: BLE001 - a broken tool file is a result here, not a crash
            found = {}
        return {"mode": mode, "servers": [_row(n, None if found is None else found.get(n, {})) for n in hub.names]}

    with ThreadPoolExecutor(max_workers=max(1, len(hubs))) as pool:
        return list(pool.map(one, hubs.items()))
