"""Teaches BullsEye your eyes: one round of about 50 seconds. Needed once, and only for eyes + hand.

  python -m pinchlight.learn

Nine dots to learn from, then sixteen to judge by: sitting as usual, leaning back, a little closer.
The camera goes on when Space is pressed and off at the end. Pictures are never kept, only numbers.
"""
import json
import random
import time
from datetime import datetime

import numpy as np

from . import calc
from . import bullseye
from . import track
from . import window
from .watch import Watch

LEARN = [(x, y) for y in (.5, .06, .94) for x in (.5, .05, .95)]


class Eyes(Watch):
    """looks: (time, our numbers, None, (head place, turn, direction of looking))."""

    def __init__(self, models, source=None):
        super().__init__(True, False, source)
        self.models, self.cost = models, {}

    def _measure_eyes(self):
        try:
            face, pose, bull = self.models

            def timed(f, name, *a):
                t = time.perf_counter()
                r = f(*a)
                self.cost.setdefault(name, []).append(time.perf_counter() - t)
                return r
            face.box = pose.last = None
            while not self._stop:
                if not (new := self._next("eyes")):
                    continue
                img, t = new
                began = time.perf_counter()
                got = timed(face, "ours", img)
                if got:
                    self.face_seen = t
                    where = timed(pose, "head", face.last, *img.size)
                    b = timed(bull, "bullseye", img, face.last, *where)
                    if np.isfinite([*b, *where[0]]).all():
                        self.looks.append((t, got[0], None, (where[0], where[1], b)))
                else:
                    pose.last = None
                del img, new
                self.frames += 1
                self._work["eyes"] += time.perf_counter() - began
        except Exception as e:
            self.error = f"{type(e).__name__}: {e}"


def judge(cm, looks, spots, first):
    """looks: list per dot. The first `first` dots teach, the rest judge.
    -> per judged dot its number and how far off the guess was, in cm."""
    flat = [(l, n) for n in range(first) for l in looks[n]]
    n = [k for _, k in flat]
    part = lambda i: np.array([l[3][i] for l, _ in flat])
    fit = bullseye.Screen(cm, True).learn(part(2), part(1), part(0), np.array([spots[k] for k in n]) * 10, n)
    out = {}
    for k in range(first, len(looks)):
        if len(looks[k]) >= 3:
            p = fit(*(np.array([l[3][j] for l in looks[k]]) for j in (2, 1, 0))) / 10
            out[k] = float(np.hypot(*(calc.rest(p) - spots[k])))
    return out


class App(window.App):
    def __init__(self, source=None, quiet=False, quick=1.0):
        super().__init__([], source, quick)
        self.quiet = quiet
        self.root.withdraw()
        self.root.title("Pinchlight: learn my eyes")
        self.file = window.OUT / f"eyes-{datetime.now():%Y%m%d-%H%M%S}.json"

    def full(self, on):
        if self.quiet:                                      # stays hidden: it must not take the keyboard
            return self.root.geometry(f"{self.W}x{self.H}")
        self.root.deiconify()
        super().full(on)

    def card(self, title, body, foot="Space: start, the camera goes on.     Esc: stop."):
        if not self.quiet:
            return super().card(title, body, foot)
        self.c.delete("all")
        self.text(.5, body)
        self.wait(.05)

    def run(self):
        try:
            self.full(True)
            self.text(.5, "One moment, getting the eye model ready. The camera is off.", 20, window.SOFT)
            self.root.update()
            self.models = track.Face(), bullseye.Pose(), bullseye.BullsEye()
            self.card("Learn my eyes", "Follow the dot with your eyes, about 50 seconds. No hand needed.\n\nSit as you like. "
                      "In the middle it asks you to lean back, then to come a little closer.\n\nNo picture is saved.")
            return self.go()
        except window.Stop:
            return None

    def go(self):
        rng = random.Random(7)
        grid = [((i + rng.uniform(.15, .85)) / 4, (j + rng.uniform(.15, .85)) / 2) for i in range(4) for j in range(2)]
        rng.shuffle(grid)
        far, near = ([(rng.uniform(.06, .47) + .5 * i, rng.uniform(.06, .47) + .5 * j) for i in (0, 1) for j in (0, 1)] for _ in range(2))
        rng.shuffle(far), rng.shuffle(near)
        plan = LEARN + grid + far + near
        stood = []
        self.watch = Eyes(self.models, self.source)
        try:
            self.watch.start()
            self.c.delete("all")
            self.text(.42, "Camera on. Look at the dot.", 22, window.SOFT, "h")
            if not self.wait(12, lambda: len(self.watch.looks) > 3):
                raise RuntimeError("no face or no picture within 12 seconds")
            self.at = .5, .5
            for n, (x, y) in enumerate(plan):
                say = {17: "Now lean back a little.", 21: "Now come a little closer."}.get(n)
                if n == 1:
                    self.c.delete("h")
                if say:
                    self.text(.42, say, 24, window.INK, "h")
                    self.wait(2.5 * self.quick)
                    self.c.delete("h")
                self.dot(x, y, .8 * self.quick)
                stood.append(time.perf_counter())
            self.wait(.6)                                    # the last pictures are still being worked on
            looks = [self.watch.since(t - .8 * self.quick, t) for t in stood]
        finally:
            w, self.watch = self.watch, None
            load = w.stop()
        seen = sum(bool(v) for v in looks[:9])
        if seen < 7:
            raise RuntimeError(f"your eyes were seen on only {seen} of 9 dots")
        spots = [((x - .5) * self.cm[0], (y - .5) * self.cm[1]) for x, y in plan]
        off = judge(self.cm, looks, spots, 9)
        if len(off) < 10:
            raise RuntimeError(f"your eyes were seen on only {len(off)} of 16 dots")
        part = lambda a, b: round(float(np.median(v)), 1) if (v := [x for n, x in off.items() if a <= n < b]) else None
        r = dict(when=datetime.now().isoformat(timespec="seconds"), screen_cm=self.cm, load=load, dots_judged=len(off),
                 ms={k: round(float(np.median(v)) * 1e3, 1) for k, v in w.cost.items()},
                 miss_cm=dict(typical=part(0, 99), worst=round(max(off.values()), 1), sitting=part(9, 17), back=part(17, 21), close=part(21, 25)))
        if not self.source:                                  # numbers only
            self.file.parent.mkdir(parents=True, exist_ok=True)
            self.file.write_text(json.dumps(r))
            rows = [(n, l) for n, v in enumerate(looks) for l in v]
            np.savez_compressed(self.file.with_suffix(".npz"), dot=[n for n, _ in rows], at=[spots[n] for n, _ in rows], f=[l[1] for _, l in rows],
                                **{k: np.array([l[3][i] for _, l in rows]) for i, k in enumerate(("head", "turn", "bullseye"))})
        self.card("Learned, the camera is off", f"Typically {r['miss_cm']['typical']} cm off.\n\nNow choose Eyes + hand in the bar.", "Space or Esc: close.")
        return r

    def close(self):
        if self.watch:
            self.watch.stop()
        self.root.destroy()


if __name__ == "__main__":
    a = App()
    try:
        r = a.run()
        print(json.dumps(r, indent=1) if r else "stopped, camera off")
    except Exception as e:
        print("stopped, camera off:", e)
    finally:
        a.close()
