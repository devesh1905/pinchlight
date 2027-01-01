"""The bar, the settings and the icon. Own windows only, no camera."""
import json
import time

import numpy as np
import pytest

from pinchlight import bar
from pinchlight import desktop
from pinchlight import ink
from pinchlight import modes
from pinchlight import panel
from pinchlight import shell

FAULTS = [desktop.reason(part, n) for part in ("camera", "eyes", "hand", "buttons", "away", None) for n in (0, 9)]
STATES = [dict(), dict(busy=True), dict(on=True), dict(on=True, hand=True, pinch=.1), dict(on=True, hint="left"), *[dict(error=e) for e in FAULTS]]


def settle(b, t=0.0, n=80):
    b.mouse = lambda *a: None
    for _ in range(n):
        t += 1 / 60
        b.tick(t)
    return b.skin.picture(b.shown)


@pytest.fixture
def make():
    made = []

    def one(look="island", **k):
        b = bar.Bar(look, scale=1.25, middle=400, quiet=True, **k)
        made.append(b)
        return b
    yield one
    for b in made:
        b.close()


def green(a):
    return ((a[..., 1] > 180) & (a[..., 0] < 90) & (a[..., 2] < 150) & (a[..., 3] > 200)).sum()


@pytest.mark.parametrize("look", bar.LOOKS)
def test_green_light_always_while_the_camera_is_on(make, look):
    b = make(look)
    assert green(settle(b)) == 0
    b.set(on=True)
    t = 2.0
    for say in (None, "click", "scroll", "page", "hint", "open"):
        b.set(hint="up" if say == "hint" else None)
        b.open = say == "open"
        for _ in range(60):                                 # also in the middle of every change
            t += 1 / 60
            if say in bar.SAY:
                b.event(say, t)
            b.tick(t)
            assert green(b.skin.picture(b.shown)) > 12, (look, say)


@pytest.mark.parametrize("look", bar.LOOKS)
def test_every_state_fits_its_window_and_leaves_the_rest_clear(make, look):
    b = make(look)
    for s in STATES:
        for shut in (False, True):
            b.set(**{**dict(on=False, busy=False, hand=False, hint=None, error=None), **s})
            b.open = shut
            a = settle(b, b.t or 0)
            assert a[..., 3].max() == 255 and not a[-3:, :, 3].any() and not a[:, :2, 3].any() and not a[:, -2:, 3].any(), (look, s, shut)


def test_buttons_do_what_they_say(make):
    done = []
    b = make(act=done.append)
    b.set(on=True)
    mid = b.left + b.W // 2
    t = 1.0
    for _ in range(60):
        t += 1 / 60
        bar.Bar.mouse(b, mid, 20, t)
        b.step(t)
    assert b.open
    x0 = (bar.SPACE[0] - bar.OPEN[0]) / 2
    for name, (l, top, r, bottom) in b.items().items():
        bar.Bar.mouse(b, b.left + (x0 + (l + r) / 2) * b.k, (9 + (top + bottom) / 2) * b.k, t)
        assert b.over == name
        b.button(True), b.button(False)
    assert done == ["hand", "eyes", "slower", "faster", "stop", "settings", "quit"]
    b.button(True)
    bar.Bar.mouse(b, mid, 20, t)                            # let go elsewhere: nothing
    b.button(False)
    assert len(done) == 7
    for _ in range(60):
        t += 1 / 60
        bar.Bar.mouse(b, 5, 900, t)
    assert not b.open and b.over is None


def test_passing_by_does_not_open_it_resting_or_a_click_does(make):
    b = make()
    b.tick(0.0)
    mid, t = b.left + b.W // 2, 1.0
    for i in range(60):                                     # a slow way through, half a second on the bar
        t += 1 / 60
        bar.Bar.mouse(b, mid - 50 + i * 2, 20, t)
        assert not b.open
    for i in range(20):
        t += 1 / 60
        bar.Bar.mouse(b, mid, 20, t)
    assert b.open
    c = make()
    c.tick(0.0)
    bar.Bar.mouse(c, mid, 20, 1.0)
    c.button(True), c.button(False)
    assert c.open


