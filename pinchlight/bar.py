"""The bar at the top of the screen: says that the camera is on, what was understood, and opens under the mouse.

  b = Bar("island", act)      act(what): "start", "stop", "hand", "eyes", "slower", "faster", "settings", "quit"
  b.set(on=True, hand=True, pinch=.4, hint=None, ...)
  b.event("click")
  wait = b.tick(t)            draws if something moved; -> seconds until it wants to be called again

Four looks, all one body: island (ink), glass, notch (grows out of the edge), dot (a dot until it has something to say).
"""
import math
import time
from collections import namedtuple


from . import glass
from . import shell
from .ink import Ink
from .skin import Look, Skin

LOOKS = ("island", "glass", "notch", "dot")
GREEN, AMBER, RED = (52, 211, 112), (255, 205, 60), (255, 94, 88)
ORANGE = 255, 90, 31                         # ours: what was done and what one presses; green is only for the camera light
SPACE = 470, 176                            # design points: the window, with room for the shadow
OPEN = 388, 112
SAY = {"click": ("cursor-click", "Click"), "scroll": ("arrows-vertical", "Scroll"), "page": ("book-open", "Page"),
       "would click": ("cursor-click", "Would click"), "would scroll": ("arrows-vertical", "Would scroll"), "would page": ("book-open", "Would turn the page")}
NO = {"mouse": ("warning", "Use the mouse for this"), "moved": ("warning", "It moved, pinch again"), "late": ("warning", "Too slow, pinch again")}       # a pinch that was not carried out
HINT = {"up": ("arrow-up", "Hand a little higher"), "down": ("arrow-down", "Hand a little lower"), "left": ("arrow-left", "Hand more to the left"),
        "right": ("arrow-right", "Hand more to the right")}
State = namedtuple("State", "kind w h radius square dot two words")       # dot, two: how far right of the middle and below it, or None


class Spring:
    def __init__(self, x):
        self.x, self.v, self.goal = x, 0.0, x

    def step(self, dt, w=20.0, damp=1.0):
        self.x, self.v = glass.spring(self.x, self.v, self.goal, w, dt, damp)
        if abs(self.x - self.goal) < .002 and abs(self.v) < .02:
            self.x, self.v = self.goal, 0.0
        return self.x != self.goal


