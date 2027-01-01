"""Which thing is meant, and when is it picked. Numbers only: no camera, no window.

Two ways to aim: with the eyes (an area, the hand steps to the neighbour) or with the hand (it points like a mouse).
Places are in centimetres on the screen from its top left. A target is (left, top, right, bottom).
"""
import math
from collections import deque

import numpy as np

from . import calc


def away(p, r):
    """How far p is from the rectangle r. 0 inside."""
    return math.hypot(max(r[0] - p[0], 0, p[0] - r[2]), max(r[1] - p[1], 0, p[1] - r[3]))


def middle(r):
    return (r[0] + r[2]) / 2, (r[1] + r[3]) / 2


def neighbour(targets, now, dx, dy, near=1e9):
    """The next target in a direction: not far off to the side, its middle at most `near` away. None at the edge."""
    n = math.hypot(dx, dy)
    dx, dy = dx / n, dy / n
    a, best, low = middle(targets[now]), None, 1e9
    for i, r in enumerate(targets):
        b = middle(r)
        along = (b[0] - a[0]) * dx + (b[1] - a[1]) * dy
        side = abs((b[0] - a[0]) * dy - (b[1] - a[1]) * dx)
        if i != now and .3 < along <= near and side < along * 1.5 and along + 2 * side < low:
            best, low = i, along + 2 * side
    return best


class Light:
    """The target that is lit. It stays lit until another one is clearly nearer for a moment, so it does not flicker."""

    # wait .06 instead of .12 halved the delay on 30 recorded picks (0.37 to 0.17 s), with 30 instead of 28 of 40 pinches right
    def __init__(self, targets, reach=6.0, margin=.6, wait=.06):
        self.targets, self.reach, self.margin, self.wait = targets, reach, margin, wait
        self.lit, self.next, self.t = None, None, 0.0

    def __call__(self, p, t):
        if not self.targets:
            self.lit = self.next = None
            return None
        d = [away(p, r) + .15 * math.dist(p, middle(r)) for r in self.targets]
        k = int(np.argmin(d))
        if away(p, self.targets[k]) > self.reach:
            k = None
        if k == self.lit or (k is not None and self.lit is not None and d[k] > d[self.lit] - self.margin):
            self.next = self.lit
        elif k != self.next:
            self.next, self.t = k, t
        elif t - self.t >= self.wait:
            self.lit = k
        return self.lit


class Ready:
    """May this pinch count? Only from a hand that was held up, clearly open, and neither turned nor came closer.
    On the recorded ten minutes of work this leaves 19 wrong pinches of 48, and counts 49 and 49 in the two rounds of 50 with the
    hand raised, also slow ones and with the hand drifting 15 % nearer and farther. Stricter limits (grow .10) left 5 wrong, but
    with that drift lost 95 of 97: unusable. Typing must be kept out in another way (keys and mouse in use) before step 4."""

    def __init__(self, held=.25, grow=.40, still=.3, open=.45):
        """open: how far the fingers must have been open. With the recorded 100 real pinches made smaller, fingers .30 open: .45 counts none,
        .26 counts 86, .20 counts 99; wrong ones in the ten minutes of work: 19, 36, 38."""
        self.held, self.grow, self.still, self.open = held, grow, still, open
        self.b, self.first, self.last = deque(), None, -9.0

    def see(self, ratio, size, t):
        if ratio is None or t - self.last > .25:
            if ratio is None and t - self.last <= .25:
                return
            self.b.clear()
            self.first = None
        if ratio is None:
            return
        if self.first is None:
            self.first = t
        self.last = t
        self.b.append((t, ratio, size))
        while t - self.b[0][0] >= .7:
            self.b.popleft()

    def why(self, t):
        """What speaks against a pinch now, or None."""
        v = [x[1] for x in self.b if x[0] < t - .1]
        s = [x[2] for x in self.b]
        if self.first is None or t - self.first < self.held or len(v) < 4:
            return "too soon"
        if max(s) / min(s) >= 1 + self.grow:
            return "size changed"
        if float(np.std(v)) >= self.still:
            return "fingers moving"
        return "not open" if float(np.median(v)) < self.open else None

    def ok(self, t):
        return self.why(t) is None