def test_an_error_says_what_and_what_to_do_until_the_next_start(make):
    b = make()
    settle(b)
    b.set(error=desktop.reason("camera"))
    b.failed = b.t
    assert b.kind(b.t + 1) == "error" and b.layout(b.t + 1).words[1] == "Camera did not start"
    assert b.kind(b.t + 600) == "stopped" and b.layout(b.t + 600).words[1] == "Stopped"
    b.set(busy=True, error=None)
    assert b.kind(b.t + 600) == "busy"
    for what, help in FAULTS:
        assert "wrong" not in what.lower() and "press play" in help.lower()
        assert ink.Ink.width(what, 15, 1.25) < 262 and ink.Ink.width(help, 12, 1.25, 400) < 262         # left of the two round buttons


def test_dot_shows_off_by_its_shape(make):
    b = make("dot")
    a = settle(b)
    y, x = round(18 * b.k), b.W // 2
    assert a[y, x, :3].max() < 60 and a[y, x - 7:x + 8, :3].max() > 120     # hollow
    b.set(on=True)
    assert settle(b, b.t)[y, x, 1] > 180                                   # filled


def test_it_never_claims_a_real_click():
    assert all(words.startswith("Would ") == name.startswith("would ") for name, (_, words) in bar.SAY.items())


def test_a_pinch_that_was_not_carried_out_says_so(make):
    b = make()
    b.set(on=True, hand=True)
    settle(b)
    b.event("mouse", b.t)
    assert b.layout(b.t + 1.5).words[1] == "Use the mouse for this" and b.kind(b.t + 2.5) == "on"


