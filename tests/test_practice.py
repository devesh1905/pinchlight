import json
import random
import threading
import time

import numpy as np
import pytest
from PIL import Image

from pinchlight import aim
from pinchlight import practice
from pinchlight import track
from pinchlight import watch
from test_gestures import FIST, OPEN, Scene, shape

SCREEN = (34.4, 21.5)
THINGS = practice.layout(SCREEN)
UP, SHUT, C = .75, .15, (.5, .4)
SCENE = Scene()
EASY = (0, .3, .4, .5)                                            # a relaxed hand: no gesture of its own


class Eyes:
    """Stands in for known.Known: the first two features are the place."""
    def __init__(self):
        self.learned = []

    def __call__(self, f):
        return np.array(f[:2])

    def picked(self, f, place):
        self.learned.append((f[:2], place))


def features(place, open=.3):
    f = np.zeros(13)
    f[:2], f[10] = place, open
    return f


def points(at):
    return np.concatenate([np.tile(at, 21), np.zeros(76)])


class Play:
    """Made-up time, looks and hands, through the same queue as the camera."""
    def __init__(self, way="eyes", order=None):
        self.run = practice.Run(THINGS, SCREEN, Eyes(), way, order or practice.ten(THINGS, random.Random(1)))
        self.t, self.at = 10.0, np.array(C)
        self.run.turn(self.t)

    def go(self, sec, ratio, look=None, by=(0, 0), open=.3):
        """look: a target. by: how far the hand moves meanwhile, in picture widths."""
        n = round(sec * 30)
        for i in range(n):
            self.t += 1 / 30
            self.at = self.at + np.array(by) / n
            self.run.q.append(("hand", self.t, ratio and (ratio, ratio, .16), None if ratio is None else points(self.at)))
            if look is not None and i % 2:
                self.run.q.append(("look", self.t, features(aim.middle(THINGS[look][2]), open)))
            self.run.turn(self.t)

    def pinch(self, k, by=(0, 0)):
        self.go(1.2, UP, k)
        self.go(.2, SHUT, k)
        if any(by):
            self.go(.3, SHUT, k, by)
        self.go(.1, UP, k)


def test_page_has_real_sizes_and_nothing_overlaps():
    r = [t[2] for t in THINGS]
    assert len(r) == 20 and all(0 <= a[0] < a[2] <= SCREEN[0] and 0 <= a[1] < a[3] <= SCREEN[1] for a in r)
    assert not any(a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3] for i, a in enumerate(r) for b in r[:i])
    small = practice.layout((29, 18))
    assert max(t[2][2] for t in small) <= 29 and max(t[2][3] for t in small) <= 18


def test_ten_right_picks():
    p = Play()
    for k in p.run.order:
        p.pinch(k)
        p.go(.6, UP, k)
    r = p.run
    m = practice.sums(r.picks)
    assert r.done and [x["wanted"] for x in r.picks] == r.order and len(set(r.order)) == 10
    assert (m["asked"], m["right_first_pinch"], m["right_after_small_move"], m["wrong"], m["skipped"], m["refused"]) == (10, 10, 0, 0, 0, 0)
    assert all(x["lit"] == x["held"] == x["wanted"] and x["miss_cm"] < .1 and 1 < x["seconds"] < 2.5 for x in r.picks)
    assert len(r.known.learned) == 10 and m["typical_seconds"] == round(float(np.median([x["seconds"] for x in r.picks])), 1)


def test_wrong_pick_shakes_and_the_name_stays():
    p = Play(order=[8, 9])
    p.pinch(12)
    r = p.run
    assert r.shake[0] == 12 and r.now["wanted"] == 8 and r.now["wrong"] == 1 and not r.picks and not r.known.learned
    p.pinch(8)
    x = r.picks[0]
    assert x["right"] and x["wrong"] == 1 and x["held"] == 12 and x["tries"] == 2
    assert r.flash[0] == 8 and practice.sums(r.picks)["right_first_pinch"] == 0


def test_small_move_goes_to_the_neighbour():
    p = Play(order=[9])
    p.pinch(8, by=(-.16 * .6, 0))                       # the user's right is the picture's left
    x, m = p.run.picks[0], practice.sums(p.run.picks)
    assert x["right"] and x["steps"] == 1 and x["held"] == 8 and m["right_first_pinch"] == 0 and m["right_after_small_move"] == 1
    assert np.allclose(p.run.known.learned[0][1], aim.middle(THINGS[9][2]))


