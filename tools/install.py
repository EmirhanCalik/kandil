"""Sets Kandil up on a new computer: packages, engines, models, settings and a desktop shortcut.

    python tools/install.py            asks what you want
    python tools/install.py --chat     only the chat, no questions
    python tools/install.py --all      also drawing, mouse and keyboard, and the shortcut

It can be stopped and started again at any time: what is there stays, a cut download goes on where it stopped.
Every download is pinned in downloads.json, with the checksum its publisher gives.
"""
from __future__ import annotations

import ctypes
import hashlib
import http.client
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from collections.abc import Callable
from pathlib import Path

import prepare

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ("https://github.com/AtomicBot-ai/atomic-engine", "atomic-v0.1.66-r14", "8c8cc0af7e8c92f05922e3024f454c895c2de66e")
MODEL = "models/Qwen4-35B-A3B-AD-Q4_K_M-v2.gguf"
SPARE = 3 * 10**9               # for the Python packages, and so that the disk is not full afterwards
CHUNK = 1 << 20
TRIES = 8                       # in a row without a single new byte
SHORTCUT = """$desktop = [Environment]::GetFolderPath('Desktop')
$s = (New-Object -ComObject WScript.Shell).CreateShortcut("$desktop\\Kandil.lnk")
$s.TargetPath = "$env:KANDIL\\venv\\Scripts\\pythonw.exe"; $s.Arguments = '"' + "$env:KANDIL\\chat\\app.py" + '"'
$s.WorkingDirectory = $env:KANDIL; $s.IconLocation = "$env:KANDIL\\chat\\web\\kandil.ico"; $s.Save()"""


class Stop(Exception):
    """Setup cannot go on. The text is for the user."""


def turkish() -> bool:
    return ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x1F if sys.platform == "win32" else False


TURKISH = turkish()


def t(tr: str, en: str) -> str:
    return tr if TURKISH else en


def gb(n: float) -> str:
    return f"{n / 1e9:.1f} GB"


# ---- downloads

def place(root: Path, item: dict) -> Path:
    """The file that shows that this download is done."""
    return root / item["unpack"] / item["proof"] if "unpack" in item else root / item["to"]


def is_there(root: Path, item: dict) -> bool:
    path = place(root, item)
    return path.is_file() and ("unpack" in item or path.stat().st_size == item["size"])


def half(root: Path, item: dict) -> Path:
    if "unpack" in item:
        return root / "data" / "setup" / (item["url"].rsplit("/", 1)[1] + ".part")
    return root / (item["to"] + ".part")


def space_needed(root: Path, items: list[dict]) -> int:
    total = SPARE
    for item in items:
        if not is_there(root, item):
            part = half(root, item)
            total += item["size"] - (part.stat().st_size if part.exists() else 0) + item.get("unpacked", 0)
    return total


def fetch(item: dict, part: Path, show: Callable[[int], None], wait: Callable[[float], None] = time.sleep) -> None:
    """Fills `part` until it is whole and right. Goes on after a cut, also one from an earlier start."""
    part.parent.mkdir(parents=True, exist_ok=True)
    size, seen = item["size"], hashlib.sha256()
    with part.open("a+b") as f:
        f.seek(0)
        while piece := f.read(CHUNK):
            seen.update(piece)
        failed = 0
        while (have := f.tell()) < size:
            why = "cut"
            try:
                ask = urllib.request.Request(item["url"], headers={"Range": f"bytes={have}-", "User-Agent": "kandil-install"})
                with urllib.request.urlopen(ask, timeout=30) as r:
                    if have and r.status != 206:                     # the server starts from the beginning, so do we
                        f.seek(0)
                        f.truncate()
                        seen = hashlib.sha256()
                    while f.tell() <= size and (piece := r.read(CHUNK)):
                        f.write(piece)
                        seen.update(piece)
                        show(f.tell())
            except urllib.error.HTTPError as e:
                if e.code in (401, 403, 404, 410):
                    raise Stop(t(f"Dosya artık bu adreste yok ({e.code}): {item['url']}",
                                 f"The file is no longer at this address ({e.code}): {item['url']}")) from e
                why = str(e)
            except (http.client.HTTPException, urllib.error.URLError, TimeoutError, ConnectionError) as e:
                why = str(e) or type(e).__name__
            failed = 0 if f.tell() > have else failed + 1
            if failed == TRIES:
                raise Stop(t(f"İndirme sürmüyor ({why}). İnterneti denetle, sonra aynı komutu yeniden çalıştır: "
                             "kaldığı yerden sürer.",
                             f"The download does not go on ({why}). Check the internet, then run the same command again: "
                             "it goes on where it stopped."))
            if f.tell() < size:
                wait(min(30, 2 ** failed))
        right = f.tell() == size and seen.hexdigest() == item["sha256"]
    if not right:
        part.unlink()
        raise Stop(t(f"İnen dosya bozuk, sildim: {part.name}. Aynı komutu yeniden çalıştır.",
                     f"The downloaded file is damaged and was deleted: {part.name}. Run the same command again."))


