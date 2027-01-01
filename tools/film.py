"""Films Pinchlight on real Windows: a real browser and the real calculator, really clicked by the program. Only the hand is scripted.
It opens its own windows over a photo, films only that, and closes them again. The camera is not used.

  python tools/film.py look OUT       open the windows, save one picture and the places that light up
  python tools/film.py shoot OUT      do the scene and film it
  python tools/film.py draw OUT       put the glass, the bar and the hand on the film (the program hides its glass from recordings)

OUT is a folder outside the repo. Look through the result before it goes anywhere.
"""
import ctypes
import json
import math
import subprocess
import sys
import tempfile
import threading
import time
from ctypes import wintypes
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
ctypes.WinDLL("user32").SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
from pinchlight import aim, bar, desk, glass, over, press
from pinchlight.desktop import Control, Things, top_at
from pinchlight.modes import find
from test_gestures import Scene, shape

user = ctypes.WinDLL("user32")
user.FindWindowW.restype = wintypes.HWND
user.SetWindowPos.argtypes = (wintypes.HWND, wintypes.HWND, *(ctypes.c_int,) * 4, ctypes.c_uint)
W, H, TOP = 1920, 1080, 60          # the filmed part of a 1920 x 1200 screen
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PAGE = "https://esawebb.org/images/archive/category/nebulae/"      # pictures by ESA/Webb, NASA and CSA, CC BY 4.0
WEB, CALC = (64, 138, 1330, 944), (1446, 250, 410, 690)
RELAXED, PX, IDLE = (0, .3, .4, .5), 50, 25


def idle():
    x = (wintypes.DWORD * 2)(8, 0)
    user.GetLastInputInfo(ctypes.byref(x))
    return (ctypes.WinDLL("kernel32").GetTickCount() - x[1]) / 1000


def paper(w, h):
    """The background: a photo by Kathrine Coonjohn, Unsplash License."""
    return Image.open(ROOT / "docs" / "img" / "lake.webp").convert("RGB").resize((w, h), Image.LANCZOS)


class Stage:
    """The background, a browser with an empty guest profile, and the calculator."""

    def __init__(self):
        import tkinter as tk
        from PIL import ImageTk
        if user.FindWindowW(None, "Calculator"):
            raise SystemExit("a calculator is open already: it is not mine, so nothing was started")
        if idle() < IDLE:
            raise SystemExit(f"the laptop was used {idle():.0f} s ago: nothing was started")
        self.root = tk.Tk()
        self.root.overrideredirect(True)
        w, h = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.root.geometry(f"{w}x{h}+0+0")
        self.im = ImageTk.PhotoImage(paper(w, h))
        tk.Label(self.root, image=self.im, bd=0).pack()
        self.root.attributes("-topmost", True)
        self.root.update()
        self.back = user.GetAncestor(self.root.winfo_id(), 2)
        self.folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.edge = subprocess.Popen([EDGE, f"--user-data-dir={self.folder.name}", "--guest", "--no-first-run", "--no-default-browser-check",
                                      "--force-renderer-accessibility", "--new-window", PAGE])
        subprocess.Popen(["calc.exe"])
        self.web = self.calc = None
        end = time.time() + 25
        while time.time() < end and not (self.web and self.calc):
            self.wait(.3)
            self.web, self.calc = self.web or self.ours(), self.calc or user.FindWindowW(None, "Calculator")
        if not (self.web and self.calc):
            self.close()
            raise SystemExit("the windows did not open")
        for h_, (x, y, w_, h2) in ((self.calc, CALC), (self.web, WEB)):
            user.ShowWindow(h_, 9)
            user.SetWindowPos(h_, -1, x, y, w_, h2, 0x40)
        self.wait(5)

    def ours(self):
        """The window of the browser started here, and of no other."""
        got = []

        @ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HWND, wintypes.LPARAM)
        def each(h, _):
            pid, name = wintypes.DWORD(), ctypes.create_unicode_buffer(60)
            user.GetWindowThreadProcessId(h, ctypes.byref(pid))
            user.GetClassNameW(h, name, 60)
            if pid.value == self.edge.pid and name.value == "Chrome_WidgetWin_1" and user.IsWindowVisible(h):
                got.append(h)
            return 1
        user.EnumWindows(each, 0)
        return got[0] if got else None

    def wait(self, s):
        end = time.time() + s
        while time.time() < end:
            self.root.update()
            time.sleep(.01)

    def close(self):
        for h in (self.calc, self.web):
            if h:
                user.PostMessageW(wintypes.HWND(h), 0x10, 0, 0)
        try:
            self.edge.wait(6)
        except subprocess.TimeoutExpired:
            self.edge.kill()
        self.root.destroy()
        time.sleep(.5)
        self.folder.cleanup()