def test_hand_points_without_eyes_choosing():
    p = Play("hand", order=[10])
    mid = np.array(aim.middle(THINGS[10][2])) - (SCREEN[0] / 2, SCREEN[1] / 2)
    p.go(.5, UP, 0)
    p.go(.5, UP, 0, by=mid * (-1, 1) / SCREEN[0] * p.run.pick.point.field)
    p.go(.8, UP, 0)
    assert p.run.lit == (10, False) and aim.away(p.run.pointed, THINGS[10][2]) == 0
    p.go(.2, SHUT, 0)
    assert p.run.lit == (10, True)
    p.go(.1, UP, 0)
    assert p.run.picks[0]["right"] and p.run.picks[0]["way"] == "hand"


def test_switching_the_way_asks_the_same_name_afresh():
    p = Play(order=[8, 9])
    p.pinch(12)
    p.run.use("hand")
    assert (p.run.now["wanted"], p.run.now["way"], p.run.now["wrong"]) == (8, "hand", 0)
    p.run.use("eyes")
    p.pinch(8)
    p.run.use("hand")                                   # during the green flash
    p.go(.6, UP, 9)
    assert len(p.run.picks) == 1 and p.run.now["wanted"] == 9 and p.run.now["way"] == "hand"


def test_blinks_do_not_move_the_light():
    p = Play()
    p.go(1, UP, 8)
    p.go(.3, UP, 0, open=.1)
    assert p.run.lit == (8, False)


def test_new_hand_is_refused_and_counted():
    p = Play(order=[8])
    p.go(1, None, 8)
    p.go(.2, UP, 8)
    p.go(.2, SHUT, 8)
    p.go(.2, UP, 8)
    assert not p.run.picks and p.run.now["refused"] == 1


def test_says_what_is_missing_and_offers_to_skip():
    p = Play(order=[8, 9])
    began = p.t
    assert p.run.missing(began) == "" and not p.run.hint
    p.go(3, UP)
    assert p.run.missing(began) == "I do not see your face" and p.run.lit == (None, False)
    p.go(2, None, 8)
    assert p.run.missing(began).startswith("Hold your hand up")
    p.go(1, UP, 8)
    assert p.run.missing(began) == ""
    p.go(15, UP, 8)
    assert p.run.hint
    p.run.skip()
    p.go(.6, UP, 8)
    assert p.run.now["wanted"] == 9 and practice.sums(p.run.picks)["skipped"] == 1 and not p.run.hint


# ---------- the window: one, never shown ----------

@pytest.fixture(scope="module")
def app(tmp_path_factory):
    a = practice.App(practice.modes.find("eyes"), source=lambda: iter(()), quiet=True, out=tmp_path_factory.mktemp("results"), seed=1)
    yield a
    assert a.root.state() == "withdrawn"
    a.close()


def grey():
    while True:
        time.sleep(1 / 60)
        yield Image.new("RGB", (64, 36), (90, 90, 90))


@pytest.fixture
def body(app, monkeypatch):
    """The real camera thread on grey pictures, with a made-up face and hand instead of the models."""
    class Face:
        last = None

        def __call__(self, img):
            r = app.turn
            if isinstance(r, practice.Play):
                return features((r.board.things[0].x, r.board.things[0].y)), None, None
            k = r.now["wanted"] if r and r.now else 0
            return features(aim.middle(THINGS_APP[k][2])), None, None

    class Hand:
        t0 = time.perf_counter()

        def __call__(self, img):
            shut = (time.perf_counter() - self.t0) % 1.3 > 1.1
            h = SCENE.hand(shape(EASY, float(shut)), C)
            r = SHUT if shut else UP
            return [dict(h, ratio=r, space=r, size=.16, at=C, more=points(C)[:108])]
    THINGS_APP = app.things
    monkeypatch.setattr(track, "Face", Face)
    monkeypatch.setattr(watch.hands, "Hands", Hand)
    monkeypatch.setattr(app, "known", Eyes())
    monkeypatch.setattr(app, "source", grey)
    app.runs = []


def threads():
    return [t for t in threading.enumerate() if "_read" in t.name or "_measure" in t.name]


def test_whole_run_in_the_window(app, body, monkeypatch):
    monkeypatch.setattr(practice, "ten", lambda things, rng: [8, 2, 18])
    m = app.run()[0]
    assert [x["wanted"] for x in m["picks"]] == [8, 2, 18] and all(x["right"] for x in m["picks"])
    assert m["load"]["pictures_a_second"] > 0 and not threads() and app.watch is None
    kept = json.loads(app.file.read_text())
    assert kept["runs"][0]["picks"] == m["picks"] and sorted(p.name[:5] for p in app.out.glob("*")) == ["pract", "trace"]


