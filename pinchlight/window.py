"""Test window for look and pinch. Clicks nothing, moves nothing, saves no picture.

  python -m pinchlight.window            all parts, in order
  python -m pinchlight.window pinch      one part (first, dark, moved, pinch, work, later, weak)

The camera goes on only when Space is pressed on a card, and off at the end of each part. Escape ends everything.
Results (numbers only) go to the folder .pinchlight in your home folder.
"""
import ctypes
import json
import random
import sys
import time
import tkinter as tk
from datetime import datetime

import numpy as np

from . import calc
from .paths import HOME as OUT
from .watch import Watch

ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
BACK, INK, SOFT, MARK = "#dfe3e7", "#15191d", "#59636d", "#b45300"   # light, like most pages
LIGHT = BACK, INK, SOFT, MARK
PARTS = ["first", "dark", "moved", "pinch", "work", "later", "weak"]
SETUP = [(x, y) for y in (.5, .05, .95) for x in (.5, .04, .96)] + [(.27, .28), (.73, .28), (.73, .72), (.27, .72)]
# Leaning belongs in the setup: without it the first trial was 38 cm off after leaning back.
MOVING = [("Keep looking at the dot, and slowly turn and nod your head a little.", [(.5, .5), (.12, .15), (.88, .85)]),
          ("Now lean back, and keep looking at the dot.", [(.88, .15), (.12, .85), (.5, .3)]),
          ("Now come a little closer, and keep looking at the dot.", [(.12, .3), (.88, .7), (.5, .8)])]
KINDS = ["geo", "geo+eye"]


class GDI:
    @staticmethod
    def screen_cm():
        dc = ctypes.windll.user32.GetDC(0)
        g = ctypes.windll.gdi32.GetDeviceCaps
        mm = g(dc, 4), g(dc, 6)
        ctypes.windll.user32.ReleaseDC(0, dc)
        return mm[0] / 10, mm[1] / 10

    @staticmethod
    def idle():
        """Seconds since any key or mouse move. Which key is never known."""
        class L(ctypes.Structure):
            _fields_ = [("size", ctypes.c_uint), ("time", ctypes.c_uint)]
        l = L(8, 0)
        ctypes.windll.user32.GetLastInputInfo(ctypes.byref(l))
        return ((ctypes.windll.kernel32.GetTickCount() - l.time) & 0xffffffff) / 1000


class Stop(Exception):
    pass