class Eye(threading.Thread):
    """Films the part of the screen, each picture with its time."""

    def __init__(self, out):
        super().__init__(daemon=True)
        self.out, self.times, self.on = out, [], True

    def run(self):
        over.user.SetThreadDpiAwarenessContext(over.REAL)
        pic, dc = over.Bitmap(), over.user.GetDC(None)
        pic.fit(W, H)
        f = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr0", "-s", f"{W}x{H}", "-r", "30", "-i", "-",
                              "-vf", "vflip", "-c:v", "libx264", "-preset", "ultrafast", "-qp", "8", "-pix_fmt", "yuv444p", str(self.out)], stdin=subprocess.PIPE)
        n, began = 0, time.perf_counter()
        while self.on:
            time.sleep(max(0, began + n / 30 - time.perf_counter()))
            n += 1
            self.times.append(time.perf_counter())
            over.gdi.BitBlt(pic.dc, 0, 0, W, H, dc, 0, TOP, 0x00CC0020)
            over.gdi.GdiFlush()
            f.stdin.write(pic.data.tobytes())
        f.stdin.close()
        f.wait()
        over.user.ReleaseDC(None, dc)
        pic.close()


def grab():
    pic, dc = over.Bitmap(), over.user.GetDC(None)
    pic.fit(W, H)
    over.gdi.BitBlt(pic.dc, 0, 0, W, H, dc, 0, TOP, 0x00CC0020)
    a = pic.data[::-1].copy()
    over.user.ReleaseDC(None, dc)
    return Image.fromarray(np.stack([a >> 16 & 255, a >> 8 & 255, a & 255], -1).astype(np.uint8))


def look(out):
    s = Stage()
    try:
        im, found = grab(), {}
        d = desk.Desk()
        for name, h in (("web", s.web), ("calc", s.calc)):
            found[name] = [[round(v) for v in r[:4]] for r in d.targets(h)]
        im.save(out / "look.png")
        (out / "look.json").write_text(json.dumps(found))
        print({k: len(v) for k, v in found.items()})
    finally:
        s.close()


class Touched(Exception):
    pass


class Player:
    """The program as in desktop.py, with a scripted hand in place of the camera."""

    def __init__(self, stage):
        self.s = stage
        self.c = Control((W / PX, 1200 / PX), PX, None, find("hand"), lambda: self.hold, 1.0)
        self.mouse, self.hold, self.follow = desk.Busy(), False, glass.Follow(1.25 * PX)
        self.things = Things(mine=[stage.back])
        self.press = press.Press(self.mouse, [stage.back], top_at)
        self.things.start(), self.press.start()
        self.scene, self.place, self.log, self.said, self.flash = Scene(noise=.004), np.array([.5, .42]), [], [], None

    def play(self, seconds, pinch=0., toward=None, by=(0, 0), turn=None):
        """turn: (from, to) degrees the hand turns from the wrist."""
        began, c = time.perf_counter(), self.c
        end = began + seconds
        while (t := time.perf_counter()) < end:
            at = c.pointer
            if toward is not None and at is not None:
                d = np.array([-(toward[0] - at[0]), toward[1] - at[1]]) / PX * .0016
                self.place = self.place + np.clip(d, -.0062, .0062)
            self.place = self.place + by
            if turn:
                self.scene.roll = math.radians(turn[0] + (turn[1] - turn[0]) * min(1, (t - began + 1 / 30) / seconds))
            h = self.scene.hand(shape(RELAXED, pinch), self.place)
            c.q.append(("hands", t, None, h))
            while (t2 := time.perf_counter()) < t + 1 / 30:
                self.beat(t2, h, pinch)
                time.sleep(.006)

    def beat(self, t, h, pinch):
        c, p = self.c, self.press
        self.hold = self.mouse()
        if self.hold:                       # somebody is at the laptop: their windows may come up
            raise Touched("the laptop was touched: the film is thrown away")
        c.things(self.things.list)
        c.turn(t)
        while c.jobs:
            p.ask(*c.jobs.popleft())
        while p.said:
            what, when = p.said.popleft()
            self.said.append((what, t))
            self.things.again = True
            self.flash = ((52, 168, 83, .7) if what in bar.SAY else (230, 150, 40, .7)), t
        self.things.pointer, self.things.wanted = c.pointer, True
        what, held, strong = c.glass(t)
        g = self.follow(what, t, held)
        if self.flash and t - self.flash[1] < .25:
            g.tint = self.flash[0]
        self.log.append((t, [g.x, g.y, g.w, g.h, g.radius, g.press, g.strength * strong, list(map(float, g.tint)), list(map(float, g.pull))],
                         float(c.ratio), (np.asarray(h["points"])[:, :2] / 1280).tolist()))
        self.s.root.update()
        for x in (self.things, p):
            if x.error:
                raise RuntimeError(x.error)

    def stop(self):
        self.things.stop(), self.press.stop()