def test_escape_ends_it_and_the_camera_goes_off(app, body):
    on = []
    app.root.after(900, lambda: (on.append(len(threads())), app.end()))
    m = app.run()[0]
    assert on == [3] and m["ended"] == "stopped" and not threads() and app.watch is None


def test_camera_error_ends_it_calmly(app, body, monkeypatch):
    def broken():
        yield Image.new("RGB", (64, 36))
        time.sleep(.3)
        raise OSError("unplugged")
    monkeypatch.setattr(app, "source", broken)
    m = app.run()[0]
    assert "unplugged" in m["ended"] and not threads() and app.watch is None


def test_unfinished_try_is_kept_and_says_why_pinches_were_refused():
    p = Play()
    p.go(1, UP, 8)
    for _ in range(3):                                      # comes twice as near while pinching: that is reaching for something
        p.run.q.append(("hand", p.t + .02, (UP, UP, .4), points(p.at)))
        p.go(.2, SHUT, 8)
        assert p.run.missing(0) == p.run.SAY["size changed"]
        p.go(1, UP, 8)
    assert p.run.now["why"] == {"size changed": 3} and not p.run.picks
    assert {x[0] for x in p.run.trace} == {"eyes", "hand"} and json.dumps(p.run.trace)


def test_live_view_mirrors_and_marks_hand_and_face():
    img = Image.new("RGB", (640, 360), (90, 90, 90))
    img.paste((0, 0, 255), (0, 0, 60, 60))                              # the camera's left is the right of a mirror
    hand = np.tile([.25, .2, 0], (21, 1))
    hand[8] = .3, .1, 0
    face = np.tile([.7, .3, 0], (478, 1))
    im = practice.live(img, [(hand, True)], face, (360, 202))
    assert im.size == (360, 202) and im.getpixel((350, 5))[2] > 200 and im.getpixel((5, 5))[2] < 120
    assert im.getpixel((252, 36)) == (255, 255, 255) and im.getpixel((108, 108)) != (90, 90, 90)
    assert practice.live(img, [], None, (360, 202)).getpixel((200, 100)) == (90, 90, 90)
    r, things = practice.corner(SCREEN), [t[2] for t in THINGS]
    assert r[2] <= SCREEN[0] and r[3] <= SCREEN[1] and not any(a[0] < r[2] and r[0] < a[2] and a[1] < r[3] and r[1] < a[3] for a in things)


def test_the_raised_hand_leads_and_a_pinching_one_stays():
    h = lambda i, y, r=.7: dict(id=i, at=(.5, y), ratio=r, size=.15)
    lead = watch.Lead()
    assert lead([]) is None and lead([h(1, .5)])["id"] == 1             # resting on the desk
    assert lead([h(1, .5), h(2, .2)])["id"] == 2                        # another one is raised
    assert lead([h(1, .15), h(2, .2)])["id"] == 2                       # a little higher is not enough
    assert lead([h(1, .0), h(2, .5, .1)])["id"] == 2                    # not in the middle of a pinch
    assert lead([h(1, .5)])["id"] == 1


def test_a_slow_moment_loses_no_hand_picture(monkeypatch):
    seen = []

    class Slow:
        def __call__(self, img):
            time.sleep(.2 if len(seen) == 3 else 0)
            return [dict(id=1, ratio=UP, space=UP, size=.16, at=C, more=points(C)[:108])]
    monkeypatch.setattr(watch.hands, "Hands", Slow)

    def pictures():
        for _ in range(20):
            time.sleep(.03)
            yield Image.new("RGB", (64, 36))
        time.sleep(.3)
    w = watch.Watch(face=False, source=pictures)
    w.on_hand = lambda h, t, more: seen.append(t)
    w.start()
    time.sleep(1.3)
    w.stop()
    assert len(seen) == 20 and seen == sorted(seen) and w.error is None


def test_the_way_changes_while_it_runs_and_eyes_are_left_alone(app, body, monkeypatch):
    monkeypatch.setattr(practice, "ten", lambda things, rng: [8, 2])
    seen = []
    app.root.after(700, lambda: app.use(practice.modes.key(app.mode, "h")))
    app.root.after(1100, lambda: seen.append((app.watch.no_eyes, app.watch.eyes)))
    app.root.after(1700, lambda: (seen.append((app.watch.no_eyes, app.watch.eyes)), app.end()))
    app.run()
    assert app.mode == practice.modes.find("hand") and seen[0][0] and seen[1][1] - seen[0][1] <= 1
    app.use(practice.modes.find("eyes"))


