"""Gestures of one or two hands: numbers in, events out. No camera, no window, no clicking. No gesture means "yes".

    ("stop",)                          open hand held still for a second, once per showing
    ("scroll", dy)                     two fingers up, moving; hand sizes since the last one, plus = down
    ("grab",) ("move", dx, dy) ("drop",)   open hand to fist; picture widths since the last one, plus = user's right, down
    ("swipe", "left" | "right")        flick of an open hand, the user's left or right
    ("size", factor) ("shift", dx, dy) ("size end",)   both hands pinching: distance over that at the start (first one
                                       is always 1.0), and how their middle moved since the last one

The picture is not mirrored: its left is the user's right. When in doubt nothing happens.
"""
import math
from collections import deque

import numpy as np

from . import aim
from . import calc

TIPS = ((5, 6, 7, 8), (9, 10, 11, 12), (13, 14, 15, 16), (17, 18, 19, 20))
UP = (.45, .45, .45, .33)      # a straight finger reaches this far past its knuckle, in palm sizes; the little one is short
FOLD = .15
HELD = .3                      # seconds of holding still before anything can start
STILL = .15                    # hand sizes that still count as still
LOST = .25                     # the hand may vanish this long
PAUSE = .3                     # between two gestures


def fingers(p, was=(0, 0, 0, 0)):
    """Per finger 1 straight, -1 folded, 0 in between. `was`: a finger must move clearly to change."""
    p = np.asarray(p, float)[:, :2].tolist()
    d = lambda a, b: math.dist(p[a], p[b])
    size = max(d(0, 5), d(0, 17), d(5, 17) * 1.3, 1e-9)
    out = []
    for (a, b, c, e), up, w in zip(TIPS, UP, was):
        reach, long = (d(0, e) - d(0, a)) / size, d(a, e) / size
        straight = d(a, e) / max(d(a, b) + d(b, c) + d(c, e), 1e-9)
        if reach > up - (.1 if w == 1 else 0) and straight > (.8 if w == 1 else .88):
            out.append(1)
        elif reach < FOLD + (.12 if w == -1 else 0) and long < .5 + (.1 if w == -1 else 0):
            out.append(-1)
        else:
            out.append(0)
    return tuple(out)


def upright(p, limit=50):
    d = np.asarray(p, float)[9, :2] - np.asarray(p, float)[0, :2]
    return abs(math.degrees(math.atan2(d[0], -d[1]))) < limit


def facing(p):
    """Palm or back towards the camera, not the edge of the hand."""
    p = np.asarray(p, float)[:, :2].tolist()
    return math.dist(p[5], p[17]) > .33 * max(math.dist(p[0], p[5]), math.dist(p[0], p[17]))


class One:
    """What one hand has been doing."""

    def __init__(self, t):
        self.t = t
        self.f, self.shape, self.since, self.next, self.t_next = (0, 0, 0, 0), None, t, None, t
        self.home, self.home_size, self.t_home = None, 0, t
        self.armed = None              # (shape, last moment, place) of the last still holding
        self.t_open, self.t_fold = -9., None
        self.pinch, self.ready, self.good = calc.Pinch(), aim.Ready(), False
        self.smooth, self.place, self.jump = calc.Smooth(2, 8), None, False

    def see(self, d, t):
        p, at, size = d["points"], np.array(d["at"], float), d["size"]
        self.jump = self.place is not None and math.dist(at, self.at) > 1.5 * size
        self.t, self.at, self.size, self.up = t, at, size, upright(p)
        self.place = self.smooth(at, t)
        self.f = fingers(p, self.f)
        ok = self.ready.ok(t)
        self.ready.see(d["ratio"], size, t)
        if self.pinch(d["ratio"], t) == "down":
            self.good = ok and self.up
        raw = None
        if self.f == (1, 1, 1, 1) and facing(p) and (d["ratio"] or 0) > .45:
            raw, self.t_open = "open", t
        elif self.f == (1, 1, -1, -1):
            raw = "two"
        self.raw = raw
        if self.f != (-1, -1, -1, -1):
            self.t_fold = None
        elif self.t_fold is None:
            self.t_fold = t
        if raw == self.shape:
            self.next = raw
        elif raw != self.next:
            self.next, self.t_next = raw, t
        elif t - self.t_next >= (.06 if raw else .12):          # one badly seen picture changes nothing
            self.shape, self.since = raw, self.t_next
        if self.home is None or math.dist(at, self.home) > STILL * size or not .8 < size / self.home_size < 1.25:
            self.home, self.home_size, self.t_home = at, size, t
        if raw and raw == self.shape and self.held(t) >= HELD:
            self.armed = raw, t, self.home

    def held(self, t):
        """How long it has been held up, still, in one shape."""
        return t - max(self.since, self.t_home) if self.shape and self.up else 0

    def again(self, t):
        """After a gesture: holding still counts from here."""
        self.home, self.armed = None, None
        self.t_home = self.since = t

    def was(self, shape, t, within):
        return self.armed is not None and self.armed[0] == shape and t - self.armed[1] <= within

    @property
    def pinching(self):
        return self.pinch.state in ("down", "hold") and self.f[0] != -1    # a fist brings thumb and finger together too

    def closing(self, t):
        """An open, still hand has just become a fist."""
        return (self.t_fold is not None and self.was("open", self.t_fold, .6) and self.t_fold - self.t_open <= .25
                and math.dist(self.at, self.armed[2]) < .8 * self.size)


