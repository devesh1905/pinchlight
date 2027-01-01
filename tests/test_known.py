import json

import numpy as np
import pytest

from pinchlight import known

SCREEN = (34.4, 21.5)
RNG = np.random.default_rng(3)


def looks(at, noise=.004, shift=(0, 0)):
    """Made-up features of eyes that look at places given in cm from the camera."""
    at = np.atleast_2d(at) - shift
    n = len(at)
    f = np.zeros((n, 13))
    d = RNG.normal(55, 3, n)
    f[:, 0], f[:, 1], f[:, 2] = RNG.normal(0, 1.5, n), RNG.normal(8, 1, n), d
    f[:, 3], f[:, 4] = RNG.normal(0, .05, (2, n))
    for axis, e, t, cols in ((0, 0, 3, (6, 8)), (1, 1, 4, (7, 9))):
        turn = (at[:, axis] - f[:, e]) / d - f[:, t]
        f[:, cols[0]] = f[:, cols[1]] = turn / 2.5
    f[:, 10] = .3
    return f + RNG.normal(0, noise, f.shape) * (np.arange(13) > 2)


def places(n):
    return np.stack([RNG.uniform(-17, 17, n), RNG.uniform(1, 21, n)], 1)


@pytest.fixture
def folder(tmp_path):
    a, dot = places(22), np.repeat(np.arange(22), 12)
    f = looks(a[dot])
    np.savez(tmp_path / "setup.npz", f=f, at=a[dot], dot=dot, wt=np.ones(len(dot)))
    np.savez(tmp_path / "1231-232720-setup.npz", f=f, at=a[dot], dot=dot)
    for stem in ("1231-230000", "1231-232720"):
        parts = {}
        for k in ("first", "moved"):
            w = places(20)
            parts[k] = dict(test=dict(numbers=dict(want=w.tolist(), looks=looks(w).tolist())))
        (tmp_path / f"{stem}.json").write_text(json.dumps(dict(when=stem, parts=dict(parts, pinch={}))))
    (tmp_path / "1231-000000.json").write_text("{broken")
    return tmp_path


def miss(k, n=40, shift=(0, 0)):
    at = places(n)
    got = np.array([k(f) for f in looks(at, shift=shift)])
    return float(np.median(np.hypot(*(got - at - (SCREEN[0] / 2, -.5)).T)))


def test_reads_every_round_once(folder):
    r = known.rounds(folder)
    assert [x[:2] for x in r] == [("1231-230000", "first"), ("1231-230000", "moved"), ("1231-232720", "setup"),
                                  ("1231-232720", "first"), ("1231-232720", "moved")]
    assert len(known.left_out(folder)) == 5


def test_newest_session_counts_more(tmp_path):
    f, a = looks(places(1), 0), np.array([[0., 10.]])
    r = lambda s, x: (s, "first", f, a + (x, 0), np.array([0]), np.ones(1))
    assert known.fit([r("a", -4), r("b", 4)]).point(f)[0, 0] > known.fit([r("a", 4), r("b", -4)]).point(f)[0, 0]


def test_knows_places_from_the_top_left(folder):
    assert miss(known.Known(SCREEN, folder)) < 1


def test_shift_is_learned_within_three_picks_and_forgotten(folder):
    k, shift = known.Known(SCREEN, folder), (4, -3)
    before = miss(k, shift=shift)
    for a in places(3):
        assert k.picked(looks(a, shift=shift)[0], a + (SCREEN[0] / 2, -.5))
    assert before > 4 and miss(k, shift=shift) < 1.5
    again = known.Known(SCREEN, folder)
    assert len(again.picks) == 3 and miss(again, shift=shift) < 1.5
    again.forget()
    assert not (folder / "picks.json").exists() and miss(again) < 1 and len(known.Known(SCREEN, folder).picks) == 0


def test_far_or_broken_picks_are_ignored_and_keep_false_writes_nothing(folder):
    k, a = known.Known(SCREEN, folder, keep=False), np.array([10., 10.])
    f = looks(a)[0]
    assert not k.picked(f, a - (18, 0)) and not k.picked(f * np.nan, a)
    assert k.picked(f, a + (SCREEN[0] / 2, -.5)) and not (folder / "picks.json").exists()


def test_nothing_recorded_still_gives_a_place_near_the_screen(tmp_path):
    p = known.Known(SCREEN, tmp_path)(looks([[0, 10]])[0])
    assert np.isfinite(p).all() and np.hypot(*(p - (17.2, 9.5))) < 15