def test_play_board_and_back_to_the_picks(app, body, monkeypatch):
    app.root.after(300, app.other)                       # on the way: P
    app.root.after(2400, app.other)                      # the pretended hand pinches every 1.3 s: one whole pinch fits in for sure
    app.root.after(3200, app.end)
    app.run()
    assert [bool(m.get("play")) for m in app.runs] == [False, True, False] and app.runs[1]["gestures"].get("pick", 0) >= 1
    app.play = False


def test_play_understands_modes_gestures_and_chips():
    known = Eyes()
    p = practice.Play(SCREEN, known, practice.modes.find("eyes"))
    t = [10.0]

    def go(sec, kind, look, at=(.5, .4), pinch=0.):
        for i in range(round(sec * 30)):
            t[0] += 1 / 30
            h = SCENE.hand(shape(kind, pinch), at)
            p.q.append(("look", t[0], features(look)))
            p.q.append(("hands", t[0], [h], h))
            p.turn(t[0])
    pic = p.board.things[1]
    go(.8, OPEN, (pic.x, pic.y))
    assert p.keys[p.pick.light.lit] == ("thing", pic.name)
    go(.5, FIST, (pic.x, pic.y))
    assert p.board.on is pic and p.count.get("grab") == 1 and "pick" not in p.count
    go(.4, OPEN, (pic.x, pic.y))
    assert p.board.on is None
    go(1, EASY, (pic.x, pic.y))
    go(.3, FIST, (pic.x, pic.y))                                        # a fist from a relaxed hand is no pinch
    go(.6, EASY, (pic.x, pic.y))
    assert "pick" not in p.count
    seen = [x for x in p.trace if x[0] == "hand"]
    assert {"open", None} <= {x[8] for x in seen} and all(x[9] == 0 for x in seen)
    json.dumps(p.trace)
    key, _, r = p.chips[0]
    go(1, EASY, aim.middle(r))
    go(.2, EASY, aim.middle(r), pinch=1.)
    go(.3, EASY, aim.middle(r))
    assert p.asked == practice.modes.find("hand")
    p.use(p.asked)
    assert not p.mode.eyes and p.pick.way == "hand" and p.lit == (None, False)


def test_camera_is_off_until_space(app, body, monkeypatch):
    monkeypatch.setattr(app, "source", None)            # a real card waits; a camera is never made here
    monkeypatch.setattr(practice, "Watch", lambda **k: pytest.fail("camera without Space"))
    app.root.after(400, app.end)
    assert app.run() == []


def test_a_long_pull_goes_on_when_the_pinched_row_has_left_the_list():
    p, t = practice.Play(SCREEN, Eyes(), practice.modes.find("hand")), [10.0]

    def go(sec, pinch, a, b=None):
        n = round(sec * 30)
        for i in range(1, n + 1):
            t[0] += 1 / 30
            h = SCENE.hand(shape(EASY, pinch), np.array(a) + (np.array(b or a) - a) * i / n)
            p.q.append(("hands", t[0], [h], h))
            p.turn(t[0])
    go(1, 0., (.5, .4)), go(.4, 0., (.5, .4), (.42, .37)), go(.3, 0., (.42, .37))
    assert p.keys[p.pick.light.lit][0] == "row"
    size = SCENE.size
    go(.2, 1., (.42, .37)), go(.8, 1., (.42, .37), (.42, .37 - 1.5 * size))
    assert p.lit[1] and p.board.goal > 1.05 * p.board.GAIN           # 1.5 less the .35 before a quick pull begins: the whole way, though the row is long gone
    go(.4, 0., (.42, .37 - 1.5 * size))
    assert p.count.get("scroll") and "pick" not in p.count and not p.lit[1]
    for _ in range(3):                                                  # and page after page by pulling
        at, was = (.42, .3), p.board.page
        go(.6, 0., at), go(.2, 1., at), go(.3, 1., at, (.42 + .8 * size, .3)), go(.5, 0., (.42 + .8 * size, .3))
        assert p.board.page == (was + 1) % 3 and p.board.leaf is None


def test_speed_is_kept(tmp_path):
    f = practice.modes.Feel(tmp_path)
    f.change(1), f.change(99)
    assert practice.modes.Feel(tmp_path).speed == practice.modes.SPEEDS[-1] and practice.modes.Feel().speed == 1
    (tmp_path / "feel.json").write_text("nonsense")
    assert practice.modes.Feel(tmp_path).speed == 1