class App:
    def __init__(self, parts, source=None, quick=1.0):
        self.parts, self.source, self.quick = parts, source, quick
        self.root = tk.Tk()
        self.root.title("Pinchlight measuring")
        self.root.configure(bg=BACK)
        self.W, self.H = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.cm = GDI.screen_cm()
        self.c = tk.Canvas(self.root, bg=BACK, highlightthickness=0)
        self.c.pack(fill="both", expand=True)
        self.over, self.space = False, False
        self.root.bind("<Escape>", lambda e: self.end())
        self.root.bind("<space>", lambda e: setattr(self, "space", True))
        self.root.protocol("WM_DELETE_WINDOW", self.end)
        self.watch = None
        self.fits, self.done, self.minutes = {}, {}, 10
        self.results = dict(when=datetime.now().isoformat(timespec="seconds"), screen_cm=self.cm, screen_px=(self.W, self.H), parts=self.done)
        OUT.mkdir(parents=True, exist_ok=True)
        self.file = OUT / f"{datetime.now():%m%d-%H%M%S}.json"

    # -- small helpers --
    def end(self):
        self.over = True

    def wait(self, sec, until=None):
        t = time.perf_counter() + sec
        while time.perf_counter() < t:
            self.root.update()
            if self.over:
                raise Stop
            if self.watch and self.watch.error:
                raise RuntimeError(self.watch.error)
            if until and until():
                return True
            time.sleep(.004)
        return False

    def full(self, on):
        self.root.overrideredirect(False)
        self.root.attributes("-topmost", on)
        self.root.attributes("-fullscreen", on)
        self.root.configure(cursor="none" if on else "")
        self.root.update()

    def text(self, y, s, size=20, color=INK, tag="t"):
        self.c.create_text(self.W / 2, self.H * y, text=s, fill=color, font=("Segoe UI", size), width=self.W * .62, justify="center", tags=tag)

    def card(self, title, body, foot="Space: start, the camera goes on.     Esc: stop."):
        self.full(True)
        self.root.deiconify()
        self.root.focus_force()
        self.c.delete("all")
        self.text(.30, title, 30)
        self.text(.50, body, 19, SOFT)
        self.text(.76, foot, 17, MARK)
        self.space = False
        if self.source:
            self.wait(.2)
            return
        while not self.wait(3600, lambda: self.space):
            pass

    def camera(self, on, **k):
        if on:
            self.watch = Watch(source=self.source, **k)
            self.watch.start()
            self.c.delete("all")
            self.text(.5, "Camera is on. One moment.", 20, SOFT)
            ok = self.wait(12, lambda: self.watch.frames > 5 and (not k.get("face", True) or self.watch.face_seen))
            if not ok:
                self.watch.stop(); self.watch = None
                raise RuntimeError("no face or no picture within 12 seconds")
            return
        w, self.watch = self.watch, None
        return w.stop()

    def place(self, x, y):
        """Screen share to centimetres from the camera (top middle)."""
        return (x - .5) * self.cm[0], y * self.cm[1] + .5

    def dot(self, x, y, seconds, hint=None):
        """Slide there, shrink, collect. -> looks while the dot stood still."""
        x0, y0 = getattr(self, "at", (.5, .5))
        t0 = time.perf_counter()
        go, settle = .35 * self.quick, .5 * self.quick
        while (s := time.perf_counter() - t0) < go + settle + seconds:
            k = min(1, s / go)
            k = k * k * (3 - 2 * k)
            r = 17 - 10 * min(1, max(0, s - go) / settle)
            px, py = (x0 + (x - x0) * k) * self.W, (y0 + (y - y0) * k) * self.H
            self.c.delete("d")
            self.c.create_oval(px - r, py - r, px + r, py + r, fill=INK, outline="", tags="d")
            self.c.create_oval(px - 2, py - 2, px + 2, py + 2, fill="#d03030", outline="", tags="d")
            self.wait(.012)
        self.at = x, y
        return self.watch.since(t0 + go + settle, t0 + go + settle + seconds)

    # -- parts --
    def learn_dots(self):
        self.c.delete("all"); self.at = (.5, .5)
        f, at, dot, patch, wt, more = [], [], [], [], [], []

        def add(n, x, y, looks, w):
            for t, v, p, q in looks:
                more.append(q)
                f.append(v); patch.append(p); at.append(self.place(x, y)); dot.append(n); wt.append(w)
        for n, (x, y) in enumerate(SETUP):
            add(n, x, y, self.dot(x, y, .8 * self.quick), 1)
        n = 100
        for say, spots in MOVING:
            self.c.delete("h")
            self.text(.42, say, 24, INK, "h")
            self.wait(3 * self.quick)
            for x, y in spots:
                add(n, x, y, self.dot(x, y, 1.8 * self.quick), 2)
                n += 1
        self.c.delete("h")
        S = [np.array(v) for v in (f, at, dot, patch, wt)]
        if len(set(dot)) < 17:
            raise RuntimeError(f"eyes seen on only {len(set(dot))} of 22 dots")
        f, at, dot, patch, wt = S
        self.fits, promise = {}, {}
        for k in KINDS:
            P = patch if k == "geo+eye" else None
            promise[k] = float(np.median(calc.left_out(k, f, at, dot, P, wt)))
            self.fits[k] = calc.learn(k, f, at, dot, P, wt)
        self.pick = min(promise, key=promise.get)              # chosen on setup dots only, never on test dots
        self.save_setup(f, at, dot, wt)
        self.raw("setup", f, more, at, dot)
        return dict(promised_cm=promise, chosen=self.pick, dots=len(set(dot)))

    def save_setup(self, f, at, dot, wt):
        """Numbers only. The eye patches are tiny pictures: they stay in memory."""
        if not self.source:
            np.savez(OUT / "setup.npz", f=f, at=at, dot=dot, wt=wt)

    def raw(self, name, f, more, at, dot):
        if not self.source:
            np.savez_compressed(self.file.with_name(f"{self.file.stem}-{name}.npz"), f=f, more=more, at=at, dot=dot)

    def old_setup(self):
        p = OUT / "setup.npz"
        if self.fits or not p.exists():
            return
        z = np.load(p)
        self.fits = {k: calc.learn(k, z["f"], z["at"], z["dot"], None, z["wt"]) for k in KINDS[:1]}
        m = {k: np.median(calc.left_out(k, z["f"], z["at"], z["dot"], None, z["wt"])) for k in self.fits}
        self.pick = min(m, key=m.get)

    def test_dots(self, seed):
        rng = random.Random(seed)
        spots = [((i + rng.uniform(.15, .85)) / 5, (j + rng.uniform(.15, .85)) / 4) for i in range(5) for j in range(4)]
        rng.shuffle(spots)
        self.c.delete("all"); self.at = (.5, .5)
        want, got, raw, lost = [], {k: [] for k in self.fits}, [], 0
        spread, keep = [], ([], [], [], [])
        for n, (x, y) in enumerate(spots):
            looks = self.dot(x, y, .8 * self.quick)
            if len(looks) < 4:
                lost += 1
                continue
            F, P = np.array([l[1] for l in looks]), np.array([l[2] for l in looks])
            want.append(self.place(x, y))
            for l in looks:
                for a, b in zip(keep, (l[1], l[3], self.place(x, y), n)):
                    a.append(b)
            for k, fit in self.fits.items():
                pts = fit.point(F, P)
                got[k].append(calc.rest(pts).tolist())
                if k == self.pick:
                    spread.append(float(np.median(np.hypot(*(pts - np.median(pts, 0)).T))))
            raw.append(np.round(np.median(F, 0), 5).tolist())
        self.raw(seed, *keep)
        if not want:
            raise RuntimeError("eyes not seen on any test dot")
        r = dict(chosen=self.pick, lost=lost, jitter_cm=float(np.median(spread)), **{k: calc.misses(got[k], want) for k in got})
        r["one_dot_fix"] = self.after_one_dot(got[self.pick], want)
        r["numbers"] = dict(want=want, got=got, looks=raw)
        return r

    @staticmethod
    def after_one_dot(got, want):
        """How good it would be if one real click had just put it right: shift by the first dot's error, judge on the rest."""
        g, w = np.array(got), np.array(want)
        return calc.misses((g - (g[0] - w[0]))[1:], w[1:]) if len(g) > 3 else None

    def eyes(self, name, title, body, setup=False):
        if not setup:
            self.old_setup()
            if not self.fits:
                raise RuntimeError("the first part has not been done yet")
        self.card(title, body)
        self.camera(True, hand=False)
        r = {}
        if setup:
            r["setup"] = self.learn_dots()
            self.c.delete("all")
            self.text(.5, "Good. Sit as usual again. Twenty more dots.", 24)
            self.wait(3 * self.quick)
        r["test"] = self.test_dots(name)
        r["load"] = self.camera(False)
        m = r["test"][self.pick]
        self.done[name] = r
        self.keep()
        self.show(f"Typical miss {m['typical']:.1f} cm, worst {m['worst']:.1f} cm.  Camera is off.")

    def do_first(self):
        self.eyes("first", "Your eyes", "Sit as you always do. Look at each dot until it moves on, first 22 for learning, then 20 for testing. In between it asks you to lean back and to come closer. Then sit as usual again.\n\nAbout 90 seconds.", True)

    def do_dark(self):
        self.shade(True)
        self.eyes("dark", "Eyes: dark screen", "Same again, on a dark screen. Sit as usual and look at 20 dots.\n\nAbout 35 seconds.")
        self.shade(False)

    def shade(self, dark):
        """A light screen may mirror in glasses; a dark one gives the camera less light. Both are measured."""
        global BACK, INK, SOFT, MARK
        BACK, INK, SOFT, MARK = ("#2b3036", "#f2f4f6", "#a9b2bb", "#ffb454") if dark else LIGHT
        self.c.configure(bg=BACK)

    def do_moved(self):
        self.eyes("moved", "Sit differently", "Shift in your chair: lean back or to one side, as you do after a while, and stay there. Then look at 20 dots.\n\nAbout 35 seconds.")

    def do_later(self):
        self.eyes("later", "After a while", "Sit as you like. Look at 20 dots.\n\nAbout 35 seconds.")

    def do_weak(self):
        self.eyes("weak", "Weak light", "Switch off or dim the light in the room, so only the screen lights your face. Then look at 20 dots.\n\nAbout 35 seconds.")

    def pinches(self):
        p, rows = calc.Pinch(), []

        self.shapes = shapes = ([], [])

        def on_hand(h, t, more):
            if more is not None:
                shapes[0].append(t); shapes[1].append(more.astype(np.float32))
            e = p(h[0] if h else None, t)
            rows.append((round(t, 4), *([round(v, 4) for v in h] if h else (None, None, None)), e, round((time.perf_counter() - t) * 1e3, 1) if e else None))
        self.watch.on_hand = on_hand
        return p, rows

    def keep_shapes(self, name):
        if not self.source:
            np.savez_compressed(self.file.with_name(f"{self.file.stem}-hand-{name}.npz"), t=self.shapes[0], more=self.shapes[1])

    def do_pinch(self):
        self.card("Pinch", "Touch thumb and first finger together, short and small, each time the circle fills. 50 times with your hand raised in front of the camera, then 50 times with your hand resting on the desk or armrest.\n\nThe word below tells you if I can see your hand. The circles come at uneven times: wait for each one. About three and a half minutes.")
        self.camera(True, face=True, hand=True)
        p, rows = self.pinches()
        r, rng = {}, random.Random(7)
        n = max(2, int(50 * self.quick))
        for half, say in (("raised", "Hand raised"), ("resting", "Hand resting on the desk or armrest, first finger and thumb towards the camera")):
            self.c.delete("all")
            self.text(.22, say, 24)
            for s in range(int(5 * self.quick), 0, -1):
                self.c.delete("n"); self.text(.5, str(s), 60, SOFT, "n"); self.wait(1)
            self.c.delete("n")
            asked, a0 = [], time.perf_counter()
            for k in range(n):
                t = time.perf_counter()
                asked.append(t)
                gap = rng.uniform(1.4, 2.6)      # uneven, so nobody can pinch in rhythm
                while (s := time.perf_counter() - t) < gap:
                    self.c.delete("d")
                    x, y, on = self.W / 2, self.H / 2, s < .35
                    self.c.create_oval(x - 60, y - 60, x + 60, y + 60, fill=MARK if on else BACK, outline=MARK, width=3, tags="d")
                    self.c.create_text(x, y + 110, text=f"{k + 1} of {n}", fill=SOFT, font=("Segoe UI", 16), tags="d")
                    see = time.perf_counter() - self.watch.hand_seen < .3
                    self.c.create_text(x, y + 150, text="I see your hand" if see else "I do not see your hand", fill=SOFT if see else "#c02020", font=("Segoe UI", 16), tags="d")
                    self.wait(.02)
            end = time.perf_counter()
            mine = [x for x in rows if a0 <= x[0] <= end]
            downs = [x for x in mine if x[4] == "down"]
            m = calc.count(asked, [x[0] for x in downs], 1.4)
            m["hand_in_view_percent"] = round(100 * float(np.mean([x[1] is not None for x in mine])), 1) if mine else 0
            m["answer_ms"] = float(np.median([x[5] for x in downs])) if downs else None
            m["answer_ms_slowest"] = max((x[5] for x in downs), default=None)
            m["ended_as"] = {k: sum(x[4] == k for x in mine) for k in ("click", "hold")}
            m["numbers"] = dict(asked=asked, rows=mine)
            r[half] = m
        r["load"] = self.camera(False)
        self.done["pinch"] = r
        self.keep_shapes("pinch")
        self.keep()
        self.show(f"Seen {r['raised']['seen']} of {n} raised, {r['resting']['seen']} of {n} resting.  Camera is off.")

    def do_work(self):
        minutes = self.minutes
        self.card("Ten minutes of your own work", "This window gets small and sits in the corner. The camera stays on for ten minutes. Type, drink, talk, scratch your head, use the mouse: anything, but no pinching on purpose. I count wrong pinches. Nothing is clicked.\n\nStop in the corner ends it at once.")
        self.camera(True, face=True, hand=True)
        p, rows = self.pinches()
        self.full(False)
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        w, h = 330, 64
        self.root.geometry(f"{w}x{h}+{self.W - w - 16}+16")
        self.c.delete("all")
        self.c.create_oval(16, 26, 28, 38, fill="#d03030", outline="")
        b = self.c.create_text(w - 40, h / 2, text="Stop", fill=MARK, font=("Segoe UI", 13, "bold"))
        cut = []
        self.c.tag_bind(b, "<Button-1>", lambda e: cut.append(1))
        t0, false, k = time.perf_counter(), [], len(rows)
        while (s := time.perf_counter() - t0) < minutes * 60 and not cut:
            left = max(0, minutes * 60 - s)
            self.c.delete("n")
            self.c.create_text(40, h / 2, anchor="w", text=f"Camera on   {int(left // 60)}:{int(left % 60):02d}", fill=INK, font=("Segoe UI", 13), tags="n")
            self.wait(.1)
            while k < len(rows):
                if rows[k][4] in ("click", "hold"):
                    false.append(dict(at=round(rows[k][0] - t0, 1), what=rows[k][4], since_input=round(GDI.idle(), 2)))
                k += 1
        s = time.perf_counter() - t0
        load = self.camera(False)
        self.root.overrideredirect(False)
        self.keep_shapes("work")
        self.done["work"] = dict(minutes=round(s / 60, 2), false=len(false), false_not_typing=sum(x["since_input"] > .5 for x in false), events=false,
                                 hand_in_view_percent=round(100 * float(np.mean([x[1] is not None for x in rows])), 1) if rows else 0, load=load,
                                 numbers=[x for x in rows if x[1] is not None])
        self.keep()
        self.full(True)
        self.show(f"{len(false)} wrong pinches in {s / 60:.1f} minutes.  Camera is off.")

    def show(self, s):
        self.full(True)
        self.c.delete("all")
        self.text(.5, s, 24)
        self.wait(3 * self.quick)

    def keep(self):
        if not self.source:
            self.file.write_text(json.dumps(self.results))

    def run(self):
        try:
            for p in self.parts:
                getattr(self, "do_" + p)()
        except Stop:
            print("stopped by the user")
        except RuntimeError as e:
            self.results["error"] = str(e)
            print("stopped:", e)
        finally:
            if self.watch:
                self.watch.stop()
            self.root.destroy()
        self.keep()
        return self.results


if __name__ == "__main__":
    parts = sys.argv[1:] or PARTS
    if bad := [p for p in parts if p not in PARTS]:
        sys.exit(f"unknown part {bad}; choose from {PARTS}")
    a = App(parts)
    a.run()
    print("camera off, results in", a.file)
