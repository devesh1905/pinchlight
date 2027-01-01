"""Gestures on made-up hands: 21 points in space, turned, projected and shaken. No camera."""
import math

import numpy as np
import pytest

from pinchlight import calc
from pinchlight import gestures

W, FPS = 1280, 25
KNUCKLE = [(-.30, -.93), (-.05, -1.), (.18, -.93), (.38, -.80)]
BONES = [(.44, .26, .2), (.48, .30, .21), (.44, .28, .2), (.34, .2, .18)]
FAN = [-8, -1, 6, 16]
OPEN, FIST, TWO, HALF = (0, 0, 0, 0), (1, 1, 1, 1), (0, 0, 1, 1), (.45, .45, .45, .45)


def shape(curl=OPEN, pinch=0., fist=None):
    """Points in palm lengths: x right in the picture, y down, z away from the camera. curl per finger 0..1."""
    p = np.zeros((21, 3))
    for i, ((x, y), bones, fan, c) in enumerate(zip(KNUCKLE, BONES, FAN, curl)):
        if i == 0:
            c = max(c, .42 * pinch)
        q, a, f = np.array([x, y, 0.]), 0., math.radians(fan)
        p[5 + 4 * i] = q
        for j, (b, bend) in enumerate(zip(bones, (80, 100, 60))):
            a += math.radians(bend * c)
            q = q + b * np.array([math.sin(f) * math.cos(a), -math.cos(f) * math.cos(a), -math.sin(a)])
            p[6 + 4 * i + j] = q
    away = np.array([(-.25, -.15, 0), (-.5, -.4, 0), (-.72, -.6, 0), (-.9, -.78, 0)])
    fist = min(curl) if fist is None else fist
    over = np.array([(-.25, -.15, -.05), (-.42, -.4, -.2), (-.35, -.65, -.35), (-.12, -.7, -.4)])
    touch = np.array([(-.25, -.15, 0), (-.5, -.4, -.1), (-.6, -.7, -.3), p[8] + (-.05, .06, 0)])
    p[1:5] = away + (over - away) * fist + (touch - away) * pinch * (1 - fist)
    return p


class Scene:
    """Plays hands to the gestures, picture by picture, and keeps what they said."""

    def __init__(self, size=.13, roll=0., yaw=0., noise=.012, seed=1, fps=FPS):
        self.g, self.t, self.ev, self.busy, self.fps = gestures.Gestures(), 0., [], [], fps
        self.size, self.roll, self.yaw, self.noise, self.r = size, math.radians(roll), math.radians(yaw), noise, np.random.default_rng(seed)

    def hand(self, p, at, k=1, flip=False):
        p = p + self.r.normal(0, self.noise, p.shape)
        if flip:
            p = p * (-1, 1, 1)
        c, s = math.cos(self.yaw), math.sin(self.yaw)
        p = p @ np.array([[c, 0, -s], [0, 1, 0], [s, 0, c]])
        c, s = math.cos(self.roll), math.sin(self.roll)
        p = p @ np.array([[c, s, 0], [-s, c, 0], [0, 0, 1]])
        mid = (np.array(at) + (0, .3 * self.size)) * W
        q = p * self.size * W + (*mid, 0)
        return dict(id=k, points=q, ratio=calc.hand_ratio(q[:, :2]), size=self.size, at=tuple(q[[5, 9], :2].mean(0) / W))

    def show(self, *hands):
        self.t += 1 / self.fps
        e = self.g(list(hands), self.t)
        self.ev += e
        self.busy.append(self.g.busy)
        return e

    def play(self, seconds, a, b=None, at=(.5, .3), to=None, pinch=(0, 0)):
        """From finger bend a to b, from place at to place to."""
        b, to, n = a if b is None else b, at if to is None else to, max(1, round(seconds * self.fps))
        for i in range(1, n + 1):
            f = i / n
            mix = lambda u, v: np.array(u, float) + (np.array(v, float) - np.array(u, float)) * f
            self.show(self.hand(shape(mix(a, b), float(mix(*pinch))), mix(at, to)))
        return self

    def none(self, seconds):
        for _ in range(round(seconds * self.fps)):
            self.show()
        return self

    def names(self):
        out = []
        for e in self.ev:
            if e[0] not in ("move", "shift", *out[-1:]):
                out.append(e[0])
        return out