WIDE = 1280             # points across a camera picture


class Flick:
    """An open hand turns a page of a book: a quick sweep of the fingers to one side. Measured at the fingertips, as the turn comes
    from the wrist and the palm hardly travels. While only pointing, the recorded palms went at most .74 hand sizes in .35 s.
    A shorter sweep counts when it snaps: real flicks went half a hand from one picture to the next, drawing the hand back glides (.2)."""
    SHORT, SNAP = .9, .4
    FAR, WITHIN, BACK = 1.2, .3, 1.0        # hand sizes, seconds, seconds in which the returning hand does nothing

    def __init__(self):
        self.b, self.last, self.since = deque(), (None, -9.0), None

    def __call__(self, hand, t, busy=False):
        """hand: one of hands.Hands or None. busy: the fingers pinch or hold. -> ("flick", "left" | "right") as the user sees it, or None."""
        if hand is None or busy:
            if busy or (self.b and t - self.b[-1][0] > .15):
                self.b.clear()
                self.since = None
            return None
        if self.b and t - self.b[-1][0] > .15:
            self.b.clear()
            self.since = None
        self.since = t if self.since is None else self.since
        tips = np.asarray(hand["points"], float)[[8, 12, 16], :2].mean(0) / WIDE
        self.b.append((t, tips, np.array(hand["at"], float), hand["size"]))
        while t - self.b[0][0] > self.WITHIN:
            self.b.popleft()
        if t - self.since < .3 or len(self.b) < 4:                  # just came into the picture
            return None
        x = np.array([b[1][0] for b in self.b])
        i = int(np.argmax(np.abs(x[-1] - x)))
        size = float(np.median([b[3] for b in self.b]))
        d, palm = (self.b[-1][1] - self.b[i][1]) / size, (self.b[-1][2] - self.b[i][2]) / size
        steps = np.abs(np.diff(x[i:])) / size
        snaps = steps.max() > self.SNAP and abs(d[0]) - abs(palm[0]) > .5
        if abs(d[0]) < (self.SHORT if snaps else self.FAR) or abs(d[1]) > .6 * abs(d[0]) or palm[0] * d[0] <= 0 or abs(palm[0]) < .15 or steps.max() > .7 * abs(d[0]):
            return None
        way = "left" if d[0] > 0 else "right"                       # the picture is not mirrored
        if t - self.last[1] < (.4 if way == self.last[0] else self.BACK):
            return None
        self.last = way, t
        self.b.clear()
        return "flick", way


