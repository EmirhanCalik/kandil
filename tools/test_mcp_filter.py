import json
import pathlib
import subprocess
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent


def run(*lines, options=()):
    p = subprocess.run([sys.executable, "-I", str(HERE / "mcp_filter.py"), "--allow", "good", "--drop-arg", "outputPath",
                        *options, "--", sys.executable, "-I", str(HERE / "fake_server.py")],
                       input="".join((x if isinstance(x, str) else json.dumps(x)) + "\n" for x in lines).encode(),
                       capture_output=True, timeout=30)
    return p.returncode, {m["id"]: m for m in map(json.loads, p.stdout.decode("utf-8").splitlines())}


def call(i, name, **args):
    return {"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": name, "arguments": args}}


class Filter(unittest.TestCase):
    def test_lists_only_allowed_tools_without_dropped_argument(self):
        code, out = run({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        tools = out[1]["result"]["tools"]
        self.assertEqual(code, 0)
        self.assertEqual([t["name"] for t in tools], ["good"])
        self.assertEqual(list(tools[0]["inputSchema"]["properties"]), ["q"])
        self.assertEqual(tools[0]["inputSchema"]["required"], ["q"])

    def test_allowed_call_passes_and_argument_is_dropped(self):
        _, out = run(call(2, "good", q="çığ", outputPath="C:/Windows/x.jpg"))
        self.assertEqual(out[2]["result"]["got"]["arguments"], {"q": "çığ"})

    def test_the_server_hears_the_given_name(self):
        hello = {"jsonrpc": "2.0", "id": 5, "method": "initialize",
                 "params": {"protocolVersion": "1", "clientInfo": {"name": "strata", "version": "2"}}}
        _, out = run(hello, options=("--client-name", "Kandil"))
        self.assertEqual(out[5]["result"]["got"], {"protocolVersion": "1", "clientInfo": {"name": "Kandil", "version": "2"}})
        _, out = run(hello)
        self.assertEqual(out[5]["result"]["got"]["clientInfo"]["name"], "strata")

    def test_other_tools_are_refused_even_when_called_by_name(self):
        _, out = run(call(3, "run_code", q="x"), {"jsonrpc": "2.0", "id": 4, "method": "tools/call"})
        self.assertIn("not allowed", out[3]["error"]["message"])
        self.assertIn("not allowed", out[4]["error"]["message"])

    def test_batch_and_broken_lines_do_not_bypass_the_check(self):
        _, out = run([call(5, "run_code")], "{broken", call(6, "good", q="ok"))
        self.assertNotIn(5, out)
        self.assertIn("error", out[None])
        self.assertIn("result", out[6])

    def test_other_methods_pass_unchanged(self):
        _, out = run({"jsonrpc": "2.0", "id": 7, "method": "initialize", "params": {"outputPath": "kept"}})
        self.assertEqual(out[7]["result"]["got"], {"outputPath": "kept"})

    def test_a_screen_packed_as_a_json_list_becomes_plain_lines(self):
        packed = json.dumps(["Ekran:\n├── (120,40) düğme \"Kaydet\"", "son"])
        texts = {8: (packed, 'Ekran:\n├── (120,40) düğme "Kaydet"\nson'), 9: ("[1, 2]", "[1, 2]"), 10: ("düz", "düz"),
                 11: ("[bozuk", "[bozuk"), 12: ("[]", "[]"), 13: ('["a", 1]', '["a", 1]')}
        calls = [call(i, "good", say=before) for i, (before, _) in texts.items()]
        _, out = run(*calls, options=["--join-text"])
        self.assertEqual({i: out[i]["result"]["content"][0]["text"] for i in texts},
                         {i: after for i, (_, after) in texts.items()})
        _, out = run(calls[0])
        self.assertEqual(out[8]["result"]["content"][0]["text"], packed)


if __name__ == "__main__":
    unittest.main()
