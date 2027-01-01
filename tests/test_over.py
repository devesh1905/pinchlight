"""The glass over Windows, above a small window of our own for a few seconds. Nothing outside that window is read, no key, no click, no focus."""
import ctypes
import subprocess
import sys
import time
from ctypes import byref
from ctypes.wintypes import POINT, RECT

import numpy as np
import pytest
from PIL import Image, ImageDraw

from pinchlight import glass
from pinchlight import over
from pinchlight.glass import Follow, Shape

W, H, X, Y = 640, 320, 240, 200
win = glass._dll("user32", dict(WindowFromPoint=(ctypes.c_void_p, POINT), GetForegroundWindow=(ctypes.c_void_p,), GetWindowRect=(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p),
                                IsWindowVisible=(ctypes.c_int, ctypes.c_void_p), GetWindowLongW=(ctypes.c_uint, ctypes.c_void_p, ctypes.c_int)))
pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")


class Under:
    """A window with an invented picture, on top of the others, never active."""

    def __init__(self, im, x=X, y=Y):
        over.user.SetThreadDpiAwarenessContext(over.REAL)
        self.x, self.y, (self.w, self.h) = x, y, im.size
        self.hwnd = over.user.CreateWindowExW(0x08000088, "STATIC", "glass test", 0x80000100, x, y, *im.size, None, None, None, None)
        over.user.ShowWindow(self.hwnd, 4)
        self.paint(im)
        time.sleep(.15)
        if not self.free():
            self.close()
            pytest.skip("something else is on top of the test window, or the screen is locked")

    def free(self):
        """Is every part of it on top? (The glass does not count: it lets everything through.)"""
        xs, ys = [*range(2, self.w, 40), self.w - 2], [*range(2, self.h, 20), self.h - 2]
        return all(win.WindowFromPoint(POINT(self.x + x, self.y + y)) == self.hwnd for x in xs for y in ys)

    def paint(self, im):
        b = over.Bitmap()
        b.fit(self.w, self.h)
        v = np.asarray(im.convert("RGB")).astype(np.uint32)[::-1]
        b.data[:] = v[..., 0] << 16 | v[..., 1] << 8 | v[..., 2]
        dc = over.user.GetDC(self.hwnd)
        over.gdi.BitBlt(dc, 0, 0, self.w, self.h, b.dc, 0, 0, 0x00CC0020)
        over.gdi.GdiFlush()
        over.user.ReleaseDC(self.hwnd, dc)
        b.close()

    def look(self, o):
        """This window's part of the screen with the glass on it, which must be let into the picture for a moment."""
        for a in o.layers:
            over.user.SetWindowDisplayAffinity(a.hwnd, 0)
        time.sleep(.06)
        assert self.free()
        b, dc = over.Bitmap(), over.user.GetDC(None)
        b.fit(self.w, self.h)
        ok = over.gdi.BitBlt(b.dc, 0, 0, self.w, self.h, dc, self.x, self.y, 0x00CC0020)
        over.gdi.GdiFlush()
        v = b.data[::-1].copy()
        over.user.ReleaseDC(None, dc)
        b.close()
        for a in o.layers:
            over.user.SetWindowDisplayAffinity(a.hwnd, 0x11)
        assert ok
        return np.stack([v >> 16 & 255, v >> 8 & 255, v & 255], 2).astype(int)

    def close(self):
        over.user.DestroyWindow(self.hwnd)


def picture():
    im = Image.new("RGB", (W, H), (238, 241, 243))
    d = ImageDraw.Draw(im)
    d.rectangle((320, 0, W, H), fill=(24, 32, 62))
    for x in range(0, W, 12):
        d.line((x, 0, x, H), fill=(120, 130, 140), width=2)
    return im


@pytest.fixture(scope="module")
def u():
    u = Under(picture())
    yield u
    u.close()


@pytest.fixture
def o(u):
    try:
        o = over.Over()
    except RuntimeError as e:
        pytest.skip(str(e))
    yield o
    o.close()


def still(o, shapes, seconds=.4):
    for i in range(round(seconds * 60)):
        o.show(shapes, i / 60)
        time.sleep(1 / 60)


def test_circle_bends_the_rim_and_leaves_the_middle(u, o):
    was = u.look(o)
    for x in (160, 480):                                # on light and on dark
        still(o, [Shape(X + x, Y + 160, 100, 100, 50)])
        diff = np.abs(u.look(o) - was).max(2)
        assert o.layers[0].seen > .9
        assert diff[148:172, x - 12:x + 12].max() <= 6 and diff[112:210, x - 48:x - 25].max() > 40
        assert diff[:, :x - 90].max() == 0 and diff[:, x + 90:].max() == 0


def test_does_not_see_itself(u, o):
    s = [Shape(X + 160, Y + 160, 100, 100, 50)]
    still(o, s)
    number, a = o.seer.got[0][0], u.look(o)
    still(o, s, .5)
    assert np.abs(u.look(o) - a).max() <= 2
    assert o.seer.got[0][0] == number                   # what it reads stays the same