views = pytest.mark.parametrize("view", [
    dict(size=.13), dict(size=.06), dict(size=.13, roll=38), dict(size=.06, roll=-38), dict(yaw=35), dict(yaw=-35), dict(fps=15), dict(fps=30, seed=5)])


def total(s, name, i=1):
    return sum(e[i] for e in s.ev if e[0] == name)


# ---------- each gesture ----------

@views
def test_stop_once_per_showing(view):
    s = Scene(**view).play(.8, OPEN)
    assert s.ev == []
    s.play(3, OPEN)
    assert s.ev == [("stop",)]
    s.none(.6).play(1.5, OPEN)
    assert s.ev == [("stop",)] * 2


@views
@pytest.mark.parametrize("way", [1, -1])
def test_scroll_and_run_on(view, way):
    s = Scene(**view)
    k = s.size
    s.play(.6, TWO)
    assert s.ev == []
    s.play(.4, TWO, to=(.5, .3 + way * 2 * k))
    assert s.names() == ["scroll"] and 1 < way * total(s, "scroll") < 2.3
    let_go = s.t
    s.play(.12, TWO, FIST, at=(.5, .3 + way * 2 * k))
    before = total(s, "scroll")
    s.play(.4, FIST, at=(.5, .3 + way * 2 * k))
    assert way * (total(s, "scroll") - before) > .05                  # runs on, the same way
    while s.g.now:
        s.play(.04, FIST, at=(.5, .3 + way * 2 * k))
    assert s.t - let_go < .85                                         # noticed within .2 s, then faded out
    n = len(s.ev)
    s.play(1, FIST, at=(.5, .3 + way * 2 * k))
    assert len(s.ev) == n


@views
@pytest.mark.parametrize("close", [.16, .4])
def test_grab_move_drop(view, close):
    s = Scene(**view).play(.6, OPEN).play(close, OPEN, FIST).play(.3, FIST)
    assert s.names() == ["grab"] and s.g.busy
    s.play(.6, FIST, to=(.4, .35)).play(.4, FIST, at=(.4, .35))
    assert total(s, "move") == pytest.approx(.1, abs=.02) and total(s, "move", 2) == pytest.approx(.05, abs=.02)
    s.play(.2, FIST, OPEN, at=(.4, .35)).play(.1, OPEN, at=(.4, .35))
    assert s.names() == ["grab", "drop"] and s.g.busy                 # still held back just after
    s.play(2, OPEN, at=(.4, .35))
    assert s.names() == ["grab", "drop"] and not s.g.busy             # and no stop from the opened hand


@views
@pytest.mark.parametrize("way,sign", [("right", -1), ("left", 1)])
def test_swipe(view, way, sign):
    s = Scene(**view)
    to = (.5 + sign * 1.8 * s.size, .3)
    s.play(.6, OPEN).play(.24, OPEN, to=to).play(.4, OPEN, at=to)
    assert s.ev == [("swipe", way)]
    s.play(.24, OPEN, at=to, to=(.5, .3)).play(1.5, OPEN)             # coming back
    assert s.ev == [("swipe", way)]


def two(s, seconds, a, b, pinch, gap, mid=((.5, .3), (.5, .3)), curl=OPEN):
    n = round(seconds * s.fps)
    for i in range(1, n + 1):
        f = i / n
        g, q = gap[0] + (gap[1] - gap[0]) * f, pinch[0] + (pinch[1] - pinch[0]) * f
        m = np.array(mid[0]) + (np.array(mid[1]) - mid[0]) * f
        s.show(*[s.hand(shape(curl, q if on else 0), m + (d * g / 2, 0), k, d > 0) for k, d, on in ((1, -1, a), (2, 1, b))])
    return s


@pytest.mark.parametrize("view", [dict(size=.13), dict(size=.07), dict(size=.1, yaw=25), dict(size=.1, roll=30), dict(fps=15)])
def test_two_hands_size_and_shift(view):
    s = Scene(**view)
    two(s, .6, 1, 1, (0, 0), (.3, .3))
    two(s, .16, 1, 1, (0, 1), (.3, .3))
    two(s, .3, 1, 1, (1, 1), (.3, .3))
    assert s.ev[0] == ("size", 1.0) and s.g.busy
    two(s, .6, 1, 1, (1, 1), (.3, .6), ((.5, .3), (.45, .3)))
    two(s, .4, 1, 1, (1, 1), (.6, .6), ((.45, .3), (.45, .3)))
    assert [e for e in s.ev if e[0] == "size"][-1][1] == pytest.approx(2, abs=.25)
    assert total(s, "shift") == pytest.approx(.05, abs=.02)
    two(s, .16, 1, 1, (1, 0), (.6, .6), ((.45, .3), (.45, .3)))
    two(s, 2, 1, 1, (0, 0), (.6, .6), ((.45, .3), (.45, .3)))
    assert s.names() == ["size", "size end"] and not s.g.busy