class Point:
    """The hand as a pointer: a small, comfortable field in front of the camera is the whole screen."""

    def __init__(self, screen, field=.30):
        self.screen, self.field, self.home, self.smooth = screen, field, None, calc.Smooth(1.2, .12)
        self.hand, self.t, self.was = None, -9.0, deque(maxlen=40)          # hand last seen, when, and where the pointer was

    def __call__(self, at, t):
        """at: place of the hand in the picture, in picture widths. The picture is not mirrored."""
        w, h = self.screen
        if self.home is None:
            self.home = np.array(at, float)             # where the hand first stops is the middle of the screen
        elif t - self.t > .25:                          # the hand was away: go on where the pointer was before it slipped out
            self.back(.15, at)
        self.hand, self.t = np.array(at, float), t
        d = np.array(at, float) - self.home
        half = self.field / 2, self.field / 2 * h / w
        for i in (0, 1):                                # past the edge the field comes along, as a mouse does
            over = abs(d[i]) - half[i]
            if over > 0:
                self.home[i] += math.copysign(over, d[i])
                d[i] = math.copysign(half[i], d[i])
        x = self.smooth((w / 2 - d[0] / self.field * w, h / 2 + d[1] / self.field * w), t)
        self.was.append((t, x))
        return x

    def back(self, ago=0.0, at=None):
        """The pointer as it was so many seconds before the hand was last seen; the hand goes on from there, as a mouse put down again."""
        if self.home is None or not self.was:
            return
        x = next((x for s, x in reversed(self.was) if s <= self.t - ago), self.was[0][1])
        w, h = self.screen
        at = self.hand if at is None else np.array(at, float)
        self.home = at - np.array((w / 2 - x[0], x[1] - h / 2)) / w * self.field
        self.smooth = calc.Smooth(1.2, .12)
        self.smooth.x, self.smooth.dx, self.smooth.t = x, np.zeros(2), self.t
        self.was.clear()
        self.was.append((self.t, x))

    def speed(self, field):
        """Another speed; the pointer stays where it is."""
        self.field = field
        self.back()

    def forget(self):
        self.home, self.smooth = None, calc.Smooth(1.2, .12)
        self.was.clear()


class Cursor:
    """Eyes and hand on one pointer: the eyes throw it near the thing, a small move of the open hand brings it onto it.
    While the hand has it, the eyes get it back only by clearly going elsewhere."""
    MOVE = .12          # hand sizes the hand must go from its rest to take over
    GAIN = 11.0         # cm per hand size: about a third of pointing with the hand alone, so finer
    FAR, WAIT = 5.0, .1 # cm and seconds the eyes must be away to take it back

    def __init__(self, screen):
        self.screen, self.at, self.eyes, self.base, self.away = screen, None, None, None, None
        self.rest, self.hand, self.t, self.gain = None, False, -9.0, self.GAIN

    def look(self, p, t):
        self.eyes = p = np.array(p, float)
        if self.hand:
            if min(math.dist(p, self.base), math.dist(p, self.at)) <= self.FAR:
                self.away = None
                return self.at
            if self.away is None:
                self.away = t
            if t - self.away < self.WAIT:
                return self.at
            self.release()
        self.at = p
        return self.at

    def move(self, at, size, t):
        """The open hand. -> True when the hand has the pointer."""
        at = np.array(at, float)
        if self.rest is None or t - self.t > .3 or self.at is None:
            self.rest, self.t = at, t
            return self.hand
        dt, self.t = t - self.t, t
        d = (at - self.rest) * (-1, 1) / size
        if self.hand:
            self.at = np.clip(self.at + d * self.gain, 0, self.screen)
            self.rest = at
        elif np.hypot(*d) > self.MOVE:
            self.hand, self.base, self.rest, self.away = True, self.eyes, at, None
        else:
            self.rest = self.rest + (at - self.rest) * min(1, dt / .8)          # slow drifting is no move
        return self.hand

    def release(self):
        self.hand, self.rest, self.away = False, None, None


