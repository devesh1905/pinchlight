"""Two hands at once, on drawn pictures. No camera."""

import numpy as np
import pytest
from PIL import Image, ImageChops

from pinchlight import gestures
from pinchlight import hands
from test_track import hand                       # leaves this file out too when the models are not there

BACK = (70, 85, 100)


@pytest.fixture(scope="module")
def base():
    return hands.track.Hand()


def cutout(pinch=0, size=.6):
    im = hand(pinch, size)
    box = ImageChops.difference(im, Image.new("RGB", im.size, BACK)).convert("L").point(lambda v: 255 * (v > 8)).getbbox()
    im = im.crop(box)
    d = ImageChops.difference(im, Image.new("RGB", im.size, BACK)).convert("L")
    return im, d.point(lambda v: 255 * (v > 8))


CUT = {(p, m): tuple(x.transpose(Image.FLIP_LEFT_RIGHT) if m else x for x in cutout(p)) for p in (0, 1) for m in (0, 1)}


def scene(*places):
    """places: (x, y, pinching, mirrored), the later ones in front."""
    im = Image.new("RGB", (1280, 720), BACK)
    for x, y, p, m in places:
        a, mask = CUT[p, m]
        im.paste(a, (int(x - a.size[0] / 2), int(y - a.size[1] / 2)), mask)
    return im


def left(r):
    return [h["id"] for h in sorted(r, key=lambda h: h["at"][0])]


def test_no_hand_and_one_hand(base):
    h = hands.Hands(base)
    assert h(scene()) == []
    for _ in range(8):
        r = h(scene((500, 360, 0, 0)))
    assert len(r) == 1 and r[0]["points"].shape == (21, 3) and .3 < r[0]["at"][0] < .5 and .03 < r[0]["size"] < .25
    one = hands.track.Hand()
    for _ in range(8):
        q = one(scene((500, 360, 0, 0)))
    assert r[0]["ratio"] == pytest.approx(q[0], abs=.05) and r[0]["size"] == pytest.approx(q[2], abs=.01)


def test_two_hands_each_with_its_own_pinch(base):
    h = hands.Hands(base)
    for _ in range(8):
        r = h(scene((400, 360, 0, 0), (880, 360, 1, 1)))
    a, b = sorted(r, key=lambda h: h["at"][0])
    assert a["ratio"] > .42 and b["ratio"] < .3 and a["id"] != b["id"]
    assert gestures.fingers(a["points"]) == (1, 1, 1, 1) and gestures.fingers(b["points"]) == (0, 1, 1, 1)


def test_numbers_stay_when_hands_come_near(base):
    h = hands.Hands(base)
    for _ in range(8):
        r = h(scene((300, 360, 0, 0), (980, 360, 0, 1)))
    ids = left(r)
    for gap in [*np.linspace(680, 200, 25), *np.linspace(200, 680, 25)]:
        r = h(scene((640 - gap / 2, 360, 0, 0), (640 + gap / 2, 360, 0, 1)))
        assert len(r) == 2 and left(r) == ids


def test_numbers_stay_when_hands_cross(base):
    h = hands.Hands(base)
    for _ in range(8):
        r = h(scene((300, 330, 0, 0), (980, 390, 0, 1)))
    ids = left(r)
    for x in np.linspace(300, 980, 30):
        r = h(scene((1280 - x, 390, 0, 1), (x, 330, 0, 0)))
        assert len({q["id"] for q in r}) == len(r)
    for _ in range(12):
        r = h(scene((300, 390, 0, 1), (980, 330, 0, 0)))
    assert left(r) == ids[::-1]


def test_a_hand_that_leaves(base):
    h = hands.Hands(base)
    for _ in range(8):
        r = h(scene((400, 360, 0, 0), (880, 360, 0, 1)))
    a, b = left(r)
    for _ in range(4):
        assert left(h(scene((400, 360, 0, 0)))) == [a]
    for _ in range(8):
        r = h(scene((400, 360, 0, 0), (880, 360, 0, 1)))
    assert left(r) == [a, b]                                   # back at once: the same number
    for _ in range(40):
        h(scene((400, 360, 0, 0)))
    for _ in range(8):
        r = h(scene((400, 360, 0, 0), (880, 360, 0, 1)))
    assert left(r)[0] == a and left(r)[1] not in (a, b)        # long gone: a new one


def test_two_tracks_on_one_hand_become_one(base):
    h = hands.Hands(base)
    im = scene((500, 360, 0, 0))
    for _ in range(8):
        r = h(im)
    twin = hands.One(base, h.now[0].hand.box)
    twin.id = 99
    twin.see(im)
    twin.was.append(twin.palm + .2)                            # it came from elsewhere
    h.now.append(twin)
    assert left(h(im)) == left(r)


def test_the_finder_runs_seldom(base):
    h, n = hands.Hands(base), [0]
    find = base.find

    def counted(x):
        n[0] += 1
        return find(x)
    base.find = counted
    try:
        for want, places in ((5, ()), (5, ((400, 360, 0, 0),)), (1, ((400, 360, 0, 0), (880, 360, 0, 1)))):
            n[0], im = 0, scene(*places)
            for _ in range(30):
                h(im)
            assert n[0] <= want
    finally:
        base.find = find