def test_clicks_go_through_outside_the_body():
    b = bar.Bar("island", scale=1.25)
    try:
        b.mouse(5, 900, 1.0)
        assert b.win.through and shell.user.GetWindowLongPtrW(b.win.hwnd, -20) & shell.THROUGH
        b.mouse(b.left + b.W // 2, 20, 1.1)
        assert not b.win.through
        assert shell.user.GetWindowLongPtrW(b.win.hwnd, -20) & 0x08000000                     # never takes the keyboard
    finally:
        b.close()


def test_settings(monkeypatch):
    done = []
    p = panel.Panel(lambda *a: done.append(a), scale=1.0, quiet=True)
    try:
        p.open((1700, 1150, 1730, 1190))
        for name, (l, t, r, b) in panel.BOX.items():
            if name == "close":
                continue
            p.mouse(p.at[0] + panel.EDGE + (l + r) / 2, p.at[1] + panel.EDGE + (t + b) / 2)
            assert p.over == name
            p.button(True), p.button(False)
        assert done == [("look", "glass"), ("look", "notch"), ("look", "dot"), ("way", "eyes"), ("real", False), ("start", None), ("quit", None), ("speed", 2), ("speed", 4), ("speed", 1), ("speed", 2),
                        ("speed", 4), ("speed", 5), ("speed", 6), ("pinch", 1), ("pinch", 3), ("pinch", 1), ("pinch", 3), ("pinch", 4), ("pinch", 5),
                        ("cursor", 2), ("cursor", 4), ("cursor", 1), ("cursor", 2), ("cursor", 4), ("cursor", 5)]
        p.hide()
        p.toggle((1700, 1150, 1730, 1190))
        assert not p.shown                                  # the same click does not open it again
    finally:
        p.close()


def test_settings_by_keyboard_alone():
    TAB, SPACE, ENTER, ESC, LEFT, UP, RIGHT, DOWN = 9, 32, 13, 27, 37, 38, 39, 40
    done = []

    def act(what, value):
        done.append((what, value))
        if what in ("look", "way"):
            p.set(**{what: value})
        elif what == "speed":
            p.set(step=value)
        elif what in ("pinch", "cursor", "real"):
            p.set(**{what: value})
    p = panel.Panel(act, scale=1.0, quiet=True)
    try:
        p.open(None)
        plain = p.content()
        assert p._on(0x100, TAB, 0) == 0 and p.words() == "Top bar, Island, chosen"
        assert np.any(np.asarray(p.content()) != np.asarray(plain))         # one sees where the keyboard is
        for k in (RIGHT, DOWN, RIGHT, LEFT, UP):
            p.typed(k)
        assert done == [("look", "glass"), ("look", "dot"), ("look", "notch"), ("look", "island")]
        done.clear()
        seen = []
        for k in (TAB, RIGHT, RIGHT, TAB, RIGHT, LEFT, LEFT, TAB, LEFT, LEFT, TAB, RIGHT, TAB, RIGHT, TAB, SPACE, TAB, ENTER):
            p.typed(k)
            seen.append(p.words())
        assert done == [("way", "eyes"), ("speed", 4), ("speed", 3), ("speed", 2), ("pinch", 1), ("cursor", 4), ("real", False), ("start", None), ("quit", None)]
        assert seen[1] == "Control with eyes and hand, chosen" and seen[4] == "Speed, 4 of 6" and seen[8] == "Pinch size, Tiny" and seen[11] == "Cursor size, Big" and seen[13] == "When I pinch: only show, chosen" and seen[14] == "Switch the camera on, button"
        p.typed(TAB, back=True)
        assert p.words().startswith("Switch the camera")
        assert not p.typed(65) and p.shown
        p.typed(ESC)
        assert not p.shown
    finally:
        p.close()


def test_windows_gets_words_for_a_screen_reader():
    import ctypes
    w = shell.Window("first")
    try:
        w.say("Camera on", focus=True)
        s = ctypes.create_unicode_buffer(99)
        ctypes.windll.user32.GetWindowTextW(ctypes.c_void_p(w.hwnd), s, 99)
        assert s.value == "Camera on"
    finally:
        w.close()


def test_large_text_in_windows_makes_it_larger(monkeypatch):
    import winreg
    was = shell.size()
    monkeypatch.setattr(winreg, "QueryValueEx", lambda *a: (200, 4))
    assert shell.size() == pytest.approx(shell.user.GetDpiForSystem() / 96 * 2) and was <= shell.size()
    p = panel.Panel(quiet=True)                             # and still all of it on the screen
    assert panel.H * p.k < shell.user.GetSystemMetrics(1) if hasattr(shell.user, "GetSystemMetrics") else True


def test_icon_beside_the_clock_comes_and_goes():
    t = shell.Tray(lambda: None)
    try:
        assert t.show(panel.face(False), "test") and t.show(panel.face(True), "test 2")
    finally:
        t.close()


def test_waits_for_the_screen():
    shell.next_picture()
    a = time.perf_counter()
    for _ in range(20):
        shell.next_picture()
    assert .05 < time.perf_counter() - a < .6


def test_choices_are_kept(tmp_path):
    f = modes.Feel(tmp_path)
    assert f.small == 1 and f.real
    f.keep(look="notch", way="eyes", small=3, big=4, real=False)
    f.change(1)
    g = modes.Feel(tmp_path)
    assert (g.look, g.way, g.step, g.pinch, g.cursor, g.real) == ("notch", "eyes", 3, .38, 1.6, False)
    (tmp_path / "feel.json").write_text(json.dumps(dict(step=1, way="nonsense", look="none")))
    g = modes.Feel(tmp_path)
    assert g.way == "hand" and g.step == 1


def test_all_icons_are_drawn():
    for n in ink.PATHS:
        m = np.asarray(ink.mask(n, 32))
        assert .03 < (m > 127).mean() < .8, n


def test_place_along_the_edge(tmp_path):
    """The bar can make room for another program's; what is kept survives, nonsense falls back to the middle."""
    import json
    from pinchlight.modes import Feel
    assert Feel(tmp_path).bar == .5
    (tmp_path / "feel.json").write_text(json.dumps(dict(step=2, bar=.7)))
    f = Feel(tmp_path)
    f.keep(big=3)
    assert Feel(tmp_path).bar == .7
    (tmp_path / "feel.json").write_text(json.dumps(dict(step=2, bar=7)))
    assert Feel(tmp_path).bar == 1.0
