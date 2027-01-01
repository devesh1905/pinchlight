"""A page to practise look and pinch, and a board to play with gestures. Everything on it is invented: nothing is opened,
clicked or moved outside this window, no picture is saved.

  python -m pinchlight.practice               one hand
  python -m pinchlight.practice eyes          eyes and hand; also: old (our own eye model instead of BullsEye)

The camera goes on when Space or P is pressed. Keys: 1 one hand, 2 eyes and hand, P play board or ten picks, S skip,
R put everything back, Escape ends everything. Results (numbers only) go to the folder .pinchlight in your home folder.
"""
import json
import math
import random
import sys
import time
import tkinter as tk
from collections import deque
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import aim
from . import board
from . import calc
from . import glass
from . import modes
from . import window
from .gestures import WIDE, Flick, Gestures
from .known import Known
from .watch import Watch

BACK, INK, SOFT, MARK = window.LIGHT
OUT = window.OUT
WARM, HOT, GREEN = (255, 150, 30), (255, 105, 0), (30, 165, 80)
FLASH, SHAKE, HINT, AWAY, STAYS = .45, .4, 20, .7, 1.5      # seconds
OPEN = calc.I["open"]

BUTTONS = "Home", "Music", "Films", "Photos", "Recipes", "Weather", "Library"
TILES = [("Morning in the hills", 0), ("Night train", 1), ("Paper boats", 2), ("City from above", 3), ("The red kite", 4),
         ("Desert road", 5), ("Moon garden", 6), ("Rain on the lake", 7), ("Orange harvest", 8), ("First snow", 9)]
SONGS = ("Slow river", "Blue hour", "Paper lanterns", "Long way home", "Seven bridges", "Salt and wind", "Quiet engine", "First light",
         "Old radio", "Summer roof", "North star", "Last tram", "Green door", "Warm stones", "Lantern street", "Far harbour", "Small hours",
         "Cinnamon", "Open window", "Kites at noon", "Silver bridge", "After the rain", "Night garden", "Slow train south", "Two cups",
         "Yellow coat", "Winter sun", "Echo hill", "Paper moon", "Morning bread")
ROWS = "Shopping for the weekend", "Ideas for the garden", "Books to read"


# ---------- the page, in cm ----------

def place(screen):
    """-> size, left, top. Real sizes; only a small screen makes it smaller."""
    k = min(1, screen[0] / 31.5, screen[1] / 21)
    return k, (screen[0] - 29.5 * k) / 2, max(0, (screen[1] - 21.5 * k) / 2)


def corner(screen):
    """Where the live camera view goes: (left, top, right, bottom)."""
    k, x0, y0 = place(screen)
    return x0 + 20 * k, y0 + 14.5 * k, x0 + 29.5 * k, y0 + (14.5 + 9.5 * 9 / 16) * k


def chips(screen, play=False):
    """The buttons on top that change the way to control: [(key, name, rectangle)]."""
    k, x0, y0 = place(screen)
    names = [(m, m.name) for m in modes.MODES] + [("play", "")] + ([("reset", "Put back")] if play else [])
    out = [(key, n, (x0 + i * 5.95 * k, y0 + .3 * k, x0 + (i * 5.95 + 5.7) * k, y0 + 1.35 * k)) for i, (key, n) in enumerate(names)]
    return out + [(key, n, (x0 + x * k, y0 + .3 * k, x0 + (x + 2.75) * k, y0 + 1.35 * k)) for key, n, x in (("slower", "Slower", 23.8), ("faster", "Faster", 26.75))]


def table(screen):
    """The play board on this screen."""
    k, x0, y0 = place(screen)
    r = lambda a, b, c, d: (x0 + a * k, y0 + b * k, x0 + c * k, y0 + d * k)
    b = board.Board(screen, r(0, 2.7, 19.3, 16.2), r(20, 3.0, 29.5, 12.4), [n for n, _ in TILES], SONGS)
    for t in b.things:
        t.w, t.h = t.w * k, t.h * k
    return b


