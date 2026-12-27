import contextlib
import hashlib
import io
import json
import re
import tempfile
import threading
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import install
import prepare

ROOT = Path(__file__).resolve().parents[1]
DOWNLOADS = json.loads((ROOT / "tools/downloads.json").read_text(encoding="utf-8"))


class Files(BaseHTTPRequestHandler):
    """Serves server.files. server.cuts: how many bytes the next answers send before the line breaks."""
    def do_GET(self):
        self.server.asked.append(self.headers["Range"])
        data = self.server.files.get(self.path)
        if data is None:
            return self.send_error(404)
        start = int(re.fullmatch(r"bytes=(\d+)-", self.headers["Range"]).group(1)) if self.server.ranges else 0
        self.send_response(206 if self.server.ranges else 200)
        self.send_header("Content-Length", str(len(data) - start))
        self.end_headers()
        cut = self.server.cuts.pop(0) if self.server.cuts else len(data)
        self.wfile.write(data[start:start + cut])

    def log_message(self, *_):
        pass


class Base(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name) / "Işıklı klasör"
        self.root.mkdir()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Files)
        self.server.files, self.server.cuts, self.server.asked, self.server.ranges = {}, [], [], True
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        p = mock.patch.object(install, "TURKISH", False)
        p.start()
        self.addCleanup(p.stop)

    def item(self, name, data, **more):
        self.server.files["/" + name] = data
        return {"part": "chat", "url": f"http://127.0.0.1:{self.server.server_port}/{name}", "size": len(data),
                "sha256": hashlib.sha256(data).hexdigest(), **more}

    def download(self, *items):
        with contextlib.redirect_stdout(io.StringIO()) as said, mock.patch.object(install.time, "sleep"):
            install.download(self.root, list(items))
        return said.getvalue()


class Download(Base):
    data = bytes(range(256)) * 9000                       # more than two chunks

    def setUp(self):
        super().setUp()
        self.model = self.item("m.gguf", self.data, to="models/m.gguf")

    def fetch(self):
        install.fetch(self.model, install.half(self.root, self.model), lambda have: None, self.waits.append)

    waits: list

    def test_a_file_lands_and_is_not_fetched_twice(self):
        self.download(self.model)
        self.assertEqual((self.root / "models/m.gguf").read_bytes(), self.data)
        self.assertEqual([p.name for p in (self.root / "models").iterdir()], ["m.gguf"])
        self.assertIn("already there", self.download(self.model))
        self.assertEqual(len(self.server.asked), 1)

    def test_goes_on_after_a_cut_line(self):
        self.server.cuts = [1000, 5000]
        self.download(self.model)
        self.assertEqual((self.root / "models/m.gguf").read_bytes(), self.data)
        self.assertEqual(self.server.asked, ["bytes=0-", "bytes=1000-", "bytes=6000-"])

    def test_goes_on_after_a_new_start(self):
        part = install.half(self.root, self.model)
        part.parent.mkdir()
        part.write_bytes(self.data[:70000])
        self.download(self.model)
        self.assertEqual(self.server.asked, ["bytes=70000-"])
        self.assertEqual((self.root / "models/m.gguf").read_bytes(), self.data)

    def test_a_server_that_cannot_go_on_starts_again(self):
        self.server.ranges = False
        self.server.cuts = [1000]
        self.download(self.model)
        self.assertEqual((self.root / "models/m.gguf").read_bytes(), self.data)

    def test_a_damaged_file_never_gets_its_name(self):
        self.model["sha256"] = "0" * 64
        with self.assertRaisesRegex(install.Stop, "damaged"):
            self.download(self.model)
        self.assertEqual(list((self.root / "models").iterdir()), [])

    def test_a_longer_file_is_damaged_too(self):
        self.server.files["/m.gguf"] = self.data + b"x" * (3 * install.CHUNK)
        with self.assertRaisesRegex(install.Stop, "damaged"):
            self.download(self.model)

    def test_gives_up_without_progress_and_keeps_the_part(self):
        self.waits = []
        self.server.cuts = [1000] + [0] * 50
        with self.assertRaisesRegex(install.Stop, "same command again"):
            self.fetch()
        self.assertEqual(len(self.server.asked), 1 + install.TRIES)
        self.assertEqual(install.half(self.root, self.model).stat().st_size, 1000)
        self.assertLessEqual(max(self.waits), 30)

    def test_a_file_that_is_gone_is_said_at_once(self):
        self.server.files.clear()
        with self.assertRaisesRegex(install.Stop, "404"):
            self.download(self.model)
        self.assertEqual(len(self.server.asked), 1)

    def test_an_own_file_of_another_size_stays(self):
        (self.root / "models").mkdir()
        (self.root / "models/m.gguf").write_bytes(b"mine")
        with self.assertRaisesRegex(install.Stop, "left alone"):
            self.download(self.model)
        self.assertEqual((self.root / "models/m.gguf").read_bytes(), b"mine")

    def test_space(self):
        self.assertEqual(install.space_needed(self.root, [self.model]), install.SPARE + len(self.data))
        part = install.half(self.root, self.model)
        part.parent.mkdir()
        part.write_bytes(b"x" * 500)
        self.assertEqual(install.space_needed(self.root, [self.model]), install.SPARE + len(self.data) - 500)
        self.download(self.item("n", b"n", to="n"))
        self.assertEqual(install.space_needed(self.root, [self.item("n", b"n", to="n")]), install.SPARE)


