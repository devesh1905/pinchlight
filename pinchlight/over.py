"""The glass over all of Windows. It takes no click, no key and no focus, and is not in the taskbar.

  o = Over()
  o.show([follow(target, t, press)], t)      shapes in real screen pixels; [] shows nothing
  o.close()

Only a small area is ever read from the screen: what a free circle bends, and only while there is one. It stays in memory.
That happens beside show(), because Windows takes 8 ms for it. Round a button nothing is read: there the glass is rim, light and shadow.
The middle is always empty, so the real screen shows through it, sharp and never late.
Screenshots and shared screens do not show the glass: it is hidden from them, so that it does not see itself.
Call show() and close() from one thread.
"""
import ctypes
import math
import threading
import time
from ctypes import byref, c_int, c_uint, c_void_p
from ctypes.wintypes import MSG, POINT, SIZE
from dataclasses import replace

import numpy as np

from . import glass

P, I, U = c_void_p, c_int, c_uint
user = glass._dll("user32", dict(
    GetDC=(P, P), ReleaseDC=(I, P, P), ShowWindow=(I, P, I), DestroyWindow=(I, P), SetWindowPos=(I, P, P, I, I, I, I, U), GetSystemMetrics=(I, I),
    CreateWindowExW=(P, U, ctypes.c_wchar_p, ctypes.c_wchar_p, U, I, I, I, I, P, P, P, P), SetWindowDisplayAffinity=(I, P, U),
    UpdateLayeredWindow=(I, P, P, P, P, P, P, U, P, U), SetThreadDpiAwarenessContext=(P, P), PeekMessageW=(I, P, P, U, U, U), DispatchMessageW=(P, P)))
gdi = glass._dll("gdi32", dict(CreateCompatibleDC=(P, P), CreateDIBSection=(P, P, P, U, P, P, U), SelectObject=(P, P, P), DeleteObject=(I, P), DeleteDC=(I, P),
                               BitBlt=(I, P, I, I, I, I, P, I, I, U), GdiFlush=(I,)))
STYLE = 0x80000 | 0x20 | 0x08000000 | 0x8 | 0x80        # layered, lets clicks through, never active, on top, not in the taskbar
REAL = P(-4)                                            # real pixels on every monitor
GRID = 16                                               # areas grow in steps of this, so that pictures can be used again


class Bitmap:
    """A Windows picture that we can also read and write. It only ever grows. Its lowest line comes first, as in OpenGL."""

    def __init__(self):
        self.dc, self.bits, self.old, self.w, self.h = gdi.CreateCompatibleDC(None), None, None, 0, 0

    def fit(self, w, h):
        if w <= self.w and h <= self.h:
            return
        w, h = max(w, self.w), max(h, self.h)
        head, at = (U * 11)(40, w, h, 1 | 32 << 16), P()
        bits = gdi.CreateDIBSection(self.dc, head, 0, byref(at), None, 0)
        if not bits:
            raise RuntimeError(f"Windows gives no picture of {w} x {h}")
        was = gdi.SelectObject(self.dc, bits)
        self.old = self.old or was
        if self.bits:
            gdi.DeleteObject(self.bits)
        self.bits, self.w, self.h, self.at = bits, w, h, at.value
        self.data = np.ctypeslib.as_array((U * (w * h)).from_address(at.value)).reshape(h, w)

    def close(self):
        if self.bits:
            gdi.SelectObject(self.dc, self.old)
            gdi.DeleteObject(self.bits)
        if self.dc:
            gdi.DeleteDC(self.dc)
        self.dc = self.bits = self.data = None


