"""The real click. Everything is decided with pretended hands; the one test that truly clicks uses an own small window, moves the real mouse
for a moment and puts it back. It runs only with EYES_CLICK=1 and after the mouse has been still for 6 seconds."""
import os
import subprocess
import sys
import threading
import time

import pytest

if sys.platform != "win32":
    pytest.skip("Windows only", allow_module_level=True)
from pinchlight import desk
from pinchlight import desktop
from pinchlight import press
from pinchlight import risky

WINDOW = r"""
import ctypes, sys, time
from ctypes import wintypes as w
u = ctypes.WinDLL("user32"); k = ctypes.WinDLL("kernel32"); L = ctypes.c_ssize_t
P = ctypes.WINFUNCTYPE(L, w.HWND, ctypes.c_uint, ctypes.c_size_t, L)
u.DefWindowProcW.argtypes = [w.HWND, ctypes.c_uint, ctypes.c_size_t, L]; u.DefWindowProcW.restype = L
class C(ctypes.Structure): _fields_ = [("s", ctypes.c_uint), ("p", P), ("a", ctypes.c_int), ("b", ctypes.c_int), ("i", ctypes.c_void_p), ("ic", ctypes.c_void_p), ("cu", ctypes.c_void_p), ("br", ctypes.c_void_p), ("m", w.LPCWSTR), ("n", w.LPCWSTR)]
def proc(h, m, a, b):
    if m == 0x111: print("button", a & 0xffff, flush=True)
    if m == 0x20A: print("wheel", ctypes.c_short(a >> 16).value, flush=True)
    return u.DefWindowProcW(h, m, a, b)
keep = P(proc); c = C(0, keep, 0, 0, None, None, None, 16, None, "eyes press test"); u.RegisterClassW(ctypes.byref(c))
u.CreateWindowExW.restype = w.HWND
u.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD] + [ctypes.c_int] * 4 + [w.HWND, ctypes.c_void_p, w.HINSTANCE, w.LPVOID]
u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
top = u.CreateWindowExW(0x08000088, "eyes press test", "press test", 0x90000000, 40, 300, 420, 260, None, None, None, None)
for n, (t, y) in enumerate((("Play", 20), ("Delete", 80), ("", 140))): u.CreateWindowExW(0, "BUTTON", t, 0x50000000, 20, y, 120, 40, top, n + 1, None, None)
print(top, flush=True)
m, end = w.MSG(), time.time() + 25
while time.time() < end:
    while u.PeekMessageW(ctypes.byref(m), None, 0, 0, 1): u.TranslateMessage(ctypes.byref(m)); u.DispatchMessageW(ctypes.byref(m))
    time.sleep(.004)
"""
RECT = (100, 100, 200, 140)


class Mouse:
    def __init__(self):
        self.lock, self.busy, self.owned = threading.RLock(), False, 0

    def __call__(self):
        return self.busy

    def own(self):
        self.owned += 1


class Hand:
    def __init__(self):
        self.did, self.at, self.down, self.stray = [], (0, 0), False, False

    def place(self):
        return self.at

    def move(self, x, y):
        self.at = (x + 40, y) if self.stray else (x, y)

    def held(self):
        return self.down

    def click(self):
        self.did.append(("click", self.at))
        return True

    def wheel(self, by):
        self.did.append(("wheel", by))
        return True

    def key(self, k):
        self.did.append(("key", k))
        return True


class Allowed:
    yes, name = True, "notepad"

    def window(self, h, d):
        return self.yes

    def program(self, h):
        return self.name


class Reader:
    found, on = ("button", ["Play"], False, False), 0

    def what(self, x, y, rect, h):
        return self.found and (x + self.on, y, *self.found)

    def area(self, h):
        return 0, 0, 900, 700


@pytest.fixture
def p():
    p = press.Press(Mouse(), mine=[9], at=lambda x, y: 9 if x > 800 else 5, allowed=Allowed(), reader=Reader, hand=Hand(), front=lambda: 5)
    p.d = Reader()
    return p


def test_a_click_goes_to_the_place(p):
    assert p._click(p.d, 150, 120, RECT) == "click" and p.hand.did == [("click", (150, 120))] and p.mouse.owned >= 2


def test_the_click_goes_along_when_the_thing_moved(p):
    p.d.on = 12
    assert p._click(p.d, 150, 120, RECT) == "click" and p.hand.did == [("click", (162, 120))]


@pytest.mark.parametrize("spoil, says", [
    (lambda p: setattr(p.allowed, "yes", False), "mouse"), (lambda p: setattr(p.allowed, "name", "cmd"), "mouse"), (lambda p: setattr(p.d, "found", None), "moved"),
    (lambda p: setattr(p.d, "found", ("button", ["Pay now"], False, False)), "mouse"), (lambda p: setattr(p.d, "found", ("field", ["x"], True, False)), "mouse"),
    (lambda p: setattr(p.mouse, "busy", True), None), (lambda p: setattr(p.hand, "down", True), None), (lambda p: setattr(p.hand, "stray", True), None), (lambda p: p.stop(), None)])