def shoot(out):
    plan = json.loads((out / "plan.json").read_text())
    s = Stage()
    p = eye = None
    good = False
    try:
        p, eye = Player(s), Eye(out / "raw.mkv")
        p.play(1.5)
        eye.start()
        for step in plan:
            kind, *v = step
            if kind == "go":
                p.play(v[2], toward=(v[0], v[1]))
            elif kind == "to":                                  # the nearest thing at least so large
                x, y, least, seconds = v
                found = [q for q in p.things.list if (q[2] - q[0]) * (q[3] - q[1]) >= least]
                q = min(found, key=lambda q: math.dist(aim.middle(q[:4]), (x, y)))
                print("goes to", q)
                # a big picture is pointed at where it shows, not at its edge
                p.play(seconds, toward=(min(q[2] - 60, max(q[0] + 60, x)), min(q[3] - 60, max(q[1] + 60, y))) if least > 5e4 else aim.middle(q[:4]))
            elif kind == "flick":
                p.play(.25, turn=(0, -20))
                p.play(.17, turn=(-20, 45), by=(.008, 0))
                p.play(.45, turn=(45, 0), by=(-.003, 0))
                p.play(v[0])
            elif kind == "pinch":
                p.play(.22, pinch=1.)
                p.play(v[0])
            elif kind == "pull":
                p.play(.25, pinch=1.)
                p.play(v[1], pinch=1., by=(0, v[0]))
                p.play(v[2])
            elif kind == "turn":
                p.play(.2, pinch=1.)
                p.play(.35, pinch=1., by=(v[0], 0))
                p.play(v[1])
            elif kind == "rest":
                p.play(v[0])
        print("carried out:", [w for w, _ in p.said], "wanted:", dict(p.c.would))
        good = True
    except Touched as e:
        print(e)
    finally:
        if eye and eye.is_alive():
            eye.on = False
            eye.join(20)
        if not good:
            (out / "raw.mkv").unlink(missing_ok=True)
        if p:
            p.stop()
        s.close()
    if not good:
        return
    (out / "log.json").write_text(json.dumps(dict(log=p.log, said=p.said, times=eye.times)))
    gaps = np.diff(eye.times) * 1e3
    print(f"{len(eye.times)} pictures, gap median {np.median(gaps):.0f} ms, longest {gaps.max():.0f} ms")


BONES = [(0, 1, 2, 3, 4), (0, 5, 6, 7, 8), (5, 9, 10, 11, 12), (9, 13, 14, 15, 16), (13, 17, 18, 19, 20), (0, 17)]


def hand(points, pinched, size=184):
    """The hand as a small card, mirrored, as one sees oneself."""
    z = 3
    im = Image.new("RGBA", (size * z, size * z))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, size * z - 1, size * z - 1), 26 * z, fill=(16, 20, 30, 214))
    p = np.asarray(points)
    p = (p - (p[0] + p[9]) / 2) * (-1, 1) * size * z * 2.9 + (size * z * .5, size * z * .58)
    for b in BONES:
        d.line([tuple(p[i]) for i in b], fill=(226, 236, 244, 255), width=5 * z, joint="curve")
    for i, (x, y) in enumerate(p):
        r, c = (9 * z, (255, 150, 30, 255)) if i in (4, 8) and pinched else (5 * z, (255, 255, 255, 255))
        d.ellipse((x - r, y - r, x + r, y + r), fill=c)
    return im.resize((size, size), Image.LANCZOS)


def draw(out):
    k = json.loads((out / "log.json").read_text())
    log, said, times = k["log"], sorted(k["said"], key=lambda x: x[1]), k["times"]
    at = np.array([x[0] for x in log])
    g = glass.Glass(None, (W, H))
    b = bar.Bar("island", scale=1.5, middle=0, quiet=True)
    b.left, b.failed, b.mouse = 0, -99., lambda *q: None
    b.skin.backdrop(1, (0, 0, b.W, b.H), np.full((b.H, b.W), 0x5896ba, np.uint32))
    b.judge(np.full((60, b.W), 0x5896ba, np.uint32))
    read = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-i", str(out / "raw.mkv"), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    write = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", "30", "-i", "-",
                              "-c:v", "libx264", "-preset", "fast", "-qp", "10", "-pix_fmt", "yuv420p", str(out / "film.mkv")], stdin=subprocess.PIPE)
    began = times[0]
    for i in range(60):
        b.set(on=True, hand=True, pinch=.9)
        b.tick((i - 60) / 60)
    for t in times:
        raw = read.stdout.read(W * H * 3)
        if len(raw) < W * H * 3:
            break
        _, s, ratio, points = log[max(0, int(np.searchsorted(at, t)) - 1)]
        im = Image.frombytes("RGB", (W, H), raw)
        while said and said[0][1] <= t:
            b.event(said.pop(0)[0], t - began)
        b.set(on=True, hand=True, pinch=ratio)
        b.tick(t - began)
        over_ = Image.fromarray(b.skin.picture(b.shown), "RGBA")
        im.paste(over_, ((W - b.W) // 2, 0), over_)
        g.picture("screen", im)
        x, y, w, h, r, pressed, strong, tint, pull = s
        g.frame([("screen", W / 2, H / 2, 1, 1)], [glass.Shape(x, y - TOP, w, h, r, press=pressed, strength=strong, tint=tuple(tint), pull=tuple(pull))])
        im = g.read()
        card = hand(points, ratio < .3)
        im.paste(card, (1655 - 92, H - 184 - 14), card)       # below the calculator
        write.stdin.write(im.tobytes())
    write.stdin.close()
    write.wait(), read.wait()
    g.close(), b.close()


if __name__ == "__main__":
    out = Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    dict(look=look, shoot=shoot, draw=draw)[sys.argv[1]](out)
