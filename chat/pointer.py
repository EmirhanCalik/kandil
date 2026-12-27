"""The coloured pointer that shows where the model is about to act, and the Esc key that stops it.

A separate program, started for one answer. One JSON line in moves the pointer: {"x": 5, "y": 9, "press": true, "text": "Kaydet"}.
Lines out: "ready", "at" when the pointer has arrived, "esc" when the user pressed the real Esc key.
Its windows let every click through and never take the focus. It never moves or clicks the mouse itself.
"""
from __future__ import annotations

import ctypes
import json
import math
import queue
import sys
import threading
import time
from ctypes import wintypes as w

from PIL import Image, ImageDraw, ImageFilter, ImageFont

COLOR = (214, 36, 110)
BANNER = "Kandil bilgisayarı kullanıyor. Durdurmak için Esc"
SMOOTH = 4                                             # shapes are drawn this much larger, then reduced
FONT = r"C:\Windows\Fonts\segoeuib.ttf"
RIPPLE_S = 0.45


# -------------------------------------------------------------------------------------------- movement
def travel_time(distance: float) -> float:
    return min(0.62, 0.22 + distance / 2600)


def path(start, end, share: float):
    """A hand does not move in a straight line: the way bends a little to one side."""
    t = min(1.0, max(0.0, share))
    s = t * t * t * (t * (6 * t - 15) + 10)
    (x0, y0), (x1, y1) = start, end
    bend = 0.09 * math.sin(math.pi * s)
    return (x0 + (x1 - x0) * s - (y1 - y0) * bend, y0 + (y1 - y0) * s + (x1 - x0) * bend)


# -------------------------------------------------------------------------------------------- pictures
def _font(size: int):
    try:
        return ImageFont.truetype(FONT, size)
    except OSError:
        return ImageFont.load_default(size)