class Archives(Base):
    def zip(self, name, files, proof):
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, "w") as z:
            for path, data in files.items():
                z.writestr(path, data)
        return self.item(name, packed.getvalue(), unpack="llamacpp", proof=proof, unpacked=10)

    def test_two_archives_in_one_folder(self):
        self.download(self.zip("a.zip", {"run.exe": "1", "data/x.bin": "2"}, "run.exe"),
                      self.zip("b.zip", {"cu.dll": "3"}, "cu.dll"))
        found = {p.relative_to(self.root).as_posix() for p in self.root.rglob("*") if p.is_file()}
        self.assertEqual(found, {"llamacpp/run.exe", "llamacpp/data/x.bin", "llamacpp/cu.dll"})     # no archive is left

    def test_nothing_lands_outside_the_folder(self):
        self.download(self.zip("a.zip", {"run.exe": "1", "../../evil.txt": "2", "C:/evil.txt": "3"}, "run.exe"))
        self.assertFalse(list(self.root.parent.glob("evil.txt")) + list(self.root.glob("evil.txt")))
        self.assertTrue(all((self.root / "llamacpp") in p.parents for p in self.root.rglob("evil.txt")))

    def test_an_archive_without_its_program(self):
        with self.assertRaisesRegex(install.Stop, "run.exe"):
            self.download(self.zip("a.zip", {"other.exe": "1"}, "run.exe"))
        self.assertFalse((self.root / "llamacpp").exists())


