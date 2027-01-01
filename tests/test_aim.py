
import numpy as np
import pytest

from pinchlight import aim

T = [(x * 7 + 1, y * 5 + 1, x * 7 + 6, y * 5 + 4) for y in range(4) for x in range(4)]     # 4 by 4
SCREEN = (34.4, 21.5)
UP, SHUT, C = .75, .15, (.5, .4)


def test_neighbours_in_all_directions_and_none_at_the_edge():
    assert [aim.neighbour(T, 5, *d) for d in ((1, 0), (-1, 0), (0, 1), (0, -1))] == [6, 4, 9, 1]
    assert aim.neighbour(T, 0, -1, 0) is None and aim.neighbour(T, 0, 0, -1) is None


def test_light_does_not_flicker_on_the_border():
    l, rng = aim.Light(T), np.random.default_rng(0)
    seen = [l((6.5 + rng.normal(0, .3), 2.5), i / 30) for i in range(150)]
    assert sum(a != b for a, b in zip(seen[10:], seen[11:])) <= 1


def test_light_goes_out_far_from_everything():
    l = aim.Light([(0, 0, 2, 2)])
    for i in range(20):
        l((1, 1), i / 30)
    assert l.lit == 0
    for i in range(20, 40):
        l((30, 20), i / 30)
    assert l.lit is None


def play(p, script, look=None, fps=30):
    """script: (seconds, ratio, place or a pair of places to move between). -> what came out"""
    out, t = [], 0.0
    for sec, ratio, at in script:
        a, b = at if isinstance(at[0], tuple) else (at, at)
        n = round(sec * fps)
        for i in range(n):
            if look is not None:
                p.look(look, t)
            q = tuple(a[k] + (b[k] - a[k]) * i / max(1, n - 1) for k in (0, 1))
            e = p.hand(ratio, .16, q, t)
            if e:
                out.append(e)
            t += 1 / fps
    return out


def test_look_and_short_pinch_picks_what_is_lit():
    assert play(aim.Pick(T, SCREEN), [(1, UP, C), (.2, SHUT, C), (.5, UP, C)], aim.middle(T[6])) == [("hold", 6), ("pick", 6)]


def test_pinch_and_move_goes_to_the_neighbour():
    r = .5 - .16 * .6, .4                                  # the user's right is the picture's left
    out = play(aim.Pick(T, SCREEN), [(1, UP, C), (.1, SHUT, C), (.4, SHUT, (C, r)), (.3, SHUT, r), (.5, UP, r)], aim.middle(T[5]))
    assert out == [("hold", 5), ("step", 6), ("pick", 6)]


def test_hand_taken_away_picks_nothing():
    assert play(aim.Pick(T, SCREEN), [(1, UP, C), (.5, SHUT, C), (1, None, C)], aim.middle(T[5])) == [("hold", 5), ("drop", None)]


def test_held_too_long_picks_nothing():
    assert play(aim.Pick(T, SCREEN), [(1, UP, C), (5, SHUT, C), (.5, UP, C)], aim.middle(T[5]))[-1] == ("drop", None)


@pytest.mark.parametrize("script", [[(.2, UP, C), (.2, SHUT, C), (.5, UP, C)], [(2, SHUT, C), (.5, SHUT, C)]])
def test_new_hand_or_fist_does_nothing(script):
    assert play(aim.Pick(T, SCREEN), script, aim.middle(T[5])) == []


def test_not_facing_the_screen_does_nothing():
    p = aim.Pick(T, SCREEN)
    p.light.lit = 5
    assert play(p, [(1, UP, C), (.2, SHUT, C), (.5, UP, C)]) == [] and p.refused == 1


def test_hand_points_and_pinch_picks():
    to = C[0] - .10, C[1] - .04                            # to the user's right and a little up
    out = play(aim.Pick(T, SCREEN, "hand"), [(.6, UP, C), (.5, UP, (C, to)), (.8, UP, to), (.2, SHUT, to), (.5, UP, to)], (17, 10))
    p = 17.2 + .1 / .3 * 34.4, 10.75 - .04 / .3 * 34.4
    want = int(np.argmin([aim.away(p, r) for r in T]))
    assert out == [("hold", want), ("pick", want)]


def test_pointer_past_the_edge_comes_back_at_once():
    pt = aim.Point(SCREEN)
    for i in range(60):
        a = pt((.5 - i * .01, .4), i / 30)
    for i in range(20):
        b = pt((-.09 + .03, .4), 2 + i / 30)
    assert a[0] > 33 and b[0] < a[0] - 2.5


