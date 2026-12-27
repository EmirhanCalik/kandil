"""A tiny tool server (MCP over stdin/stdout) for the browser tests. Reaches nothing.
Called with "computer", "files" or "chrome" it offers a keyboard, file or page tool instead of a search."""
import json
import sys
import time

sys.stdin.reconfigure(encoding="utf-8")
sys.stdout.reconfigure(encoding="utf-8")
TOOL = {"name": "web_search_exa", "description": "search",
        "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}}}
if sys.argv[1:] == ["computer"]:
    TOOL = {"name": "Shortcut", "description": "keys",
            "inputSchema": {"type": "object", "properties": {"shortcut": {"type": "string"}}}}
if sys.argv[1:] == ["files"]:
    TOOL = {"name": "read_text_file", "description": "read",
            "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}}}}
if sys.argv[1:] == ["chrome"]:
    TOOL = {"name": "browser_navigate", "description": "open",
            "inputSchema": {"type": "object", "properties": {"url": {"type": "string"}}}}

for line in sys.stdin:
    m = json.loads(line)
    if "id" not in m:
        continue
    if m["method"] == "initialize":
        r = {"protocolVersion": m["params"]["protocolVersion"], "capabilities": {"tools": {}},
             "serverInfo": {"name": "fake", "version": "1"}}
    elif m["method"] == "tools/list":
        r = {"tools": [TOOL]}
    elif m["method"] == "tools/call":
        time.sleep(1 if sys.argv[1:] == ["chrome"] else 0)           # Chrome waits for its approval page
        said = "sonuç: " + json.dumps(m["params"]["arguments"], ensure_ascii=False)
        r = {"content": [{"type": "text", "text": said}]}
    else:
        r = {}
    print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r}, ensure_ascii=False), flush=True)
