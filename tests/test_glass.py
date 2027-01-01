"""The glass cursor: its motion, and frames drawn unseen."""
import math
import random

import numpy as np
import pytest
from PIL import Image, ImageDraw

from pinchlight import glass
from pinchlight.glass import Follow, Shape

BACK = 223, 227, 231
BUTTON = 200, 100, 420, 170, 14


def go(f, target, start, seconds, hz=60, press=False):
    """-> the shapes, one for each frame"""
    n = round(seconds * hz)
    return [f(target, start + (i + 1) / hz, press) for i in range(n)]


# ---------- motion ----------

def test_fades_in_and_out():
    f = Follow(70)
    assert f(None, 0).strength == 0
    s = go(f, (300, 200), 0, .3)[-1]
    assert s.strength > .98 and (s.x, s.y) == pytest.approx((300, 200)) and s.w == pytest.approx(70, abs=.5) and s.radius == pytest.approx(35, abs=.3)
    gone = go(f, None, .3, .4)[-1]
    assert gone.strength == 0 and gone.x == pytest.approx(300)


@pytest.mark.parametrize("hz", [30, 60, 144])
def test_flows_into_a_button(hz):
    f = Follow(70)
    go(f, (900, 600), 0, .5, hz)
    way = go(f, BUTTON, .5, .2, hz)
    s = way[-1]
    assert (s.x, s.y) == pytest.approx((310, 135), abs=4) and (s.w, s.h, s.radius) == pytest.approx((232, 82, 20), abs=2)
    assert min(a.x for a in way) > 307 and max(a.w for a in way) < 235          # not past it
    s = go(f, BUTTON, .7, .3, hz)[-1]
    assert (s.x, s.y, s.w, s.h, s.radius) == pytest.approx((310, 135, 232, 82, 20), abs=.05)


def test_frame_rate_does_not_matter():
    ends = []
    for hz in (30, 60, 240):
        f = Follow(70)
        go(f, (100, 100), 0, .5, hz)
        ends.append(go(f, (700, 300), .5, .1, hz)[-1])
    assert max(e.x for e in ends) - min(e.x for e in ends) < 3


def test_trembling_is_calmed_and_movement_does_not_lag():
    rng, f = random.Random(1), Follow(70)
    go(f, (500, 500), 0, .5)
    x = [f((500 + rng.gauss(0, 2.5), 500), .5 + i / 60).x for i in range(240)]
    assert np.std(x) < 1.0
    f = Follow(70)
    far = [100 + 600 * i / 60 - f((100 + 600 * i / 60, 300), i / 60).x for i in range(90)]
    assert max(map(abs, far[45:])) < 14                 # at 600 px a second: under 25 ms
    after = [f((far_end := 100 + 600 * 89 / 60, 300), (90 + i) / 60).x - far_end for i in range(40)]
    assert max(after) < 8 and abs(after[-1]) < 1        # stops without swinging past


def test_stretches_only_while_it_flies():
    f = Follow(70)
    go(f, (100, 100), 0, .4)
    way = [math.hypot(*s.pull) for s in go(f, (1100, 100), .4, .6)]
    assert .1 < max(way) < .21 and way[-1] < .001


def test_press_squeezes_and_springs_back():
    f = Follow(100)
    go(f, (100, 100), 0, .5)
    down = go(f, (100, 100), .5, .3, press=True)[-1]
    assert down.w == pytest.approx(92, abs=.5) and down.press > .97
    up = go(f, (100, 100), .8, .5)
    assert 100.5 < max(s.w for s in up) < 104 and up[-1].w == pytest.approx(100, abs=.2)
    assert all(0 <= s.press <= 1 for s in up)


def test_pauses_and_nonsense():
    f = Follow(70)
    f((10, 10), 5)
    for target, t in (((900, 900), 5000), ((float("nan"), 3), 5000.1), (BUTTON, 9e6), (None, 9e6), ((5, 5), 9e6 - 50), ((5, 5), 9e8)):
        s = f(target, t, True)
        assert all(map(math.isfinite, (s.x, s.y, s.w, s.h, s.radius, s.press, s.strength, *s.pull)))


# ---------- frames ----------

@pytest.fixture(scope="module")
def g():
    try:
        g = glass.Glass(None, (640, 400))
    except RuntimeError as e:
        pytest.skip(str(e))
    page = Image.new("RGBA", (220, 70), (255, 255, 255, 255))
    d = ImageDraw.Draw(page)
    for x in range(60, 160, 8):
        d.line((x, 24, x, 46), fill=(20, 25, 30), width=2)
    g.picture("button", page)
    flag = Image.new("RGB", (40, 20), (200, 30, 40))
    flag.paste((20, 60, 210), (0, 10, 20, 20))
    g.picture("flag", flag)
    yield g
    g.close()


def pixels(g, *a, **k):
    g.frame(*a, back=BACK, **k)
    return np.asarray(g.read()).astype(int)


def test_a_picture_lands_where_asked(g):
    p = pixels(g, [("flag", 100, 50, 1, 1), ("flag", 500, 300, 2, .5)], [])
    assert tuple(p[5, 5]) == BACK and tuple(p[39, 100]) == BACK and tuple(p[50, 121]) == BACK
    assert tuple(p[42, 85]) == tuple(p[42, 115]) == tuple(p[57, 115]) == (200, 30, 40) and tuple(p[57, 85]) == (20, 60, 210)
    assert p[285, 530] == pytest.approx([(a + b) / 2 for a, b in zip(BACK, (200, 30, 40))], abs=1)