class Seer(threading.Thread):
    """Reads small areas of the screen, one after another, only when asked. The newest is in `got[k]`: (number, area, points or None)."""

    def __init__(self):
        super().__init__(daemon=True, name="glass sees")
        self.want, self.got, self.ask, self.on, self.count = {}, {}, threading.Event(), True, 0

    def run(self):
        user.SetThreadDpiAwarenessContext(REAL)
        pic, dc = Bitmap(), user.GetDC(None)
        while self.ask.wait() and self.on:
            self.ask.clear()
            for k in (0, 1):
                area = self.want.pop(k, None)
                if area is None:
                    continue
                l, t, w, h = area
                pic.fit(w, h)
                ok = gdi.BitBlt(pic.dc, 0, pic.h - h, w, h, dc, l, t, 0x00CC0020)
                gdi.GdiFlush()
                if not ok:                              # locked, or the screen changed: ask for it anew
                    user.ReleaseDC(None, dc)
                    dc = user.GetDC(None)
                new, old = pic.data[:h, :w] & 0xffffff if ok else None, self.got.get(k)
                if new is not None and not new.any():   # protected video comes back black: rather show the real thing
                    new = None
                if old and old[1] == area and (old[2] is new if new is None or old[2] is None else np.array_equal(old[2], new)):
                    continue
                self.count += 1
                self.got[k] = self.count, area, new
        user.ReleaseDC(None, dc)
        pic.close()

    def stop(self):
        self.on = False
        self.ask.set()
        self.join(2)


class Layer:
    """One small clear window."""

    def __init__(self):
        self.hwnd = user.CreateWindowExW(STYLE, "STATIC", "glass", 0x80000000, 0, 0, 1, 1, None, None, None, None)
        if not self.hwnd:
            raise RuntimeError(f"Windows gives no window for the glass (error {ctypes.get_last_error()})")
        self.pic, self.up, self.key, self.seen, self.raised = Bitmap(), False, None, 0.0, 0.0
        self.alone = bool(user.SetWindowDisplayAffinity(self.hwnd, 0x11))       # not in captures; before Windows 10 2004 it cannot be, then nothing is read

    def put(self, box):
        x, y, w, h = box
        ok = user.UpdateLayeredWindow(self.hwnd, None, byref(POINT(x, y)), byref(SIZE(w, h)), self.pic.dc, byref(POINT(0, self.pic.h - h)), 0, byref(U(0x01FF0000)), 2)
        if not ok:
            raise RuntimeError(f"Windows does not show the glass (error {ctypes.get_last_error()})")

    def raise_(self, now):
        """Show it, above windows that came on top later."""
        if not self.up or now - self.raised > 1:
            user.SetWindowPos(self.hwnd, P(-1), 0, 0, 0, 0, 0x1 | 0x2 | 0x10 | 0x40 | 0x200)     # same size and place, never active
            self.up, self.raised = True, now

    def hide(self):
        if self.up:
            user.ShowWindow(self.hwnd, 0)
        self.up, self.key, self.seen = False, None, 0.0

    def close(self):
        if self.hwnd:
            user.DestroyWindow(self.hwnd)
            self.pic.close()
        self.hwnd = None


