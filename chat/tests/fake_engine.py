"""A stand-in for the model program: fixed answers, same protocol. The last question decides what happens."""
import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MARKDOWN = """## Başlık

Bir **kalın** kelime ve $a^2+b^2=c^2$ formülü. Fiyat $5 ile $10 arası.

| Ürün | Fiyat |
|---|---|
| Çay | 20 |

```python
def topla(a, b):
    return a + b
```

<img src=x onerror="window.hacked=1"><script>window.hacked=1</script>[kötü](javascript:alert(1)) [iyi](https://example.com)
"""

OWNERS = {"dosya": ("files__", "path"), "yap": ("computer__", "shortcut"), "krom": ("chrome__", "url")}


def plan(body: dict):
    """-> list of (delay, delta) and the finish reason"""
    messages = body["messages"]
    last = messages[-1]
    asked = next(m["content"] for m in reversed(messages) if m["role"] == "user")
    if last["role"] == "tool":
        return [(0, {"content": f"Araç dedi ki: {last['content'][:60]}"})], "stop"
    words = asked if isinstance(asked, str) else asked[-1]["text"]
    if words.startswith("düzenle:") and any(t["function"]["name"] == "draw__edit" for t in body.get("tools") or []):
        change, _, number = words[8:].strip().partition(" no ")
        call = {"index": 0, "id": "c1", "type": "function", "function": {
            "name": "draw__edit", "arguments": json.dumps({"change": change, "title": change, "caption": "Resmi değiştirdim.",
                                                           **({"picture": int(number)} if number else {})})}}
        return [(0, {"tool_calls": [call]})], "tool_calls"
    if isinstance(asked, list):
        return [(0, {"content": "Resim görüldü: " + str(sum(p["type"] == "image_url" for p in asked))})], "stop"
    if asked.endswith("büyük kod, plan.]"):               # how hard is it?
        return [(0, {"content": {"zor": "**C**", "bilmem": "Bence orta"}.get(asked.split("\n")[0], "A")})], "stop"
    others = [t["function"]["name"] for t in body.get("tools") or [] if not t["function"]["name"].startswith("draw__")]
    if asked.startswith("ara:") and others:
        name = others[0]
        call = {"index": 0, "id": "c1", "type": "function", "function": {"name": name, "arguments": ""}}
        args = json.dumps({"url": asked[4:].strip()} if "http" in asked else {"query": asked[4:].strip()})
        return [(0, {"content": "Bakıyorum."}), (0, {"tool_calls": [call]}),
                (0, {"tool_calls": [{"index": 0, "function": {"arguments": args[:5]}}]}),
                (0, {"tool_calls": [{"index": 0, "function": {"arguments": args[5:]}}]})], "tool_calls"
    if asked.startswith("çiz:") and body.get("tools"):
        call = {"index": 0, "id": "c1", "type": "function", "function": {
            "name": "draw__picture", "arguments": json.dumps({
                "prompt": asked[4:].strip(), "title": asked[4:].strip(), "caption": "Bir resim çizdim.",
                **({"more": True} if asked.endswith("devam") else {})})}}
        return [(0, {"tool_calls": [call]})], "tool_calls"
    if asked == "boş":
        return [(0, {"reasoning_content": "Ne desem?"})], "stop"
    word, _, rest = asked.partition(":")
    if word in OWNERS and body.get("tools"):
        server, argument = OWNERS[word]
        name = next(t["function"]["name"] for t in body["tools"] if t["function"]["name"].startswith(server))
        call = {"index": 0, "id": "c1", "type": "function", "function": {
            "name": name, "arguments": json.dumps({argument: rest.strip()})}}
        return [(0, {"tool_calls": [call]})], "tool_calls"
    if asked == "yavaş":
        return [(0.05, {"content": f"parça{i} "}) for i in range(400)], "stop"
    if asked == "sessiz":
        return [(30, {"content": "geç"})], "stop"
    if asked == "biçim":
        return [(0, {"reasoning_content": "Önce düşündüm."}), *((0, {"content": MARKDOWN[i:i + 7]})
                                                               for i in range(0, len(MARKDOWN), 7))], "stop"
    if asked == "uzun":
        return [(0, {"content": "yarım"})], "length"
    return [(0, {"content": f"Cevap: {asked[-200:]} ({len(messages)} mesaj)"})], "stop"


class Handler(BaseHTTPRequestHandler):
    key = os.environ.get("STRATA_API_KEY") or os.environ.get("LLAMA_API_KEY") or ""
    seen: list = []

    def log_message(self, *args):
        pass

    def _json(self, status, value):
        data = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _allowed(self):
        if self.key and self.headers.get("Authorization") != f"Bearer {self.key}":
            self._json(401, {"error": {"message": "no key"}})
            return False
        return True

    def do_GET(self):
        if self._allowed():
            self._json(200, {"data": []})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if not self._allowed():
            return
        self.seen.append(body)
        if body["messages"][-1].get("content") == "bozuk":
            return self._json(400, {"error": {"message": "prompt is longer than the context"}})
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        steps, finish = plan(body)
        try:
            for delay, delta in steps:
                time.sleep(delay)
                self._event({"choices": [{"index": 0, "delta": delta, "finish_reason": None}]})
            self._event({"choices": [{"index": 0, "delta": {}, "finish_reason": finish}]})
            self._event({"choices": [], "usage": {"completion_tokens": len(steps)}})
            self.wfile.write(b"data: [DONE]\n\n")
        except OSError:
            pass

    def _event(self, value):
        self.wfile.write(b"data: " + json.dumps(value).encode() + b"\n\n")
        self.wfile.flush()


def serve(port: int = 0) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    return server


if __name__ == "__main__":
    serve(int(sys.argv[1])).serve_forever()