# ---------- nothing may happen ----------

@views
@pytest.mark.parametrize("rest", [OPEN, (.1, .3, .4, .5), (.1, .8, .9, .95)])
def test_one_hand_pinch_is_no_gesture(view, rest):
    s = Scene(**view)
    s.play(.6, rest)
    for hold in (.12, 1.0):
        s.play(.12, rest, pinch=(0, 1)).play(hold, rest, pinch=(1, 1), to=(.5, .3 + s.size))
        s.play(.12, rest, pinch=(1, 0), at=(.5, .3 + s.size)).play(.3, rest)
    assert s.ev == [] and not any(s.busy)


@views
def test_slow_closing_and_fist_from_the_start(view):
    s = Scene(**view).play(.4, OPEN).play(1.5, OPEN, FIST).play(.5, FIST).play(.5, FIST, to=(.3, .3))
    s.none(.5).play(.5, FIST).play(.5, FIST, to=(.3, .3)).play(.3, FIST, OPEN, at=(.3, .3))
    assert s.ev == []


@views
@pytest.mark.parametrize("curl", [OPEN, TWO, HALF, FIST])
@pytest.mark.parametrize("seconds", [.4, 1.2])
def test_hand_passing_through(view, curl, seconds):
    s = Scene(**view).play(seconds, curl, at=(.1, .5), to=(.9, .3)).none(.3).play(seconds, curl, at=(.8, .7), to=(.4, .1))
    assert s.ev == []


@views
def test_typing_and_scratching(view):
    """Fingers bending on their own, the hand wandering and jumping a little. Held up, which is harder than real typing."""
    s = Scene(**view)
    c, at, hit = np.full(4, .4), np.array([.5, .3]), np.zeros(4)
    for i in range(60 * s.fps):
        if s.r.random() < 8 / s.fps:
            hit[s.r.integers(4)] = .3
        if s.r.random() < 1 / s.fps:
            at = np.clip(at + s.r.normal(0, .5 * s.size, 2), .2, .7)
        hit *= .6
        s.show(s.hand(shape(np.clip(c + hit + s.r.normal(0, .04, 4), 0, 1)), at))
    for i in range(20 * s.fps):                                        # scratching: all fingers, 4 times a second
        a = .45 + .3 * math.sin(2 * math.pi * 4 * i / s.fps)
        s.show(s.hand(shape([a] * 4), (.5 + .3 * s.size * math.sin(i / s.fps * 9), .2)))
    assert s.ev == []


def test_hanging_or_lying_hands_do_nothing():
    for roll in (90, 180, -100):
        s = Scene(roll=roll).play(1.5, OPEN).play(.16, OPEN, FIST).play(.5, FIST).play(.6, TWO).play(.4, TWO, to=(.5, .6))
        assert s.ev == []


def test_edge_of_the_hand_is_no_palm():
    assert Scene(yaw=75).play(3, OPEN).ev == []


def test_two_hands_one_pinching_or_far_apart_in_time():
    s = Scene()
    two(s, .6, 1, 1, (0, 0), (.4, .4))
    two(s, .16, 1, 0, (0, 1), (.4, .4))
    two(s, .5, 1, 0, (1, 1), (.4, .6))
    assert not s.g.busy and "size" not in s.names()
    s = Scene()
    two(s, 2, 1, 1, (1, 1), (.4, .6))                                 # closed from the start
    assert s.ev == []


# ---------- lost midway ----------

@views
def test_lost_while_grabbing(view):
    s = Scene(**view).play(.6, OPEN).play(.16, OPEN, FIST).play(.3, FIST)
    s.none(.12).play(.3, FIST)
    assert s.names() == ["grab"]                                      # a short gap is bridged
    s.none(.6)
    assert s.ev[-1] == ("drop",) and not s.g.busy
    s.play(1, FIST, to=(.3, .3)).play(.3, FIST, OPEN, at=(.3, .3))
    assert s.names() == ["grab", "drop"]


