"""The play board: invented pictures and a list, moved by gestures. Pure numbers in cm, no window. Nothing real is touched.

Feed it gesture events and what is aimed at; it changes places, sizes and pages, and says which gesture it understood.
"""
import math
from dataclasses import dataclass

PAGES, LEAST, MOST = 3, .6, 2.4
REACH = .30             # this share of the picture's width moves a thing across the whole screen, as in aim.Point


@dataclass
class Thing:
    name: str
    page: int
    x: float            # middle
    y: float
    w: float = 5.5
    h: float = 4.0
    size: float = 1.0
    home: tuple = ()

    def __post_init__(self):
        self.home = self.x, self.y

    @property
    def rect(self):
        w, h = self.w * self.size / 2, self.h * self.size / 2
        return self.x - w, self.y - h, self.x + w, self.y + h


class Board:
    ROW = 1.6
    GAIN = 9.0              # cm the list goes per hand size
    TURN, LEAF = .2, 1.0    # hand sizes sideways from which a page let go turns by itself; and to turn it all the way
    SOFT = .045             # seconds the list needs to follow the hand: the hand comes 30 times a second, the screen 60 and more

    def __init__(self, screen, area, listing, names, rows):
        """area: where pictures may be, listing: the scrolling list, both (left, top, right, bottom)."""
        self.screen, self.area, self.listing, self.rows = screen, area, listing, list(rows)
        self.things, self.page, self.scroll, self.on, self.start = [], 0, 0.0, None, 1.0
        self.goal, self.glide, self.t, self.speed = 0.0, None, None, 1.0        # where the list goes; its speed when let go
        self.pulled = 0.0                   # sideways way of this pull
        self.leaf = None                    # a page on its way: [from, +1 or -1, how far 0..1, None (in the hand) or 0 or 1 (where it goes)]
        self.chosen = None                  # picked last, as in targets()
        w, h = area[2] - area[0], area[3] - area[1]
        for i, n in enumerate(names):
            p, k = divmod(i, 4)
            if p < PAGES:
                self.things.append(Thing(n, p, area[0] + w * (.27 + .46 * (k % 2)), area[1] + h * (.27 + .46 * (k // 2))))

    # -- what can be aimed at --
    def targets(self):
        """-> [(("thing" | "row", name), (left, top, right, bottom))], the front one first."""
        out = [(("thing", t.name), t.rect) for t in reversed(self.things) if t.page == self.page and not self.leaf]
        l, t, r, b = self.listing
        for i, n in enumerate(self.rows):
            y = t + i * self.ROW - self.scroll
            if y >= t - .01 and y + self.ROW * .85 <= b + .01:
                out.append((("row", n), (l, y, r, y + self.ROW * .85)))
        return out

    @property
    def longest(self):
        return max(0.0, len(self.rows) * self.ROW - (self.listing[3] - self.listing[1]))

    # -- what happens --
    def pick(self, what):
        self.chosen = None if what == self.chosen else what
        if what and what[0] == "thing":
            self.front(what[1])
        return "pick"

    def front(self, name):
        """To the front: drawn last."""
        t = next(t for t in self.things if t.name == name)
        self.things.remove(t)
        self.things.append(t)
        return t

    def event(self, e, aimed=None):
        """e: from aim.Pick, gestures.Flick and gestures.Gestures. aimed: what is lit, as in targets(). -> name of the gesture shown, or None."""
        kind = e[0]
        if kind == "stop":                                      # only what is running: an open hand is also how one aims
            was, self.glide = self.glide, None
            return "stop" if was else None
        if kind == "pull":
            self.glide = None
            if e[1] == 1:
                self.roll(e[3])
                return "scroll"
            self.pulled += e[2]
            if self.leaf is None or self.leaf[3] is not None:       # takes hold of a page; it follows the hand
                if abs(self.pulled) < .02:
                    return None
                self.leaf = [self.page, 1 if self.pulled < 0 else -1, 0.0, None]
            self.leaf[2] = min(1.0, max(0.0, -self.pulled * self.leaf[1] / self.LEAF))
            return None
        if kind == "let go":
            self.pulled = 0.0
            if e[1] == 1:
                self.glide = max(-12.0, min(12.0, e[2])) if abs(e[2]) > .5 else None
            elif self.leaf and self.leaf[3] is None:
                fast = -e[2] * self.leaf[1]                     # a short quick pull is enough
                return self.turn(self.leaf[1]) if fast > -1 and (self.leaf[2] * self.LEAF > self.TURN or fast > 1.2) else self.fall()
            return None
        if kind == "flick":
            self.leaf = None
            return self.turn(1 if e[1] == "left" else -1)
        if kind == "grab" or (kind == "size" and self.on is None):
            one = aimed if aimed and aimed[0] == "thing" else self.chosen
            if one and one[0] == "thing":
                self.on = self.front(one[1])
                self.start = self.on.size
        if kind in ("drop", "size end"):
            self.on = None
            return None
        if self.on is None:
            return None
        if kind == "size":
            self.on.size = min(MOST, max(LEAST, self.start * e[1]))
        if kind in ("move", "shift"):
            self.on.x += e[1] / REACH * self.screen[0]
            self.on.y += e[2] / REACH * self.screen[0]
        self.keep(self.on)
        return "size" if kind in ("size", "shift") else "grab"

    def turn(self, step):
        """The page goes over, from where the hand left it."""
        self.leaf = [self.page, step, self.leaf[2] if self.leaf else 0.0, 1]
        self.page = (self.page + step) % PAGES
        self.on = self.chosen = None
        return "page"

    def fall(self):
        """Not far enough, or the hand is gone: back it goes."""
        if self.leaf and self.leaf[3] is None:
            self.leaf[3], self.pulled = 0, 0.0

    def roll(self, hands):
        """The list goes with the hand."""
        self.goal = min(self.longest, max(0.0, self.goal - hands * self.GAIN * self.speed))

    def run(self, t):
        """Every picture: the list follows and runs on when let go, a page turns. -> has anything moved"""
        dt, self.t = 0.0 if self.t is None else min(.1, max(0.0, t - self.t)), t
        if self.glide:
            self.roll(self.glide * dt)
            self.glide *= math.exp(-2.4 * dt)
            if abs(self.glide) < .1:
                self.glide = None
        was, leaf = self.scroll, self.leaf
        self.scroll += (self.goal - self.scroll) * (1 - math.exp(-dt / self.SOFT))
        if abs(self.goal - self.scroll) < .004:
            self.scroll = self.goal
        if leaf and leaf[3] is not None:
            leaf[2] += math.copysign(dt / .38, leaf[3] - .5)
            if not 0 < leaf[2] < 1:
                self.leaf = None
        return self.scroll != was or leaf is not None

    @property
    def sheets(self):
        """-> (page below, page on top, how far the top one is turned 0..1). Nothing turns: (None, page, 0)."""
        if not self.leaf:
            return None, self.page, 0.0
        a, step, f, _ = self.leaf
        b, f = (a + step) % PAGES, f * f * (3 - 2 * f)
        return (b, a, f) if step > 0 else (a, b, 1 - f)

    def reset(self):
        for t in self.things:
            (t.x, t.y), t.size = t.home, 1.0
        self.scroll = self.goal = 0.0
        self.chosen = self.on = self.glide = self.leaf = None
        self.page = 0

    def keep(self, t):
        """Never lost: the middle stays inside the area."""
        l, a, r, b = self.area
        t.x, t.y = min(r, max(l, t.x)), min(b, max(a, t.y))
