"""Made-up number series with a known answer. Run: py -3.13 -m pytest -q laptop/eyes/tests"""

import numpy as np
import pytest

from pinchlight import calc as c

W, H = 34.5, 21.5
SETUP = [(x, y) for y in (.06, .5, .94) for x in (.05, .5, .95)] + [(.27, .28), (.73, .28), (.73, .72), (.27, .72)]


def person(place, head, rng, noise=.004, yaw=0., pitch=0., n=20):
    """What the camera would measure when someone at `head` looks at `place` (cm). Head partly turned."""
    out = []
    for _ in range(n):
        e = np.array(head) + rng.normal(0, .1, 3)
        want = np.array([(place[0] - e[0]) / e[2], (place[1] - e[1]) / e[2]])
        turn = np.array([yaw, pitch]) + rng.normal(0, .004, 2)
        eye = want - turn - np.array([.06, -.04])          # .06/-.04: this eye's own offset
        a, v = eye / 2.2
        g = lambda: rng.normal(0, noise)
        out.append([e[0], e[1], e[2], turn[0], turn[1], g(), a + g(), v + g(), a + g(), v + g(), .3 - .3 * v + g(), a * 2 + 5 * g(), v * 2 + 5 * g()])
    return np.array(out)


def setup(rng, noise=.004):
    f, at, dot, wt = [], [], [], []
    for i, (x, y) in enumerate(SETUP):
        p = ((x - .5) * W, y * H + .5)
        f.append(person(p, (1, 6, 55), rng, noise)); at += [p] * 20; dot += [i] * 20; wt += [1] * 20
    for i, (x, y) in enumerate([(.5, .5), (.12, .15), (.88, .15), (.88, .85), (.12, .85)], 20):
        p = ((x - .5) * W, y * H + .5)
        for j in range(4):
            f.append(person(p, (1 + rng.normal(0, 2), 6 + rng.normal(0, 1), 55), rng, noise, rng.normal(0, .12), rng.normal(0, .08), 5))
        at += [p] * 20; dot += [i] * 20; wt += [3] * 20
    return np.concatenate(f), np.array(at), np.array(dot), np.array(wt)


def try_out(fit, rng, head, yaw=0., pitch=0., noise=.004):
    got, want = [], []
    for _ in range(20):
        p = (rng.uniform(-.45, .45) * W, rng.uniform(.06, .94) * H + .5)
        got.append(c.rest(fit.point(person(p, head, rng, noise, yaw, pitch)))); want.append(p)
    return c.misses(got, want)


@pytest.mark.parametrize("kind", ["plain", "geo"])
def test_fit_finds_new_dots(kind):
    rng = np.random.default_rng(1)
    f, at, dot, wt = setup(rng)
    assert try_out(c.learn(kind, f, at, dot, weight=wt), rng, (1, 6, 55))["typical"] < 1.0


def test_geo_keeps_working_after_the_head_moves():
    rng = np.random.default_rng(2)
    f, at, dot, wt = setup(rng)
    moved = dict(head=(-5, 3, 65), yaw=.15, pitch=-.05)
    geo = try_out(c.learn("geo", f, at, dot, weight=wt), rng, **moved)["typical"]
    plain = try_out(c.learn("plain", f, at, dot, weight=wt), rng, **moved)["typical"]
    assert geo < 2 and geo < plain


def test_left_out_is_honest():
    """The miss promised from the setup dots is about the miss on new dots."""
    rng = np.random.default_rng(3)
    f, at, dot, wt = setup(rng, .02)
    promised = np.median(c.left_out("geo", f, at, dot, weight=wt))
    real = try_out(c.learn("geo", f, at, dot, weight=wt), rng, (1, 6, 55), noise=.02)["typical"]
    assert real / 2.5 < promised < real * 2.5


def test_eye_patch_carries_what_the_points_miss():
    rng = np.random.default_rng(4)
    f, at, dot, wt = setup(rng)
    f[:, [6, 7, 8, 9, 10, 11, 12]] = rng.normal(0, .01, (len(f), 7))     # points say nothing about the eyes
    base = rng.normal(0, 1, (2, 120))
    patch = (at / 20) @ base * .1 + rng.normal(0, .02, (len(f), 120))
    assert np.median(c.left_out("geo+eye", f, at, dot, patch, wt)) < .6 * np.median(c.left_out("geo", f, at, dot, weight=wt))


def test_rest_ignores_a_glance():
    p = np.concatenate([np.random.default_rng(0).normal(5, .3, (20, 2)), np.full((6, 2), 15.)])
    assert np.hypot(*(c.rest(p) - 5)) < .3