def test_lost_while_scrolling_does_not_run_on():
    s = Scene().play(.6, TWO).play(.3, TWO, to=(.5, .5))
    n = len(s.ev)
    s.none(1)
    assert n and len(s.ev) == n and not s.g.busy


def test_lost_before_anything_and_during_a_flick():
    s = Scene().play(.6, OPEN).none(1).play(.6, OPEN).play(.08, OPEN, to=(.4, .3)).none(1)
    assert s.ev == [] and not s.g.busy


def test_one_of_two_lost():
    s = Scene()
    two(s, .6, 1, 1, (0, 0), (.3, .3))
    two(s, .16, 1, 1, (0, 1), (.3, .3))
    two(s, .3, 1, 1, (1, 1), (.3, .4))
    s.play(.6, OPEN, pinch=(1, 1), at=(.3, .3))
    assert s.ev[-1] == ("size end",) and s.names() == ["size", "size end"]


def test_window_that_stood_still():
    s = Scene().play(.6, OPEN).play(.16, OPEN, FIST).play(.3, FIST)
    s.t += 3
    s.play(.3, FIST, at=(.2, .3))
    assert s.names() == ["grab", "drop"] and total(s, "move") == pytest.approx(0, abs=.02)


def flicks(steps, size=.27, fps=30, seed=1):
    """steps: (seconds, turn of the wrist in degrees from, to, place from, to, pinch). The hand turns about the wrist, as at a book."""
    s, f, t, out = Scene(size=size, seed=seed), gestures.Flick(), 0.0, []
    for sec, a, b, p, q, pinch in steps:
        n = round(sec * fps)
        for i in range(1, n + 1):
            t += 1 / fps
            u = i / n
            s.roll = math.radians(a + (b - a) * u)
            h = s.hand(shape((.1, .2, .3, .4), pinch) + (0, .0, 0), np.array(p) + (np.array(q) - p) * u)
            out += [e[1] for e in [f(h, t, pinch > 0)] if e]
    return out


@pytest.mark.parametrize("seed", range(5))
@pytest.mark.parametrize("size", (.18, .27))
def test_a_page_is_turned_with_the_wrist(size, seed):
    o, a, b = (.3, .4), (.26, .4), (.34, .4)
    for sign, way in ((1, "left"), (-1, "right")):
        k, e = (a, b) if sign > 0 else (b, a)
        assert flicks([(1, -20 * sign, -20 * sign, k, k, 0), (.2, -20 * sign, 45 * sign, k, e, 0), (.3, 45 * sign, 45 * sign, e, e, 0),
                       (.4, 45 * sign, -20 * sign, e, k, 0), (1, -20 * sign, -20 * sign, k, k, 0)], size, seed=seed) == [way]


def test_a_short_sweep_counts_only_when_it_snaps():
    """Numbers from the recording of 1 January 2027: a flick too short for the old rule, and a hand drawn back before a flick."""
    def turns(tips, palm):
        f, out = gestures.Flick(), []
        for i, (a, b) in enumerate(zip([0] * 12 + tips, [0] * 12 + palm)):
            p = np.zeros((21, 3))
            p[:, 0] = (.5 + a * .2) * gestures.WIDE
            out.append(f(dict(points=p, at=(.5 + b * .2, .5), size=.2), i / 30))
        return [e[1] for e in out if e]
    assert turns([-.01, -.06, -.11, -.11, -.01, .19, .88, .91, .83], [0, 0, 0, .01, .1, .09, .17, .18, .15]) == ["left"]
    assert turns([.12, .11, .01, -.08, -.28, -.42, -.64, -.73, -.89, -1.0], [.01, .02, -.05, -.06, -.01, -.08, -.12, -.16, -.2, -.25]) == []


def test_pointing_raising_and_pulling_turn_no_page():
    o = (.3, .4)
    assert flicks([(1, 0, 0, o, o, 0), (.35, 0, 0, o, (.3 + .75 * .27, .4), 0), (.5, 0, 0, (.5, .4), (.5, .4), 0)]) == []      # the quickest recorded pointing
    assert flicks([(.3, 0, 0, (.1, .6), o, 0), (.5, 0, 0, o, o, 0), (.3, 0, 0, o, (.3, .1), 0), (.8, 0, 60, (.3, .1), (.3, .1), 0)]) == []
    assert flicks([(1, 0, 0, o, o, 0), (.2, 0, 50, o, (.4, .4), 1.)]) == []
