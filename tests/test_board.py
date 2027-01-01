
import pytest

from pinchlight import board
from pinchlight import modes

SCREEN = 34.4, 21.5


def make():
    return board.Board(SCREEN, (2, 3, 22, 18), (24, 3, 32, 11), [f"p{i}" for i in range(12)], [f"r{i}" for i in range(12)])


def after(b, seconds):
    t = b.t or 0.0
    for i in range(round(seconds * 60) + 1):
        b.run(t + i / 60)


def aimed(b, name):
    return next(k for k, _ in b.targets() if k == ("thing", name))


def test_targets_fit_and_do_not_overlap():
    t = make().targets()
    assert [k[0] for k, _ in t].count("thing") == 4 and [k[0] for k, _ in t].count("row") == 5
    r = [x for _, x in t]
    assert not any(a[0] < c[2] and c[0] < a[2] and a[1] < c[3] and c[1] < a[3] for i, a in enumerate(r) for c in r[:i])


def test_grab_moves_only_the_aimed_one_and_drop_lets_go():
    b = make()
    k = aimed(b, "p1")
    assert b.event(("grab",), k) == "grab"
    one = b.things[-1]
    assert one.name == "p1"
    x = one.x
    b.event(("move", -.03, .01))
    assert one.x == pytest.approx(x - 3.44) and one.y == pytest.approx(one.home[1] + .01 / .3 * 34.4)
    b.event(("drop",))
    assert b.event(("move", .1, 0)) is None and one.x == pytest.approx(x - 3.44)
    b.event(("grab",), None)
    assert b.on is None                                         # nothing aimed at, nothing picked: nothing moves
    b.event(("grab",), aimed(b, "p1")), b.event(("move", 5, 5))
    assert (one.x, one.y) == (22, 18)                           # never lost


def test_two_hands_change_the_size_within_limits():
    b = make()
    b.pick(aimed(b, "p2"))
    b.event(("size", 1.0), None)
    b.event(("size", 1.5)), b.event(("shift", .01, 0))
    one = b.things[-1]
    assert one.name == "p2" and one.size == 1.5
    b.event(("size end",)), b.event(("size", 1.0), aimed(b, "p2")), b.event(("size", 9))
    assert one.size == board.MOST and b.event(("size end",)) is None


def test_pull_scrolls_and_turns_one_page():
    b = make()
    assert b.event(("pull", 1, 0, -.3)) == "scroll" and b.goal == pytest.approx(.3 * b.GAIN)
    after(b, .5)
    assert b.scroll == pytest.approx(.3 * b.GAIN, abs=.01)
    b.event(("pull", 1, 0, -9)), after(b, .5)
    assert b.scroll == pytest.approx(b.longest) and b.targets()[-1][0] == ("row", "r11")
    assert not any(b.event(("pull", 0, -.1, 0)) for _ in range(20)) and b.page == 0 and b.sheets == (1, 0, 1)
    assert b.event(("let go", 0, 0.0)) == "page" and b.page == 1
    after(b, .5)
    assert b.leaf is None
    assert {k[1] for k, _ in b.targets() if k[0] == "thing"} == {"p4", "p5", "p6", "p7"}
    for dx, v, page in ((-.1, 0, 1), (-.1, -3, 2), (.1, 3, 1), (.4, -3, 1), (.4, 0, 0), (.4, 0, 2)):      # short: falls back; short and quick: turns
        b.event(("pull", 0, dx, 0)), b.event(("let go", 0, v)), after(b, .5)
        assert b.page == page and b.leaf is None and b.glide is None


def test_a_flick_turns_the_page_and_a_lost_hand_lets_it_fall():
    b = make()
    assert b.event(("flick", "left")) == "page" and b.page == 1 and not [k for k, _ in b.targets() if k[0] == "thing"]
    b.event(("flick", "left"))                                      # quick again: also fine
    assert b.page == 2
    after(b, .5)
    assert b.event(("flick", "right")) == "page" and b.page == 1 and b.sheets[:2] == (2, 1)
    after(b, .5)
    b.event(("pull", 0, -.5, 0)), b.fall(), after(b, .5)
    assert b.page == 1 and b.sheets == (None, 1, 0)


def test_a_list_let_go_runs_on_and_stops():
    b = make()
    b.event(("pull", 1, 0, -.1)), b.event(("let go", 1, -3.0))
    was = b.scroll
    for i in range(20):
        b.run(i / 60)
    assert b.scroll > was + 1 and b.event(("stop",)) == "stop" and b.glide is None
    assert b.event(("stop",)) is None                              # an open hand does nothing else
    b.event(("let go", 1, -3.0))
    for i in range(300):
        b.run(i / 60)
    assert b.glide is None


def test_put_back():
    b = make()
    b.event(("grab",), aimed(b, "p1")), b.event(("move", .02, 0)), b.event(("pull", 1, 0, -.5)), b.event(("pull", 0, -1, 0))
    b.reset()
    assert b.scroll == 0 and b.page == 0 and b.on is None and all((t.x, t.y) == t.home and t.size == 1 for t in b.things)


def test_picked_stays_the_same_picture_when_others_come_to_the_front():
    b = make()
    b.pick(aimed(b, "p3"))
    b.event(("grab",), aimed(b, "p0")), b.event(("drop",))
    assert b.chosen == ("thing", "p3") and b.things[-1].name == "p0"
    b.pick(b.chosen)
    assert b.chosen is None


def test_modes_and_keys():
    one, eyes = modes.MODES
    assert not one.eyes and eyes.eyes
    assert modes.key(one, "2") == eyes and modes.key(eyes, "H") == one and modes.key(one, "Tab") == eyes and modes.key(one, "x") is None
