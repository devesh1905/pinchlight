"""The settings: opens beside the icon at the clock, closes with a click elsewhere or Esc.

  p = Panel(act)          act(what, value): ("look", "glass"), ("way", "eyes"), ("speed", 4), ("pinch", 2), ("cursor", 3), ("real", False), ("start", None), ("stop", None), ("quit", None)
  p.set(on=True, look="glass", way="hand", step=3, pinch=2, cursor=3)
  keys: Tab from group to group, arrows choose, Space or Enter presses, Esc closes
  p.open(spot)            spot: the icon's left, top, right, bottom; None: under the bar
  wait = p.tick()
"""
import ctypes
import math
import time
from ctypes import byref
from ctypes.wintypes import RECT

import numpy as np
from PIL import Image

from . import bar
from . import glass
from . import shell
from .ink import Ink, rounded
from .skin import Look, Skin

W, H, EDGE = 360, 722, 28                   # design points; EDGE is room for the shadow
NAMES = dict(island="Island", glass="Glass", notch="Notch", dot="Dot")
GREEN, ORANGE, WHITE, DARK = bar.GREEN, bar.ORANGE, (255, 255, 255), (16, 18, 21)
CARD = 156, 88
BOX = {"close": (W - 46, 14, W - 14, 46), **{("look", n): (20 + 164 * (i % 2), 88 + 96 * (i // 2), 176 + 164 * (i % 2), 176 + 96 * (i // 2)) for i, n in enumerate(bar.LOOKS)},
       ("way", "hand"): (20, 308, 180, 350), ("way", "eyes"): (180, 308, 340, 350), ("real", True): (20, 606, 180, 648), ("real", False): (180, 606, 340, 648), "go": (20, 666, 254, 706), "quit": (262, 666, 340, 706)}
SLIDES = {"speed": ("step", 384, ("1", "2", "3", "4", "5", "6")), "pinch": ("pinch", 458, ("Tiny", "Small", "Medium", "Large", "Wide")),
          "cursor": ("cursor", 532, ("Smallest", "Small", "Normal", "Big", "Biggest"))}        # its value, its place, its steps
for _n, (_, _t, _steps) in SLIDES.items():
    BOX[_n, "less"], BOX[_n, "more"] = (20, _t, 62, _t + 42), (298, _t, 340, _t + 42)
    BOX.update({(_n, i + 1): (62 + 236 / len(_steps) * i, _t, 62 + 236 / len(_steps) * (i + 1), _t + 42) for i in range(len(_steps))})
PAIRS = {"way": (308, (("hand", "hand-pointing", "One hand"), ("eyes", "eye", "Eyes + hand"))), "real": (606, ((True, "cursor-click", "Click"), (False, "eye", "Only show")))}
STOPS = "look", "way", "speed", "pinch", "cursor", "real", "go", "quit", "close"       # where Tab stops
soft = lambda a: (*WHITE, a)


def view(w, h, k):
    """A plain page with lines of text behind the small bars; on it one sees what each look covers and what the glass does."""
    i = Ink(w / k, h / k, k)
    i.im.paste((226, 229, 232, 255), (0, 0, *i.im.size))
    for n, (x, wide) in enumerate(((11, 128), (11, 134), (11, 92), (11, 134), (11, 60))):
        y = 10 + 11 * n
        i.plate((x, y, x + wide, y + 4), 2, (150, 156, 163))
    return np.asarray(i.im.convert("RGB"))


def previews(k):
    """Each look as it really is, on a small screen. -> name: picture"""
    w, h, out = round(CARD[0] * k), round(CARD[1] * k), {}
    back = view(w, h, k)
    b = bar.Bar("island", scale=k, middle=0, quiet=True)
    try:
        full = np.zeros((b.H, b.W, 3), np.uint8)
        at = (b.W - w) // 2
        full[:h, at:at + w] = back
        p = full.astype(np.uint32)
        p = (p[..., 0] << 16 | p[..., 1] << 8 | p[..., 2])[::-1].copy()
        b.skin.backdrop(1, (0, 0, b.W, b.H), p)
        b.judge(p[-round(40 * k):, at:at + w])
        b.set(on=True, hand=True, pinch=.8)
        t = 0.0
        for name in bar.LOOKS:
            b.look = name
            b.mouse = lambda *a: None
            for _ in range(70):
                t += 1 / 50
                b.step(t)
            im = Image.fromarray(full).convert("RGBA")
            im.alpha_composite(Image.fromarray(b.skin.picture(b.shown), "RGBA"))
            im = im.crop((at, 0, at + w, h))
            im.putalpha(rounded(w, h, 14 * k))
            out[name] = im
    finally:
        b.close()
    return out


class Panel:
    def __init__(self, act=lambda what, value: None, scale=None, quiet=False):
        self.act, self.quiet, self.k = act, quiet, scale or shell.size()
        if not scale:                                       # large text must not push the buttons off the screen
            area = RECT()
            shell.user.SystemParametersInfoW(0x30, 0, byref(area), 0)
            self.k = min(self.k, (area.bottom - area.top) * .94 / H)
        self.w, self.h = (round((v + 2 * EDGE) * self.k) for v in (W, H))
        self.s = dict(on=False, busy=False, look="island", way="hand", step=3, pinch=2, cursor=3, real=True, error=None)
        self.focus, self.keys = 0, False                    # where the keyboard is; shown only once it is used
        self.over = self.press = None
        self.shown, self.closed, self.t, self.key, self.skin, self.cards, self.win = False, -9.0, None, None, None, None, None
        self.v = dict(show=bar.Spring(0.0), way=bar.Spring(0.0), real=bar.Spring(0.0), speed=bar.Spring(3.0), pinch=bar.Spring(2.0), cursor=bar.Spring(3.0))
        self.up, self.at, self.held, self.still, self.ready = 1, (0, 0), True, (None, None), None

    def set(self, **s):
        assert not set(s) - set(self.s), s
        self.s.update(s)

    # -- open and close --
    def toggle(self, spot):
        if self.shown:
            self.hide()
        elif time.perf_counter() - self.closed > .35:       # the click that closed it must not open it again
            self.open(spot)

    def prepare(self):
        """A third of a second of work, best done before the camera is on."""
        if not self.skin:
            self.skin, self.cards = Skin(self.w, self.h, self.k), previews(self.k)
            if not self.quiet:
                self.win = shell.Window("Pinchlight settings", self._on, active=True)
                self.win.let_through(False)

    def open(self, spot):
        self.prepare()
        area, e = RECT(), EDGE * self.k
        shell.user.SystemParametersInfoW(0x30, 0, byref(area), 0)
        if spot:
            self.up, gap = (1 if spot[1] > (area.top + area.bottom) / 2 else -1), 12 * self.k
            x = (spot[0] + spot[2]) / 2 - self.w / 2
            y = min(spot[1], area.bottom) - gap - (self.h - e) if self.up > 0 else max(spot[3], area.top) + gap - e
        else:
            self.up, x, y = -1, (area.left + area.right - self.w) / 2, area.top + 60 * self.k - e
        x = min(max(x, area.left + 10 * self.k - e), area.right - 10 * self.k + e - self.w)
        self.at = round(x), round(y)
        self.v["way"].x, self.v["real"].x = float(self.s["way"] == "eyes"), float(not self.s["real"])
        for name, (value, *_) in SLIDES.items():
            self.v[name].x = float(self.s[value])
        self.shown, self.t, self.held, self.over, self.press = True, None, True, None, None
        self.focus, self.keys = 0, False
        self.tick()
        if self.win:
            self.win.raise_(time.perf_counter())
            shell.user.SetForegroundWindow(self.win.hwnd)

    def hide(self):
        if self.shown:
            self.shown, self.closed, self.over, self.press = False, time.perf_counter(), None, None

    # -- the mouse --
    def hit(self, x, y):
        """Screen pixels -> inside?, what is there."""
        x, y = (x - self.at[0]) / self.k - EDGE, (y - self.at[1]) / self.k - EDGE
        return 0 <= x < W and 0 <= y < H, next((n for n, (l, t, r, b) in BOX.items() if l <= x < r and t <= y < b), None)

    def mouse(self, x, y):
        inside, self.over = self.hit(x, y)
        if self.slid(self.press):                           # the knob is held: it follows
            name, n = self.press[0], len(SLIDES[self.press[0]][2])
            self.put(name, math.ceil(((x - self.at[0]) / self.k - EDGE - 62) / (236 / n)))
        return inside

    def button(self, down):
        s = self.s
        if down:
            self.press, self.keys = self.over, False
            if self.slid(self.over):
                self.put(*self.over)
            return
        was, self.press = self.press, None
        if was is not None and was == self.over:
            self.use(was)

    @staticmethod
    def slid(what):
        """Is this a place on a slide?"""
        return isinstance(what, tuple) and what[0] in SLIDES and isinstance(what[1], int)

    def put(self, name, n):
        value, _, steps = SLIDES[name]
        n = min(len(steps), max(1, n))
        if n != self.s[value]:
            self.act(name, n)

    def use(self, was):
        s = self.s
        if was == "close":
            self.hide()
        elif was[0] in SLIDES:
            if not self.slid(was):
                self.put(was[0], s[SLIDES[was[0]][0]] + (1 if was[1] == "more" else -1))
        elif was == "go":
            self.act("stop" if s["on"] or s["busy"] else "start", None)
        elif was == "quit":
            self.act("quit", None)
        elif was[1] != s[was[0]]:
            self.act(*was)

    def typed(self, code, back=False):
        """A key was pressed. back: with Shift. -> was it for us?"""
        s, step = self.s, {0x25: -1, 0x27: 1, 0x26: -2, 0x28: 2}.get(code)
        if code == 0x1B:
            self.hide()
            return True
        if code not in (0x09, 0x20, 0x0D) and step is None:
            return False
        if not self.keys:                                   # the first key only shows where we are
            self.keys = True
            if code == 0x09:
                return True
        at = STOPS[self.focus]
        if code == 0x09:
            self.focus = (self.focus + (-1 if back else 1)) % len(STOPS)
        elif step is None:
            if at in ("go", "quit", "close"):
                self.use(at)
        elif at == "look":
            n = bar.LOOKS.index(s["look"]) + step if s["look"] in bar.LOOKS else 0
            if 0 <= n < 4:
                self.act("look", bar.LOOKS[n])
        elif at == "way":
            way = "eyes" if step > 0 else "hand"
            if way != s["way"]:
                self.act("way", way)
        elif at == "real":
            if (step < 0) != s["real"]:
                self.act("real", step < 0)
        elif at in SLIDES:
            self.put(at, s[SLIDES[at][0]] + (1 if code in (0x27, 0x26) else -1))
        return True

    def words(self):
        """For a screen reader: where the keyboard is and what is chosen there."""
        s, on = self.s, self.s["on"] or self.s["busy"]
        here = {"look": f"Top bar, {NAMES.get(s['look'], s['look'])}, chosen", "way": f"Control with {'one hand' if s['way'] == 'hand' else 'eyes and hand'}, chosen", "real": f"When I pinch: {'click' if s['real'] else 'only show'}, chosen", "speed": f"Speed, {s['step']} of 6",
                **{name: f"{title}, {SLIDES[name][2][s[name] - 1]}" for name, title in (("pinch", "Pinch size"), ("cursor", "Cursor size"))},
                "go": f"Switch the camera {'off' if on else 'on'}, button", "quit": "Quit, button", "close": "Close settings, button"}[STOPS[self.focus]]
        return here if self.keys else f"Pinchlight settings. {self.status()}"

    def status(self):
        s = self.s
        return (("Camera on, a pinch clicks" if s["real"] else "Camera on, show only: nothing is clicked") if s["on"] else "Starting the camera" if s["busy"] else ". ".join(s["error"]) if s["error"]
                else "Camera off")

    def _on(self, m, w, l):
        if m in (shell.DOWN, shell.UP):
            self.mouse(*shell.pointer())
            self.button(m == shell.DOWN)
            if m == shell.DOWN:
                shell.user.SetCapture(self.win.hwnd)
            else:
                shell.user.ReleaseCapture()
            return 0
        if m == shell.ACTIVE and not w & 0xffff:
            self.hide()
            return 0
        if m == 0x100 and self.typed(w, bool(shell.user.GetAsyncKeyState(0x10) & 0x8000)):
            return 0
        if m == 0x20 and self.win:
            self.win.hand(self.over is not None)
            return 1

    # -- pictures --
    def tick(self, t=None):
        t, v, s = time.perf_counter() if t is None else t, self.v, self.s
        if not self.shown and v["show"].x == 0:
            if self.skin and self.ready != s:               # once, for the next opening
                self.ready = dict(s)
                self.content()
            return .25
        dt, self.t = 0.0 if self.t is None else min(.1, max(0.0, t - self.t)), t
        if self.win:
            inside, held = self.mouse(*shell.pointer()), any(shell.user.GetAsyncKeyState(b) & 0x8000 for b in (1, 2))
            if held and not self.held and not inside and not self.press:
                self.hide()
            self.held = held
        for n, goal in dict(show=float(self.shown), way=float(s["way"] == "eyes"), real=float(not s["real"]), **{name: float(s[value]) for name, (value, *_) in SLIDES.items()}).items():
            v[n].goal = goal
        moving = v["show"].step(dt, 60 if shell.calm() else 26 if self.shown else 34)
        for name in PAIRS:
            moving = v[name].step(dt, 26, .8) | moving
        for name in SLIDES:
            moving = v[name].step(dt, 30, .85) | moving
        if not self.shown and v["show"].x < .01:
            v["show"].x = v["show"].v = 0.0
            if self.win:
                self.win.hide()
            return .25
        if self.win and self.shown:
            self.win.say(self.words(), focus=True)
        words = repr((sorted(s.items()), self.over, self.press, self.keys and self.focus, self.keys, round(v["way"].x, 3), round(v["real"].x, 3), *(round(v[name].x, 3) for name in SLIDES)))
        k, x = self.k, v["show"].x
        place = self.at[0], self.at[1] + round((1 - x) * 16 * k * self.up), min(1.0, max(0.0, x))
        if words != self.key:
            self.skin.write("all", self.content())
            self.key, self.look = words, Look(self.w / 2, self.h / 2, W * k, H * k, 28 * k, square=2.5, new=("all", 1.0, 0.0, 1.0))
            if self.win:
                self.win.pic.fit(self.w, self.h)
                self.skin.draw(self.look, self.win.pic.at, self.win.pic.w)
                self.win.put(place[0], place[1], self.w, self.h, place[2])
        elif self.win:
            self.win.glide(*place)
        return .008 if moving else .03

    def content(self):
        """What stands still is drawn once; what slides comes on top."""
        key = repr((sorted(self.s.items()), self.over, self.press, self.keys and self.focus, self.keys))
        if self.still[0] != key:
            self.still = key, self.rest()
        i = Ink(1, 1, self.k)
        i.im = self.still[1].copy()
        self.slide(i)
        return i.im

    def rest(self):
        i, s, k = Ink(W, H, self.k), self.s, self.k
        lit = lambda n, rest, hot: soft(hot + .06 if self.press == n else hot if self.over == n else rest)
        on = s["on"] or s["busy"]
        fault = s["error"] if not on else None
        side = round(28 * k)
        i.im.alpha_composite(mark(side, WHITE), (round(20 * k), round(20 * k)))
        i.text(fault[0] if fault else "Pinchlight", 58, 25, 15, WHITE)
        i.text(fault[1] if fault else self.status(), 58, 43, 12, GREEN if s["on"] else soft(.62), 400)
        i.plate(BOX["close"], 16, lit("close", .10, .20))
        i.icon("x", W - 30, 30, 13, soft(.86))
        i.text("Top bar", 20, 74, 12, soft(.62), 500)
        for n in bar.LOOKS:
            l, t, r, b = box = BOX["look", n]
            i.im.alpha_composite(self.cards[n], (round(l * k), round(t * k)))
            if s["look"] == n:
                i.plate((l - 3, t - 3, r + 3, b + 3), 17, ORANGE, 2)
                i.plate((r - 27, b - 27, r - 8, b - 8), 10, ORANGE)
                i.icon("check", r - 17.5, b - 17.5, 11, DARK)
            elif self.over == ("look", n):
                i.plate((l - 3, t - 3, r + 3, b + 3), 17, soft(.38), 2)
            i.text(NAMES[n], l + 11, b - 16, 13, DARK)
        for title, top in (("Control with", 308), ("When I pinch", 606)):
            i.text(title, 20, top - 14, 12, soft(.62), 500)
            i.plate((20, top, 340, top + 42), 21, soft(.09))
        for name, title in (("speed", "Speed"), ("pinch", "Pinch size"), ("cursor", "Cursor size")):
            value, top, steps = SLIDES[name]
            i.text(title, 20, top - 14, 12, soft(.62), 500)
            i.text(steps[s[value] - 1], 340, top - 14, 12, WHITE, 600, "r")
            i.plate((20, top, 340, top + 42), 21, soft(.09))
            for n, icon, end in (((name, "less"), "minus", s[value] <= 1), ((name, "more"), "plus", s[value] >= len(steps))):
                l, t, r, b = BOX[n]
                if self.over == n and not end:
                    i.plate((l + 4, t + 4, r - 4, b - 4), 17, lit(n, 0, .12))
                i.icon(icon, (l + r) / 2, top + 21, 13, soft(.28 if end else .9))
        color = WHITE if on else ORANGE
        i.plate(BOX["go"], 20, tuple(min(255, round(c * (.86 if self.press == "go" else 1.1 if self.over == "go" else 1))) for c in color))
        ink, word = DARK, "Switch the camera off" if on else "Switch the camera on"
        w = 22 + Ink.width(word, 13, k)
        i.icon("stop" if on else "play", 137 - w / 2 + 7, 686, 15, ink)
        i.text(word, 137 - w / 2 + 22, 686, 13, ink)
        i.plate(BOX["quit"], 20, lit("quit", .10, .20))
        if self.keys:
            self.ring(i)
        i.text("Quit", 301, 686, 13, WHITE, 600, "m")
        return i.im

    def ring(self, i):
        """Where the keyboard is."""
        at = STOPS[self.focus]
        l, t, r, b = {"look": BOX.get(("look", self.s["look"]), BOX["look", "island"]), "way": (20, 308, 340, 350), "speed": (20, 384, 340, 426), "pinch": (20, 458, 340, 500), "cursor": (20, 532, 340, 574), "real": (20, 606, 340, 648)}.get(at) or BOX[at]
        more = 6 if at == "look" else 4                     # outside the ring of what is chosen
        i.plate((l - more, t - more, r + more, b + more), 20 if at == "look" else 25, WHITE, 2)

    def slide(self, i):
        s, k = self.s, self.k
        for name, (top, both) in PAIRS.items():
            x = 23 + 160 * self.v[name].x
            i.plate((x, top + 3, x + 154, top + 39), 18, soft(.94))
            for n, icon, word in both:
                l, t, r, b = BOX[name, n]
                ink = DARK if s[name] == n else soft(1.0 if self.over == (name, n) else .8)
                w = 23 + Ink.width(word, 13, k)
                i.icon(icon, (l + r - w) / 2 + 8, top + 21, 17, ink)
                i.text(word, (l + r - w) / 2 + 23, top + 21, 13, ink)
        for name, (_, top, steps) in SLIDES.items():
            x, y, now = lambda n: 62 + 236 / len(steps) * (n - .5), top + 21, self.v[name].x
            i.plate((x(1) - 2, y - 2, x(len(steps)) + 2, y + 2), 2, soft(.20))
            i.plate((x(1) - 2, y - 2, max(x(1) + 2, x(now)), y + 2), 2, ORANGE)
            for n in range(1, len(steps) + 1):
                if n > now:
                    i.plate((x(n) - 2.5, y - 2.5, x(n) + 2.5, y + 2.5), 3, (120, 122, 126))
            r = 11 if self.slid(self.press) and self.press[0] == name else 9
            i.plate((x(now) - r, y - r, x(now) + r, y + r), r, WHITE)

    def close(self):
        if self.win:
            self.win.close()
        if self.skin:
            self.skin.close()
        self.win = self.skin = None


def mark(px, ink):
    """The logo: two fingertips pressed flat against each other, one of them orange."""
    n = px * 8
    y, x = (np.mgrid[0:n, 0:n] + .5) / n * 86 - 43
    along, over = (x + y) * .7071, (x - y) * .7071         # along the line of light, and across it
    a = np.zeros((n, n, 4), np.float32)
    for side, color in ((1, ORANGE), (-1, ink)):
        a[(side * over > 2.2) & (np.hypot(along, side * over - 19.7) < 25.5)] = (*color, 255)
    a = a.reshape(px, 8, px, 8, 4)
    full = a[..., 3:].sum((1, 3))
    color = (a[..., :3] * (a[..., 3:] > 0)).sum((1, 3)) / np.maximum(full / 255, 1)
    return Image.fromarray(np.dstack([color, full / 64]).round().astype(np.uint8), "RGBA")


def face(on, px=32, light=False):
    """The icon beside the clock; a green dot while the camera is on."""
    i = Ink(px, px, 1)
    i.im = mark(px, DARK if light else WHITE)
    if on:
        r = px * .19
        a = np.asarray(i.im).copy()
        y, x = np.mgrid[0:px, 0:px] + .5
        a[..., 3] = (a[..., 3] * np.clip(np.hypot(x - px * .79, y - px * .79) - r - px * .07, 0, 1)).astype(np.uint8)
        i.im = Image.fromarray(a, "RGBA")
        i.plate((px * .79 - r, px * .79 - r, px * .79 + r, px * .79 + r), r, GREEN)
    return i.im


def light_taskbar():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return bool(winreg.QueryValueEx(k, "SystemUsesLightTheme")[0])
    except OSError:
        return False
