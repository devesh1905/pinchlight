"""Up to two hands in a camera picture, each with a number that stays with it. Pictures are dropped at once."""
import copy
import math
from collections import deque

import numpy as np

from . import track

KNUCKLES = [5, 9]        # these stay put while fingers bend, so they tell where the hand is


class One:
    """One followed hand. Uses track.Hand's way of following, with the models it already loaded."""

    def __init__(self, base, box):
        self.hand, self.id, self.was = copy.copy(base), None, deque(maxlen=5)
        self.hand.box = box

    def see(self, img):
        r = self.hand(img)
        if r is None:
            return False
        self.ratio, self.space, self.size = r
        self.points = self.hand.last
        self.palm = self.points[track.PALM, :2].mean(0) / img.size[0]
        return True

    def expect(self, pictures=1):
        """Where the palm should be now if it went on as before."""
        a, b = self.was[0], self.was[-1]
        return b + (b - a) / max(1, len(self.was) - 1) * min(pictures, 6)

    def out(self, w):
        return dict(id=self.id, points=self.points, ratio=self.ratio, space=self.space, size=self.size, more=self.hand.more,
                    at=tuple(float(v) for v in self.points[KNUCKLES, :2].mean(0) / w))


def same(a, b):
    """Both landed on one hand."""
    return math.dist(a.palm, b.palm) < .4 * max(a.size, b.size)


class Hands:
    EVERY = 6            # look for new hands at most every so many pictures
    KEEP = 30            # a hand found again within so many pictures, near where it went, keeps its number

    def __init__(self, base=None):
        self.base = base or track.Hand()
        self.now, self.gone, self.n, self.t_find, self.next = [], [], 0, -99, 1

    def __call__(self, img):
        """-> list of 0 to 2 dicts: id, points (21x3, picture pixels), ratio, size and at (picture widths)."""
        self.n += 1
        here = []
        for h in self.now:
            here.append(h) if h.see(img) else self.lose(h)
        if len(here) == 2 and same(*here):
            off = [math.dist(h.palm, h.expect()) for h in here]
            self.lose(here.pop(int(off[1] >= off[0])))          # the one that jumped is wrong
        if len(here) < 2 and self.n - self.t_find >= self.EVERY:
            self.t_find = self.n
            for box in self.palms(img):
                if len(here) == 2:
                    break
                if any(math.dist(box[0], h.hand.box[0]) < .25 * h.hand.box[1] for h in here):
                    continue
                h = One(self.base, box)
                if h.see(img) and not any(same(h, o) for o in here):
                    self.name(h)
                    here.append(h)
        for h in here:
            h.was.append(h.palm)
        self.now = here
        self.gone = [g for g in self.gone if self.n - g[1] <= self.KEEP]
        return [h.out(img.size[0]) for h in here]

    def lose(self, h):
        self.gone.append((h, self.n))

    def name(self, h):
        """The number of a hand lost a moment ago near here, else a new one."""
        near = [(math.dist(h.palm, g.expect(self.n - n + 1)), i) for i, (g, n) in enumerate(self.gone)]
        if near and min(near)[0] < 2 * h.size:
            h.id = self.gone.pop(min(near)[1])[0].id
        else:
            h.id, self.next = self.next, self.next + 1

    def palms(self, img):
        """Boxes round the clearest palms, best first."""
        w, h = img.size
        m = max(w, h)
        x, back = track.cut(img, (w / 2, h / 2), m, 0, 192, 1 / 255, 0)
        raw, score = self.base.find(x)
        score, mid, out = score.reshape(-1).copy(), raw.reshape(len(self.base.grid), -1)[:, :2] / 192 + self.base.grid, []
        for _ in range(3):
            got = track.best(raw, score, self.base.grid, 192, .5)
            if got is None:
                break
            v = got[0]
            score[np.hypot(*(mid - v[:2]).T) < max(v[2:4]) * .5] = -99
            p = back(v[[0, 1, 4, 5, 8, 9]].reshape(3, 2) * 192)
            d, size = p[2] - p[1], max(v[2:4]) * m
            a = math.atan2(d[0], -d[1])
            out.append((p[0] + np.array([math.sin(a), -math.cos(a)]) * size * .5, size * 2.6, a))
        return out