def layout(screen):
    """-> [(kind, name, (left, top, right, bottom))]."""
    k, x0, y0 = place(screen)
    out = []

    def add(kind, name, x, y, w, h):
        out.append((kind, name, (x0 + x * k, y0 + y * k, x0 + (x + w) * k, y0 + (y + h) * k)))
    for i, n in enumerate(BUTTONS):
        add("button", n, i * 26 / 6, 3.0, 3.5, 1.1)
    for i, (n, _) in enumerate(TILES):
        add("tile", n, i % 5 * 6, 5.0 + i // 5 * 4.6, 5.5, 4.0)
    for i, n in enumerate(ROWS):
        add("row", n, 0, 14.5 + i * 1.45, 19.3, 1.2)
    return out


def ten(things, rng):
    """Ten different ones, of every kind."""
    of = lambda kind, n: rng.sample([i for i, t in enumerate(things) if t[0] == kind], n)
    out = of("button", 3) + of("tile", 5) + of("row", 2)
    rng.shuffle(out)
    return out


# ---------- one run, no window ----------

class Run:
    """Ten picks. Looks and hands come in through `q` from any thread; everything else happens in `turn`.
    q takes ("look", time, features) and ("hand", time, h, more), as watch.py gives them."""

    speed, pinch = 1.0, .45

    def __init__(self, things, screen, known, way, order):
        self.things, self.screen, self.known, self.order = things, screen, known, list(order)
        self.targets = [t[2] for t in things]
        self.q, self.picks, self.now = deque(), [], None
        self.looks, self.opens = deque(maxlen=60), deque(maxlen=300)
        self.face = self.hand = self.pointed = None     # when last seen; where the hand points
        self.flash = self.shake = self.last_why = None  # (target, since) twice; why the last pinch was refused
        self.done, self.told = False, (0, -9.0)          # pinches refused, when last
        self.gap, self.trace = None, []                 # how open the fingers are; numbers of the whole run
        self.use(way)

    def use(self, way):
        """Eyes or hand. The name being asked for starts afresh."""
        self.place = None                               # of the hand in the picture
        self.way, self.pick, self.smooth, self.hold = way, aim.Pick(self.targets, self.screen, way, speed=self.speed), calc.Smooth(), None
        self.pick.ready.open = self.pinch
        self.looks.clear()
        if self.now and not self.flash:
            self.ask(self.t)

    def ask(self, t):
        w = self.order[len(self.picks)]
        self.t = self.busy = t
        self.now = dict(way=self.way, wanted=w, name=self.things[w][1], lit=None, held=None, tries=0, steps=0, seconds=None, wrong=0,
                        refused=0, miss_cm=None, right=False)
        self.asked, self.refused, self.pick.why = t, self.pick.refused, {}

    def turn(self, t):
        """Handle all that came in, up to now."""
        if self.now is None and not self.done:
            self.ask(t)
        self.t = t
        got = []
        while self.q:
            got.append(self.q.popleft())
        for kind, at, *v in sorted(got, key=lambda x: x[1]):
            if not self.done:
                (self._look if kind == "look" else self._hand)(at, *v)
        if self.shake and t - self.shake[1] > SHAKE:
            self.shake = None
        if self.flash and t - self.flash[1] > FLASH:
            self.flash = None
            if len(self.picks) == len(self.order):
                self.done, self.now = True, None
            else:
                self.ask(t)

    def _look(self, t, f):
        self.face = t
        self.opens.append(f[OPEN])
        if f[OPEN] < .55 * np.median(self.opens):       # a blink
            return
        p = self.known(f)
        self.looks.append((t, f, p))
        self.pick.look(self.smooth(p, t), t)
        self.trace.append(("eyes", round(t, 3), *(round(float(v), 2) for v in p), self.pick.lit))

    def _hand(self, t, h, more):
        if h is None or h[0] is None or not math.isfinite(h[0]):
            e, self.gap = self.pick.hand(None, None, None, t), None
        else:
            self.hand, self.gap = t, float(h[0])
            self.place = at = np.asarray(more[:42], float).reshape(21, 2)[[5, 9]].mean(0)
            e = self.pick.hand(h[0], h[2], at, t)
            self.trace.append(("hand", round(t, 3), round(float(h[0]), 3), round(float(h[2]), 4), e and e[0], sum(self.pick.why.values()),
                               *(round(float(v), 3) for v in at), self.pick.lit))
        if self.way == "hand":
            self.pointed = None if self.pick.point.home is None else self.pick.point.smooth.x
        if self.flash or t < self.asked:                # between two names nothing counts
            if e and e[0] == "hold":
                self.hold = None
            self.refused = self.pick.refused
            return
        n = self.now
        for k, v in self.pick.why.items():
            if v != (n.get("why") or {}).get(k, 0):
                self.last_why = k
        n["refused"], n["why"] = self.pick.refused - self.refused, dict(self.pick.why)
        if not e:
            return
        if e[0] == "hold":
            self.hold, n["tries"] = t, n["tries"] + 1
            if n["held"] is None:
                n["lit"], n["held"] = self.pick.light.lit, e[1]
        elif e[0] == "pick" and self.hold is not None:
            self._picked(e[1], t)
        elif e[0] == "drop":
            self.hold = None

    def _picked(self, k, t):
        n, since, self.hold = self.now, self.hold, None
        self.busy, n["steps"] = t, self.pick.moved
        if k != n["wanted"]:
            n["wrong"] += 1
            self.shake = k, self.t
            return
        n["right"], n["seconds"] = True, round(t - self.asked, 2)
        v = [x for x in self.looks if since - .6 <= x[0] <= since - .05]
        if len(v) >= 3:                                 # where the eyes were before the fingers moved
            r, mid = self.targets[k], aim.middle(self.targets[k])
            if r[2] - r[0] > 8:                             # a long row: nobody knows where along it the eyes were
                mid = float(np.median([x[2][0] for x in v])), mid[1]
            n["miss_cm"] = round(float(np.hypot(*(np.median([x[2] for x in v], 0) - mid))), 2)
            self.known.picked(np.median([x[1] for x in v], 0), mid)
        self._next(k)

    def _next(self, k):
        self.picks.append(self.now)
        self.flash = k, self.t

    def skip(self):
        if self.now and not self.flash:
            self._next(None)

    @property
    def hint(self):
        return bool(self.now) and not self.flash and self.t - self.busy > HINT

    @property
    def lit(self):
        """What glows, and is it held. Nothing while the face is turned away."""
        if self.flash or self.done or (self.way == "eyes" and self.t - self.pick.last_look > .5):
            return None, False
        return self.pick.lit, self.pick.held is not None

    SAY = {"too soon": "Hold your hand up a moment, then pinch", "size changed": "Hold your hand still, then pinch", "fingers moving": "Fingers open, then pinch",
           "not open": "Open thumb and finger wider, then pinch", "nothing lit": "Look at the thing until it lights up", "face not seen": "I do not see your eyes"}

    def missing(self, began):
        gone = lambda s: self.t - (s if s is not None else began + 1.5) > AWAY
        if self.now and self.now["refused"] > self.told[0]:
            self.told = self.now["refused"], self.t
        elif self.now and self.now["refused"] < self.told[0]:
            self.told = 0, -9.0
        return ("I do not see your face" if self.way == "eyes" and gone(self.face) else "Hold your hand up, in front of the camera" if gone(self.hand)
                else self.SAY.get(self.last_why, "") if self.t - self.told[1] < 1.5 else "")


def sums(picks):
    """The three numbers of a run."""
    s = [p["seconds"] for p in picks if p["right"]]
    return dict(asked=len(picks), right_first_pinch=sum(p["right"] and p["tries"] == 1 and p["steps"] == 0 for p in picks),
                right_after_small_move=sum(p["right"] and p["wrong"] == 0 and p["steps"] > 0 for p in picks),
                skipped=sum(not p["right"] for p in picks), wrong=sum(p["wrong"] for p in picks), refused=sum(p["refused"] for p in picks),
                typical_seconds=round(float(np.median(s)), 1) if s else None)


# ---------- the play board, no window ----------

class Play:
    """Pick, pull to scroll or change the page, grab, resize. q takes ("look", time, features) and ("hands", time, all hands, the leading one)."""

    def __init__(self, screen, known, mode):
        self.screen, self.known, self.board, self.chips = screen, known, table(screen), chips(screen, True)
        self.q, self.t, self.face, self.hand, self.gap = deque(), 0.0, None, None, None
        self.shown, self.count, self.trace = (None, -9.0), {}, []       # the gesture seen last, how often each, numbers
        self.lead, self.asked, self.points, self.place, self.flick, self.speed, self.pinch = None, None, {}, None, Flick(), 1.0, .45                              # a chip picked; per hand its place on the screen
        self.use(mode)

    def use(self, mode):
        self.mode, self.keys = mode, []
        self.pick, self.gest, self.smooth = aim.Pick([], self.screen, mode.way, True, self.speed), Gestures(("stop", "grab", "size")), calc.Smooth()
        self.pick.ready.open = self.pinch
        self.board.on = None
        self.points.clear()
        self.targets()

    def targets(self):
        new = self.board.targets() + [((("chip", key)), r) for key, _, r in self.chips]
        old, self.keys = self.keys, [k for k, _ in new]
        at = {k: i for i, k in enumerate(self.keys)}
        self.pick.aim_at([r for _, r in new], lambda i: at.get(old[i]) if i < len(old) else None)

    def turn(self, t):
        self.t = t
        got = []
        while self.q:
            got.append(self.q.popleft())
        for kind, at, *v in sorted(got, key=lambda x: x[1]):
            (self._look if kind == "look" else self._hands)(at, *v)
        if self.board.leaf and not self.pick.closed:
            self.board.fall()                           # the hand went away with a page in it
        if self.board.run(t):
            self.targets()

    def _look(self, t, f):
        if self.mode.eyes:
            self.face = t
            p = self.smooth(self.known(f), t)
            self.pick.look(p, t)
            self.trace.append(("eyes", round(t, 3), *(round(float(v), 2) for v in p)))

    def _hands(self, t, found, one):
        self.hand, self.gap = (t, one["ratio"]) if one else (self.hand, None)
        self.lead = self.gest.lead = one["id"] if one else None
        for h in found:
            if h["id"] not in self.points:
                self.points[h["id"]] = [aim.Point(self.screen), None, t]
            p = self.points[h["id"]]
            p[1:] = p[0](h["at"], t), t
        self.points = {k: p for k, p in self.points.items() if t - p[2] < .5}
        if one:
            self.place = one["at"]
        lit = self.pick.before(t)
        e = self.flick(one, t, self.pick.closed or self.gest.now is not None or bool(one and self.gest.fist(one["id"])))
        if e:
            self.pick.flicked(t)
            self.show(self.board.event(e), t, True)
        for e in self.gest(found, t):
            name = self.board.event(e, self.keys[lit] if lit is not None else None)
            if name:
                self.show(name, t, e[0] not in ("move", "shift") and e != ("size", 1.0) or name != self.shown[0])
        for h in found:                                 # numbers only: also what was tried and not understood
            g, tip = self.gest.hands[h["id"]], np.asarray(h["points"], float)[[4, 8, 12, 16, 20], :2] / WIDE
            out = int(((tip < 0) | (tip > (1, .5625))).any(1).sum())        # fingertips outside the picture
            self.trace.append(("hand", round(t, 3), h["id"], round(float(h["ratio"]), 3), round(float(h["size"]), 3),
                               *(round(float(v), 3) for v in h["at"]), g.f, g.raw, out, self.gest.now, lit, *(round(float(v), 3) for v in tip[1:4].mean(0))))
        if self.gest.busy or (one and self.gest.fist(one["id"])):
            self.pick.let_go()
        else:
            e = self.pick.hand(one["ratio"], one["size"], one["at"], t) if one else self.pick.hand(None, None, None, t)
            if e and e[0] == "pick":
                kind, k = self.keys[e[1]]
                if k == "reset":
                    self.board.reset()
                elif kind == "chip":
                    self.asked = k
                else:
                    self.show(self.board.pick((kind, k)), t, True)
            elif e and e[0] in ("pull", "let go"):
                if name := self.board.event(e):
                    self.show(name, t, False)
        self.targets()

    def show(self, name, t, new):
        if (new and name != self.shown[0]) or t - self.shown[1] > .3:
            self.count[name] = self.count.get(name, 0) + 1
            self.trace.append(("gesture", round(t, 3), name))
        self.shown = name, t

    @property
    def lit(self):
        if self.board.on or (self.mode.eyes and self.t - self.pick.last_look > .5):
            return None, False
        return self.pick.lit, self.pick.closed

    def missing(self, began):
        gone = lambda s: self.t - (s if s is not None else began + 1.5) > AWAY
        return "I do not see your face" if self.mode.eyes and gone(self.face) else "Hold your hand up, in front of the camera" if gone(self.hand) else ""


# ---------- drawing ----------

def font(px, bold=False):
    try:
        return ImageFont.truetype("seguisb.ttf" if bold else "segoeui.ttf", round(px))
    except OSError:
        return ImageFont.load_default(round(px))


SKIES = ["#f4c98b #6f9a7c", "#26345c #11182e", "#9fd3e6 #3f86a8", "#c9d4df #5c6f86", "#bfe3f2 #7fb069",
         "#f6d5a0 #c98146", "#3b2f63 #1d3a3a", "#a9bcc9 #4d6f80", "#fbe2ae #d9822b", "#dfeaf2 #a9bfce"]


def scene(n, w, h):
    """A little invented landscape: sky, a sun or moon, two hills."""
    a, b = SKIES[n].split()
    rng = random.Random(n)
    im = Image.new("RGB", (w, h), a)
    d = ImageDraw.Draw(im)
    r, x, y = h * rng.uniform(.13, .2), w * rng.uniform(.2, .8), h * rng.uniform(.25, .4)
    d.ellipse((x - r, y - r, x + r, y + r), fill="#e8503a" if n == 4 else "#fdf6e0")
    far = Image.blend(Image.new("RGB", (1, 1), a), Image.new("RGB", (1, 1), b), .55).getpixel((0, 0))
    for color, base in ((far, .62), (b, .8)):
        p, q = rng.uniform(0, 6), rng.uniform(4, 7)
        d.polygon([(0, h)] + [(i, h * (base + .09 * math.sin(p + q * i / w))) for i in range(w + 1)] + [(w, h)], fill=color)
    return im


def draw_thing(kind, name, w, h, cm):
    """One button, tile or row as a picture with round corners, drawn double and made smaller so edges are smooth."""
    W, H, u = 2 * w, 2 * h, 2 * cm
    im = Image.new("RGB", (W, H), "#ffffff")
    d = ImageDraw.Draw(im)
    if kind == "button":
        d.text((W / 2, H / 2), name, font=font(.42 * u), fill=INK, anchor="mm")
    elif kind == "row":
        d.ellipse((.4 * u, H / 2 - .22 * u, .84 * u, H / 2 + .22 * u), outline="#9aa5af", width=max(2, round(.05 * u)))
        d.text((1.25 * u, H / 2), name, font=font(.42 * u), fill=INK, anchor="lm")
    else:
        im.paste(scene(dict(TILES)[name], W, round(H * .77)), (0, 0))
        d.text((.25 * u, H * .885), name, font=font(.38 * u), fill=INK, anchor="lm")
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, W - 1, H - 1), .22 * u, fill=255)
    im.putalpha(mask)
    return im.resize((w, h), Image.LANCZOS)