class Over:
    """Up to two glass cursors over everything. size: what they usually measure, only to make room at once."""
    REST = .1           # px: smaller changes are not drawn again

    def __init__(self, size=120):
        self.glass, self.layers, self.seer, self.tex = None, [], None, {}
        was = user.SetThreadDpiAwarenessContext(REAL)
        try:
            self.glass = g = glass.Glass(None, (max(64, int(size) + 96),) * 2)
            g._sheet("last")
            p = g.programs["lens"]
            g.gl.UseProgram(p.id)
            g.gl.Uniform1i(p["over"], 1)
            self.layers = [Layer(), Layer()]
            self.seer = Seer()
            self.seer.start()
        except Exception:
            self.close()
            raise
        finally:
            user.SetThreadDpiAwarenessContext(was)

    def show(self, cursors, t=0.0):
        """Draw and show. Nothing is done when nothing changed."""
        if not self.glass:
            raise RuntimeError("this Over is closed")
        was = user.SetThreadDpiAwarenessContext(REAL)
        try:
            m = MSG()
            for a in self.layers:
                while user.PeekMessageW(byref(m), a.hwnd, 0, 0, 1):
                    user.DispatchMessageW(byref(m))
            cursors = [c for c in cursors if c and c.strength > .004 and all(map(math.isfinite, (c.x, c.y, c.w, c.h)))][:2]
            groups, melt = self.glass._groups(cursors)
            for k, g in enumerate(groups):
                self._one(k, g, melt)
            for a in self.layers[len(groups):]:
                a.hide()
        finally:
            user.SetThreadDpiAwarenessContext(was)

    @staticmethod
    def _area(g, more, clip=None):
        """The area round these shapes, with so many px more. -> left, top, width, height in whole steps, or None"""
        out = []
        for c in g:
            s = 1 + math.hypot(*c.pull)
            x, y = c.w / 2 * s + more, c.h / 2 * s + more
            if math.hypot(*c.pull) > .001:              # stretched to any side
                x = y = max(x, y)
            out.append((c.x - x, c.y - y, c.x + x, c.y + y))
        l, t = (math.floor(min(v)) for v in list(zip(*out))[:2])
        r, b = (math.ceil(max(v)) for v in list(zip(*out))[2:])
        r, b = l + -(-(r - l) // GRID) * GRID, t + -(-(b - t) // GRID) * GRID
        if clip:
            l, t, r, b = max(l, clip[0]), max(t, clip[1]), min(r, clip[2]), min(b, clip[3])
        return (l, t, r - l, b - t) if r > l and b > t else None

    def _one(self, k, g, melt):
        now, a, G = time.perf_counter(), self.layers[k], self.glass
        free, got = min(map(G._free, g)), None
        if free > .02 and a.alone:
            x, y, w, h = (user.GetSystemMetrics(i) for i in (76, 77, 78, 79))       # all monitors together
            area = self._area(g, 12 + melt / 4, (x, y, x + w, y + h))
            if area:
                self.seer.want[k] = area
                self.seer.ask.set()
            got = self.seer.got.get(k)
        see = min(1, 2 * free) if got and got[2] is not None else 0.0
        a.seen = see if abs(see - a.seen) < .02 else a.seen + .35 * (see - a.seen)
        near = lambda v, s: round(v / s)
        key = (got and got[0], near(a.seen, .02), near(melt, .2), *((*(near(v, self.REST) for v in (c.x, c.y, c.w, c.h, c.radius)), near(c.press, .01),
               near(c.strength, .005), *(near(v, .003) for v in c.pull), *c.tint) for c in g))
        if key != a.key:
            box = self._area(g, 32 + melt / 4)
            self._draw(a, k, g, melt, box, got)
            a.put(box)
            a.key = key
        a.raise_(now)

    def _draw(self, a, k, g, melt, box, got):
        x, y, w, h = box
        gl, G = self.glass._here(), self.glass
        if w > G.w or h > G.h:
            G.w, G.h = max(w, G.w), max(h, G.h)
            G._sheet("last")
        a.pic.fit(w, h)
        p = G.programs["lens"]
        gl.UseProgram(p.id)
        if got and got[2] is not None:
            tex, number, size = self.tex.get(k) or (G._texture(), 0, None)
            (l, t, sw, sh), points = got[1], got[2]
            gl.BindTexture(glass.TEX, tex)
            if number != got[0]:
                if size == (sw, sh):
                    gl.TexSubImage2D(glass.TEX, 0, 0, 0, sw, sh, 0x80E1, 0x1401, points.ctypes.data)
                else:
                    gl.TexImage2D(glass.TEX, 0, 0x8058, sw, sh, 0, 0x80E1, 0x1401, points.ctypes.data)
                self.tex[k] = tex, got[0], (sw, sh)
            gl.Uniform4f(p["from"], l - x, t - y, sw, sh)
        else:
            gl.Uniform4f(p["from"], 0, 0, 1, 1)
        gl.BindFramebuffer(glass.BUFFER, G.sheets["last"][0])
        gl.Viewport(0, 0, w, h)
        gl.Disable(0x0BE2)
        gl.Uniform2f(p["size"], w, h)
        gl.Uniform1f(p["seen"], a.seen if got and got[2] is not None else 0)
        G._body(p, [replace(c, x=c.x - x, y=c.y - y) for c in g], melt)
        gl.Uniform4f(p["box"], 0, 0, w, h)              # all of it: what is not glass becomes clear
        gl.DrawArrays(5, 0, 4)
        gl.PixelStorei(0x0D02, a.pic.w)
        gl.ReadPixels(0, 0, w, h, 0x80E1, 0x1401, a.pic.at)
        gl.PixelStorei(0x0D02, 0)

    def close(self):
        """Takes the glass away and frees everything. Safe to call twice."""
        if self.seer:
            self.seer.stop()
        for a in self.layers:
            a.close()
        if self.glass:
            for tex, *_ in self.tex.values():
                self.glass._here().DeleteTextures(1, byref(U(tex)))
            self.glass.close()
        self.glass, self.layers, self.seer, self.tex = None, [], None, {}