def unpack(archive: Path, folder: Path, proof: str) -> None:
    """All files first beside their place. The proof moves last, so a cut unpacking is done again."""
    fresh = folder.parent / (folder.name + ".new")
    shutil.rmtree(fresh, ignore_errors=True)
    with zipfile.ZipFile(archive) as z:
        if proof not in z.namelist():
            raise Stop(t(f"{archive.name} içinde {proof} yok.", f"There is no {proof} in {archive.name}."))
        z.extractall(fresh)                                          # removes ".." and drive letters itself
    files = [p for p in fresh.rglob("*") if p.is_file()]
    for p in sorted(files, key=lambda p: p == fresh / proof):
        target = folder / p.relative_to(fresh)
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(p, target)
    shutil.rmtree(fresh)


def progress(name: str, size: int) -> Callable[[int], None]:
    start = last = time.monotonic()
    first: int | None = None

    def show(have: int) -> None:
        nonlocal last, first
        now = time.monotonic()
        first = have if first is None else first
        if now - last < 0.5 and have < size:
            return
        last = now
        speed = max(have - first, 0) / max(now - start, 0.001)
        left = f", {(size - have) / speed / 60:.0f} {t('dk kaldı', 'min left')}" if speed and have < size else ""
        print(f"\r  {name[:44]}  {gb(have)} / {gb(size)}, {speed / 1e6:.0f} MB/s{left}".ljust(110), end="", flush=True)
    return show


def download(root: Path, items: list[dict]) -> None:
    for n, item in enumerate(items, 1):
        name = item["url"].rsplit("/", 1)[1]
        if is_there(root, item):
            print(f"[{n}/{len(items)}] {name}: {t('zaten var', 'already there')}")
            continue
        target = place(root, item)
        if target.exists():
            raise Stop(t(f"Bu dosya var ama boyu farklı, dokunmadım: {target}. Yenisini istiyorsan adını değiştir ya da sil.",
                         f"This file is there with another size, it was left alone: {target}. "
                         "Rename or delete it to get the new one."))
        print(f"[{n}/{len(items)}] {name}")
        part = half(root, item)
        fetch(item, part, progress(name, item["size"]))
        print()
        if "unpack" in item:
            unpack(part, root / item["unpack"], item["proof"])
            part.unlink()
        else:
            os.replace(part, target)


# ---- the other steps

def run(*command: str | Path, **how) -> None:
    done = subprocess.run([str(c) for c in command], check=False, **how)
    if done.returncode:
        said = " ".join(map(str, command))
        raise Stop(t(f"Bu komut hata verdi: {said}", f"This command failed: {said}"))


def python_of(root: Path, name: str) -> Path:
    return root / name / "Scripts" / "python.exe"


def packages(root: Path, name: str, *what: str) -> None:
    if not python_of(root, name).exists():
        run(sys.executable, "-m", "venv", root / name)
    run(python_of(root, name), "-m", "pip", "install", "-q", "--disable-pip-version-check", *what, cwd=root)


def engine_source(root: Path) -> None:
    address, tag, commit = ENGINE
    if not (root / "src").exists():
        run("git", "-c", "advice.detachedHead=false", "clone", "-q", "--branch", tag, "--depth", "1", address, root / "src")
    got = subprocess.run(["git", "-C", str(root / "src"), "rev-parse", "HEAD"], capture_output=True, text=True, check=False)
    if got.stdout.strip() != commit:
        raise Stop(t(f"src klasöründe beklenen sürüm yok ({tag}). Klasörü sil, aynı komutu yeniden çalıştır.",
                     f"The src folder is not the expected version ({tag}). Delete the folder and run the same command again."))


def tokenizer(root: Path) -> None:
    if not (root / "models" / "tokenizer" / "vocab.json").exists():  # written last
        run(python_of(root, "venv"), "-X", "utf8", root / "src/terminal/tools/strata_tokenizer.py", "--gguf", root / MODEL,
            "--out", root / "models")


def shortcut(root: Path) -> None:
    run("powershell", "-NoProfile", "-NonInteractive", "-Command", SHORTCUT, env={**os.environ, "KANDIL": str(root)})


# ---- the computer

def memory() -> float:
    class Status(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong), *((n, ctypes.c_ulonglong) for n in "abcdefg")]
    s = Status(length=ctypes.sizeof(Status))
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
    return s.a / 2**30


