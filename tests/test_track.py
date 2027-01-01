"""The tracker on a public sample photo (Grace Hopper, comes with matplotlib) and on drawn hands. No camera."""

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFilter

from pinchlight import track

if not (track.MODELS / "hand_points.onnx").exists():
    pytest.skip("models are not there, see README", allow_module_level=True)


def photo(mirror=False):
    mpl = pytest.importorskip("matplotlib")
    g = Image.open(mpl.get_data_path() + "/sample_data/grace_hopper.jpg").convert("RGB").resize((614, 720))
    im = Image.new("RGB", (1280, 720), (90, 90, 90))
    im.paste(g, (333, 0))
    return im.transpose(Image.FLIP_LEFT_RIGHT) if mirror else im


def look(im):
    f = track.Face()
    for _ in range(4):
        r = f(im)
    return dict(zip(track.calc.NAMES, r[0])), f


def test_pupils_are_found():
    _, f = look(photo())
    s = 720 / 600
    for i, (x, y) in ((468, (222.7, 195.4)), (473, (305.4, 189.8))):      # read off the enlarged photo
        assert np.hypot(*(f.last[i, :2] - (333 + x * s, y * s))) < 6


def test_mirrored_photo_mirrors_the_numbers():
    a, b = look(photo())[0], look(photo(True))[0]
    for n in ("ex", "roll"):
        assert a[n] == pytest.approx(-b[n], abs=.05 * max(1, abs(a[n])))
    for n in ("tx", "a_net", "a_dark"):
        assert a[n] == pytest.approx(-b[n], abs=.04)
    for n in ("ey", "dist", "ty", "open"):
        assert a[n] == pytest.approx(b[n], abs=.05 * max(1, abs(a[n])))


def hand(pinch, size):
    im = Image.new("RGB", (1280, 720), (70, 85, 100))
    d = ImageDraw.Draw(im)
    P = lambda x, y: (640 + x * size, 420 + y * size)

    def line(pts, w):
        for col, ww in (((170, 115, 90), w + 5), ((214, 164, 134), w)):
            q, r = [P(*p) for p in pts], ww * size / 2
            d.line(q, fill=col, width=int(ww * size), joint="curve")
            for x, y in q:
                d.ellipse([x - r, y - r, x + r, y + r], fill=col)
    line([(0, 250), (0, 130)], 95)
    line([(-12, -20), (-14, -100), (-15, -150), (-16, -195)], 32)
    line([(22, -15), (28, -90), (31, -135), (33, -175)], 30)
    line([(54, 0), (68, -55), (75, -90), (80, -122)], 26)
    d.polygon([P(*p) for p in ((-65, -15), (-20, -32), (30, -28), (68, 0), (58, 120), (30, 150), (-35, 150), (-55, 90))], fill=(214, 164, 134))
    line([(-48, -20), (-80, -75), (-112, -85), (-128, -62)] if pinch else [(-48, -20), (-58, -85), (-62, -130), (-66, -170)], 32)
    line([(-40, 90), (-90, 40), (-118, -10), (-130, -52)] if pinch else [(-40, 90), (-90, 45), (-125, 5), (-150, -35)], 36)
    return im.filter(ImageFilter.GaussianBlur(1.2))                  # a camera has no razor-sharp edges


@pytest.mark.parametrize("size", [1.0, .6])
def test_drawn_hand_open_and_pinching(size):
    h, p = track.Hand(), track.calc.Pinch()
    got = []
    for pinch in (0, 1):
        im = hand(pinch, size)
        for _ in range(4):
            r = h(im)
        got.append(r[0])
    assert got[0] > p.open and got[1] < p.close


def test_empty_picture_shows_nothing():
    im = Image.new("RGB", (1280, 720), (90, 90, 90))
    assert track.Face()(im) is None and track.Hand()(im) is None
