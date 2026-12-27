"""Allowlist in front of a stdio MCP server.

    python -I mcp_filter.py --allow a,b,c [--drop-arg outputPath] [--join-text] [--client-name NAME] -- command args...

The engine runs tool calls without asking, so tools that can run code or write anywhere must not reach the model:
only allowed tools are listed, a call to any other one is refused here, and dropped arguments never reach the server.
--join-text: a text result that is a JSON list of texts (windows-mcp sends the screen like that) becomes plain lines.
--client-name: the name the server hears, for servers that show it to the user (the approval page in Chrome).
"""
import argparse
import json
import shutil
import subprocess
import sys
import threading


def filter_request(msg, allow, drop):
    """(message to forward or None, reply to send back or None)."""
    if not isinstance(msg, dict):                             # JSON-RPC batches would bypass the check
        return None, {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "batches are not allowed"}}
    if msg.get("method") != "tools/call":
        return msg, None
    params = msg.get("params") or {}
    if params.get("name") not in allow:
        return None, {"jsonrpc": "2.0", "id": msg.get("id"),
                      "error": {"code": -32602, "message": f"tool {params.get('name')!r} is not allowed"}}
    args = {k: v for k, v in (params.get("arguments") or {}).items() if k not in drop}
    return {**msg, "params": {**params, "arguments": args}}, None


def filter_response(msg, allow, drop):
    result = msg.get("result") if isinstance(msg, dict) else None
    if not isinstance(result, dict) or not isinstance(result.get("tools"), list):
        return msg
    tools = []
    for t in result["tools"]:
        if t.get("name") not in allow:
            continue
        schema = dict(t.get("inputSchema") or {})
        if drop and isinstance(schema.get("properties"), dict):
            schema["properties"] = {k: v for k, v in schema["properties"].items() if k not in drop}
            if "required" in schema:
                schema["required"] = [k for k in schema["required"] if k not in drop]
        tools.append({**t, "inputSchema": schema})
    return {**msg, "result": {**result, "tools": tools}}


def rename_client(msg, name):
    if not name or not isinstance(msg, dict) or msg.get("method") != "initialize":
        return msg
    params = msg.get("params") or {}
    return {**msg, "params": {**params, "clientInfo": {**(params.get("clientInfo") or {}), "name": name}}}


def plain(text):
    try:
        parts = json.loads(text)
    except ValueError:
        return text
    return "\n".join(parts) if isinstance(parts, list) and parts and all(isinstance(p, str) for p in parts) else text


def join_text(msg):
    result = msg.get("result") if isinstance(msg, dict) else None
    if not isinstance(result, dict) or not isinstance(result.get("content"), list):
        return msg
    content = [{**c, "text": plain(c["text"])} if isinstance(c, dict) and isinstance(c.get("text"), str) else c
               for c in result["content"]]
    return {**msg, "result": {**result, "content": content}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--allow", required=True)
    ap.add_argument("--drop-arg", action="append", default=[])
    ap.add_argument("--join-text", action="store_true")
    ap.add_argument("--client-name")
    ap.add_argument("command", nargs=argparse.REMAINDER)
    a = ap.parse_args()
    command = a.command[1:] if a.command[:1] == ["--"] else a.command
    if not command:
        ap.error("no command")
    allow, drop = set(a.allow.split(",")), set(a.drop_arg)
    child = subprocess.Popen([shutil.which(command[0]) or command[0], *command[1:]],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    lock = threading.Lock()

    def send(msg):
        with lock:
            sys.stdout.buffer.write(json.dumps(msg, ensure_ascii=False).encode("utf-8") + b"\n")
            sys.stdout.buffer.flush()

    def from_client():
        try:
            for line in sys.stdin.buffer:
                if not line.strip():
                    continue
                try:
                    msg = json.loads(line)
                except ValueError:                            # never forward what could not be checked
                    continue
                forward, reply = filter_request(rename_client(msg, a.client_name), allow, drop)
                if reply is not None:
                    send(reply)
                if forward is not None:
                    child.stdin.write(json.dumps(forward, ensure_ascii=False).encode("utf-8") + b"\n")
                    child.stdin.flush()
        except OSError:
            pass
        finally:
            try:
                child.stdin.close()
            except OSError:
                pass

    threading.Thread(target=from_client, daemon=True).start()
    for line in child.stdout:
        try:
            msg = json.loads(line)
        except ValueError:                                    # a stray log line is not protocol
            continue
        msg = filter_response(msg, allow, drop)
        send(join_text(msg) if a.join_text else msg)
    return child.wait()


if __name__ == "__main__":
    sys.exit(main())