class Gestures:
    FLICK = 1.0, .35        # hand sizes sideways, within seconds
    BACK = 1.2              # the hand coming back after a flick is not a flick
    RUN = .5                # scrolling fades out within this

    def __init__(self, use=("stop", "scroll", "swipe", "grab", "size"), stop=1.0):
        """use: the gestures wanted. stop: seconds to show the open palm. lead: only this hand (id) stops and grabs; None: any."""
        self.use, self.stop, self.lead = use, stop, None
        self.hands, self.now, self.who = {}, None, ()
        self.t, self.rest, self.shown, self.t_open = -9., -9., False, -9.
        self.flick, self.runs = (None, -9.), None

    @property
    def busy(self):
        """Hold back the one-hand pinch now."""
        h = self.hands.values()
        return (self.now is not None or self.t < self.rest or sum(x.pinching for x in h) == 2
                or any(x.closing(self.t) for x in h))

    def fist(self, k):
        """Hand k is a fist now: thumb and finger touch, but it is no pinch (0 of 91 recorded real pinches look like this)."""
        h = self.hands.get(k)
        return h is not None and h.t_fold is not None and h.t - h.t_fold >= .03

    def __call__(self, hands, t):
        """hands: from hands.Hands. -> list of events."""
        before, self.t, out = self.t, t, []
        self.hands = {k: h for k, h in self.hands.items() if t - h.t <= LOST}
        for d in hands:
            if d["id"] not in self.hands:
                self.hands[d["id"]] = One(t)
            self.hands[d["id"]].see(d, t)
        if any(h.t == t and h.raw == "open" for h in self.hands.values()):
            self.t_open = t
        elif t - self.t_open > .4 and self.now is None:
            self.shown = False                                  # the open hand is gone: the next one is a new showing
        if self.now == "run":
            self.run(t, out, t - before)
        elif self.now:
            own = self.who
            if any(h.jump or h not in self.hands.values() for h in own):
                self.runs = None
                out += {"grab": [("drop",)], "size": [("size end",)]}.get(self.now, [])
                self.end(t)
            elif all(h.t == t for h in own):
                getattr(self, "_" + self.now)(own, t, out)
        elif t >= self.rest:
            self.start(t, out)
        return out

    def end(self, t):
        self.now, self.who, self.rest, self.t_open, self.shown = None, (), t + PAUSE, t, True
        for h in self.hands.values():
            h.again(t)

    def begin(self, what, *hands):
        self.now, self.who = what, hands
        self.sent = np.mean([h.place for h in hands], 0)
        self.t_off = None

    def start(self, t, out):
        here = [h for h in self.hands.values() if h.t == t]
        if "size" in self.use and len(here) == 2 and all(h.pinching for h in here):
            a, b = here
            gap = math.dist(a.place, b.place)
            if (a.good and b.good and abs(a.pinch.t_down - b.pinch.t_down) <= .5 and gap > .6 * max(a.size, b.size)
                    and min(a.pinch.t_down, b.pinch.t_down) >= self.rest and t - max(a.pinch.t_down, b.pinch.t_down) >= .1):
                self.begin("size", a, b)
                self.gap, self.factor = gap, 1.0
                out.append(("size", 1.0))
            return
        pinched = any(h.pinching for h in self.hands.values())
        for h in here:
            if self.lead is not None and h is not self.hands.get(self.lead):
                continue
            if "stop" in self.use and h.raw == "open" and h.shape == "open" and h.held(t) >= self.stop and not self.shown:
                out.append(("stop",))
                return self.end(t)
            if pinched:
                continue
            if "grab" in self.use and h.closing(t) and t - h.t_fold >= .08:
                self.begin("grab", h)
                return out.append(("grab",))
            if "scroll" in self.use and h.raw == "two" and h.was("two", t, .5):
                dx, dy = (h.at - h.armed[2]) / h.size
                if abs(dy) > STILL and abs(dy) > 1.5 * abs(dx):
                    self.begin("scroll", h)
                    self.unit, self.track = h.size, deque([(t, h.place[1])])
                    return
            if "swipe" in self.use and h.raw == "open" and h.up and h.was("open", t, self.FLICK[1]):
                dx, dy = (h.at - h.armed[2]) / h.size
                if abs(dx) >= self.FLICK[0] and abs(dy) < .4 * abs(dx):
                    way = "right" if dx < 0 else "left"
                    if self.flick[0] in (None, way) or t - self.flick[1] > self.BACK:
                        self.flick = way, t
                        out.append(("swipe", way))
                    return self.end(t)

    def off(self, on, t, wait):
        """True when the hand has left the shape for a moment."""
        if on:
            self.t_off = None
        elif self.t_off is None:
            self.t_off = t
        return self.t_off is not None and t - self.t_off >= wait

    def moved(self, to, least):
        d = to - self.sent
        if np.hypot(*d) < least:                                # trembling
            return None
        self.sent = to
        return float(-d[0]), float(d[1])

    def _grab(self, own, t, out):
        h, = own
        fist = h.f.count(-1) >= 3
        if self.off(fist, t, .06):
            out.append(("drop",))
            self.end(t)
        elif h.f == (-1, -1, -1, -1):                           # while it opens nothing moves any more
            d = self.moved(h.place, .003)
            if d:
                out.append(("move", *d))

    def _size(self, own, t, out):
        a, b = own
        if self.off(a.pinching and b.pinching, t, 0):
            out.append(("size end",))
            return self.end(t)
        f = math.dist(a.place, b.place) / self.gap
        if abs(f - self.factor) >= .01:
            self.factor = f
            out.append(("size", f))
        d = self.moved((a.place + b.place) / 2, .003)
        if d:
            out.append(("shift", *d))

    def _scroll(self, own, t, out):
        h, = own
        if h.raw == "two":
            self.track.append((t, h.place[1]))
            while t - self.track[0][0] > .15:
                self.track.popleft()
            dy = (h.place[1] - self.sent[1]) / self.unit
            if abs(dy) >= .02:
                self.sent = h.place
                out.append(("scroll", float(dy)))
        if self.off(h.raw == "two", t, .12):
            (t0, y0), (t1, y1) = self.track[0], self.track[-1]
            v = (y1 - y0) / self.unit / (t1 - t0) if t1 - t0 > .05 else 0
            self.now, self.who, self.runs = "run", (), (t, max(-8., min(8., v)))

    def run(self, t, out, dt):
        t0, v = self.runs
        v *= max(0, 1 - (t - t0) / self.RUN) ** 2
        if abs(v) < .2:
            self.runs = None
            return self.end(t)
        out.append(("scroll", float(v * min(.1, dt))))