def test_refused_pinch_does_not_spoil_the_next():
    p = aim.Pick(T, SCREEN)                                # the first comes too soon
    out = play(p, [(.2, UP, C), (.2, SHUT, C), (.45, UP, C), (.2, SHUT, C), (.5, UP, C)], aim.middle(T[5]))
    assert out == [("hold", 5), ("pick", 5)] and p.why == {"too soon": 1}


def test_second_pinch_soon_after_the_first():
    s = [(1, UP, C), (.2, SHUT, C), (.4, UP, C), (.2, SHUT, C), (.5, UP, C)]
    assert play(aim.Pick(T, SCREEN), s, aim.middle(T[5])) == [("hold", 5), ("pick", 5)] * 2


ROWS = [(2, 14 + i * 1.45, 21, 15.2 + i * 1.45) for i in range(3)]


def test_the_hand_moves_the_glass_from_where_the_eyes_are_to_the_right_row():
    down = C[0], C[1] + .16 * .22
    eyes = aim.middle(ROWS[0])
    out = play(aim.Pick(ROWS, SCREEN), [(1, UP, C), (.3, UP, (C, down)), (.5, UP, down), (.2, SHUT, down), (.5, UP, down)], eyes)
    assert out == [("hold", 1), ("pick", 1)]
    p = aim.Pick(ROWS, SCREEN)                                      # slow drifting changes nothing
    play(p, [(1, UP, C), (4, UP, (C, down))], eyes)
    assert p.light.lit == 0 and not p.cursor.hand


def test_eyes_take_the_glass_back_by_going_elsewhere():
    c = aim.Cursor(SCREEN)
    for i in range(30):
        c.look((10, 10), i / 30), c.move(C, .16, i / 30)
    c.move((C[0] - .03, C[1]), .16, 1)
    c.move((C[0] - .06, C[1]), .16, 1.03)
    assert c.hand and c.at[0] == pytest.approx(10 + .03 / .16 * c.GAIN)
    at = tuple(c.at)
    c.look((11.5, 9), 1.05)                                         # the eyes wander a little: the hand keeps it
    c.look((25, 9), 1.07)                                           # one bad look
    c.look((11, 10), 1.1)
    assert c.hand and tuple(c.at) == at
    c.look((25, 9), 1.2), c.look((25, 9), 1.35)
    assert not c.hand and tuple(c.at) == (25, 9)


def test_pinch_and_pull_scrolls_and_picks_nothing():
    for way in ("eyes", "hand"):
        up = C[0], C[1] - .16
        out = play(aim.Pick(T, SCREEN, way, True), [(1, UP, C), (.2, SHUT, C), (.5, SHUT, (C, up)), (.5, UP, up)], aim.middle(T[6]))
        assert out[0][0] == "hold" and {e[0] for e in out[1:-1]} == {"pull"} and all(e[1] == 1 for e in out[1:-1])
        assert sum(e[3] for e in out[1:-1]) == pytest.approx(-1 + aim.Pick.EARLY, abs=.1) and out[-1][:2] == ("let go", 1) and out[-1][2] < -1


def test_a_pinching_hand_that_trembles_still_picks():
    out = play(aim.Pick(T, SCREEN, "hand", True), [(1, UP, C), (.3, SHUT, (C, (C[0] + .16 * .1, C[1]))), (.5, UP, C)])
    assert [e[0] for e in out] == ["hold", "pick"]


def test_pointer_goes_on_from_where_it_was_after_a_pull():
    p, up = aim.Pick(T, SCREEN, "hand", True), (C[0], C[1] - .1)
    play(p, [(1, UP, C), (.3, SHUT, C), (.4, SHUT, (C, up)), (.3, UP, up)])
    assert np.allclose(p.point.smooth.x, (17.2, 10.75), atol=.5)       # it was in the middle before


def test_a_hand_that_drifts_while_it_pinches_still_picks():
    for far in (.1, .2, .3):                                # hand sizes, in a quick pinch; the last of it while the fingers open
        p = aim.Pick(T, SCREEN, "eyes", True)
        got = play(p, [(1, UP, C), (.25, SHUT, (C, (C[0] + .02, C[1] + far * .16))), (.3, UP, (C[0] + .02, C[1] + far * .16))], aim.middle(T[6]))
        assert got[-1] == ("pick", 6) and not [e for e in got if e[0] == "let go"], (far, got)


