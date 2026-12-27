"""Speaks like pointer.py without drawing anything. An order whose text contains "ESC" plays the user pressing Esc."""
import json
import sys

print("ready", flush=True)
for line in sys.stdin:
    print("esc" if "ESC" in json.loads(line)["text"] else "at", flush=True)