def pointer_picture(scale: float, text: str = "", ripple: float | None = None):
    """-> (picture, the point in it that marks the target). `ripple` runs from 0 to 1 after a click."""
    k = scale * SMOOTH
    font = _font(round(13 * k))
    text = text if len(text) <= 34 else text[:33] + "…"
    wide = font.getlength(text) / k if text else 0
    size = (round((60 + wide + 50) * k), round(108 * k))
    tip = (round(46 * k), round(46 * k))
    im = Image.new("RGBA", size, (*COLOR, 0))
    d = ImageDraw.Draw(im)
    if ripple is not None and ripple < 1:
        r = (8 + 34 * (1 - (1 - ripple) ** 3)) * k
        d.ellipse([tip[0] - r, tip[1] - r, tip[0] + r, tip[1] + r], fill=(*COLOR, round(70 * (1 - ripple))),
                  outline=(*COLOR, round(255 * (1 - ripple))), width=round(3 * k))
    push = 0.86 if ripple is not None and ripple < 0.35 else 1.0
    shape = [(0, 0), (0, 25), (6.6, 19.4), (17.6, 18.4)]
    points = [(tip[0] + x * push * k, tip[1] + y * push * k) for x, y in shape]
    shade = Image.new("RGBA", size, (20, 8, 40, 0))
    ImageDraw.Draw(shade).polygon([(x + k, y + 3 * k) for x, y in points], fill=(20, 8, 40, 120))
    im.alpha_composite(shade.filter(ImageFilter.GaussianBlur(3 * k)))
    d.line([*points, points[0], points[1]], fill="white", width=round(5 * k), joint="curve")
    for x, y in points:
        d.ellipse([x - 2.5 * k, y - 2.5 * k, x + 2.5 * k, y + 2.5 * k], fill="white")
    d.polygon(points, fill=(*COLOR, 255))
    if text:
        left, top = tip[0] + 17 * k, tip[1] + 25 * k
        d.rounded_rectangle([left, top, left + (wide + 22) * k, top + 25 * k], radius=12.5 * k, fill=(*COLOR, 255),
                            outline="white", width=round(1.5 * k))
        d.text((left + 11 * k, top + 12.5 * k), text, font=font, fill="white", anchor="lm")
    small = im.resize((size[0] // SMOOTH, size[1] // SMOOTH), Image.Resampling.LANCZOS)
    return small, (tip[0] // SMOOTH, tip[1] // SMOOTH)


def banner_picture(scale: float):
    k = scale * SMOOTH
    font = _font(round(14 * k))
    size = (round(font.getlength(BANNER) + 62 * k), round(40 * k))
    im = Image.new("RGBA", size, (27, 24, 56, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, size[0] - 1, size[1] - 1], radius=20 * k, fill=(27, 24, 56, 240))
    d.ellipse([17 * k, 14 * k, 29 * k, 26 * k], fill=(*COLOR, 255))
    d.text((40 * k, 20 * k), BANNER, font=font, fill="white", anchor="lm")
    return im.resize((size[0] // SMOOTH, size[1] // SMOOTH), Image.Resampling.LANCZOS)


def edge_pictures(width: int, height: int, scale: float):
    """Four strips that glow along the edges of the screen -> [(picture, x, y)]"""
    deep = max(4, round(9 * scale))
    down = Image.new("RGBA", (1, deep))
    for i in range(deep):
        down.putpixel((0, i), (*COLOR, round(230 * (1 - i / deep) ** 2)))
    top, left = down.resize((width, deep)), down.rotate(90, expand=True).resize((deep, height))
    return [(top, 0, 0), (top.transpose(Image.Transpose.FLIP_TOP_BOTTOM), 0, height - deep),
            (left, 0, 0), (left.transpose(Image.Transpose.FLIP_LEFT_RIGHT), width - deep, 0)]


# -------------------------------------------------------------------------------------------- Windows
if sys.platform == "win32":
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    LRESULT = ctypes.c_ssize_t
    HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, w.WPARAM, w.LPARAM)

    class KeyInfo(ctypes.Structure):
        _fields_ = [("vk", w.DWORD), ("scan", w.DWORD), ("flags", w.DWORD), ("time", w.DWORD), ("extra", ctypes.c_size_t)]

    class Blend(ctypes.Structure):
        _fields_ = [("op", ctypes.c_byte), ("flags", ctypes.c_byte), ("alpha", ctypes.c_ubyte), ("format", ctypes.c_byte)]

    class BitmapInfo(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("width", w.LONG), ("height", w.LONG), ("planes", w.WORD), ("bits", w.WORD),
                    ("compression", w.DWORD), ("image", w.DWORD), ("xper", w.LONG), ("yper", w.LONG), ("used", w.DWORD),
                    ("important", w.DWORD), ("colors", w.DWORD * 3)]

    for library, name, result, arguments in (
            (user32, "CreateWindowExW", w.HWND, [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, *[ctypes.c_int] * 4, w.HWND, w.HMENU,
                                                 w.HINSTANCE, w.LPVOID]),
            (user32, "ShowWindow", w.BOOL, [w.HWND, ctypes.c_int]),
            (user32, "SetWindowPos", w.BOOL, [w.HWND, w.HWND, *[ctypes.c_int] * 4, w.UINT]),
            (user32, "UpdateLayeredWindow", w.BOOL, [w.HWND, w.HDC, ctypes.POINTER(w.POINT), ctypes.POINTER(w.SIZE), w.HDC,
                                                     ctypes.POINTER(w.POINT), w.DWORD, ctypes.POINTER(Blend), w.DWORD]),
            (user32, "GetDC", w.HDC, [w.HWND]), (user32, "ReleaseDC", ctypes.c_int, [w.HWND, w.HDC]),
            (user32, "SetWindowsHookExW", w.HHOOK, [ctypes.c_int, HOOKPROC, w.HINSTANCE, w.DWORD]),
            (user32, "CallNextHookEx", LRESULT, [w.HHOOK, ctypes.c_int, w.WPARAM, w.LPARAM]),
            (user32, "SetProcessDpiAwarenessContext", w.BOOL, [w.HANDLE]),
            (user32, "PeekMessageW", w.BOOL, [ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT, w.UINT]),
            (user32, "DispatchMessageW", LRESULT, [ctypes.POINTER(w.MSG)]),
            (gdi32, "CreateCompatibleDC", w.HDC, [w.HDC]), (gdi32, "DeleteDC", w.BOOL, [w.HDC]),
            (gdi32, "CreateDIBSection", w.HBITMAP, [w.HDC, ctypes.POINTER(BitmapInfo), w.UINT, ctypes.POINTER(ctypes.c_void_p),
                                                    w.HANDLE, w.DWORD]),
            (gdi32, "SelectObject", w.HGDIOBJ, [w.HDC, w.HGDIOBJ]), (gdi32, "DeleteObject", w.BOOL, [w.HGDIOBJ]),
            (kernel32, "GetModuleHandleW", w.HMODULE, [w.LPCWSTR])):
        function = getattr(library, name)
        function.restype, function.argtypes = result, arguments

    class Overlay:
        """A picture on top of everything. Clicks go through it, the window list and Alt+Tab do not show it."""

        def __init__(self):
            style = 0x80000 | 0x20 | 0x8 | 0x80 | 0x8000000      # layered, click-through, topmost, tool window, no focus
            self.handle = user32.CreateWindowExW(style, "Static", None, 0x80000000, 0, 0, 1, 1, None, None, None, None)
            if not self.handle:
                raise ctypes.WinError(ctypes.get_last_error())
            self.shown = False

        def show(self, picture: Image.Image, x: int, y: int, alpha: int = 255) -> None:
            width, height = picture.size
            info = BitmapInfo(size=40, width=width, height=-height, planes=1, bits=32)
            bits = ctypes.c_void_p()
            screen = user32.GetDC(None)
            memory = gdi32.CreateCompatibleDC(screen)
            bitmap = gdi32.CreateDIBSection(memory, ctypes.byref(info), 0, ctypes.byref(bits), None, 0)
            data = picture.convert("RGBa").tobytes("raw", "BGRa")
            ctypes.memmove(bits, data, len(data))
            old = gdi32.SelectObject(memory, bitmap)
            user32.UpdateLayeredWindow(self.handle, screen, w.POINT(round(x), round(y)), w.SIZE(width, height), memory,
                                       w.POINT(0, 0), 0, Blend(0, 0, alpha, 1), 2)
            gdi32.SelectObject(memory, old)
            gdi32.DeleteObject(bitmap)
            gdi32.DeleteDC(memory)
            user32.ReleaseDC(None, screen)
            if not self.shown:
                user32.ShowWindow(self.handle, 8)                # show without taking the focus
                self.shown = True

        def move(self, x: float, y: float) -> None:
            user32.SetWindowPos(self.handle, w.HWND(-1), round(x), round(y), 0, 0, 0x1 | 0x10)   # keep size, no focus


def say(word: str) -> None:
    sys.stdout.write(word + "\n")
    sys.stdout.flush()


def is_real_escape(vk: int, flags: int, down: bool) -> bool:
    """Keys the model sends carry the "injected" flag: they must not stop it, and it cannot fake the user's key."""
    return down and vk == 0x1B and not flags & 0x10


def main() -> int:
    user32.SetProcessDpiAwarenessContext(w.HANDLE(-4))
    orders: queue.SimpleQueue = queue.SimpleQueue()

    def read():
        for line in sys.stdin:
            try:
                orders.put(json.loads(line))
            except ValueError:
                continue
        orders.put(None)

    def on_key(code, kind, data):
        if code == 0:
            key = ctypes.cast(data, ctypes.POINTER(KeyInfo)).contents
            if is_real_escape(key.vk, key.flags, kind in (0x100, 0x104)):
                threading.Thread(target=say, args=("esc",), daemon=True).start()
        return user32.CallNextHookEx(None, code, kind, data)

    hook = HOOKPROC(on_key)                            # the name keeps it alive as long as the program runs
    if not user32.SetWindowsHookExW(13, hook, kernel32.GetModuleHandleW(None), 0):
        raise ctypes.WinError(ctypes.get_last_error())
    width, height = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    scale = user32.GetDpiForSystem() / 96
    for picture, x, y in edge_pictures(width, height, scale):
        Overlay().show(picture, x, y)
    banner = banner_picture(scale)
    Overlay().show(banner, (width - banner.width) // 2, round(14 * scale))
    start = w.POINT()
    user32.GetCursorPos(ctypes.byref(start))
    spot = (start.x, start.y)
    hand = Overlay()
    picture, tip = pointer_picture(scale)
    hand.show(picture, spot[0] - tip[0], spot[1] - tip[1])
    threading.Thread(target=read, daemon=True).start()
    say("ready")

    going = None                                       # (from, to, start time, seconds, press)
    text, pressed = "", None
    message = w.MSG()
    while True:
        while user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
            user32.DispatchMessageW(ctypes.byref(message))
        now = time.monotonic()
        try:
            order = orders.get(timeout=0.008 if going or pressed else 0.015)
            if order is None:
                return 0
            text = str(order.get("text") or "")
            goal = (int(order["x"]), int(order["y"])) if "x" in order else spot
            seconds = travel_time(math.dist(spot, goal)) if goal != spot else 0.0
            going, pressed = (spot, goal, now, seconds, bool(order.get("press"))), None
            picture, tip = pointer_picture(scale, text)
            hand.show(picture, spot[0] - tip[0], spot[1] - tip[1])
        except queue.Empty:
            pass
        except (TypeError, ValueError, AttributeError):
            say("at")
        if going:
            origin, goal, began, seconds, press = going
            share = 1.0 if seconds == 0 else (now - began) / seconds
            spot = path(origin, goal, share)
            hand.move(spot[0] - tip[0], spot[1] - tip[1])
            if share >= 1:
                spot, going = goal, None
                pressed = now if press else None
                say("at")
        elif pressed:
            share = (now - pressed) / RIPPLE_S
            picture, tip = pointer_picture(scale, text, share)
            hand.show(picture, spot[0] - tip[0], spot[1] - tip[1])
            if share >= 1:
                pressed = None


if __name__ == "__main__":
    sys.stdin.reconfigure(encoding="utf-8")
    sys.exit(main())