BONES = [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10), (10, 11), (11, 12), (9, 13), (13, 14), (14, 15), (15, 16),
         (13, 17), (0, 17), (17, 18), (18, 19), (19, 20)]
EYES = (468, 469), (473, 474)       # iris middle and rim


def live(img, found, face, size, held=False):
    """The camera picture as a mirror, with dots on the hands and the face. For the screen only."""
    w, h = size
    im = img.resize(size, Image.BILINEAR).transpose(Image.FLIP_LEFT_RIGHT)
    d = ImageDraw.Draw(im)
    at = lambda p: [(float((1 - x) * w), float(y * w)) for x, y in np.asarray(p)[:, :2]]
    ball = lambda p, r, color: d.ellipse((p[0] - r, p[1] - r, p[0] + r, p[1] + r), fill=color)
    if face is not None:
        p = at(face)
        for q in p[:468:2]:
            d.rectangle((q[0], q[1], q[0] + 1, q[1] + 1), fill=(150, 225, 255))
        for a, b in EYES if len(p) > 474 else ():
            r = max(3, math.dist(p[a], p[b]))
            d.ellipse((p[a][0] - r, p[a][1] - r, p[a][0] + r, p[a][1] + r), outline=(255, 60, 60), width=2)
    for points, leads in found:
        p, color = at(points), WARM if leads else (190, 195, 200)
        for a, b in BONES:
            d.line((*p[a], *p[b]), fill=color, width=2)
        for i, q in enumerate(p):
            ball(q, 6 if leads and i in (4, 8) else 3, (GREEN if held else (255, 255, 255)) if leads and i in (4, 8) else color)
        if leads:
            d.line((*p[4], *p[8]), fill=GREEN if held else (255, 255, 255), width=2)
    return im


