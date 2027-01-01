"""Eyes, on made-up looks. BullsEye itself is only run where it was downloaded."""

import numpy as np
import pytest

pytest.importorskip("torch")
from pinchlight import bullseye

CM = 34.4, 21.5


def test_screen_learns_an_odd_camera_and_person_from_nine_dots():
    rng, true = np.random.default_rng(3), bullseye.Screen(CM)
    true.p = true.p + rng.normal(0, 1, 13) * bullseye.Screen.SCALE * .5
    dot = np.repeat(np.arange(9), 6)
    look = rng.uniform(-.3, .3, (9, 2))[dot]
    R = np.stack([bullseye.turn(rng.normal(0, .1, 3)) for _ in dot])
    mid = np.array([0, 30, 560]) + rng.normal(0, 20, (len(dot), 3))
    at = true(look, R, mid)
    s = bullseye.Screen(CM).learn(look + rng.normal(0, .005, look.shape), R, mid, at, dot)
    new = rng.uniform(-.25, .25, look.shape)
    assert np.median(np.hypot(*(s(new, R, mid) - true(new, R, mid)).T)) < 12         # mm


def test_head_place_and_turn_are_found():
    rv, tv = np.array([.1, -.2, .05]), np.array([20.0, 40, 600])
    q = bullseye.HEAD @ bullseye.turn(rv).T + tv
    p = np.zeros((478, 3))
    p[bullseye.AT, :2] = q[:, :2] / q[:, 2:] * .88 * 1280 + (640, 360)
    mid, R, _, _ = bullseye.Pose()(p, 1280, 720)
    assert np.allclose(mid, (q[:4].mean(0) + q[4:].mean(0)) / 2, atol=.5)
    assert np.allclose(R @ R.T, np.eye(3), atol=1e-9) and np.allclose(R[2], mid / np.linalg.norm(mid), atol=1e-6)


def test_old_pictures_are_skipped_and_times_are_when_taken():
    from pinchlight.watch import fresh

    class Packet:
        time_base = 1 / 30

        def __init__(self, n):
            self.pts = n

        def decode(self):
            n = self.pts
            return [type("F", (), dict(to_image=lambda s: n))()]
    now = [0.0]

    def camera():
        for n in range(90):                                 # frames 30 to 59 pile up for a second, then come at once
            now[0] = 100 + max(n / 30, 60 / 30 if 30 <= n < 60 else 0)
            yield Packet(n)
    old = []
    got = list(fresh(camera(), clock=lambda: now[0], dropped=old))
    assert all(abs(t - (100 + n / 30)) < .025 for n, t in got)
    assert 12 <= len(old) <= 17 and len(got) + len(old) == 90 and got[-1][0] == 89


def test_a_camera_clock_that_runs_slow_loses_nothing():
    """A test camera seemed to run about 1 % slow: after 45 seconds good pictures were taken for late ones."""
    from pinchlight.watch import fresh
    P = lambda n: type("P", (), dict(pts=n, time_base=.99 / 30, decode=lambda s: [type("F", (), dict(to_image=lambda s: n))()]))()
    now, old = [0.0], []

    def camera():
        for n in range(30 * 180):
            now[0] = n / 30
            yield P(n)
    got = list(fresh(camera(), clock=lambda: now[0], dropped=old))
    assert not old and all(abs(t - n / 30) < .01 for n, t in got)


def test_fresh_recovers_when_the_camera_clock_jumps():
    from pinchlight.watch import fresh
    P = lambda n, pts: type("P", (), dict(pts=pts, time_base=1 / 30, decode=lambda s: [type("F", (), dict(to_image=lambda s: n))()]))()
    now = [0.0]

    def camera():
        for n in range(300):
            now[0] = n / 30
            yield P(n, n if n < 100 else n - 90)
    got = [n for n, _ in fresh(camera(), clock=lambda: now[0])]
    assert got[-1] == 299 and 99 in got and len(got) > 230


def test_sharp_knows_the_eyes_from_a_comparison_and_learns_from_picks(tmp_path):
    rng, true = np.random.default_rng(5), bullseye.Screen(CM, True) if (bullseye.BULLSEYE / "models/prior").exists() else pytest.skip("BullsEye is not here")
    dot = np.repeat(np.arange(25), 5)
    look, R = rng.uniform(-.3, .3, (25, 2))[dot], np.stack([bullseye.turn(rng.normal(0, .1, 3)) for _ in range(25)])[dot]    # still on each dot
    mid = (np.array([0, 30, 560]) + rng.normal(0, 20, (25, 3)))[dot]
    at = true(look, R, mid) / 10
    np.savez(tmp_path / "eyes-1.npz", dot=dot, at=at, head=mid, turn=R, bullseye=look)
    s = bullseye.Sharp(CM, tmp_path, models=(None, None))
    x = lambda k: np.concatenate([np.zeros(13), look[k], mid[k], R[k].reshape(-1)])
    miss = lambda: np.median([np.hypot(*(s(x(k)) - at[k] - np.array(CM) / 2)) for k in range(85, 125)])
    assert miss() < 1
    assert s.picked(x(90), at[90] + np.array(CM) / 2) and not s.picked(x(90), at[90] + 40)
    assert len(bullseye.Sharp(CM, tmp_path, models=(None, None)).picks) == 1 and miss() < 1


@pytest.mark.skipif(not (bullseye.BULLSEYE / "models/heads").exists(), reason="BullsEye is not here")
def test_whole_round_without_camera():
    """A still public photo as the camera: everything runs, the camera thread ends, nothing is written."""
    mpl = pytest.importorskip("matplotlib")
    from PIL import Image
    from pinchlight import learn
    import time
    img = Image.new("RGB", (1280, 720))
    img.paste(Image.open(mpl.get_data_path() + "/sample_data/grace_hopper.jpg").convert("RGB").resize((614, 720)), (333, 0))

    def source():
        while True:
            time.sleep(1 / 30)
            yield img
    before = set(learn.window.OUT.glob("*"))
    a = learn.App(source, quiet=True, quick=1.0)
    try:
        r = a.run()
        assert not a.root.winfo_viewable() and a.watch is None
    finally:
        a.close()
    assert r["dots_judged"] == 16 and r["miss_cm"]["typical"] > 0
    assert set(learn.window.OUT.glob("*")) == before
    print(r)