def test_when_it_must_not_click(p, spoil, says):
    spoil(p)
    assert p._click(p.d, 150, 120, RECT) == says and not p.hand.did


def test_never_our_own_windows(p):
    assert p._click(p.d, 850, 20, RECT) == p._wheel(p.d, 850, 20, (30, True)) == p._page(p.d, 850, 20, 1) == "mouse" and not p.hand.did


def test_wheel_and_page(p):
    assert p._wheel(p.d, 150, 120, (-30, True)) == "scroll" and p._wheel(p.d, 150, 120, (-20, False)) is None
    assert p.hand.did == [("wheel", -30), ("wheel", -20)]
    p.mouse.busy = True                                     # the mouse is used in the middle of a pull: that pull is over
    p._wheel(p.d, 150, 120, (-20, False))
    p.mouse.busy = False
    p._wheel(p.d, 150, 120, (-20, False))
    assert len(p.hand.did) == 2
    assert p._page(p.d, 150, 120, 1) == "page" and p.hand.did[-1] == ("key", 0x22)
    p.front = lambda: 6
    assert p._page(p.d, 150, 120, -1) == "page" and p.hand.did[-1] == ("wheel", press.LEAF)


def test_what_stays_with_the_mouse():
    k = lambda name, kind="button", program="chrome", rect=RECT, switch=False: risky.keeps(program, (kind, [name] if name else [], False, switch), rect, (0, 0, 900, 700))
    for n in ("Send", "send-button", "btnDelete", "Place your bid", "Buy now", "Yes", "OK", "Continue", "Allow once", "Approve", "Log out", "Don't save", "", "அனுப்பு"):
        assert k(n), n
    for n in ("Play", "Search", "Back", "Next", "Home", "New tab", "Payload", "Settings", "Mute"):
        assert not k(n), n
    assert not k("How to order books online and why we love to share them with friends", "link") and k("Delete all of the forty seven photos in this very long album now", "link")
    assert not k("How to report a bug", "link") and k("Report repository", "link")
    assert k("Play", program="cmd") and k("Play", program="Code") and k("Wi-Fi", program="SystemSettings", switch=True) and k("Like", program="WhatsApp") and not k("Like")
    assert k("Close", rect=(860, 0, 900, 30)) and not k("Close", rect=(300, 0, 320, 20))


def test_own_input_does_not_count_as_the_persons():
    now, last, at = [0.0], [5], [(100, 100)]
    b = desk.Busy(lambda: now[0], lambda: last[0], lambda: at[0])
    at[0], last[0] = (700, 300), 6
    b.own()
    last[0], now[0] = 7, .03                                # Windows counts it a moment later
    assert not b()
    now[0], last[0] = .2, 8
    assert b()                                              # a key of the person
    now[0], at[0] = 2.0, (730, 300)
    assert b()


def test_the_mouse_is_at_one_place_for_every_thread():
    got = []

    def other():
        desk.Desk()                                         # measures in real pixels
        got.append(desk.Busy._place())
    for _ in range(5):                                      # the mouse may truly move meanwhile
        t = threading.Thread(target=other)
        t.start(), t.join()
        if got[-1] == desk.Busy._place():
            return
    assert False, got


@pytest.mark.skipif(not os.environ.get("EYES_CLICK"), reason="moves the real mouse; EYES_CLICK=1")
def test_truly_clicks_an_own_window():
    b = desk.Busy()
    still = time.time()
    began = still
    while time.time() - still < 6:
        if b():
            still = time.time()
        if time.time() - began > 60:
            pytest.skip("the mouse is in use")
        time.sleep(.02)
    w = subprocess.Popen([sys.executable, "-c", WINDOW], stdout=subprocess.PIPE, text=True)
    h, was, out = int(w.stdout.readline()), desk.Busy._place(), []
    threading.Thread(target=lambda: out.extend(w.stdout), daemon=True).start()
    p = press.Press(b, at=desktop.top_at, allowed=type("A", (Allowed,), {"window": lambda s, x, d: x == h})())
    try:
        time.sleep(.3)
        rects = sorted((r for r in desk.Desk().targets(h)), key=lambda r: r[1])
        assert len(rects) == 3
        p.start()
        took = []
        for r in rects:
            p.ask("click", (r[0] + r[2]) // 2, (r[1] + r[3]) // 2, r[:4])
            time.sleep(.5)
            took.append(round(p.took * 1e3))
        p.ask("click", 60, 335, (1, 2, 3, 4))
        time.sleep(.3)
        x, y = rects[0][2] + 80, rects[0][1]
        for i in range(5):
            p.ask("wheel", x, y, (-30, i == 0))
        p.ask("page", x, y, 1)
        time.sleep(.5)
        print("ms from pinch to click", took, [s[0] for s in p.said], out, "busy after", b())
        assert p.error is None and [s[0] for s in p.said] == ["click", "mouse", "mouse", "moved", "scroll", "page"]
        got = [x.split() for x in out]
        assert [x for x in got if x[0] == "button"] == [["button", "1"]]
        assert sum(int(x[1]) for x in got if x[0] == "wheel") == -150 - press.LEAF and not b()
    finally:
        p.stop()
        press.Hand().move(*was)
        w.kill()
