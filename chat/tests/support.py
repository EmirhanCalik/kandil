from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]      # tools/verify.mjs sets the import path


class FakeHub:
    """Stands in for the tool programs; remembers what was called."""

    def __init__(self, name="search__web_search_exa", result="bulundu", ok=True):
        self.name, self.result, self.ok, self.calls, self.closed = name, result, ok, [], False

    def openai_tools(self):
        return [{"type": "function", "function": {"name": self.name, "description": "", "parameters": {"type": "object"}}}]

    def call(self, name, args, cancel=None):
        self.calls.append((name, args))
        if isinstance(self.result, Exception):
            raise self.result
        return {"ok": self.ok, "text": self.result}

    def status(self):
        server = self.name.split("__")[0]
        return {"servers": [{"name": server, "status": "ready" if self.ok else "failed", "tools": self.openai_tools()}]}

    def start(self):
        pass

    def wait(self, timeout):
        pass

    def close(self):
        self.closed = True