class Bar:
    LINGER, EVENT, HINTS = .35, .95, .9     # seconds: open after the mouse left; a word stays; a hint stays at least
    REST, FAULT = .25, 8    # the mouse must rest so long, as it is often only on its way to a browser tab; an error in words, then only its sign

    def __init__(self, look="island", act=lambda what: None, scale=None, middle=None, quiet=False):
        """quiet: no window at all, for pictures and tests."""
        self.look, self.act, self.quiet = look if look in LOOKS else LOOKS[0], act, quiet
        self.k = scale or shell.size()
        self.W, self.H = (round(v * self.k) for v in SPACE)
        self.left = round((middle if middle is not None else shell.glass.ctypes.windll.user32.GetSystemMetrics(0) / 2) - self.W / 2)
        if middle is not None and not quiet:                # the opened bar stays on the screen
            edge = round((self.W - OPEN[0] * self.k) / 2)
            self.left = max(-edge, min(shell.glass.ctypes.windll.user32.GetSystemMetrics(0) - self.W + edge, self.left))
        self.skin = Skin(self.W, self.H, self.k)
        self.calm = shell.calm()
        self.s = dict(on=False, busy=False, eyes=False, step=3, hand=False, pinch=1.0, hint=None, error=None, real=True)
        self.said, self.hinted, self.failed = (None, -9.0), (None, -9.0), -9.0
        self.over = self.press = None                       # the button under the mouse, the one held down
        self.inside, self.open, self.t = False, False, None
        self.still = (0, 0), 0.0                            # where the mouse came to rest, and when
        self.now, self.old, self.since, self.key, self.dark = None, "", -9.0, None, False
        self.win = self.seer = None
        self.asked, self.flows, self.warm = -9.0, False, ""
        if not quiet:
            self.win = shell.Window("Pinchlight bar", self._on)
            self._see()
        at = self.layout()
        self.v = {n: Spring(x) for n, x in self.goals(at).items()}
        self.v["alpha"].x = 0.0

    # -- what it should be --
    def set(self, **s):
        assert not set(s) - set(self.s), s
        if s.get("error") and s["error"] != self.s["error"]:
            self.failed = time.perf_counter()
        self.s.update(s)

    def event(self, what, t=None):
        self.said = what, time.perf_counter() if t is None else t

    def change(self, look):
        self.look = look
        self._see()

    def _see(self):
        """Only glass needs to know what lies behind; to see it, it must not see itself."""
        if self.quiet:
            return
        want = self.look == "glass" and self.win.hide_from_captures(True)
        if want and not self.seer:
            from . import over
            self.seer = over.Seer()
            self.seer.start()
        elif not want:
            self.win.hide_from_captures(False)
            if self.seer:
                self.seer.stop()
            self.seer = None

    def kind(self, t):
        s = self.s
        if s["hint"] and (s["hint"] != self.hinted[0] or t - self.hinted[1] > self.HINTS / 2):
            self.hinted = s["hint"], t
        if self.open:
            return "open"
        if s["busy"]:
            return "busy"
        if not s["on"]:
            return "off" if not s["error"] else "error" if t - self.failed < self.FAULT else "stopped"
        if t - self.said[1] < self.EVENT * (2 if self.said[0] in NO else 1):
            return self.said[0]
        return "hint " + self.hinted[0] if t - self.hinted[1] < self.HINTS else "on" if s["hand"] else "wait"

    def layout(self, t=-5.0):
        kind, small = self.kind(t), self.look == "dot"
        tw = lambda s: Ink.width(s, 13, self.k)
        if kind == "open":
            w, h = OPEN
            return State(kind, w, h, 30, 2.5, (22 - w / 2, 27 - h / 2), None, None)
        if kind in ("off", "on", "wait") and small:
            return State(kind, 18, 18, 9, 2, (0, 0), None, None)
        if kind in ("on", "wait"):
            return State(kind, 88, 32, 16, 2, (-27.5, 0), (24.5, 0), None)
        icon, words = SAY.get(kind) or NO.get(kind) or (HINT[kind[5:]] if kind.startswith("hint") else None) or dict(
            off=("hand-pointing", "Off"), busy=(None, "Starting"), error=("warning", (self.s["error"] or [""])[0]), stopped=("warning", "Stopped"))[kind]
        w = (49 if icon else 28) + tw(words) + (30 if kind == "busy" else 17)
        return State(kind, w, 34 if kind not in ("off", "stopped") else 32, 17, 2, (16.5 - w / 2, 0), (w / 2 - 17.5, 0) if kind == "busy" else None, (icon, words))

    def goals(self, a):
        hang = self.look == "notch"
        more = a.radius if hang else 0                      # its upper corners lie beyond the edge
        top = 0 if hang else 9
        g = dict(hid=float(more), w=a.w + (8 if hang and a.kind != "open" else 0), h=a.h + more, y=top + (a.h - more) / 2, radius=a.radius if not hang else min(a.radius, 22 if a.kind == "open" else 14),
                 square=a.square, hang=float(hang), glass=float(self.look == "glass"), alpha=1.0, dx=a.dot[0], dy=a.dot[1] + more / 2,
                 dr=4.0 if a.kind != "open" else 4.5, ta=float(a.two is not None), sep=2.2 + 5.3 * min(1, max(0, (self.s["pinch"] - .18) / .7)))
        if a.two:
            g["tx"] = a.two[0]
        return g

    # -- words --
    @property
    def ink(self):
        return (18, 27, 33) if self.dark and self.look == "glass" else (255, 255, 255)

    def accent(self, c):
        return tuple(round(v * .56) for v in c) if self.dark and self.look == "glass" else c

    def items(self):
        """What can be pressed when open: name -> box in design points from its upper left corner."""
        w, h = OPEN
        return {"hand": (12, 56, 109, 98), "eyes": (109, 56, 222, 98), "slower": (230, 56, 264, 98), "faster": (292, 56, 326, 98),
                "stop" if self.s["on"] or self.s["busy"] else "start": (334, 56, 376, 98), "settings": (w - 84, 11, w - 52, 43), "quit": (w - 44, 11, w - 12, 43)}

    def write(self, a):
        """-> the name of the picture with the words of this state, drawn when new."""
        s, c = self.s, self.ink
        name = repr((a.kind, a.words if a.kind != "open" else None, c, *((s["on"], s["busy"], s["eyes"], s["step"], s["error"], s["real"], self.over, self.press) if a.kind == "open" else (s["eyes"],))))
        if a.words is None and a.kind not in ("open", "on", "wait") or self.look == "dot" and a.kind in ("off", "on", "wait"):
            return ""
        if name in self.skin.words:
            return name
        self.skin.forget({self.now, self.old, self.warm})
        i, y = Ink(a.w, a.h, self.k), a.h / 2
        tone = lambda x: (*c, x)
        if a.kind == "open":
            self.write_open(i, tone)
        elif a.kind in ("on", "wait"):
            i.icon("eye" if s["eyes"] else "hand-pointing", a.w / 2 - 5, y, 18, tone(1.0 if a.kind == "on" else .42))
        else:
            icon, words = a.words
            if icon:
                color = tone(.6) if a.kind == "off" else self.accent(AMBER) if a.kind.startswith("hint") or a.kind in NO else self.accent(RED) if a.kind in ("error", "stopped") else self.accent(ORANGE)
                i.icon(icon, 37, y, 18, color)
            i.text(words, 49.5 if icon else 28, y, 13, tone(.72 if a.kind == "off" else 1.0))
        self.skin.write(name, i.im)
        return name

    def write_open(self, i, tone):
        s, box = self.s, self.items()
        face = lambda n, rest, hot: tone(hot + .07 if self.press == n else hot if self.over == n else rest)
        fault = s["error"] if not s["on"] and not s["busy"] else None
        i.text("Camera on" if s["on"] else "Starting" if s["busy"] else fault[0] if fault else "Camera off", 36, 19.5, 15, tone(1.0))
        i.text(("Pinch to click, pull to scroll" if s["real"] else "Show only, nothing is clicked") if s["on"] else "One moment" if s["busy"] else fault[1] if fault else "Press play to begin", 36, 36.5, 12,
               tone(.58 if tone(1)[0] > 128 else .74), 400)
        for n, icon in (("settings", "gear-six"), ("quit", "power")):
            l, t, r, b = box[n]
            i.plate(box[n], 16, face(n, .10, .20))
            i.icon(icon, (l + r) / 2, (t + b) / 2, 16, tone(.86))
        i.plate((12, 56, 222, 98), 21, tone(.09))
        for n, icon, word, mine in (("hand", "hand-pointing", "One hand", not s["eyes"]), ("eyes", "eye", "Eyes + hand", s["eyes"])):
            l, t, r, b = box[n]
            if mine:
                i.plate((l + 3, t + 3, r - 3, b - 3), 18, tone(.94))
            elif self.over == n:
                i.plate((l + 3, t + 3, r - 3, b - 3), 18, tone(.08))
            ink = (255, 255, 255) if mine and sum(tone(1)[:3]) < 300 else (16, 18, 21) if mine else tone(.82)
            w = 21 + Ink.width(word, 13, self.k)
            i.icon(icon, (l + r - w) / 2 + 8, 77, 16, ink)
            i.text(word, (l + r - w) / 2 + 21, 77, 13, ink)
        i.plate((230, 56, 326, 98), 21, tone(.09))
        for n, icon, end in (("slower", "minus", s["step"] <= 1), ("faster", "plus", s["step"] >= 6)):
            l, t, r, b = box[n]
            if self.over == n and not end:
                i.plate((l + 3, t + 5, r - 1, b - 5) if n == "slower" else (l + 1, t + 5, r - 3, b - 5), 16, face(n, 0, .12))
            i.icon(icon, (l + r) / 2, 77, 13, tone(.28 if end else .9))
        i.text(str(s["step"]), 278, 70, 13, tone(1.0), 600, "m")
        i.text("Speed", 278, 85, 12, tone(.82), 400, "m")
        n = "stop" if "stop" in box else "start"
        on = tone(1.0)[:3] if n == "stop" else ORANGE
        i.plate(box[n], 21, tuple(min(255, round(v * (1.0 if self.over != n else 1.1 if self.press != n else .85))) for v in on))
        i.icon("stop" if n == "stop" else "play", 355 + (n == "start") * .8, 77, 17, (255, 255, 255) if n == "stop" and sum(on) < 300 else (16, 18, 21))

    # -- the mouse --
    def at(self, x, y):
        """Screen pixels -> inside the body?, the button there."""
        x, y = (x - self.left) / self.k, y / self.k
        v = self.v
        l, t = SPACE[0] / 2 - v["w"].x / 2, v["y"].x - v["h"].x / 2
        slack = 3 if not self.open else 8
        inside = l - slack <= x <= l + v["w"].x + slack and max(0, t) - slack <= y <= t + v["h"].x + slack
        x, y = x - (SPACE[0] - OPEN[0]) / 2, y - (0 if self.look == "notch" else 9)
        hit = next((n for n, (a, b, c, d) in self.items().items() if a <= x < c and b <= y < d), None) if self.open else None
        return inside, hit

    def mouse(self, x, y, t):
        inside, hit = self.at(x, y)
        if not inside or not self.inside or math.dist((x, y), self.still[0]) > 4 * self.k:
            self.still = (x, y), t
        if inside:
            self.t_out = t
        self.inside = inside
        if inside and not self.open and t - self.still[1] > self.REST:
            self.open = True
        elif self.open and not inside and not self.press and t - self.t_out > self.LINGER:
            self.open = False
        self.over = hit if self.open else None
        if self.win:
            self.win.let_through(not inside)

    def button(self, down):
        if down and not self.open and self.inside:
            self.open = True                                # a click does not wait
        elif down:
            self.press = self.over
        else:
            was, self.press = self.press, None
            if was and was == self.over:
                self.act(was)

    def _on(self, m, w, l):
        if m in (shell.DOWN, shell.UP):
            self.mouse(*shell.pointer(), time.perf_counter())
            self.button(m == shell.DOWN)
            if m == shell.DOWN:
                shell.user.SetCapture(self.win.hwnd)
            else:
                shell.user.ReleaseCapture()
            return 0
        if m == 0x20 and self.win:                          # which pointer to show
            self.win.hand(self.over is not None)
            return 1

    # -- pictures --
    def tick(self, t=None):
        t = time.perf_counter() if t is None else t
        dt, self.t = 0.0 if self.t is None else min(.1, max(0.0, t - self.t)), t
        if self.win:
            self.mouse(*shell.pointer(), t)
        back = self.behind()
        moving, k = self.step(t, dt)
        key = repr(k), back
        if key != self.key:
            self.key = key
            if self.win:
                self.win.pic.fit(self.W, self.H)
                self.skin.draw(k, self.win.pic.at, self.win.pic.w)
                self.win.put(self.left, 0, self.W, self.H)
        if self.win:
            s = self.s
            self.win.say("Pinchlight: " + (("camera on, a pinch clicks" if s["real"] else "camera on, show only, nothing is clicked") if s["on"] else "starting the camera" if s["busy"] else
                                               f"{s['error'][0]}. {s['error'][1]}" if s["error"] else "camera off"))
            self.win.raise_(t)
        return .008 if moving == 2 else .016 if moving else .03 if self.inside or self.s["on"] else .06

    def step(self, t, dt=.02):
        """All but the drawing. -> 2 moving, 1 only the small dots, 0 at rest; the picture to draw"""
        a = self.layout(t)
        moving = self.motion(a, t, dt)
        self.shown = self.picture(a, t)
        if not moving and not self.open:                    # so that opening starts without a hitch
            self.warm = self.write(a._replace(kind="open", w=OPEN[0], h=OPEN[1]))
        return moving, self.shown

    def behind(self):
        """Ask for what lies behind, take the newest. -> its number"""
        if not self.seer:
            return 0
        got, v = self.seer.got.get(0), self.v
        if self.t - self.asked > (1.0 if self.flows or self.t - self.since < .45 else .15):      # reading makes Windows late: not while it flows
            self.asked = self.t
            self.seer.want[0] = (self.left, 0, self.W, round((OPEN[1] + 26 if self.open else 72) * self.k))
            self.seer.ask.set()
        if got and got[2] is not None:
            n, (l, top, w, h), points = got
            if n != self.skin.number:
                self.skin.backdrop(n, (l - self.left, top, w, h), points)
                self.judge(points)
            return n
        return 0

    def judge(self, points):
        """Dark words on a light backdrop, light words on a dark one; not back and forth in between."""
        p = points[::4, ::4]
        light = float(((p >> 16 & 255) * .3 + (p >> 8 & 255) * .59 + (p & 255) * .11).mean())
        self.dark = light > (128 if self.dark else 158)

    def motion(self, a, t, dt):
        name, goals, v = self.write(a), self.goals(a), self.v
        kind = a.kind
        if self.now is None:
            self.now = name
        elif name != self.now:
            if self.was == kind:                                # the same with another button lit: at once
                self.now = name
            else:
                self.old, self.now, self.since = self.now, name, t
        self.was = kind
        for n, x in goals.items():
            v.setdefault(n, Spring(x)).goal = x
        bigger, moving, small = v["w"].goal > v["w"].x, False, False
        for n, s in v.items():
            if n == "sep":
                small = s.step(dt, 34)
            elif self.calm:
                moving |= s.step(dt, 60)
            elif n in ("w", "h", "y", "hid"):
                moving |= s.step(dt, 17 if bigger else 19, .70 if bigger else .86)
            elif n in ("dx", "dy", "tx", "radius"):
                moving |= s.step(dt, 20, .85)
            else:
                moving |= s.step(dt, 22 if n != "ta" or s.goal else 40)
        self.flows = moving
        return 2 if moving or t - self.since < .45 else int(small or kind == "busy")

    def picture(self, a, t):
        v, k, s = {n: q.x for n, q in self.v.items()}, self.k, self.s
        f = min(1.0, (t - self.since) / .34)
        come, go = glass.ease((f - .22) / .78), glass.ease(f / .42)
        if self.calm:
            come, go = f, f
        x, y = SPACE[0] / 2 * k, v["y"] * k
        color = AMBER if s["busy"] else GREEN if s["on"] else None
        unit = lambda c, a: (*(q / 255 for q in c), a)
        ink = self.ink
        dot = unit(self.accent(color), 1.0) if color else unit(ink, .72)
        sep = v["sep"] if not s["busy"] else 4.6 + 2.6 * math.sin(t * 7)
        shut = s["on"] and s["pinch"] < .3 and s["hand"]
        more = v["hid"] / 2                                # part of a notch lies above the edge
        return Look(x, y, max(4, v["w"]) * k, max(4, v["h"]) * k, v["radius"] * k, v["square"], v["hang"], v["glass"], .85, min(1, max(0, v["alpha"])),
                    veil=(.97, .98, .99, .50) if self.dark else (.07, .085, .10, .60),
                    new=(self.now, come, 2.6 * (1 - come), 1.0 if come > .995 else .90 + .10 * come), old=(self.old, 1 - go, 2.6 * go, 1 + .06 * go) if f < 1 else ("", 0, 0, 1),
                    dot=(x + v["dx"] * k, y + v["dy"] * k, v["dr"] * k, 1.0 if color else -1.0), dot_color=dot,
                    two=(x + v.get("tx", 24.5) * k, y + more * k, sep * k, 3.3 * k), shift=(0, more * k),
                    two_color=unit(self.accent(ORANGE) if shut else ink, max(0, min(1, v["ta"])) * (.95 if s["hand"] or s["busy"] else .30)))

    def close(self):
        if self.seer:
            self.seer.stop()
        if self.win:
            self.win.close()
        self.skin.close()
        self.win = self.seer = None
