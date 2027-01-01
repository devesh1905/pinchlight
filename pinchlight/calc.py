"""The calculations for look and pinch: numbers in, numbers out. No camera, no pictures kept, no window.

Screen places are in centimetres from the camera: x to the user's right, y down.
"""
import math
from dataclasses import dataclass, field

import numpy as np

# ---------- iris ----------

def dark_middle(light, guess, eye):
    """Middle of the iris from the dark pixels round a first guess, finer than a pixel. None when unsure.
    Across the whole screen the iris moves only a few pixels, so whole pixels are too coarse."""
    h, w = light.shape
    r = eye * 0.22
    if eye < 12:
        return None
    c = np.array(guess, float)
    for _ in range(6):
        x0, x1, y0, y1 = int(c[0] - r), int(c[0] + r) + 2, int(c[1] - r), int(c[1] + r) + 2
        if x0 < 0 or y0 < 0 or x1 > w or y1 > h:
            return None
        v = light[y0:y1, x0:x1].astype(float)
        yy, xx = np.mgrid[y0:y1, x0:x1]
        inside = np.clip(r + 0.5 - np.hypot(xx - c[0], yy - c[1]), 0, 1)  # soft edge: no jumps
        low = np.percentile(v, 5)
        limit = low + (np.average(v, weights=inside + 1e-9) - low) * 0.9
        if limit - low < 4:
            return None
        k = np.clip(limit - v, 0, None) * inside
        if k.sum() <= 0:
            return None
        new = np.array([(k * xx).sum(), (k * yy).sum()]) / k.sum()
        moved = np.abs(new - c).sum()
        c = new
        if moved < 0.02:
            break
    return c if np.hypot(*(c - guess)) < r else None


def in_eye(q, a, b):
    """Where q sits between the eye corners a and b: along (-0.5..0.5) and below the line, in eye widths."""
    d = b - a
    n = float(d @ d)
    m = q - (a + b) / 2
    return float(m @ d) / n, float(m[1] * d[0] - m[0] * d[1]) / n


# ---------- where on the screen ----------

NAMES = ["ex", "ey", "dist", "tx", "ty", "roll", "a_net", "v_net", "a_dark", "v_dark", "open", "look_x", "look_y"]
I = {n: i for i, n in enumerate(NAMES)}


def _geo(f, axis):
    """Straight line from the eye to the screen, written so that its unknowns are plain factors.
    place = eye + distance * (head turn + eye turn + own offset)"""
    d = f[:, I["dist"]]
    one = np.ones(len(f))
    if axis == 0:
        cols = [one, f[:, I["ex"]], d * f[:, I["tx"]], d * f[:, I["a_net"]], d * f[:, I["a_dark"]], d * f[:, I["look_x"]], d * f[:, I["roll"]], d / 50]
        mean = [0, 1, 1, 1.25, 1.25, 0, 0, 0]
        sd = [8, .3, .5, 1.2, 1.2, .5, .3, 12]
    else:
        cols = [one, f[:, I["ey"]], d * f[:, I["ty"]], d * f[:, I["v_net"]], d * f[:, I["v_dark"]], d * f[:, I["look_y"]], d * f[:, I["open"]], d / 50]
        mean = [0, 1, 1, 1.25, 1.25, 0, 0, 0]
        sd = [8, .3, .5, 1.5, 1.5, .5, 1.5, 12]
    return np.stack(cols, 1), np.array(mean, float), np.array(sd, float)


def _plain(f, stats):
    m, s = stats
    z = (f - m) / s
    return np.concatenate([np.ones((len(f), 1)), z], 1), np.zeros(f.shape[1] + 1), np.array([40.] + [6.] * f.shape[1])


# Smallest change that counts, so tiny head movements during setup do not look important.
LEAST = np.array([1, 1, 3, .04, .04, .05, .02, .02, .02, .02, .04, .06, .06])


@dataclass
class Fit:
    kind: str
    wx: np.ndarray
    wy: np.ndarray
    stats: tuple = None
    patch_mean: np.ndarray = None

    def point(self, f, patch=None):
        f = np.atleast_2d(f)
        out = []
        for axis, w in ((0, self.wx), (1, self.wy)):
            A = _columns(self.kind, f, patch, axis, self.stats, self.patch_mean)[0]
            out.append(A @ w)
        return np.stack(out, 1)


