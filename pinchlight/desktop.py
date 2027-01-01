"""Look, hand and glass over all of Windows. A pinch clicks what is lit, pinch and pull scrolls, a flick turns the page (press.py); or,
as chosen in the settings, it only shows what it would do. Sending, paying, deleting and approving stay with the mouse (risky.py).

  python -m pinchlight           as it was last time
  python -m pinchlight eyes     eyes + hand

The bar at the top (bar.py) says whether the camera is on; put the mouse on it and press play, or stop. Settings (panel.py) open from
the icon beside the clock. It stops by itself after three minutes without a hand. Places of buttons are read by desk.py, windows of the block list are left out (allowed.py).
"""
import ctypes
import math
import threading
import time
from collections import Counter, deque
from pathlib import Path
from ctypes.wintypes import HWND, POINT

from . import aim
from . import calc
from . import desk
from . import modes
from . import press
from .gestures import Flick

user = ctypes.WinDLL("user32")
user.WindowFromPoint.restype = HWND
user.WindowFromPoint.argtypes = (POINT,)
AWAY, STAYS = 180, 1.5      # seconds without a hand: off; the glass stays where it was


def top_at(x, y):
    """The whole window seen at a place."""
    h = user.WindowFromPoint(POINT(int(x), int(y)))
    return desk.user.GetAncestor(h, 2) if h else None


class Things(threading.Thread):
    """Keeps the list of what can be picked: in the window in front and in the one under the pointer. A thread of its own,
    as a slow window may take its time."""
    AGAIN = 1.0             # seconds between two readings; right away when another window comes

    def __init__(self, reader=desk.Desk, allowed=None, front=lambda: desk.user.GetForegroundWindow(), at=top_at, mine=()):
        super().__init__(daemon=True)
        self.again = False                                      # something was clicked: read at once
        self.reader, self.allowed, self.front, self.at, self.mine = reader, allowed, front, at, set(mine)
        self.pointer, self.wanted, self.list, self.took, self.error, self._stop = None, True, [], 0.0, None, threading.Event()

    def run(self):
        try:
            d, seen, when = self.reader(), None, -9.0
            if self.allowed is None:
                from .allowed import Allowed
                self.allowed = Allowed().window
            while not self._stop.wait(.08):
                if not self.wanted:                                 # no hand: nothing to read
                    seen = None
                    continue
                now = tuple(dict.fromkeys(h for h in (self.front(), self.at(*self.pointer) if self.pointer else None) if h and h not in self.mine))
                t = time.perf_counter()
                if now != seen or self.again or t - when > max(self.AGAIN, 8 * self.took):        # a slow window is asked less often
                    self.again = False
                    self.list = self.read(d, now)
                    seen, when = now, time.perf_counter()
                    self.took = when - t
        except Exception as e:
            self.error, self.list = f"{type(e).__name__}: {e}", []

    def read(self, d, windows):
        out = []
        for h in windows:
            if self.allowed(h, d):
                out += [r for r in d.targets(h) if self.at((r[0] + r[2]) / 2, (r[1] + r[3]) / 2) == h]     # not what another window covers
        return out

    def stop(self):
        self._stop.set()


