import time

import numpy as np
import pytest

from pinchlight import desktop
from pinchlight import modes
from test_gestures import Scene, shape

SCREEN, PX = (34.4, 21.5), 55.8
R = [(900, 560, 1000, 600, "button"), (900, 620, 1000, 660, "button"), (100, 100, 200, 140, "link")]
EASY = (0, .3, .4, .5)


def play(c, steps, look=None, t=10.0):
    s = Scene()
    for sec, pinch, at in steps:
        for _ in range(round(sec * 30)):
            t += 1 / 30
            if look:
                c.q.append(("look", t, look))
            c.q.append(("hands", t, None, s.hand(shape(EASY, pinch), at)))
            c.turn(t)
    return t


def test_eyes_light_a_real_place_and_a_pinch_only_counts():
    c = desktop.Control(SCREEN, PX, lambda f: f, modes.find("eyes"))
    c.things(R)
    at = (950 / PX, 580 / PX)
    t = play(c, [(1, 0, (.5, .4))], at)
    what, held, _ = c.glass(t)
    assert what == (950, 580, pytest.approx(1.6 * PX)) and not held
    t = play(c, [(.2, 1., (.5, .4))], at, t)
    assert c.glass(t)[1]
    t = play(c, [(.4, 0, (.5, .4))], at, t)
    assert c.would == {"click": 1} and c.glass(t + 1)[2] < 1 and c.glass(t + 2)[0] is None


def test_pull_would_scroll_once():
    c = desktop.Control(SCREEN, PX, None, modes.find("hand"))
    c.things(R)
    play(c, [(1, 0, (.5, .4)), (.2, 1., (.5, .4))] + [(.04, 1., (.5, .4 - .005 * i)) for i in range(20)] + [(.5, 0, (.5, .3))])
    assert c.would == {"scroll": 1}


def test_mouse_in_use_stops_everything():
    c = desktop.Control(SCREEN, PX, None, modes.find("hand"), lambda: True)
    c.things(R)
    t = play(c, [(1, 0, (.5, .4)), (.2, 1., (.5, .4)), (.4, 0, (.5, .4))])
    assert not c.would and c.glass(t)[0] is None


def test_light_stays_when_the_list_is_read_again():
    c = desktop.Control(SCREEN, PX, lambda f: f, modes.find("eyes"))
    c.things(R)
    play(c, [(1, 0, (.5, .4))], (950 / PX, 580 / PX))
    c.things(R[::-1])
    assert c.pick.lit == 2
    c.things([])
    assert c.pick.lit is None


class Reader:
    def targets(self, h):
        return {1: [(0, 0, 10, 10, "button"), (50, 0, 60, 10, "button")], 2: [(200, 0, 210, 10, "link")]}[h]


def test_reads_front_and_pointed_window_but_nothing_covered_or_blocked():
    at = lambda x, y: 2 if x > 40 else 1
    th = desktop.Things(Reader, lambda h, d: True, lambda: 1, at)
    th.pointer = 205, 5
    th.start()
    time.sleep(.4)
    assert [r[0] for r in th.list] == [0, 200]
    th.stop()
    th = desktop.Things(Reader, lambda h, d: h != 1, lambda: 1, at)
    th.start()
    time.sleep(.3)
    assert th.list == [] and th.error is None
    th.stop()


def test_a_little_pinch_counts_when_chosen_and_not_otherwise():
    """Fingers only a third of a hand open, all the time, also between the pinches."""
    def clicks(pinch, way="hand", gap=.33):
        c = desktop.Control(SCREEN, PX, lambda f: f, modes.find(way), pinch=pinch)
        c.things(R)
        t, n = 0.0, 0
        for ratio, sec in [(gap, 1.0)] + [(.10, .15), (gap, .7)] * 5:
            for _ in range(round(sec * 30)):
                t += 1 / 30
                if way == "eyes":
                    c.q.append(("look", t, (950 / PX, 580 / PX)))
                c.q.append(("hands", t, None, dict(ratio=ratio, size=.2, at=np.array((.5, .4)))))
                c.turn(t)
        return c.would["click"]
    for way in ("hand", "eyes"):
        assert clicks(modes.PINCHES[1], way) == 5 and clicks(modes.PINCHES[-1], way) == 0
        assert clicks(modes.PINCHES[-1], way, .8) == 5
    assert clicks(modes.PINCHES[0], gap=.25) == 5


def test_the_circle_is_as_big_as_chosen():
    def size(n):
        c = desktop.Control(SCREEN, PX, None, modes.find("hand"), size=n)
        c.things(R)
        t = play(c, [(1, 0, (.5, .4))])
        return c.glass(t if isinstance(t, float) else c.seen)[0][2]
    sizes = [size(n) for n in modes.CURSORS]
    assert sizes == sorted(sizes) and sizes[0] > 30 and sizes[-1] == pytest.approx(1.6 * sizes[2])


def test_a_pinch_asks_for_a_click_in_the_lit_thing():
    c = desktop.Control(SCREEN, PX, lambda f: f, modes.find("eyes"))
    c.things(R)
    play(c, [(1, 0, (.5, .4)), (.2, 1., (.5, .4)), (.4, 0, (.5, .4))], (950 / PX, 580 / PX))
    (what, x, y, rect), = c.jobs
    assert what == "click" and rect == R[0][:4] and 920 <= x <= 980 and 570 <= y <= 590


def pulled(steps):
    c = desktop.Control(SCREEN, PX, None, modes.find("hand"))
    c.things(R)
    t = play(c, [(1, 0, (.5, .4)), (.2, 1., (.5, .4))] + steps)
    play(c, [(2, 0, (.5, .3))], t=t)
    return c, [j for j in c.jobs if j[0] == "wheel"], [j for j in c.jobs if j[0] == "page"]


def test_pulling_turns_the_wheel_with_the_hand():
    for way in (-1, 1):
        c, wheel, page = pulled([(.04, 1., (.5, .4 + way * .005 * i)) for i in range(20)] + [(.5, 1., (.5, .4 + way * .1))])
        assert wheel and not page and not [j for j in c.jobs if j[0] == "click"]
        assert all(j[3][0] * way > 0 for j in wheel)                                    # up with the hand, the page goes up
        assert [j[3][1] for j in wheel] == [True] + [False] * (len(wheel) - 1)
        assert len({j[1:3] for j in wheel}) == 1                                        # the mouse stays where the pull began


def test_pulling_sideways_turns_one_page():
    for way, step in ((1, 1), (-1, -1)):                    # the picture is not mirrored: right in the picture is the person's left
        c, wheel, page = pulled([(.04, 1., (.5 + way * .005 * i, .4)) for i in range(20)])
        assert [j[3] for j in page] == [step] and not wheel


def test_the_mouse_ends_a_pull():
    busy = [False]
    c = desktop.Control(SCREEN, PX, None, modes.find("hand"), lambda: busy[0])
    c.things(R)
    t = play(c, [(1, 0, (.5, .4)), (.2, 1., (.5, .4))] + [(.04, 1., (.5, .4 - .005 * i)) for i in range(12)])
    busy[0] = True
    t = play(c, [(.1, 1., (.5, .34))], t=t)
    c.jobs.clear()
    busy[0] = False
    play(c, [(.5, 1., (.5, .30)), (1, 0, (.5, .3))], t=t)
    assert not c.jobs