class Whole(Base):
    """All steps in order, without the internet and without other programs."""
    broken = None                  # a word in a command, and what happens when it runs

    def go(self, *args, answers=(), free=10**12):
        (self.root / "tools").mkdir(exist_ok=True)
        for name in prepare.COPIES:
            (self.root / name).parent.mkdir(exist_ok=True)
            (self.root / name).write_bytes((ROOT / name).read_bytes())
        (self.root / "tools/downloads.json").write_text(json.dumps(DOWNLOADS), encoding="utf-8")
        self.ran, self.got = [], []

        def fetched(root, items):
            self.got = items
            for i in items:
                install.place(root, i).parent.mkdir(parents=True, exist_ok=True)
                install.place(root, i).touch()

        def ran(*command, **_):
            self.ran.append(" ".join(map(str, command)))
            if self.broken and self.broken[0] in self.ran[-1]:
                raise self.broken[1]
            if "-m venv" in self.ran[-1]:
                install.python_of(command[-1].parent, command[-1].name).parent.mkdir(parents=True)
                install.python_of(command[-1].parent, command[-1].name).touch()
            if "strata_tokenizer" in self.ran[-1]:
                (self.root / "models/tokenizer").mkdir(exist_ok=True)
                (self.root / "models/tokenizer/vocab.json").touch()
        with mock.patch.multiple(install, download=fetched, run=ran, engine_source=mock.DEFAULT, warnings=lambda: ["slow"]), \
                mock.patch.object(install.shutil, "disk_usage", return_value=mock.Mock(free=free)), \
                mock.patch("builtins.input", side_effect=list(answers) or EOFError), \
                contextlib.redirect_stdout(io.StringIO()) as said:
            code = install.main(list(args), self.root)
        return code, said.getvalue()

    def test_only_the_chat(self):
        code, said = self.go("--chat")
        self.assertEqual(code, 0, said)
        self.assertEqual({i["part"] for i in self.got}, {"chat"})
        self.assertIn("Ready", said)
        self.assertTrue((self.root / "chat/settings.json").exists())
        self.assertFalse([c for c in self.ran if "windows-mcp" in c or "powershell" in c])

    def test_everything(self):
        code, said = self.go("--all")
        self.assertEqual(code, 0, said)
        self.assertEqual(self.got, DOWNLOADS)
        self.assertEqual(prepare.missing(self.root), [])
        self.assertTrue([c for c in self.ran if "windows-mcp==0.8.5" in c])
        self.assertTrue(self.ran[-1].startswith("powershell"))

    def test_a_second_start_repeats_only_what_is_not_finished(self):
        self.go("--chat")
        self.go("--chat")
        self.assertFalse([c for c in self.ran if "-m venv" in c or "strata_tokenizer" in c])
        (self.root / "models/tokenizer/vocab.json").unlink()                # stopped half way
        self.go("--chat")
        self.assertTrue([c for c in self.ran if "strata_tokenizer" in c])

    def test_asks_for_each_part(self):
        code, _ = self.go(answers=["n", "y", "Evet"])
        self.assertEqual((code, {i["part"] for i in self.got}), (0, {"chat"}))
        self.assertTrue([c for c in self.ran if "windows-mcp" in c] and [c for c in self.ran if "powershell" in c])

    def test_a_full_disk_stops_before_anything_is_done(self):
        code, said = self.go("--chat", free=10**9)
        self.assertEqual((code, self.ran, self.got), (1, [], []))
        self.assertIn("Not enough disk space", said)

    def test_a_failed_shortcut_does_not_spoil_the_rest(self):
        self.broken = ("powershell", install.Stop("no"))
        code, said = self.go("--all")
        self.assertEqual(code, 0)
        self.assertRegex(said, "(?s)shortcut could not be made.*Ready")

    def test_a_failed_step_is_said_without_a_traceback(self):
        for error in (install.Stop("pip is unhappy"), OSError(28, "No space left on device"), KeyboardInterrupt()):
            with self.subTest(error=error):
                self.broken = ("pip install", error)
                code, said = self.go("--chat")
                self.assertEqual((code, self.got), (1, []))
                self.assertIn(str(error) or "Stopped", said)

    def test_an_unknown_word_shows_the_help(self):
        self.assertEqual(self.go("--everything")[0], 2)
        self.assertEqual(self.ran, [])


class Lists(unittest.TestCase):
    def test_downloads_are_pinned(self):
        for i in DOWNLOADS:
            self.assertRegex(i["url"], r"^https://(github\.com/.+/releases/download/|huggingface\.co/.+/resolve/[0-9a-f]{40}/)")
            self.assertRegex(i["sha256"], r"^[0-9a-f]{64}$")

    def test_the_settings_need_exactly_these_files(self):
        named = "".join((ROOT / n).read_text(encoding="utf-8") for n in prepare.COPIES)
        needed = set(re.findall(r"\{root\}/([^\"]+\.(?:gguf|safetensors|exe))", named)) - {"venv/Scripts/python.exe"}
        given = {install.place(Path(), i).as_posix() for i in DOWNLOADS}
        self.assertEqual(needed, {g for g in given if not g.endswith(".dll")})
        self.assertIn(install.MODEL, given)

    def test_both_readmes_name_every_file_and_version(self):
        for readme in ("README.md", "README.tr.md"):
            text = (ROOT / readme).read_text(encoding="utf-8")
            for word in [install.ENGINE[1], "windows-mcp==0.8.5", *(i["url"].rsplit("/", 1)[1] for i in DOWNLOADS)]:
                self.assertIn(word, text, readme)
        self.assertIn(install.ENGINE[2], (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))

    def test_both_readmes_give_the_same_requirements(self):
        numbers = []
        for readme, title in (("README.md", "Requirements"), ("README.tr.md", "Gerekenler")):
            text = (ROOT / readme).read_text(encoding="utf-8").split(f"## {title}\n")[1].split("\n## ")[0]
            numbers.append(sorted(re.findall(r"\d+(?:\.\d+)?", text)))
            self.assertIn(f"/blob/{install.ENGINE[2]}/", text)
        self.assertEqual(*numbers)


if __name__ == "__main__":
    unittest.main()
