"""The real click, wheel and page key. The only place that touches other windows, and only right after a pinch, a pull or a flick.

Before every one: not our own windows, not a window of the block list (allowed.py), the mouse at rest. Before a click also: still the same
thing at that place, and nothing that sends, pays, deletes or approves (risky.py): that stays with the mouse. Names are compared in memory
and forgotten.
    p = Press(mouse=desk.Busy(), mine=[...]); p.start(); p.ask("click", x, y, rect); p.said -> [(what, time)]
"""
import ctypes
import queue
import threading
import time
from collections import deque
from ctypes import c_void_p

from . import desk
from . import risky

user = ctypes.WinDLL("user32")
LEFT, RIGHT, WHEEL, UP = (2, 4), (8, 16), 0x800, 2
PAGE = {1: 0x22, -1: 0x21}          # Page Down, Page Up
LEAF = 700                          # a page by the wheel, where the window under the pointer is not the one in front


class Input(ctypes.Structure):
    class _Any(ctypes.Union):
        class Mouse(ctypes.Structure):
            _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long), ("data", ctypes.c_long), ("flags", ctypes.c_ulong), ("time", ctypes.c_ulong), ("more", c_void_p)]

        class Key(ctypes.Structure):
            _fields_ = [("key", ctypes.c_ushort), ("scan", ctypes.c_ushort), ("flags", ctypes.c_ulong), ("time", ctypes.c_ulong), ("more", c_void_p)]
        _fields_ = [("mouse", Mouse), ("key", Key)]
    _fields_ = [("kind", ctypes.c_ulong), ("v", _Any)]


user.SendInput.argtypes = (ctypes.c_uint, c_void_p, ctypes.c_int)


class Hand:
    """What Windows is told. Replaced in the tests."""

    def place(self):
        return desk.Busy._place()

    def move(self, x, y):
        user.SetCursorPos(round(x), round(y))

    def _send(self, *all):
        a = (Input * len(all))(*all)
        return user.SendInput(len(a), a, ctypes.sizeof(Input)) == len(a)

    @staticmethod
    def _mouse(flags, data=0):
        i = Input(kind=0)
        i.v.mouse.flags, i.v.mouse.data = flags, data
        return i

    def click(self):
        down, up = RIGHT if user.GetSystemMetrics(23) else LEFT         # a left-handed mouse: Windows swaps them back
        return self._send(self._mouse(down), self._mouse(up))

    def wheel(self, by):
        return self._send(self._mouse(WHEEL, by))

    def key(self, k):
        a, b = Input(kind=1), Input(kind=1)
        a.v.key.key = b.v.key.key = k
        a.v.key.flags, b.v.key.flags = 1, 1 | UP
        return self._send(a, b)

    def held(self):
        """Is Shift, Ctrl, Alt, the Windows key or a mouse button down? Then a click would mean something else. No other key is looked at."""
        return any(user.GetAsyncKeyState(k) & 0x8000 for k in (1, 2, 4, 0x10, 0x11, 0x12, 0x5B, 0x5C))


class Press(threading.Thread):
    def __init__(self, mouse, mine=(), at=None, allowed=None, reader=desk.Desk, hand=None, front=lambda: desk.user.GetForegroundWindow()):
        super().__init__(daemon=True)
        self.mouse, self.mine, self.at, self.allowed, self.reader, self.hand, self.front = mouse, set(mine), at, allowed, reader, hand or Hand(), front
        self.todo, self.said, self.error, self.ended, self.took = queue.SimpleQueue(), deque(maxlen=20), None, False, 0.0
        self.pull = None                                        # the window this pull scrolls, asked once

    def ask(self, what, x, y, more=None):
        self.todo.put((what, x, y, more, time.perf_counter()))

    def stop(self):
        self.ended = True
        self.todo.put(None)

    def run(self):
        try:
            d = self.reader()
            if self.allowed is None:
                from .allowed import Allowed
                self.allowed = Allowed()
            while not self.ended:
                job = self.todo.get()
                if job is None:
                    continue
                what, x, y, more, asked = job
                if time.perf_counter() - asked > .6:            # a window held us up: that pinch is over
                    says = "late" if what == "click" else None
                else:
                    says = getattr(self, "_" + what)(d, x, y, more)
                self.took = time.perf_counter() - asked
                if says and not self.ended:
                    self.said.append((says, time.perf_counter()))
        except Exception as e:
            self.error = f"{type(e).__name__}: {e}"

    def _ours(self, d, x, y):
        """The window there if it may be touched."""
        h = self.at(x, y)
        return h if h and h not in self.mine and self.allowed.window(h, d) else None

    def _free(self):
        return not self.ended and not self.mouse() and not self.hand.held()

    def _put(self, x, y):
        """The mouse to this place. -> is it there?"""
        self.hand.move(x, y)
        self.mouse.own()
        a = self.hand.place()
        return max(abs(a[0] - x), abs(a[1] - y)) <= 2

    def _click(self, d, x, y, rect):
        h = self._ours(d, x, y)
        if not h:
            return "mouse"
        found = d.what(x, y, rect, h)
        if found is None:
            return "moved"
        x, y, *found = found
        if risky.keeps(self.allowed.program(h), found, rect, d.area(h)):
            return "mouse"
        with self.mouse.lock:
            if not self._free() or self.at(x, y) != h:
                return None
            if not self._put(x, y):
                return None
            time.sleep(.012)                                    # the thing sees the mouse come before it is pressed
            a = self.hand.place()
            if self.ended or self.at(x, y) != h or max(abs(a[0] - x), abs(a[1] - y)) > 2:
                return None
            ok = self.hand.click()
            self.mouse.own()
        return "click" if ok else "mouse"

    def _wheel(self, d, x, y, more):
        """more: (how far, is this the first of a pull)"""
        by, first = more
        if first:
            self.pull = self._ours(d, x, y)
            if not self.pull:
                return "mouse"
        if not self.pull:
            return None
        with self.mouse.lock:
            if not self._free() or self.at(x, y) != self.pull or not (self._put(x, y) if first else True):
                self.pull = None
                return None
            self.hand.wheel(by)
            self.mouse.own()
        return "scroll" if first else None

    def _page(self, d, x, y, way):
        h = self._ours(d, x, y)
        if not h:
            return "mouse"
        keys = h == self.front() and self.allowed.program(h).lower() not in risky.SETTINGS      # there the key would move a slider
        with self.mouse.lock:
            if not self._free() or self.at(x, y) != h:
                return None
            if keys and self.front() == h:
                ok = self.hand.key(PAGE[way])
            else:
                ok = self._put(x, y) and self.hand.wheel(-way * LEAF)
            self.mouse.own()
        return "page" if ok else None