def test_round_a_button_nothing_is_read_and_the_text_is_untouched(u, o):
    was = u.look(o)
    still(o, [Shape(X + 320, Y + 160, 500, 70, 18)])
    diff = np.abs(u.look(o) - was).max(2)
    assert not o.seer.got and diff[145:175, 100:540].max() <= 6 and diff[120:135, 100:540].max() > 15


def test_nothing_shows_nothing(u, o):
    was = u.look(o)
    still(o, [Shape(X + 160, Y + 160, 100, 100, 50)], .1)
    assert win.IsWindowVisible(o.layers[0].hwnd) and not win.IsWindowVisible(o.layers[1].hwnd)
    o.show([], 1)
    assert not any(win.IsWindowVisible(a.hwnd) for a in o.layers)
    o.show([Follow(80)(None, 0), None, Shape(float("nan"), 5, 9, 9, 4)], 1)
    assert not any(win.IsWindowVisible(a.hwnd) for a in o.layers) and (u.look(o) == was).all()


def test_clicks_and_focus_go_past_it(u, o):
    focus = win.GetForegroundWindow()
    still(o, [Shape(X + 160, Y + 160, 100, 100, 50), Shape(X + 480, Y + 160, 200, 70, 18)], .1)
    assert win.GetForegroundWindow() == focus
    code = ("import ctypes,sys;from ctypes.wintypes import POINT;u=ctypes.WinDLL('user32');u.SetThreadDpiAwarenessContext.argtypes=[ctypes.c_void_p];"
            "u.SetThreadDpiAwarenessContext(-4);u.WindowFromPoint.argtypes=[POINT];u.WindowFromPoint.restype=ctypes.c_void_p;"
            "print(*[u.WindowFromPoint(POINT(int(a),int(b))) for a,b in zip(sys.argv[1::2],sys.argv[2::2])])")
    at = [(X + 160, Y + 160), (X + 112, Y + 160), (X + 480, Y + 160), (X + 385, Y + 160)]
    seen = subprocess.run([sys.executable, "-c", code, *(str(v) for p in at for v in p)], capture_output=True, text=True).stdout.split()
    assert seen == [str(u.hwnd)] * 4                    # as another program sees it
    assert win.GetWindowLongW(o.layers[0].hwnd, -20) & over.STYLE == over.STYLE


def test_protected_content_stays_visible(u, o):
    over.user.SetWindowDisplayAffinity(u.hwnd, 1)       # what a protected video does: black in every capture
    try:
        time.sleep(.1)
        still(o, [Shape(X + 160, Y + 160, 100, 100, 50)])
        assert o.seer.got[0][2] is None and o.layers[0].seen == 0
    finally:
        over.user.SetWindowDisplayAffinity(u.hwnd, 0)
    time.sleep(.1)
    a = o.layers[0].pic                                 # what lies on the screen: clear but for rim, light and shadow
    alpha = a.data[:176, :176] >> 24
    assert alpha[82:106, 70:94].max() <= 6 and .02 < (alpha > 40).mean() < .3


def test_two_drops_share_one_window(u, o):
    still(o, [Shape(X + 130, Y + 160, 80, 80, 40), Shape(X + 215, Y + 160, 80, 80, 40)], .2)
    assert [a.up for a in o.layers] == [True, False]
    still(o, [Shape(X + 130, Y + 160, 80, 80, 40), Shape(X + 480, Y + 160, 80, 80, 40)], .2)
    assert [a.up for a in o.layers] == [True, True]


def test_places_left_of_and_above_the_first_screen(o):
    s = Shape(-500, -300, 400, 70, 18)                  # a button there: nothing is read
    o.show([s], 0)
    r = RECT()
    win.GetWindowRect(o.layers[0].hwnd, byref(r))
    assert r.left < -700 < -300 < r.right and r.top < -335 < -265 < r.bottom
    assert over.Over._area([Shape(-5, 5, 80, 80, 40)], 10, (-1920, 0, 1920, 1200)) == (-55, 0, 112, 67)
    assert over.Over._area([Shape(9000, 5, 80, 80, 40)], 10, (0, 0, 1920, 1200)) is None


def test_nothing_new_is_not_drawn_again(u, o, monkeypatch):
    s = [Shape(X + 480, Y + 160, 200, 70, 18)]
    still(o, s, .1)
    drawn = []
    monkeypatch.setattr(o, "_draw", lambda *a: drawn.append(a))
    still(o, s, .1)
    assert not drawn


def test_close_twice(u):
    o = over.Over()
    o.show([Shape(X + 160, Y + 160, 60, 60, 30)], 0)
    seer = o.seer
    o.close()
    o.close()
    assert not seer.is_alive()
    with pytest.raises(RuntimeError, match="closed"):
        o.show([], 0)