class Control:
    """The numbers, no window: looks and hands in, what the glass shows and what a pinch would do out."""

    CM, SOFT, RUN = 9.0, .045, 2.4          # as on the board: cm per hand size; seconds to follow the hand; how fast a list let go comes to rest
    TURN = .2                               # hand sizes sideways from which a pull turns the page

    def __init__(self, screen, px, known, mode, busy=lambda: False, speed=1.0, pinch=.45, size=1.0):
        """screen: cm. px: screen pixels per cm. pinch: how far the fingers must have been open. size: of the circle."""
        self.screen, self.px, self.known, self.mode, self.busy = screen, px, known, mode, busy
        self.pick, self.smooth, self.q = aim.Pick([], screen, mode.way, True, speed), calc.Smooth(), deque()
        self.pick.ready.open, self.size = pinch, size
        self.flick, self.place, self.ratio = Flick(), None, 1.0
        self.speed, self.jobs = speed, deque()                  # jobs: for press.py, (what, x, y, more)
        self.scroll, self.glide, self.side, self.place0, self.t, self.first = 0.0, None, 0.0, None, None, False
        self.rects, self.would, self.seen, self.done = [], Counter(), -9.0, None      # done: (what, time) for a short flash

    def things(self, rects):
        """rects in pixels, as from desk.py. The light stays on a thing that is still there."""
        if rects is self.rects:
            return
        at = {r[:4]: i for i, r in enumerate(rects)}
        old, self.rects = self.rects, rects
        self.pick.aim_at([tuple(v / self.px for v in r[:4]) for r in rects], lambda i: at.get(old[i][:4]))

    def turn(self, t):
        got = []
        while self.q:
            got.append(self.q.popleft())
        for kind, at, *v in sorted(got, key=lambda x: x[1]):
            if kind == "look" and self.mode.eyes:
                self.pick.look(self.smooth(self.known(v[0]), at), at)
            elif kind == "hands":
                self._hand(at, v[1])
        self._roll(t)

    def _hand(self, t, one):
        if one:
            self.seen, self.place, self.ratio = t, one["at"], one["ratio"]
        if self.busy():                                             # the mouse and the keys win
            self.pick.let_go()
            self.flick(None, t, True)
            self.scroll, self.glide, self.side, self.place0 = 0.0, None, 0.0, None
            return
        turned = self.flick(one if one and "points" in one else None, t, self.pick.closed)
        if turned:
            self.pick.flicked(t)
            self.does("page", t, self.pointer, 1 if turned[1] == "left" else -1)
            return
        e = self.pick.hand(one["ratio"], one["size"], one["at"], t) if one else self.pick.hand(None, None, None, t)
        if not e:
            return
        if e[0] == "hold":                                          # a list that runs on stops under the fingers
            self.glide, self.scroll, self.side, self.place0 = None, 0.0, 0.0, None
        elif e[0] == "pick" and e[1] is not None and e[1] < len(self.rects):
            r = self.rects[e[1]]
            self.does("click", t, self.inside(r), r[:4])
        elif e[0] == "pull" and e[1] == 1:
            if self.place0 is None:
                self.place0, self.first = self.pointer, True
                self.does("scroll", t)
            self.done = "scroll", t
            self.scroll += e[3] * self.CM * self.speed * self.px
        elif e[0] == "pull":
            self.side += e[2]
        elif e[0] == "let go" and e[1] == 1:
            self.glide = max(-12.0, min(12.0, e[2])) if abs(e[2]) > .5 else None
        elif e[0] == "let go":
            way = -1 if self.side > 0 else 1                        # the page goes with the hand: to the left, the next one
            fast = -e[2] * way                                      # a short quick pull is enough
            if fast > -1 and (abs(self.side) > self.TURN or fast > 1.2):
                self.does("page", t, self.pointer, way)
            self.side = 0.0

    def _roll(self, t):
        """The wheel follows the hand smoothly and runs on when let go. One wheel step is about one pixel."""
        dt, self.t = 0.0 if self.t is None else min(.1, max(0.0, t - self.t)), t
        if self.glide:
            self.scroll += self.glide * dt * self.CM * self.speed * self.px
            self.glide *= math.exp(-self.RUN * dt)
            if abs(self.glide) < .1:
                self.glide = None
        by = round(self.scroll * (1 - math.exp(-dt / self.SOFT)))
        if self.place0 and abs(by) >= 4:
            self.scroll -= by
            self.jobs.append(("wheel", *self.place0, (by, self.first)))
            self.first = False

    def inside(self, r):
        """Where in the thing to click: under the pointer, but not at its edge."""
        x, y = aim.middle(r)
        at = self.pointer or (x, y)
        side = lambda v, a, b: min(b - (b - a) * .25, max(a + (b - a) * .25, v))
        return round(side(at[0], r[0], r[2])), round(side(at[1], r[1], r[3]))

    def does(self, what, t, at=None, more=None):
        self.would[what] += 1
        self.done = what, t
        if at:
            self.jobs.append((what, *at, more))

    @property
    def pointer(self):
        """Where the glass is, in pixels, or None."""
        p = self.pick
        at = p.cursor.at if self.mode.eyes else p.point.smooth.x if p.point.home is not None else None
        return None if at is None else tuple(float(v) * self.px for v in at)

    def glass(self, t):
        """-> ((x, y, size) in pixels or None, pressed, how strong). A circle, a little bigger on a thing; pale for a moment when the hand is lost."""
        gone = t - self.seen
        if gone > STAYS or self.busy():
            return None, False, 1.0
        k, held, at = self.pick.lit, self.pick.closed, self.pointer
        r = self.rects[k] if k is not None and k < len(self.rects) else None
        if r and self.mode.eyes and not self.pick.cursor.hand:
            x, y = aim.middle(r)
            at = (x if at is None or r[2] - r[0] < 8 * self.px else min(r[2] - self.px, max(r[0] + self.px, at[0]))), y
        on = r and at is not None and aim.away(at, r) < .45 * self.px
        return None if at is None else (*at, (1.6 if on else 1.25) * self.size * self.px), held, .45 if gone > .3 else 1.0

    @property
    def advice(self):
        return aim.leaving(self.place) if self.place is not None else None


