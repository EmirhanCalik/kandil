"""Stands in for the drawing program: same arguments, a plain picture. The prompt decides what happens."""
import sys
import time

from PIL import Image

sys.stdout.reconfigure(encoding="utf-8")               # Windows in English has no "ı" in its old character table
args = dict(zip(sys.argv[1::2], sys.argv[2::2], strict=True))
prompt, steps = args["-p"], int(args["--steps"])
print("[INFO ] loading", args, flush=True)
print("|====| 1095/1095 - 3.20GB/s", flush=True)
if "broken" in prompt:
    sys.exit("out of memory")
if "slow" in prompt or ("bekle" in prompt and args["-W"] == "768"):
    time.sleep(60)
if "-r" in args:                                       # a change: the old picture must be readable
    Image.open(args["-r"]).load()
for i in range(1, steps + 1):
    sys.stdout.write(f"\r|====| {i}/{steps} - 1.20s/it")
    sys.stdout.flush()
    time.sleep(0.02)
if "nothing" not in prompt:
    Image.new("RGB", (int(args["-W"]), int(args["-H"])), "olive" if "-r" in args else "teal").save(args["-o"])