def test_half_clear_edges_stay_clean(g):
    im = Image.new("RGBA", (20, 20), (0, 0, 0, 0))
    im.paste((255, 255, 255, 128), (0, 0, 10, 20))
    g.picture("half", im)
    p = pixels(g, [("half", 50, 50, 1.5, 1)], [])
    assert p[40:60, 30:70].min() >= 222                 # no dark line where white meets nothing


def test_glass_bends_the_rim_and_leaves_the_middle(g):
    s = [("button", 310, 135, 1, 1)]
    was, now = pixels(g, s), pixels(g, s, [Shape(310, 135, 232, 82, 20)])
    diff = np.abs(now - was).max(2)
    assert diff[116:154, 225:395].max() <= 4            # the text
    assert diff[95:100, 220:400].mean() > 8 and diff[135, 195:203].max() > 8
    assert diff[250:].max() == 0 and diff[:, 500:].max() == 0


def test_circle_shows_on_light_and_dark(g):
    dark = Image.new("RGB", (200, 200), (18, 22, 40))
    g.picture("dark", dark)
    s = [("dark", 500, 200, 1, 1)]
    was = pixels(g, s)
    for x in (150, 500):
        diff = np.abs(pixels(g, s, [Shape(x, 200, 70, 70, 35)]) - was).max(2)
        assert diff[160:172, x - 10:x + 10].max() > 20 and diff[195:205, x - 5:x + 5].max() <= 4


def test_nothing_and_faded_draw_nothing(g):
    s = [("button", 310, 135, 1, 1)]
    assert (pixels(g, s) == pixels(g, s, [Shape(310, 135, 90, 90, 45, strength=0), None])).all()
    assert (pixels(g, s) == pixels(g, s, [Follow(70)(None, 0)])).all()


def test_two_drops_melt(g):
    a, b = Shape(280, 300, 70, 70, 35), Shape(356, 300, 70, 70, 35)
    was = pixels(g, [])
    both, one = np.abs(pixels(g, [], [a, b]) - was).max(2), np.abs(pixels(g, [], [a]) - was).max(2)
    assert one[300, 318] < 60
    row = pixels(g, [], [a, b])[300, 300:337]           # between them: clear glass, no rim
    assert np.abs(row - BACK).max() < 12 and both[300, 390].max() > 15


def test_glow(g):
    p = pixels(g, [("glow", 300, 200, 100, 50, 12, (255, 150, 30), .8)])
    assert p[170, 300, 2] < 160 and tuple(p[200, 420]) == BACK and abs(p[200, 300] - BACK).max() <= 2
    assert p[170, 300, 2] < p[160, 300, 2] <= p[145, 300, 2]


def test_a_picture_of_the_same_size_keeps_its_texture(g):
    g.picture("view", Image.new("RGB", (53, 30), (10, 20, 30)))
    was = g.tex["view"][0]
    s = [("view", 100, 100, 1, 1)]
    assert tuple(pixels(g, s)[100, 100]) == (10, 20, 30)
    g.picture("view", Image.new("RGB", (53, 30), (200, 100, 50)))
    assert g.tex["view"][0] == was and tuple(pixels(g, s)[100, 100]) == (200, 100, 50)
    g.picture("view", Image.new("RGB", (20, 20), (1, 2, 3)))
    assert g.tex["view"] == (was, (20, 20)) and tuple(pixels(g, s)[100, 121]) == BACK


def test_a_bad_shader_says_why(g):
    with pytest.raises(RuntimeError, match="(?s)the odd shader does not compile.*nothing_here"):
        glass.Program(g.gl, "odd", "#version 330 core\nout vec4 c; void main() { c = nothing_here; }")


def test_resize_and_close_twice(g):
    h = glass.Glass(None, (200, 100))
    h.frame([], [Shape(100, 50, 40, 40, 20)])
    h.resize(300, 150)
    h.frame([], [])
    assert h.read().size == (300, 150)
    h.close()
    h.close()
    with pytest.raises(RuntimeError, match="closed"):
        h.frame([], [])
    assert pixels(g, []).shape == (400, 640, 3)         # the other one still works


def test_inside_a_hidden_tk_frame():
    tk = pytest.importorskip("tkinter")
    try:
        root = tk.Tk()
    except tk.TclError as e:
        pytest.skip(str(e))
    root.withdraw()
    try:
        f = tk.Frame(root, width=300, height=200, bg="")
        f.pack()
        f.update_idletasks()
        for _ in range(2):                              # a second Glass in the same window works too
            try:
                h = glass.Glass(f.winfo_id(), (300, 200))
            except RuntimeError as e:
                pytest.skip(str(e))
            h.frame([], [Shape(150, 100, 60, 60, 30)], back=BACK)
            root.update()
            p = np.asarray(h.read()).astype(int)
            assert tuple(p[5, 5]) == BACK and abs(p[60:75, 150] - BACK).max() > 15
            h.close()
        assert root.state() == "withdrawn"
    finally:
        root.destroy()