def test_misses():
    m = c.misses([(0, 0), (3, 4), (0, 1)], [(0, 0)] * 3)
    assert (m["typical"], m["worst"], m["n"]) == (1, 5, 3)


def test_smooth_is_calm_then_quick():
    rng, s = np.random.default_rng(5), c.Smooth()
    x = np.concatenate([np.zeros(60), np.full(30, 20.)])[:, None] + rng.normal(0, .8, (90, 2))
    y = np.array([s(v, i / 30) for i, v in enumerate(x)])
    assert y[20:60].std() < .6 * x[20:60].std()
    assert abs(y[66, 0] - 20) < 3      # within 0.23 s of the jump


@pytest.mark.parametrize("dx,dy", [(0, 0), (.3, -.4), (1.7, .6)])
def test_iris_finer_than_a_pixel(dx, dy):
    yy, xx = np.mgrid[0:60, 0:90]
    m = np.array([45 + dx, 30 + dy])
    img = 170 - 120 * np.clip(6.5 - np.hypot(xx - m[0], yy - m[1]), 0, 1) + np.random.default_rng(0).normal(0, 3, (60, 90))
    got = c.dark_middle(img.clip(0, 255).astype(np.uint8), (45, 30), 42)
    assert np.hypot(*(got - m)) < .25


def test_iris_says_no_when_nothing_is_dark():
    assert c.dark_middle(np.full((60, 90), 120, np.uint8), (45, 30), 42) is None


def test_in_eye():
    a, b = np.array([0., 0.]), np.array([10., 0.])
    assert c.in_eye(np.array([7., 1.]), a, b) == pytest.approx((.2, .1))


# ---- pinch ----

def series(*parts, fps=30, noise=.015, seed=0):
    """parts: (value or None, seconds), moving over 3 pictures from one to the next."""
    v, last = [], None
    for val, sec in parts:
        n = round(sec * fps)
        if val is None or last is None:
            v += [val] * n
        else:
            v += [last + (val - last) * min(1, (i + 1) / 3) for i in range(n)]
        last = val
    rng = np.random.default_rng(seed)
    return [(None if x is None else x + rng.normal(0, noise), i / fps) for i, x in enumerate(v)]


def run(s, **k):
    p = c.Pinch(**k)
    for x, t in s:
        p(x, t)
    return [e for e, _ in p.events], p


def test_hundred_pinches():
    ev, p = run(series(*[(.8, .8), (.1, .15)] * 100, (.8, .5)))
    assert ev.count("click") == 100 and ev.count("down") == 100


def test_answer_within_a_picture_of_closing():
    _, p = run(series((.8, 1), (.1, .2), (.8, .5), noise=0))
    assert p.events[0] == ("down", pytest.approx(1 + 2 / 30, abs=.001))


def test_hold_then_up():
    assert run(series((.8, .5), (.1, 1.5), (.8, .5)))[0] == ["down", "hold", "up"]


def test_nothing_from_cup_fist_and_half_open_hand():
    assert run(series((.15, 5)))[0] == []                                        # already closed: a cup, a fist
    assert run([(.8 - .6 * min(1, i / 45), i / 30) for i in range(90)])[0] == []  # slow grasp
    assert run(series((.36, 20), noise=.03))[0] == []                            # typing hand, half open


def test_flicker_is_not_a_click():
    s = series((.8, 1), noise=0) + [(.1, 1.0)] + [(.8, 1.033 + i / 30) for i in range(20)]
    assert "click" not in run(s)[0]


def test_short_loss_of_the_hand_is_survived_long_is_not():
    assert "hold" in run(series((.8, .5), (.1, .3), (None, .15), (.1, .8)))[0]
    ev = run(series((.8, .5), (.1, 1), (None, 1)))[0]
    assert ev == ["down", "hold", "up"]
    assert run(series((.8, .5), (None, 1), (.1, 1)))[0] == []


def test_hand_ratio_does_not_care_about_distance():
    p = np.random.default_rng(0).normal(0, 1, (21, 2))
    assert c.hand_ratio(p) == pytest.approx(c.hand_ratio(p * 3 + 7))


def test_count():
    r = c.count([0, 2, 4, 6], [.5, 2.4, 2.9, 6.05, 7.9], 1.5)
    assert (r["seen"], r["missed"], r["extra"]) == (2, 2, 1)


def test_flat_resting_hand_and_double_seen_pinch():
    s = series(*[(.48, .8), (.2, .2)] * 20, (.48, .5), noise=.02)
    assert run(s)[0].count("click") == 20
    assert run(series((.8, 1), (.1, .15), (.8, .1), (.1, .15), (.8, 1), noise=0))[0] == ["down", "click"]
