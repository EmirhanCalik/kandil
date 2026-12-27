"""First step after cloning: writes chat/settings.json and engine.json for this folder and lists the files still missing.

    venv/Scripts/python.exe tools/prepare.py

Files that are already there stay as they are, so it can run again at any time.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

COPIES = {"chat/settings.example.json": "chat/settings.json", "engine.example.json": "engine.json"}


def prepare(root: Path) -> list[str]:
    """The files that were written. The chat fills in {root} itself, the engine cannot: it gets whole paths."""
    written = []
    (root / "data").mkdir(exist_ok=True)
    for source, target in COPIES.items():
        if (root / target).exists():
            continue
        text = (root / source).read_text(encoding="utf-8")
        if target == "engine.json":
            text = text.replace("{root}", root.as_posix())
        (root / target).write_text(text, encoding="utf-8")
        written.append(target)
    return written


def missing(root: Path) -> list[str]:
    """Programs and models named in the two files that are not on the disk yet."""
    found = []
    for name in COPIES.values():
        text = (root / name).read_text(encoding="utf-8").replace("{root}", root.as_posix())
        found += re.findall(r'"([^"]+\.(?:gguf|safetensors|exe)|[^"]+/tokenizer)"', text)
    return sorted({f for f in found if not Path(f).exists()})


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    for name in prepare(root):
        print("written:", name)
    absent = missing(root)
    for name in absent:
        print("missing:", name)
    print("Not everything is there yet, see README.md." if absent else "Ready: start chat/app.py")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