PATCH_SD = 2.5


def _columns(kind, f, patch, axis, stats, patch_mean):
    if kind == "plain":
        return _plain(f, stats)
    A, m, s = _geo(f, axis)
    if kind == "geo+eye":
        P = np.atleast_2d(patch) - patch_mean
        A = np.concatenate([A, P * PATCH_SD], 1)
        m = np.concatenate([m, np.zeros(P.shape[1])])
        s = np.concatenate([s, np.ones(P.shape[1]) * 2])
    return A, m, s


def learn(kind, f, at, dot, patch=None, weight=None, noise=1.5):
    """Ridge regression towards a sensible starting guess. Each dot counts once, however many looks it has.
    `weight` per look multiplies that (moving-head dots carry more)."""
    f, at, dot = np.asarray(f, float), np.asarray(at, float), np.asarray(dot)
    _, back, count = np.unique(dot, return_inverse=True, return_counts=True)
    w = 1 / count[back]
    if weight is not None:
        w = w * np.asarray(weight, float)
    stats = None
    if kind == "plain":
        m = np.average(f, axis=0, weights=w)
        stats = m, np.maximum(LEAST, np.sqrt(np.average((f - m) ** 2, axis=0, weights=w)))
    pm = np.average(patch, axis=0, weights=w) if kind == "geo+eye" else None
    ws = []
    for axis in (0, 1):
        A, m, s = _columns(kind, f, patch, axis, stats, pm)
        W = w[:, None] / noise ** 2
        ws.append(m + np.linalg.solve(A.T @ (A * W) + np.diag(1 / s ** 2), A.T @ (W[:, 0] * (at[:, axis] - A @ m))))
    return Fit(kind, ws[0], ws[1], stats, pm)


def rest(points, near=2.5):
    """The place the eyes rested on: middle of the main group, so one glance or blink does not pull it off."""
    p = np.asarray(points, float)
    m = np.median(p, axis=0)
    close = p[np.hypot(*(p - m).T) < near]
    return close.mean(0) if len(close) else m


def left_out(kind, f, at, dot, patch=None, weight=None):
    """Miss in cm per setup dot, each guessed by a fit that never saw it."""
    f, at, dot = np.asarray(f, float), np.asarray(at, float), np.asarray(dot)
    out = []
    for d in np.unique(dot):
        t = dot == d
        sub = lambda v: None if v is None else np.asarray(v)[~t]
        fit = learn(kind, f[~t], at[~t], dot[~t], sub(patch), sub(weight))
        p = rest(fit.point(f[t], None if patch is None else np.asarray(patch)[t]))
        out.append(float(np.hypot(*(p - at[t][0]))))
    return out


def misses(points, targets):
    """Typical (middle), nine of ten, and worst miss, in the unit given."""
    e = np.sort(np.hypot(*(np.asarray(points, float) - np.asarray(targets, float)).T))
    return dict(typical=float(np.median(e)), nine_of_ten=float(np.percentile(e, 90)), worst=float(e[-1]), n=len(e))


class Smooth:
    """One-euro filter: calm while the eyes rest, quick when they jump."""

    def __init__(self, calm=1.0, quick=0.15):
        self.calm, self.quick, self.x, self.dx, self.t = calm, quick, None, 0.0, None

    @staticmethod
    def _part(cut, dt):
        r = 2 * math.pi * cut * dt
        return r / (r + 1)

    def __call__(self, x, t):
        x = np.asarray(x, float)
        if self.x is None or t - self.t > 0.5:
            self.x, self.dx, self.t = x, np.zeros_like(x), t
            return x
        dt = max(1e-3, t - self.t)
        self.dx = self.dx + self._part(1.0, dt) * ((x - self.x) / dt - self.dx)
        self.x = self.x + self._part(self.calm + self.quick * np.linalg.norm(self.dx), dt) * (x - self.x)
        self.t = t
        return self.x


# ---------- pinch ----------

