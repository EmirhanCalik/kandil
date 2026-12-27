"""Echo MCP server for the tests: lists three tools and returns the arguments it was given."""
import json
import sys

sys.stdin.reconfigure(encoding="utf-8")
P = {"type": "object", "properties": {"q": {}, "outputPath": {}}, "required": ["q", "outputPath"]}
print("a log line that is not JSON", flush=True)
for line in sys.stdin:
    m = json.loads(line)
    r = {"tools": [{"name": n, "inputSchema": P} for n in ("good", "bad", "run_code")]} if m["method"] == "tools/list" \
        else {"got": m.get("params")}
    say = ((m.get("params") or {}).get("arguments") or {}).get("say")
    if say is not None:
        r["content"] = [{"type": "text", "text": say}]
    print(json.dumps({"jsonrpc": "2.0", "id": m.get("id"), "result": r}), flush=True)