def test_a_slow_small_drift_is_no_pull():
    p = aim.Pick(T, SCREEN, "eyes", True)
    got = play(p, [(1, UP, C), (.6, SHUT, (C, (C[0], C[1] + .25 * .16))), (.3, UP, (C[0], C[1] + .25 * .16))], aim.middle(T[6]))
    assert got[-1] == ("pick", 6)


def test_fingers_that_open_a_little_are_still_closed():
    p, out = aim.calc.Pinch(fast=.6), []
    for i, r in enumerate([.9] * 20 + [.6, .22, .37, .39, .34, .42, .38, .4, .39] + [.8] * 5):
        out.append(p(r, i / 30))
    assert [e for e in out if e] == ["down", "click"]


def test_letting_go_and_new_targets():
    p = aim.Pick(T, SCREEN)
    assert play(p, [(1, UP, C), (.1, SHUT, C)], aim.middle(T[6])) == [("hold", 6)]
    p.let_go()
    assert play(p, [(.5, UP, C)], aim.middle(T[6])) == []
    p.aim_at(T[::-1], lambda k: 15 - k)                             # the same things in another order: the light stays on it
    assert p.lit == 9
    p.aim_at(T[:3])
    assert p.lit is None and p.targets == T[:3]


def test_hand_alone_needs_no_face():
    assert [e[0] for e in play(aim.Pick(T, SCREEN, "hand"), [(1, UP, C), (.2, SHUT, C), (.5, UP, C)])] == ["hold", "pick"]


def test_nothing_to_light_up():
    for way in ("eyes", "hand"):
        p = aim.Pick([], SCREEN, way, True)
        assert [e[0] for e in play(p, [(1, UP, C), (.2, SHUT, C), (.5, UP, C)], (5, 5))] == ["hold", "drop"]       # good for a pull only
        p = aim.Pick([], SCREEN, way)
        assert play(p, [(1, UP, C), (.2, SHUT, C), (.5, UP, C)], (5, 5)) == [] and p.why == {"nothing lit": 1}


def test_the_pointer_goes_on_where_the_hand_slipped_out():
    p = aim.Pick(T, SCREEN, "hand", True)
    play(p, [(1, UP, C), (.4, UP, (C, (.45, .44))), (.5, UP, (.45, .44))])
    was = p.point.smooth.x.copy()
    for i in range(60):
        p.hand(None, None, None, 1.95 + i / 30)
    assert p.light.lit is None
    for i in range(5):
        p.hand(UP, .16, (.6, .2), 4 + i / 30)                        # comes back somewhere else
    assert np.allclose(p.point.smooth.x, was, atol=.2) and p.light.lit is not None


def test_speed_changes_how_far_it_goes_and_not_where_it_is():
    far = []
    for s in (1, 2):
        p = aim.Pick(T, SCREEN, "hand", True, s)
        play(p, [(1, UP, C), (.3, UP, (C, (.48, .4))), (1, UP, (.48, .4))])
        far.append(p.point.smooth.x[0] - 17.2)
        was = p.point.smooth.x.copy()
        p.speed(1.5)
        assert np.allclose(p.hand(UP, .16, (.48, .4), 2.4) or p.point.smooth.x, was, atol=.05)
    assert far[1] == pytest.approx(2 * far[0], rel=.05) and far[0] > 1


def test_half_open_fingers_right_after_a_pull_may_pull_again_but_not_pick():
    up, half = (C[0], C[1] - .1), .43
    pull = [(1, UP, C), (.2, SHUT, C), (.3, SHUT, (C, up)), (.5, half, up)]
    p = aim.Pick(T, SCREEN, "hand", True)
    assert [e[0] for e in play(p, pull + [(.2, SHUT, up), (.3, UP, up)])][-2:] == ["hold", "drop"]
    p = aim.Pick(T, SCREEN, "hand", True)
    assert [e[0] for e in play(p, pull + [(.2, SHUT, up), (.3, SHUT, (up, C)), (.3, UP, C)])].count("let go") == 2


def test_says_where_the_hand_should_go():
    assert [aim.leaving(p) for p in ((.3, .4), (.3, .53), (.03, .3), (.97, .3), (.3, .02))] == [None, "up", "left", "right", "down"]
