import subprocess
import sys
import time

import pytest

if sys.platform != "win32":
    pytest.skip("Windows only", allow_module_level=True)
from pinchlight import desk

# an own small window with real Windows buttons, in a program of its own, never in front of the keyboard
WINDOW = r"""
import ctypes, sys, time
from ctypes import wintypes as w
u = ctypes.WinDLL("user32"); u.CreateWindowExW.restype = w.HWND
u.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD] + [ctypes.c_int] * 4 + [w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID]
u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
top = u.CreateWindowExW(0x08000088, "#32770", "test", 0x80000000, 40, 40, 420, 260, None, None, None, None)
one = lambda kind, style, x, y, a, b: u.CreateWindowExW(0, kind, "x", 0x50000000 | style, x, y, a, b, top, None, None, None)
one("BUTTON", 0, 20, 20, 120, 40); one("BUTTON", 3, 20, 80, 120, 30); one("EDIT", 0, 20, 130, 200, 30); one("EDIT", 0x20, 20, 180, 200, 30)
one("BUTTON", 0x08000000, 200, 20, 120, 40); one("STATIC", 0, 200, 80, 120, 30)
u.ShowWindow(top, 8); print(top, flush=True)
m, end = w.MSG(), time.time() + 12
while time.time() < end:
    while u.PeekMessageW(ctypes.byref(m), None, 0, 0, 1): u.TranslateMessage(ctypes.byref(m)); u.DispatchMessageW(ctypes.byref(m))
    time.sleep(.005)
"""


@pytest.fixture(scope="module")
def window():
    p = subprocess.Popen([sys.executable, "-c", WINDOW], stdout=subprocess.PIPE, text=True)
    yield int(p.stdout.readline())
    p.kill()


def test_finds_buttons_by_place_and_no_password_field(window):
    d = desk.Desk()
    t = time.perf_counter()
    got = d.targets(window)
    print("took", round((time.perf_counter() - t) * 1e3, 1), "ms", got)
    k = [g[4] for g in got]
    assert sorted(k) == ["button", "check", "field"]              # not the password field, the switched off button, the plain text
    b = next(g for g in got if g[4] == "button")
    assert (b[2] - b[0], b[3] - b[1]) == (120, 40)


def test_two_threads_may_start_at_the_same_moment():
    import threading
    ok = []
    for _ in range(12):
        go = threading.Event()
        both = [threading.Thread(target=lambda: (go.wait(), desk.Desk(), ok.append(1))) for _ in range(2)]
        [t.start() for t in both], go.set(), [t.join() for t in both]
    assert len(ok) == 24


def test_finds_the_very_thing_again_at_the_moment_of_a_click(window):
    d = desk.Desk()
    b = next(g for g in d.targets(window) if g[4] == "button")
    x, y = (b[0] + b[2]) // 2, (b[1] + b[3]) // 2
    assert d.what(x, y, b[:4], window)[:4] == (x, y, "button", ["x"])
    assert desk.Desk().what(x, y, b[:4], window) is not None                # also from another reader
    assert d.what(x, y, (1, 2, 3, 4), window) is None
    for _ in range(300):
        d.what(x, y, b[:4], window), d.address(window)                     # Windows' objects are let go of in the right order


def test_no_window_gives_nothing():
    assert desk.Desk().targets(0x7FFFFFF0) == []


def test_tidy():
    small = [(i * 50, 0, i * 50 + 40, 20, "button") for i in range(5)]
    assert desk.tidy(small + [(0, 0, 400, 30, "item"), (0, 0, 41, 21, "item"), (0, 0, 900, 900, "button")], 1000 * 1000) == small


def test_mouse_and_keys_win():
    now, last, at = [0.0], [5], [(100, 100)]
    b = desk.Busy(lambda: now[0], lambda: last[0], lambda: at[0])
    assert not b()
    last[0], at[0] = 6, (103, 100)                                # the table shakes
    assert not b()
    last[0], at[0] = 7, (140, 100)
    assert b()
    now[0] = 1.6
    assert not b()
    last[0] = 8                                                   # a key
    assert b()
    now[0] = 2.7
    assert not b()
