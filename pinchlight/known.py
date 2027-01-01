"""Knows the eyes from rounds already recorded, so no new dots are needed. Learns on from every right pick.

Numbers only. Places are in centimetres from the top left of the screen, as in aim.py.
"""
import json
import os
import time
from pathlib import Path

import numpy as np

from . import calc
from .paths import HOME as OUT

PARTS = "first", "dark", "moved", "later", "weak"
OLDER = .6          # each session before the newest counts this much of the next one
PICK, FADE = 3.0, .93   # the newest pick counts as three dots, each one before it a little less
KEEP = 200          # picks kept
FAR = 15.0          # cm: a pick this far from the guess was not looked at


def rounds(folder):
    """-> [(session, part, features, places in cm from the camera, dot numbers, weight per line)], oldest session first."""
    folder, out, when = Path(folder), [], {}
    files = sorted(folder.glob("setup*.npz")) + sorted(folder.glob("*-setup.npz"))
    for p in reversed(files):                                       # the dated one first: setup.npz is a copy of the newest
        with np.load(p) as z:
            f, at, dot = z["f"], z["at"], z["dot"]
            wt = z["wt"] if "wt" in z.files else np.where(dot >= 100, 2, 1)
        same = [i for i, r in enumerate(out) if r[2].shape == f.shape and np.array_equal(r[2], f)]
        if not same:
            out.append((p.stem[:-6] if p.stem.endswith("-setup") else p.stem, "setup", f, at, dot, wt))
    for p in sorted(folder.glob("[01]*.json")):                      # named by month and day: January starts with 0
        try:
            d = json.loads(p.read_text())
            parts, when[p.stem] = d.get("parts", {}), d.get("when", "")
        except (ValueError, AttributeError):
            continue
        for k in PARTS:
            n = (parts.get(k) or {}).get("test", {}).get("numbers")
            if n and len(n["looks"]):
                f = np.array(n["looks"], float)
                out.append((p.stem, k, f, np.array(n["want"], float), np.arange(len(f)), np.ones(len(f))))
    return sorted(out, key=lambda r: when.get(r[0], "9"))           # a loose setup.npz is the newest


def fit(rs, f=(), at=(), weight=()):
    """One fit from rounds, and from single places (picks) with a weight each."""
    names = list(dict.fromkeys(r[0] for r in rs))
    F, A, D, W, n = [], [], [], [], 0
    for s, _, a, b, d, w in rs:
        F.append(a); A.append(b); W.append(w * OLDER ** (len(names) - 1 - names.index(s)))
        d = np.unique(d, return_inverse=True)[1] + n
        D.append(d)
        n = d.max() + 1
    F.append(np.reshape(f, (-1, len(calc.NAMES)))); A.append(np.reshape(at, (-1, 2)))
    D.append(np.arange(len(f)) + n); W.append(np.reshape(weight, -1))
    return calc.learn("geo", *(np.concatenate(v) for v in (F, A, D)), weight=np.concatenate(W))


class Known:
    def __init__(self, screen, folder=OUT, keep=True):
        """screen: width and height in cm. keep False: nothing is written."""
        self.screen, self.file, self.keep = screen, Path(folder) / "picks.json", keep
        self.rounds, self.picks = rounds(folder), []
        try:
            self.picks = [p for p in json.loads(self.file.read_text()) if len(p["f"]) == len(calc.NAMES)]
        except (OSError, ValueError, KeyError, TypeError):
            pass
        self._learn()

    @property
    def ready(self):
        """Anything learned yet? Without it every look lands in the middle of the screen."""
        return self.fit is not None

    def _learn(self):
        if not self.rounds and not self.picks:
            self.fit, self.shift = None, np.zeros(2)
            return
        f = np.array([p["f"] for p in self.picks]).reshape(-1, len(calc.NAMES))
        at = np.array([p["at"] for p in self.picks]).reshape(-1, 2) + (-self.screen[0] / 2, .5)
        self.fit = fit(self.rounds, f, at, PICK * FADE ** np.arange(len(f))[::-1])
        self.shift = (at[-3:] - self.fit.point(f[-3:])).mean(0) if len(f) else np.zeros(2)

    def __call__(self, features):
        """-> the place looked at."""
        if self.fit is None:
            return np.array(self.screen) / 2
        return self.fit.point(features)[0] + self.shift + (self.screen[0] / 2, -.5)

    def picked(self, features, place):
        """A right pick: the eyes were on that place. -> False when that cannot be."""
        f = np.asarray(features, float)
        if not np.isfinite(f).all() or np.hypot(*(self(f) - place)) > FAR:
            return False
        self.picks = (self.picks + [dict(t=round(time.time()), f=np.round(f, 5).tolist(), at=[round(float(v), 2) for v in place])])[-KEEP:]
        self._learn()
        if self.keep:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            new = self.file.with_suffix(".new")
            new.write_text(json.dumps(self.picks))
            os.replace(new, self.file)
        return True

    def forget(self):
        """All picks away. The recorded rounds stay."""
        self.picks = []
        if self.keep:
            self.file.unlink(missing_ok=True)
        self._learn()


def left_out(folder=OUT, sessions=False):
    """Miss in cm per recorded round, guessed by a fit that never saw it (or, stricter, nothing of its whole session)."""
    rs, out = rounds(folder), {}
    for r in rs:
        other = [q for q in rs if q is not r and not (sessions and q[0] == r[0])]
        if other:
            p = fit(other).point(r[2])
            dots = np.unique(r[4])
            out[f"{r[0]} {r[1]}"] = calc.misses([calc.rest(p[r[4] == d]) for d in dots], [r[3][r[4] == d][0] for d in dots])
    return out


if __name__ == "__main__":
    import sys
    for say, s in (("without that round", False), ("without that whole session", True)):
        m = left_out(sys.argv[1] if len(sys.argv) > 1 else OUT, s)
        print(f"Miss in cm, learned {say}:")
        for k, v in m.items():
            print(f"  {k:22} typical {v['typical']:4.1f}  worst {v['worst']:4.1f}")
        if m:
            print(f"  {'all rounds':22} typical {np.median([v['typical'] for v in m.values()]):4.1f}")