class Pick:
    """Puts it together. Feed it looks and hands; it says ("pick", target) when something is chosen."""
    STEP = .45          # hand sizes to move for the next neighbour
    LONG = 4.0          # held longer than this without moving on: let it go
    PULL = .18          # hand sizes; 95 of 100 recorded pinches moved less than .07 while closed. .25 missed 4 of 23 recorded pulls
    EARLY, FIRST = .35, .4         # a hand drifts while it pinches: this far before it is a pull, in the first so many seconds
    AFTER = 1.5         # seconds after a pull in which the next pinch may come from half-open fingers, but only to pull again

    def __init__(self, targets, screen, way="eyes", pull=False, speed=1.0):
        """pull: pinch, hold and move says ("pull", axis, dx, dy) in hand sizes and at the end ("let go", axis, speed)."""
        self.way, self.targets, self.pull, self.pulling = way, targets, pull, None
        self.cursor, self.track = Cursor(screen), deque()
        self.light, self.pinch, self.ready, self.point = Light(targets), calc.Pinch(fast=.6), Ready(), Point(screen)
        self.held, self.from_, self.moved, self.t_hold = None, None, 0, 0.0
        self.least, self.opening, self.far = 1.0, False, 0.0
        self.refused, self.last_look, self.was = 0, -9.0, deque(maxlen=30)
        self.why = {}                                    # refused pinches by reason
        self.hand_there, self.t_pull, self.only = False, -9.0, False        # only: this pinch may pull, not pick
        self.empty = False                               # pinched beside everything: also good for a pull
        self.speed(speed)

    def speed(self, s):
        """1: as it was made; 2: the pointer goes twice as far."""
        self.point.speed(.30 / s)
        self.cursor.gain = Cursor.GAIN * s

    @property
    def closed(self):
        """The fingers hold something, or pull. What was pinched may have gone out of the list meanwhile."""
        return self.held is not None or self.pulling is not None or self.empty

    @property
    def lit(self):
        return self.held if self.held is not None else self.light.lit

    def look(self, p, t):
        """Eyes: the place looked at (cm). Also tells that the face is turned to the screen."""
        self.last_look = t
        if self.way == "eyes" and not self.closed:
            self.light_at(self.cursor.look(p, t), t)

    def light_at(self, p, t):
        self.light.wait, self.light.margin = (.03, .15) if self.way == "hand" or self.cursor.hand else (.06, .6)
        self.was.append((t, self.light(p, t)))

    def before(self, t):
        """What was lit a moment ago: the pinch itself shakes the pointer, and eyes run ahead."""
        b = [(s, r) for s, r, _ in self.ready.b if s < t]
        wide = .85 * float(np.median([r for _, r in b])) if b else 0
        start = max([s for s, r in b if r >= wide], default=t)      # when the fingers began to close
        old = [k for s, k in self.was if s <= max(t - .3, min(t - .1, start))]
        return old[-1] if old else self.light.lit

    def hand(self, ratio, size, at, t):
        self.hand_there = ratio is not None
        if self.way == "eyes" and not self.closed and ratio is not None and t - self.last_look < .3:
            if self.pinch.state in ("down", "hold") or ratio < self.ready.open:
                self.cursor.rest = None                      # closing fingers shake the hand: that is no move
            elif self.cursor.move(at, size, t):
                self.light_at(self.cursor.at, t)
        if self.way == "hand" and not self.closed:
            if ratio is not None:
                self.light_at(self.point(at, t), t)
            elif t - self.ready.last > 1:
                self.light.lit = None
                if t - self.ready.last > 10:
                    self.point.forget()
        why = self.ready.why(t)
        self.ready.see(ratio, size, t)
        e = self.pinch(ratio, t)
        if e == "down":
            aim, self.only = self.before(t), False
            if self.pull and why in ("too soon", "not open") and t - self.t_pull < self.AFTER:
                why, self.only = None, True
            why = why or ("face not seen" if self.way == "eyes" and t - self.last_look > .5 else "nothing lit" if aim is None and not self.pull else None)
            if why:
                self.refused += 1
                self.why[why] = self.why.get(why, 0) + 1
                return None
            self.held, self.from_, self.moved, self.t_hold = aim, np.array(at, float), 0, t
            self.empty, self.least, self.opening = aim is None, ratio, False
            self.only = self.only or self.empty
            self.start = self.from_
            return "hold", aim
        if e in ("click", "up"):
            self.ready.b.clear()                             # a pinch, refused or not, must not make the next one look unsteady
        if not self.closed:
            return None
        if ratio is None:
            if e == "up" or t - self.ready.last > .25:       # the hand is gone: nothing is picked, a list runs on
                return self.end_pull(t) if self.pulling is not None else self.drop()
            return None
        if ratio is not None and self.pinch.state in ("down", "hold"):
            self.least, self.opening = min(self.least, ratio), ratio > max(.3, min(self.least, ratio) + .12)         # opening fingers move the hand: no pull begins then
        if e in ("click", "up"):
            k, self.held, self.empty = self.held, None, False
            self.cursor.release()
            if self.way == "hand" and self.point.home is not None:       # the pointer stayed while the fingers were closed: go on from there
                self.point.home = self.point.home + np.array(at, float) - self.start
            self.point.hand = np.array(at, float)
            if self.pulling is not None:
                if k is not None and not self.only and self.far < self.EARLY and t - self.t_hold < .8:       # it hardly went anywhere: meant as a pinch
                    self.pulling = None
                    return "pick", k
                return self.end_pull(t)
            return ("drop", None) if self.only else ("pick", k)
        if self.pinch.state not in ("down", "hold") or (self.pulling is None and t - self.t_hold > self.LONG):
            return self.drop()
        if self.pull:
            return self.pulled(np.array(at, float), t)
        if self.way == "eyes":
            d = (np.array(at, float) - self.from_) * (-1, 1) / size
            i = int(abs(d[1]) > abs(d[0]))
            if abs(d[i]) > self.STEP:
                way = [0, 0]
                way[i] = float(np.sign(d[i]))
                k = neighbour(self.targets, self.held, *way)
                self.from_, self.t_hold = np.array(at, float), t
                if k is not None:
                    self.held, self.moved = k, self.moved + 1
                    return "step", k
        return None

    def pulled(self, at, t):
        size = self.ready.b[-1][2] if self.pulling is None else self.unit
        if self.pulling is None:
            d = (at - self.from_) * (-1, 1) / size
            if np.hypot(*d) < (self.EARLY if t - self.t_hold < self.FIRST else self.PULL) or self.opening:
                return None
            self.far = 0.0
            self.pulling, self.unit = int(abs(d[1]) > abs(d[0])), size      # 0 sideways, 1 up and down; stays so until the fingers open
            self.track.clear()
            self.calm = calc.Smooth(2, 2.5)
            self.from_ = self.calm(at / size, t)                            # starts here, without a jump
        now = self.calm(at / size, t)
        d, self.from_ = (now - self.from_) * (-1, 1), now
        self.track.append((t, d[self.pulling]))
        self.far = max(self.far, float(np.hypot(*(at - self.start))) / self.unit)
        while t - self.track[0][0] > .12:
            self.track.popleft()
        return "pull", self.pulling, float(d[0]), float(d[1])

    def end_pull(self, t):
        axis, self.pulling, self.held, self.t_pull, self.empty = self.pulling, None, None, t, False
        v = [x[1] for x in self.track][:-1]                     # the opening fingers move the hand once more
        return "let go", axis, float(sum(v) / .12) if len(v) > 1 else 0.0

    def aim_at(self, targets, to=lambda k: None):
        """Other things, or the same ones moved. to: the new number of an old one, None when it is gone."""
        go = lambda k: None if k is None else to(k)
        self.held, self.light.lit, self.light.next = go(self.held), go(self.light.lit), go(self.light.next)
        self.was = deque(((t, go(k)) for t, k in self.was), maxlen=30)
        self.targets = self.light.targets = targets

    def let_go(self):
        """Something else uses the hand now: this pinch does not count."""
        self.held, self.pulling, self.empty = None, None, False
        self.pinch.state = "no"
        self.ready.b.clear()

    def flicked(self, t):
        """The hand turned a page: no pinch, and the pointer goes back to where it was before."""
        self.let_go()
        if self.way == "hand":
            self.point.back(.35)
        self.cursor.rest = None


    def drop(self):
        self.held, self.pulling, self.empty = None, None, False
        return "drop", None


def leaving(at):
    """The hand is about to slip out of the camera picture: where it should go, as the user sees it, or None.
    In the recorded try it was lost seven times, six times at the bottom (place .52 to .63)."""
    x, y = at
    return "up" if y > .50 else "left" if x < .07 else "right" if x > .93 else "down" if y < .05 else None