@dataclass
class Pinch:
    """Thumb tip to first fingertip, as a share of the hand's size.
    down: the fingers just closed. click: opened again soon. hold: stayed closed. up: a hold ended.
    A hand that was never open first (holding a cup, a fist) does nothing.
    The limits shrink for a flat, resting hand, which never looks as open to the camera."""
    close: float = 0.30
    open: float = 0.42
    fast: float = 0.30      # from open to closed within this many seconds, else it is grasping, not pinching
    short: float = 0.6      # longer is a hold
    least: float = 0.04     # shorter is a flicker
    lost: float = 0.25      # the hand may vanish this long
    again: float = 0.2      # closed again this soon after opening: the same pinch, seen badly
    usual: float = 0.65     # how open an open hand looks; less in the last 1.5 s: limits shrink, down to half
    part: float = 0.35      # opened again: this part of the way from the closest to how open the hand was before
    state: str = "no"       # no, ready, down, hold
    low: float = 0.0
    level: float = 0.0
    t_open: float = -9.0
    t_down: float = 0.0
    t_seen: float = -9.0
    t_up: float = -9.0
    quiet: bool = False
    seen: list = field(default_factory=list)
    events: list = field(default_factory=list)

    def _say(self, what, t):
        if what in ("click", "up"):
            self.t_up = t
        if what == "down":
            self.quiet = t - self.t_up <= self.again
        if self.quiet and what in ("down", "click"):
            return None
        self.quiet = False
        self.events.append((what, t))
        return what

    def __call__(self, ratio, t):
        """ratio None = no hand seen. Returns an event name or None."""
        if ratio is None or not math.isfinite(ratio):
            if self.state != "no" and t - self.t_seen > self.lost:
                was, self.state = self.state, "no"
                if was == "hold":
                    return self._say("up", t)
            return None
        gap, self.t_seen = t - self.t_seen, t
        self.seen = [x for x in self.seen if t - x[0] < 1.5] + [(t, ratio)]
        scale = min(1, max(.5, np.percentile([x[1] for x in self.seen], 85) / self.usual))
        ratio /= scale
        self.low = min(self.low, ratio)
        up = max((self.close + self.open) / 2, self.low + self.part * (self.level - self.low))
        if gap > self.lost and self.state != "hold":
            self.state = "no"
        if self.state in ("no", "ready"):
            if ratio > self.open:
                self.state, self.t_open = "ready", t
            elif ratio < self.close and self.state == "ready":
                if t - self.t_open <= self.fast:
                    self.state, self.t_down, self.low = "down", t, ratio
                    self.level = float(np.percentile([x[1] for x in self.seen], 85)) / scale
                    return self._say("down", t)
                self.state = "no"
        elif self.state == "down":
            if ratio > up:
                self.state = "ready" if ratio > self.open else "no"
                self.t_open = t
                if t - self.t_down >= self.least:
                    return self._say("click", t)
            elif t - self.t_down > self.short:
                self.state = "hold"
                return self._say("hold", t)
        elif self.state == "hold" and ratio > up:
            self.state, self.t_open = "ready" if ratio > self.open else "no", t
            return self._say("up", t)
        return None


def hand_ratio(p):
    """p: 21 hand points, same unit in all directions. Thumb tip to first fingertip over the size of the palm."""
    p = np.asarray(p, float)
    d = lambda a, b: float(np.linalg.norm(p[a] - p[b]))
    size = max(d(0, 5), d(0, 17), d(5, 17) * 1.3)
    return d(4, 8) / size if size > 0 else None


def count(prompts, seen, window):
    """Match pinches to the moments they were asked for. prompts, seen: times. Each pinch answers one prompt."""
    seen, hit, extra = sorted(seen), 0, 0
    waits = []
    prompts = sorted(prompts)
    for i, p in enumerate(prompts):
        end = min(p + window, prompts[i + 1] if i + 1 < len(prompts) else 1e18)
        got = [s for s in seen if p + 0.1 <= s < end]
        if got:
            hit += 1
            waits.append(got[0] - p)
            extra += len(got) - 1
    return dict(asked=len(prompts), seen=hit, missed=len(prompts) - hit, extra=extra, wait=float(np.median(waits)) if waits else None)