def graphics_memory() -> float:
    try:
        said = subprocess.run(["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
                              capture_output=True, text=True, timeout=20, check=True).stdout
        return max(float(line) for line in said.split("\n") if line.strip()) / 1024
    except (OSError, subprocess.SubprocessError, ValueError):
        return 0


def warnings() -> list[str]:
    """What may make Kandil slow or leave a part of it out. None of it stops the setup."""
    found = []
    if (card := graphics_memory()) < 7.5:
        found.append(t(f"8 GB bellekli bir NVIDIA ekran kartı gerekiyor, bulunan: {card:.0f} GB.",
                       f"An NVIDIA graphics card with 8 GB of memory is needed, found: {card:.0f} GB."))
    if (ram := memory()) < 60:
        found.append(t(f"64 GB RAM ile denendi, bu bilgisayarda {ram:.0f} GB var.",
                       f"Kandil was tried with 64 GB of RAM, this computer has {ram:.0f} GB."))
    for program, use in (("npx", "Node.js"), ("uvx", "uv")):
        if not shutil.which(program):
            found.append(t(f"{use} yok: internet, klasör ve Chrome düğmelerinin bir kısmı çalışmaz.",
                           f"{use} is missing: some of the internet, folder and Chrome switches will not work."))
    return found


def check_computer() -> None:
    if sys.platform != "win32":
        raise Stop("Kandil runs on Windows only.")
    if sys.version_info < (3, 13) or sys.maxsize < 2**32:
        raise Stop(t("64 bit Python 3.13 veya üstü gerekiyor.", "Python 3.13 or newer, 64 bit, is needed."))
    if not shutil.which("git"):
        raise Stop(t("Git yok. Kur, yeni bir PowerShell penceresi aç ve yeniden dene.",
                     "Git is missing. Install it, open a new PowerShell window and try again."))


def wanted(question: str) -> bool:
    try:
        return input(f"{question} {t('[e/h]', '[y/n]')} ").strip().lower()[:1] in ("e", "y")
    except EOFError:
        return False


def setup(root: Path, choice: str, downloads: list[dict]) -> None:
    check_computer()
    for w in warnings():
        print("!", w)

    def yes(tr: str, en: str) -> bool:
        return choice == "--all" or (not choice and wanted(t(tr, en)))
    drawing = yes("Resim çizme ve fotoğraf değiştirme de kurulsun mu? (yaklaşık 15 GB)",
                  "Also drawing and changing photos? (about 15 GB)")
    computer = yes("Fare ve klavye izni için gereken araç da kurulsun mu?",
                   "Also the tool for the mouse and keyboard permission?")
    link = yes("Masaüstüne kısayol konsun mu?", "Put a shortcut on the desktop?")

    items = [i for i in downloads if i["part"] == "chat" or drawing]
    need, free = space_needed(root, items), shutil.disk_usage(root).free
    if need > free:
        raise Stop(t(f"Diskte yer yetmiyor: {gb(need)} gerekiyor, {gb(free)} boş.",
                     f"Not enough disk space: {gb(need)} needed, {gb(free)} free."))
    print(t("Python paketleri", "Python packages"))
    packages(root, "venv", "-r", "requirements.txt")
    engine_source(root)
    download(root, items)
    tokenizer(root)
    if computer:
        print("windows-mcp")
        packages(root, "winmcp", "windows-mcp==0.8.5")
    prepare.prepare(root)
    absent = [f for f in prepare.missing(root) if drawing or "/drawing/" not in f]
    if absent:
        raise Stop(t("Şu dosyalar eksik kaldı: ", "These files are still missing: ") + ", ".join(absent))
    if link:
        try:
            shortcut(root)
        except Stop:                                                 # everything else is ready, so only say it
            print(t("! Masaüstü kısayolu yapılamadı.", "! The desktop shortcut could not be made."))
    print(t("\nHazır. Başlatmak için: ", "\nReady. To start: ") + r"venv\Scripts\pythonw chat\app.py")


def main(args: list[str], root: Path = ROOT) -> int:
    if args not in ([], ["--chat"], ["--all"]):
        print(__doc__)
        return 2
    try:
        setup(root, "".join(args), json.loads((root / "tools" / "downloads.json").read_text(encoding="utf-8")))
    except Stop as e:
        print(f"\n{e}")
        return 1
    except OSError as e:                                             # a full disk, a file in use
        print(f"\n{e}\n" + t("Aynı komut kaldığı yerden sürer.", "The same command goes on where it stopped."))
        return 1
    except KeyboardInterrupt:
        print(t("\nDurdu. Aynı komut kaldığı yerden sürer.", "\nStopped. The same command goes on where it stopped."))
        return 1
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