class App(window.App):
    """The window. quiet: never shown, never takes the keyboard (tests)."""

    def __init__(self, mode=modes.MODES[0], source=None, quiet=False, out=None, seed=None, sharp=False):
        super().__init__([], source)
        self.root.withdraw()
        self.quiet, self.mode, self.out, self.rng = quiet, mode, Path(out or OUT), random.Random(seed)
        self.save = out is not None or source is None
        self.root.title("Pinchlight: practice")
        for k in ("1", "2", "e", "h", "E", "H", "<Tab>"):
            self.root.bind(k, lambda e, k=k.strip("<>"): self.use(modes.key(self.mode, k)))
        for k in "sS":
            self.root.bind(k, lambda e: isinstance(self.turn, Run) and self.turn.skip())
        for k in "rR":
            self.root.bind(k, lambda e: isinstance(self.turn, Play) and self.turn.board.reset())
        for k, by in (("minus", -1), ("KP_Subtract", -1), ("plus", 1), ("equal", 1), ("KP_Add", 1)):
            self.root.bind(f"<{k}>", lambda e, by=by: self.faster(by))
        for k in "pP":
            self.root.bind(k, lambda e: self.other())
        self.px = self.W / self.cm[0]                   # picture points per cm
        self.things, self.chips = layout(self.cm), chips(self.cm)
        self.known, self.model = None, "ours"
        if sharp:
            try:
                from . import bullseye
                self.known, self.model = bullseye.Sharp(self.cm, self.out, self.save), "BullsEye"
            except Exception as e:                          # not downloaded, no graphics chip, eyes not learned yet
                print("BullsEye is not used:", e)
        self.known = self.known or Known(self.cm, self.out, self.save)
        self.turn, self.runs, self.play, self.on_card, self.feel = None, [], False, False, modes.Feel(self.out if self.save else None)
        self.file = self.out / f"practice-{datetime.now():%Y%m%d-%H%M%S}.json"
        self.holder = tk.Frame(self.root, width=self.W, height=self.H, bg="")         # OpenGL draws in here
        self.holder.bind("<Button-1>", lambda e: self.click(e.x / self.px, e.y / self.px))
        self.gl, self.has = None, {}                    # has: size of each uploaded picture; for texts also what it says

    # -- window --
    def full(self, on):
        if not self.quiet:
            self.root.deiconify()                       # hidden since the start; full screen needs a shown window
            return super().full(on)
        self.root.geometry(f"{self.W}x{self.H}")         # stays hidden: even an invisible window would take the keyboard
        self.root.update()

    def use(self, mode):
        if mode is None:
            return
        if mode.eyes and not getattr(self.known, "ready", True):
            self.root.title(f"Pinchlight: {modes.TEACH}")
            return
        self.mode, self.said = mode, None
        if self.watch:
            self.watch.no_eyes = not mode.eyes
        if isinstance(self.turn, Play):
            self.turn.use(mode)
        elif self.turn and not self.turn.done and self.turn.way != mode.way:
            self.turn.use(mode.way)

    def other(self):
        """P: on a card, start the play board; while running, change between it and the ten picks."""
        if self.on_card:
            self.play = self.space = True
        elif self.turn:
            self.play, self.change = not self.play, True

    def faster(self, by):
        """How far the glass and the lists go with the hand. Kept for the next time."""
        self.feel.change(by)
        if self.turn:
            self.tune(self.turn)

    def tune(self, r):
        r.speed = self.feel.speed
        r.pick.speed(r.speed)
        r.pinch = r.pick.ready.open = self.feel.pinch           # chosen in the settings of Pinchlight
        if isinstance(r, Play):
            r.board.speed = r.speed

    def act(self, key):
        """A chip was picked, by hand or with the mouse."""
        if key == "play":
            self.other()
        elif key in ("slower", "faster"):
            self.faster(1 if key == "faster" else -1)
        else:
            self.use(key)

    def click(self, x, y):
        for key, _, r in chips(self.cm, isinstance(self.turn, Play)):
            if self.turn and aim.away((x, y), r) == 0:
                self.turn.board.reset() if key == "reset" else self.act(key)

    def card(self, title, body, foot):
        """body may be a function, so that the keys change it. -> True on Space."""
        self.holder.place_forget()
        self.full(True)
        if not self.quiet:
            self.root.focus_force()
        self.root.configure(cursor="")
        self.space, self.said, self.on_card, end = False, None, True, time.perf_counter() + .2

        def ready():
            s = body() if callable(body) else body
            if s != self.said:
                self.said = s
                self.c.delete("all")
                self.text(.17, title, 30)
                self.text(.48, s, 19, SOFT)
                self.text(.82, foot, 17, MARK)
                self.c.update_idletasks()
            return self.space
        try:
            while not self.wait(.05, ready):
                if self.source and time.perf_counter() > end:
                    return True
        finally:
            self.on_card = False
        return True

    # -- pictures --
    def paint(self, name, im):
        self.gl.picture(name, im)
        self.has[name] = im.size

    def pictures(self):
        """Once: OpenGL, and every picture that stays the same."""
        if self.gl:
            return
        self.gl = glass.Glass(None if self.quiet else self.holder.winfo_id(), (self.W, self.H))
        for kind, name, r in self.things:
            self.paint(name, draw_thing(kind, name, *(round((r[i + 2] - r[i]) * self.px) for i in (0, 1)), self.px))
        for n in SONGS:
            l, t, r, _ = table(self.cm).listing
            self.paint("song " + n, draw_thing("row", n, round((r - l) * self.px), round(board.Board.ROW * .85 * self.px), self.px))
        l, t, r, b = table(self.cm).area
        w, h, e = round((r - l + .6) * self.px), round((b - t + .4) * self.px), .25 * self.px
        im = Image.new("RGBA", (w, h), (250, 250, 248, 0))              # a page of the book, a little darker at the fold
        ImageDraw.Draw(im).rounded_rectangle((0, 0, w - 1, h - 1), e, fill=(250, 250, 248, 255))
        fold = 1 - .13 * np.exp(-np.arange(w) / (.5 * self.px))
        a = np.asarray(im).astype(float)
        a[..., :3] *= fold[None, :, None]
        self.paint("sheet", Image.fromarray(a.astype(np.uint8), "RGBA"))
        for n, a in (("dark", np.linspace(.35, 1, w)), ("cast", np.linspace(1, 0, w) ** 2)):       # shade on the turning page, and its shadow
            self.paint(n, Image.fromarray(np.dstack([np.zeros((h, w, 3)), np.repeat(a[None] * 90, h, 0) * (np.asarray(im)[..., 3] > 127)]).astype(np.uint8), "RGBA"))
        s = round(.4 * self.px)
        for n, color in (("dot", (90, 100, 110)), ("dot held", HOT), ("dot right", GREEN)):
            im = Image.new("RGBA", (4 * s, 4 * s), color + (0,))
            ImageDraw.Draw(im).ellipse((4, 4, 4 * s - 5, 4 * s - 5), fill=color + (255,))
            self.paint(n, im.resize((s, s), Image.LANCZOS))

    def plate(self, name, says, w, h, on, small=""):
        """A chip or hint: a rounded plate with a word or two, drawn again only when it changes."""
        want = says, small, on
        if self.has.get(name + "?") != want:
            self.has[name + "?"] = want
            im = Image.new("RGBA", (2 * w, 2 * h), (255, 255, 255, 0))
            d, u = ImageDraw.Draw(im), 2 * self.px
            d.rounded_rectangle((2, 2, 2 * w - 3, 2 * h - 3), .3 * u, fill=(38, 46, 54, 255) if on else (255, 255, 255, 235))
            ink = "#ffffff" if on else INK
            if small:
                d.text((w, h * .72), says, font=font(min(.36, 1.7 * w / self.px / len(says)) * u, True), fill=ink, anchor="mm")
                d.text((w, h * 1.36), small, font=font(.29 * u), fill="#d6dde3" if on else SOFT, anchor="mm")
            else:
                d.text((w, h), says, font=font(.38 * u, on), fill=ink, anchor="mm")
            self.paint(name, im.resize((w, h), Image.LANCZOS))

    def say(self, out, name, s, x, y, cm=.5, color=INK, anchor="m", bold=False):
        """A line of text into the list of sprites. anchor: l, m or r of x (cm)."""
        if not s:
            return
        if self.has.get(name + "?") != (s, color):
            self.has[name + "?"] = s, color
            f = font(cm * self.px, bold)
            l, t, r, b = f.getbbox(s, anchor="ls")
            im = Image.new("RGBA", (int(r - l) + 6, round(cm * self.px * 1.7)), color + "00")
            ImageDraw.Draw(im).text((3 - l, round(cm * self.px * 1.2)), s, font=f, fill=color, anchor="ls")
            self.paint(name, im)
        w = self.has[name][0]
        out.append((name, x * self.px + {"l": w / 2, "m": 0, "r": -w / 2}[anchor], y * self.px, 1.0, 1.0))

    def middle(self, r):
        return (r[0] + r[2]) / 2 * self.px, (r[1] + r[3]) / 2 * self.px, (r[2] - r[0]) * self.px, (r[3] - r[1]) * self.px

    def glow(self, out, r, color, strong):
        x, y, w, h = self.middle(r)
        out.append(("glow", x, y, w, h, .22 * self.px, color, strong))

    def draw(self, r, t, began):
        """One picture of the page: things, words, the live view, and the glass on top."""
        out, held = [], r.lit[1]
        for key, name, box in chips(self.cm, self.play):
            x, y, w, h = self.middle(box)
            n = f"chip {name}"
            says = f"Faster  ({self.feel.step + 1})" if key == "faster" else name or ("Ten picks" if self.play else "Play board")
            self.plate(n, says, round(w), round(h), key == self.mode)
            out.append((n, x, y, 1.0, 1.0))
        (self.draw_board if self.play else self.draw_picks)(out, r, t)
        k, x0, y0 = place(self.cm)
        self.say(out, "below", r.missing(began), x0 + 9.7 * k, y0 + 20.4 * k, .5, MARK)
        self.look_in(out, held or t - getattr(r, "shown", (0, -9.0))[1] < .3 or bool(getattr(r, "flash", None)), t)
        if r.gap is not None and r.hand is not None and r.t - r.hand < .4:
            n = "dot held" if held else "dot right" if getattr(r, "flash", None) else "dot"
            g = .2 + min(1, max(0, r.gap)) * .7
            out += [(n, (x0 + (1.2 + d * g) * k) * self.px, (y0 + 20.4 * k) * self.px, 1.0, 1.0) for d in (-1, 1)]
        glasses = self.cursors(r, t, held)
        self.edge(out, r)
        self.gl.frame(out, glasses, back=self.back, t=t - began)

    def draw_picks(self, out, r, t):
        k, held = r.lit
        right = r.flash[0] if r.flash else None
        if right is not None:
            self.glow(out, self.things[right][2], GREEN, 1.0)
        elif k is not None:
            self.glow(out, self.things[k][2], HOT if held else WARM, .9 if held else .45)
        for i, (_, name, box) in enumerate(self.things):
            x, y, _, _ = self.middle(box)
            off = 0
            if r.shake and r.shake[0] == i:
                s = min(1, max(0, (t - r.shake[1]) / SHAKE))
                off = .16 * self.px * math.sin(s * 6 * math.pi) * (1 - s)
            out.append((name, x + off, y, .97 if held and i == k else 1.0, 1.0))
        s, x0, y0 = place(self.cm)
        if r.now:
            self.say(out, "ask", f"Pick: {r.now['name']}", x0 + 14.75 * s, y0 + 2.2 * s, .85, INK, "m", True)
            self.say(out, "count", f"{min(len(r.picks) + (not r.flash), len(r.order))} of {len(r.order)}", x0, y0 + 2.2 * s, .45, SOFT, "l")
        self.say(out, "on", "Camera on", x0 + 29.5 * s, y0 + 2.2 * s, .45, INK, "r")
        self.say(out, "hint", "S: skip this one" if r.hint else "", x0 + 19.3 * s, y0 + 19.3 * s, .42, SOFT, "r")

    def draw_board(self, out, r, t):
        b, (k, held) = r.board, r.lit
        lit = r.keys[k] if k is not None else None
        rects = dict(b.targets())
        under, over, f = b.sheets
        l, top, right, low = b.area
        mx, my, w, _ = self.middle((l - .3, top - .2, right + .3, low + .2))
        edge, leaf = (l - .3) * self.px, [] if f <= 0 else [((l - .3) * self.px, my, w, min(f, .995) * math.pi / 2)]
        if leaf:                                                # the page below, then the shadow of the one that turns
            out.append(("sheet", mx, my, 1.0, 1.0))
            out += [(th.name, *self.middle(th.rect)[:2], th.size, 1.0) for th in b.things if th.page == under]
            out.append(("cast", edge + w / 2, my, 1.0, 1 - f))
        out.append(("sheet", mx, my, 1.0, 1.0, *leaf))
        if b.on:
            self.glow(out, b.on.rect, HOT, .9)
        elif lit:
            self.glow(out, r.pick.targets[k], HOT if held else WARM, .9 if held else .45)
        for th in b.things:
            if th.page == over:
                x, y, _, _ = self.middle(th.rect)
                if b.chosen == ("thing", th.name) and not leaf:
                    self.glow(out, th.rect, GREEN, .5)
                out.append((th.name, x, y, th.size * (.98 if b.on is th else 1.0), 1.0, *leaf))
        if leaf:
            out.append(("dark", mx, my, 1.0, math.sin(f * math.pi / 2), *leaf))
        l, top, right, low = b.listing
        for i, n in enumerate(b.rows):
            y = top + i * b.ROW - b.scroll
            seen = min(1, max(0, 1 + (y - top) / .9)) * min(1, max(0, 1 + (low - y - b.ROW * .85) / .9))
            if seen > 0:
                box = l, y, right, y + b.ROW * .85
                if b.chosen == ("row", n) and ("row", n) in rects:
                    self.glow(out, box, GREEN, .5)
                x, y, _, _ = self.middle(box)
                out.append(("song " + n, x, y, 1.0, seen))
        s, x0, y0 = place(self.cm)
        self.say(out, "page", f"Page {b.page + 1} of {board.PAGES}", x0, y0 + 2.2 * s, .5, SOFT, "l")
        self.say(out, "on", "Camera on", x0 + 29.5 * s, y0 + 2.2 * s, .45, INK, "r")
        for i, (name, hand, does) in enumerate(modes.GESTURES):
            box = x0 + i * 3.9 * s, y0 + 17.2 * s, x0 + (i * 3.9 + 3.7) * s, y0 + 18.8 * s
            x, y, w, h = self.middle(box)
            self.plate("does " + name, hand, round(w), round(h), r.shown[0] == name and t - r.shown[1] < .7, does)
            out.append(("does " + name, x, y, 1.0, 1.0))

    def look_in(self, out, held, t):
        """The live view, at most 15 times a second."""
        l, top, r, low = corner(self.cm)
        x, y, w, h = self.middle((l, top, r, low))
        v = self.watch.view if self.watch else None
        if "live" not in self.has:
            self.paint("live", Image.new("RGB", (round(w), round(h)), "#dfe3e6"))
        if v is not None and v is not self.seen[0] and t - self.seen[1] > .06:
            self.seen = v, t
            self.paint("live", live(*v, self.watch.face_points if self.mode.eyes else None, (round(w), round(h)), held))
        out.append(("live", x, y, 1.0, 1.0))

    # -- the glass --
    def cursors(self, r, t, held):
        """The glass is a circle on its way with the hand or the eyes. On something it grows a little, a pinch makes it smaller.
        When the hand is lost it stays a moment, pale, where it was: there it goes on."""
        playing, rects, (k, _) = isinstance(r, Play), r.pick.targets, r.lit
        gone = 9 if r.hand is None else r.t - r.hand
        at = None
        if playing and r.board.on:
            at = aim.middle(r.board.on.rect)
        elif gone < STAYS:
            if not r.mode.eyes:
                at = r.pick.point.smooth.x if r.pick.point.home is not None else None
            elif k is not None and not r.pick.cursor.hand:              # the eyes have it: in the middle, or along a wide row
                l, _, right, _ = rects[k]
                x, y = aim.middle(rects[k])
                at = (x if right - l < 8 or r.pick.cursor.at is None else min(right - 1, max(l + 1, r.pick.cursor.at[0]))), y
            elif r.pick.cursor.hand:
                at = r.pick.cursor.at
        on = at is not None and k is not None and aim.away(at, rects[k]) < .45
        down = held or (playing and r.board.on is not None)
        size = (1.6 if on or down else 1.25) * self.feel.cursor * self.px
        out = [self.follow[0](None if at is None else (at[0] * self.px, at[1] * self.px, size), t, down)]
        out[0].tint = (*HOT, .5) if down else (*WARM, .22 if on else 0.0)
        if gone > .3:
            out[0].strength *= .45
        second = None
        if playing and r.gest.now == "size" and len(r.points) == 2:
            second = next((p[1] for i, p in r.points.items() if i != r.lead), None)
        out.append(self.follow[1](None if second is None else tuple(v * self.px for v in second), t, playing and r.gest.now == "size"))
        return [s for s in out if s.strength > .01]

    WAY = {"up": "↑  hand a little higher", "down": "↓  hand a little lower", "left": "←  hand more to the left", "right": "hand more to the right  →"}

    def edge(self, out, r):
        """Words beside the glass when the hand is about to leave the camera picture, or just has."""
        way = aim.leaving(r.place) if r.place is not None and r.hand is not None and r.t - r.hand < STAYS else None
        x = self.follow[0].goal
        if way and x:
            w, h = 5.6 * self.px, .95 * self.px
            self.plate("edge", self.WAY[way], round(w), round(h), True)
            y = x[1] + 1.5 * self.px if x[1] < self.H - 3 * self.px else x[1] - 1.5 * self.px
            out.append(("edge", min(self.W - w / 2, max(w / 2, x[0])), y, 1.0, 1.0))

    # -- running --
    def begin(self):
        self.change = False
        self.turn = Play(self.cm, self.known, self.mode) if self.play else Run(self.things, self.cm, self.known, self.mode.way, ten(self.things, self.rng))
        if not self.play:
            self.turn.mode = self.mode
        self.tune(self.turn)
        self.follow = [glass.Follow(1.25 * self.px), glass.Follow(1.0 * self.px)]
        return self.turn

    def end_run(self, load, why):
        r, self.turn = self.turn, None
        if isinstance(r, Play):
            m = dict(play=True, mode=r.mode.name, gestures=r.count, load=load)
        else:
            m = dict(sums(r.picks), model=self.model, picks=r.picks, unfinished=r.now, load=load)
        self.runs.append(dict(m, **({"ended": why} if why else {})))
        self.write(r.trace)

    def go(self):
        """Camera on, ten picks or the play board, camera off."""
        load = why = None
        self.c.delete("all")
        self.text(.5, "One moment, the camera is starting.", 20, SOFT)
        self.root.update()
        self.pictures()
        self.back, self.seen = tuple(v // 257 for v in self.root.winfo_rgb(BACK)), (None, 0.0)
        r = self.begin()

        def hands(found, one, t):
            r = self.turn
            if isinstance(r, Play):
                r.q.append(("hands", t, [dict(h) for h in found], one and dict(one)))
            elif r:
                r.q.append(("hand", t, one and (one["ratio"], one["space"], one["size"]), one and np.array(one["more"])))
        try:
            self.watch = Watch(source=self.source, gaze=getattr(self.known, "see", None), show=True)
            self.watch.no_eyes, self.watch.on_hands = not self.mode.eyes, hands
            self.watch.start()
            if not self.wait(12, lambda: self.watch.frames > 0):
                raise RuntimeError("no picture within 12 seconds")
            if not self.quiet:
                self.holder.place(x=0, y=0, relwidth=1, relheight=1)
                self.root.update()
            began, last = time.perf_counter(), 0.0
            while not getattr(r, "done", False):
                new = [x for x in list(self.watch.looks) if x[0] > last]
                if new:
                    last = new[-1][0]
                    r.q.extend(("look", x[0], x[1]) for x in new)
                t = time.perf_counter()
                r.turn(t)
                if isinstance(r, Play) and r.asked:
                    asked, r.asked = r.asked, None
                    self.act(asked)
                if self.change:
                    self.end_run(None, None)
                    r, began = self.begin(), t
                    continue
                r.mode = self.mode
                self.draw(r, t, began)
                self.wait(max(.001, .013 - (time.perf_counter() - t)))       # about 70 pictures a second at most
        except Exception as e:
            why = "stopped" if isinstance(e, window.Stop) else str(e)
            raise
        finally:
            w, self.watch = self.watch, None
            if w and w.running:
                load = w.stop()
            self.seen = None, 0.0
            if self.gl and "live" in self.has:                      # no camera picture stays anywhere
                self.paint("live", Image.new("RGB", self.has["live"], "#dfe3e6"))
            self.end_run(load, why)
        return self.runs[-1]

    def write(self, trace=()):
        if self.save:
            self.out.mkdir(parents=True, exist_ok=True)
            self.file.write_text(json.dumps(dict(when=datetime.now().isoformat(timespec="seconds"), screen_cm=self.cm, runs=self.runs)))
            if trace:                                       # numbers: where the look was, how open the fingers were
                self.file.with_name(f"trace-{self.file.stem[9:]}-{len(self.runs)}.json").write_text(json.dumps(trace))

    def hello(self):
        how = ("Look at a thing. The glass goes round it. Is it on the wrong thing? Move your open hand a little:\n"
               "the glass goes with it. Touch thumb and first finger together, short, to pick." if self.mode.eyes else
               "Hold your hand up and move the glass circle. Touch thumb and first finger together, short, to pick.\nYour eyes are not used.")
        ways = "\n".join(f"{'▸ ' if m == self.mode else '    '}{i}   {m.name}" for i, m in enumerate(modes.MODES, 1))
        return f"{ways}\n\n{how}\n\nNothing here is real, so nothing can go wrong. No picture is saved."

    def result(self, m):
        if m.get("play"):
            does = {g[0]: g[1] for g in modes.GESTURES}
            return "Seen: " + (", ".join(f"{does[k]} {v}" for k, v in m["gestures"].items()) or "no gesture") + "\n\nThe camera is off."
        n = m["asked"]
        s = f"Right at the first pinch: {m['right_first_pinch']} of {n}\n"
        if any(p["way"] == "eyes" for p in m["picks"]):
            s += f"Right after the small move: {m['right_after_small_move']} more\n"
        return s + (f"Typical time for one: {m['typical_seconds']:.1f} seconds" if m["typical_seconds"] is not None else "") + "\n\nThe camera is off."

    def run(self, board=False):
        """-> the runs. The window stays until close(). board: the first start opens the play board."""
        self.over = False
        keys = "Space: ten picks.     P: play board.     1 or 2: the way to control.     Esc: end."
        try:
            if board:
                self.card("Scroll and change pages",
                          "Turn the page:  open hand, flick it to the side with the wrist, as at a book.\n"
                          "Or pinch, move the hand sideways, let go: the page comes along.\n\n"
                          "Scroll:  pinch, keep the fingers closed, move the hand up or down, let go.\n\n"
                          "Glass too slow or too quick:  keys + and -, or the buttons at the top right.\n\n"
                          "Nothing here is real, so nothing can go wrong. No picture is saved.",
                          "Space: start.     Esc: end.\nThe camera goes on when you start.")
                self.play = True
            else:
                self.card("Pinchlight", self.hello, keys + "\nThe camera goes on when you start.")
            while True:
                try:
                    m = self.go()
                except window.Stop:
                    raise
                except Exception as e:
                    print("stopped:", e)
                    self.play = False
                    self.card("The camera stopped", "Maybe another program is using it, or it is covered or unplugged.\n\nThe camera is off.", keys)
                else:
                    self.play = False
                    self.card("Done", self.result(m), keys + "\nThe camera goes on when you start.")
                if self.source:
                    break
        except window.Stop:
            pass
        return self.runs

    def close(self):
        if self.watch:
            self.watch.stop()
        if self.gl:
            self.gl.close()
        self.root.destroy()


if __name__ == "__main__":
    words = sys.argv[1:]
    if set(words) - {"eyes", "hand", "old", "board"}:
        sys.exit("choose eyes or hand, old, board")
    a = App(modes.find("eyes" if "eyes" in words else "hand"), sharp="eyes" in words and "old" not in words)
    try:
        a.run("board" in words)
    finally:
        a.close()
    if a.runs:
        print("camera off, results in", a.file)