def reason(part, pictures=0):
    """What to tell the person: (what happened, what to do)."""
    return {"camera": ("Camera stopped", "Plug it in or wake it, then press play") if pictures else ("Camera did not start", "Close other apps that use it, then press play"),
            "teach": ("Eyes not learned yet", "Choose one hand, or see the README"),
            "eyes": ("Eyes could not be read", "Choose one hand, then press play"), "hand": ("Hand could not be read", "Press play to try again"),
            "buttons": ("Buttons could not be read", "Press play to try again"),
            "click": ("Clicking stopped working", "Press play to try again"),
            "away": ("No hand for 3 minutes", "The camera is off. Press play to go on")}.get(part, ("Stopped by a fault", "Press play to try again"))


def learned(screen, folder):
    """What is known of the person's eyes: with BullsEye, or else with the plain measure; None when nothing is."""
    from .known import Known
    if any(Path(folder).glob("eyes-*.npz")):                # learn.py was done
        try:
            from . import bullseye
            return bullseye.Sharp(screen, folder)
        except Exception as e:                              # no PyTorch, no graphics chip, files gone
            print("BullsEye is not used:", e)
    plain = Known(screen, folder)
    return plain if plain.ready else None


def main(way=None, asked=lambda: False):
    """asked(): is this program to leave?"""
    import tkinter as tk
    from . import bar as bars
    from . import glass
    from . import over
    from . import panel
    from . import shell
    from .paths import HOME
    from .watch import Watch
    from . import window
    root = tk.Tk()
    root.withdraw()
    W = root.winfo_screenwidth()
    cm = window.GDI.screen_cm()
    folder = HOME
    feel = modes.Feel(folder)
    px, mode, on = W / cm[0], modes.find(way or feel.way), {}
    wishes, known, light = deque(), None, panel.light_taskbar()        # buttons only leave a wish: Windows calls them in the middle of its own work
    bar = bars.Bar(feel.look, lambda what: wishes.append((what, None)), middle=feel.bar * W)
    settings = panel.Panel(lambda what, value: wishes.append((what, value)))
    tray = shell.Tray(lambda: wishes.append(("tray", None)))

    def show():
        """The bar, the settings and the icon say what is so."""
        running = bool(on)
        first = running and on["watch"].frames > 0
        bar.set(on=first, busy=running and not first, eyes=mode.eyes, step=feel.step + 1, real=feel.real)
        settings.set(on=first, busy=running and not first, error=bar.s["error"], look=bar.look, way=mode.way, step=feel.step + 1, pinch=feel.small + 1, cursor=feel.big + 1, real=feel.real)
        says = ("Pinchlight: camera on, a pinch clicks" if feel.real else "Pinchlight: camera on, show only") if running else "Pinchlight: camera off"
        if tray.now != says:
            tray.show(panel.face(running, light=light), says)

    def control():
        return Control(cm, px, known, mode, lambda: on.get("hold", True), feel.speed, feel.pinch, feel.cursor)          # asked of Windows once a turn, below

    def wish(what, value):
        nonlocal mode
        if what in ("hand", "eyes", "way"):
            mode = modes.find(value or what)
            feel.keep(way=mode.way)
        elif what in ("slower", "faster", "speed"):
            feel.change(value - 1 - feel.step if what == "speed" else 1 if what == "faster" else -1)
        elif what == "pinch":
            feel.keep(small=value - 1)
        elif what == "cursor":
            feel.keep(big=value - 1)
        elif what == "real":
            feel.keep(real=value)
            if "control" in on:
                on["control"].jobs.clear()
        elif what == "look":
            feel.keep(look=value)
            bar.change(value)
        elif what == "tray":
            settings.toggle(tray.place())
        elif what == "settings":
            settings.toggle(None)
        elif what == "start" and not on:
            begin()
        elif what == "stop":
            stop()
        elif what == "quit":
            stop()
            root.quit()
        if on and what in ("slower", "faster", "speed", "pinch", "cursor"):
            on["control"].pick.speed(feel.speed)
            on["control"].speed = feel.speed
            on["control"].pick.ready.open, on["control"].size = feel.pinch, feel.cursor
        elif on and what in ("hand", "eyes", "way") and mode.eyes and known is None:
            stop(), begin()                                 # the eye model comes in now
        elif on and what in ("hand", "eyes", "way"):
            on["watch"].no_eyes, would = not mode.eyes, on["control"].would
            on["control"] = control()
            on["control"].would = would

    def begin():
        nonlocal known
        on["hold"] = False
        if mode.eyes and known is None:                     # only now: one hand needs neither PyTorch nor a learned eye
            known = learned(cm, folder)
            if known is None:
                return fail(RuntimeError(modes.TEACH), "teach")
        try:
            mine = [bar.win.hwnd, settings.win.hwnd]
            w = Watch(gaze=getattr(known, "see", None))
            on.update(watch=w, mouse=desk.Busy(), control=control(), over=over.Over(1.6 * modes.CURSORS[-1] * px), last=0.0, follow=glass.Follow(1.25 * px), began=time.perf_counter(),
                      things=Things(mine=mine))
            on["press"] = press.Press(on["mouse"], mine, top_at)
            w.no_eyes = not mode.eyes
            w.on_hands = lambda found, one, t: "control" in on and on["control"].q.append(("hands", t, None, one and dict(one)))
            bar.set(error=None)
            w.start(), on["things"].start(), on["press"].start()
        except Exception as e:
            fail(e)

    def stop():
        if not on:
            return
        went = dict(on)
        on.clear()
        load = went["watch"].stop() if "watch" in went else None        # first of all
        for name, end in (("press", "stop"), ("things", "stop"), ("over", "close")):
            if name in went:
                getattr(went[name], end)()
        bar.set(hint=None, hand=False)
        if "control" in went:
            print("camera off. Understood:", dict(went["control"].would), "carried out:", dict(went.get("did", {})), load, went["things"].error or "")

    def fail(e, part=None):
        pictures = on["watch"].frames if "watch" in on else 0
        print(f"stopped: {type(e).__name__}: {e}")
        stop()
        bar.set(error=reason(part, pictures))

    def turn():
        """One picture of the pointer. Whatever goes wrong, the camera goes off."""
        try:
            if on:
                work()
        except Exception as e:
            fail(e)

    def work():
        t, c = time.perf_counter(), on["control"]
        on["hold"] = on["mouse"]()
        new = [x for x in list(on["watch"].looks) if x[0] > on["last"]]
        if new:
            on["last"] = new[-1][0]
            c.q.extend(("look", x[0], x[1]) for x in new)
        c.things(on["things"].list)
        before, p = sum(c.would.values()), on["press"]
        c.turn(t)
        if not feel.real and sum(c.would.values()) > before:
            bar.event("would " + c.done[0], t)
        while c.jobs:
            job = c.jobs.popleft()
            if feel.real:
                p.ask(*job)
        while p.said:
            what, when = p.said.popleft()
            on.setdefault("did", Counter())[what] += 1
            bar.event(what, t)
            on["things"].again = True
            on["flash"] = (52, 168, 83, .7) if what in bars.SAY else (230, 150, 40, .7), t
        on["things"].pointer, on["things"].wanted = c.pointer, t - c.seen < 2
        what, held, strong = c.glass(t)
        s = on["follow"](what, t, held)
        s.strength *= strong
        bar.set(hint=c.advice if t - c.seen < STAYS else None, hand=t - c.seen < .3, pinch=c.ratio)
        if feel.real and "flash" in on and t - on["flash"][1] < .25:
            s.tint = on["flash"][0]
        elif not feel.real and c.done and t - c.done[1] < .25:
            s.tint = (52, 168, 83, .7)
        on["over"].show([s] if s.strength > .01 else [], t)
        if on["watch"].error:
            return fail(RuntimeError(on["watch"].error), on["watch"].part)
        if on["things"].error:
            return fail(RuntimeError(on["things"].error), "buttons")
        if on["press"].error:
            return fail(RuntimeError(on["press"].error), "click")
        if t - max(c.seen, on["began"]) > AWAY:
            fail(RuntimeError("three minutes without a hand"), "away")

    def frame():
        """One beat for pointer, bar and settings; in step with the screen while the bar moves. Without the bar nobody sees that the camera is on: then it goes off."""
        nonlocal turned
        try:
            t = time.perf_counter()
            if asked():
                wishes.append(("quit", None))
            while wishes:
                wish(*wishes.popleft())
            if t - turned > .012:
                turned = t
                turn()
            show()
            wait = min(bar.tick(), settings.tick())
            smooth(wait < .01 or bool(on))
            if wait < .01:
                shell.next_picture()
                wait = 0
            elif on:
                wait = max(.001, turned + .0135 - time.perf_counter())
            root.after(round(wait * 1e3), frame)
        except Exception as e:
            fail(e)
            root.quit()
            raise

    smooth, turned = shell.Fine(), 0.0
    root.report_callback_exception = lambda kind, e, tb: print(f"stopped: {kind.__name__}: {e}")
    try:
        settings.prepare()
        root.after(1, frame)
        root.mainloop()
    finally:
        stop()
        smooth(False)
        for x in (settings, bar, tray):
            x.close()
        root.destroy()
