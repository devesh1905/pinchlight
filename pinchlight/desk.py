"""What can be clicked on the screen: places and kinds only, from Windows' own list (UI Automation). Reads, never clicks.

Of the things themselves no name, text or value is asked for (only a browser's address line, see allowed.py, and the name of a thing that is
about to be clicked, see risky.py), and password fields are left out by Windows itself. No download: plain COM by ctypes.
    d = Desk(); d.targets(window)  -> [(left, top, right, bottom, kind)] in screen pixels, smallest things first
Use one Desk per thread. A window that hangs can hold a call for at most WAIT.
"""
import ctypes
import re
import threading
import time
from ctypes import POINTER, byref, c_int, c_long, c_short, c_ulong, c_ushort, c_void_p
from ctypes.wintypes import DWORD, HWND, POINT, RECT

ole, auto, user = ctypes.OleDLL("ole32"), ctypes.OleDLL("oleaut32"), ctypes.WinDLL("user32", use_last_error=True)
user.GetWindow.restype = user.GetForegroundWindow.restype = user.GetAncestor.restype = HWND
user.SetThreadDpiAwarenessContext.restype, user.SetThreadDpiAwarenessContext.argtypes = c_void_p, (c_void_p,)
user.GetWindow.argtypes, user.GetAncestor.argtypes = (HWND, ctypes.c_uint), (HWND, ctypes.c_uint)
WAIT = 1500                     # ms
MOST = 1500                     # things in one window
RECTANGLE, KIND, ENABLED, CONTROL, PASSWORD, OFF, INVOKE, TOGGLE, SELECT, EXPAND, VALUE = (
    30001, 30003, 30010, 30016, 30019, 30022, 30031, 30041, 30036, 30028, 30043)
KINDS = {50000: "button", 50002: "check", 50003: "choice", 50004: "field", 50005: "link", 50007: "item", 50011: "menu", 50013: "radio",
         50019: "tab", 50024: "item", 50029: "item", 50031: "button", 50006: "picture", 50035: "button"}


class Guid(ctypes.Structure):
    _fields_ = [("a", c_ulong), ("b", c_ushort), ("c", c_ushort), ("d", ctypes.c_ubyte * 8)]

    def __init__(self, s):
        super().__init__()
        ole.CLSIDFromString(ctypes.c_wchar_p(s), byref(self))


class Variant(ctypes.Structure):
    class Value(ctypes.Union):
        _fields_ = [("i", c_long), ("b", c_short), ("p", c_void_p), ("room", ctypes.c_byte * 16)]
    _fields_ = [("kind", c_ushort), ("r", c_ushort * 3), ("v", Value)]


auto.VariantClear.argtypes = [POINTER(Variant)]


class Com:
    """One COM object; methods are called by their place in its table."""

    def __init__(self, p):
        self.p = p

    def __call__(self, n, *args, types=()):
        table = ctypes.cast(ctypes.cast(self.p, POINTER(c_void_p))[0], POINTER(c_void_p))
        return ctypes.WINFUNCTYPE(ctypes.HRESULT, c_void_p, *types)(table[n])(self.p, *args)

    def get(self, n, *args, types=()):
        """A method whose last argument gives back another object."""
        out = c_void_p()
        self(n, *args, byref(out), types=(*types, POINTER(c_void_p)))
        return Com(out.value) if out.value else None

    def __del__(self):
        if self.p and ctypes:
            table = ctypes.cast(ctypes.cast(self.p, POINTER(c_void_p))[0], POINTER(c_void_p))
            ctypes.WINFUNCTYPE(c_ulong, c_void_p)(table[2])(self.p)
            self.p = None


class Desk:
    ONE = threading.Lock()
    known = {}                  # (window, place) -> the thing itself, of the newest readings; shared by the threads, so that a click finds the very thing that was lit

    def __init__(self):
        with self.ONE:                                          # Windows fails now and then when two threads start at the same moment
            self._start()

    def _start(self):
        user.SetThreadDpiAwarenessContext(c_void_p(-4))         # real pixels, whatever the display scale
        try:
            ole.CoInitializeEx(None, 0)
        except OSError:                                         # this thread has it already, another way
            pass
        p = c_void_p()
        ole.CoCreateInstance(byref(Guid("{E22AD333-B25F-460C-83D0-0581107395C9}")), None, 1,      # CUIAutomation8, IUIAutomation2
                             byref(Guid("{34723AFF-0C9D-49D0-9896-7AB52DF8CD8A}")), byref(p))
        self.a = Com(p.value)
        self.a(61, WAIT, types=(DWORD,))                        # connection and answer time limits
        self.a(63, WAIT, types=(DWORD,))
        both = lambda x, y: self.a.get(25, x.p, y.p, types=(c_void_p, c_void_p))
        self.seen = both(self._is(CONTROL, True), both(self._is(OFF, False), both(self._is(PASSWORD, False), self._is(ENABLED, True))))
        self.cache = self.a.get(20)
        for n in (RECTANGLE, KIND, INVOKE, TOGGLE, SELECT, EXPAND, VALUE):
            self.cache(3, n, types=(c_int,))

    def _is(self, what, yes):
        v = Variant()
        v.kind, v.v.b = 11, -1 if yes else 0
        return self.a.get(23, what, v, types=(c_int, Variant))

    @staticmethod
    def _value(e, what):
        v = Variant()
        e(12, what, byref(v), types=(c_int, POINTER(Variant)))
        try:
            if v.kind == 0x2005:                                # a rectangle: left, top, width, height
                x = (ctypes.c_double * 4).from_address(ctypes.cast(c_void_p(v.v.p + 16), POINTER(c_void_p))[0])
                return tuple(x)
            return v.v.i if v.kind == 3 else bool(v.v.b) if v.kind == 11 else None
        finally:
            auto.VariantClear(byref(v))

    def address(self, window):
        """What a browser shows in its address line, or None. Only to check it against the block list."""
        v = Variant()
        try:
            v.kind, v.v.i = 3, 50004
            field = self.a.get(23, KIND, v, types=(c_int, Variant))         # kept in hand while it is used
            e = self.a.get(6, window, types=(HWND,)).get(5, 4, field.p, types=(c_int, c_void_p))
            if not e:
                return None
            v = Variant()
            e(10, 30045, byref(v), types=(c_int, POINTER(Variant)))
            try:
                return ctypes.wstring_at(v.v.p) if v.kind == 8 and v.v.p else None
            finally:
                auto.VariantClear(byref(v))
        except OSError:
            return None

    def area(self, window):
        r = RECT()
        user.GetWindowRect(HWND(window), byref(r))
        return r.left, r.top, r.right, r.bottom

    def _now(self, e, what):
        v = Variant()
        e(10, what, byref(v), types=(c_int, POINTER(Variant)))
        try:
            if v.kind == 0x2005:
                return tuple((ctypes.c_double * 4).from_address(ctypes.cast(c_void_p(v.v.p + 16), POINTER(c_void_p))[0]))
            return ctypes.wstring_at(v.v.p) if v.kind == 8 and v.v.p else v.v.i if v.kind == 3 else bool(v.v.b) if v.kind == 11 else None
        finally:
            auto.VariantClear(byref(v))

    def names(self, e):
        """What the thing is called, for the moment of a click only; nobody keeps it."""
        out = []
        for n in (30005, 30013, 30011):                         # name, help, the maker's name
            s = self._now(e, n)
            if s and isinstance(s, str) and not (n == 30011 and not re.search("[A-Za-z]{3}", s)):
                out.append(s[:300])
        return out

    def within(self, e, walker, now, area):
        """The name of a thing without one: in its parts, or in the box drawn closely round it."""
        out, todo, n = [], [e], 0
        while todo and n < 15:
            box = todo.pop(0)                                   # kept in hand: Windows lets go of it with its last name
            c = walker.get(4, box.p, types=(c_void_p,))         # its first part, then the next ones
            while c and n < 15:
                n += 1
                out += self.names(c)
                todo.append(c)
                c = walker.get(6, c.p, types=(c_void_p,))
        for _ in range(3):
            e = walker.get(3, e.p, types=(c_void_p,)) if e and not out else None
            r = self.place(e, area) if e else None
            if not r or (r[2] - r[0]) * (r[3] - r[1]) > 2 * (now[2] - now[0]) * (now[3] - now[1]):
                break
            out = self.names(e)
        return out

    def place(self, e, area):
        l, t, w, h = self._now(e, RECTANGLE) or (0, 0, 0, 0)
        return round(max(l, area[0])), round(max(t, area[1])), round(min(l + w, area[2])), round(min(t + h, area[3]))

    def what(self, x, y, rect, window):
        """The thing that was lit, as it is now. -> (x, y, kind, names, is a password, is a switch), or None when it is gone or covered.
        x, y: where to press; it goes along when the thing has moved a little. names: of the thing, and of whatever lies on top of it there."""
        try:
            area, e = self.area(window), self.known.get((window, *rect))
            if not e:
                return None
            now = self.place(e, area)
            if now[2] - now[0] < 6 or now[3] - now[1] < 6 or self._now(e, OFF):
                return None
            if max(abs(p - q) for p, q in zip(now, rect)) > 3:          # the same thing, a little further on
                x, y = (now[i] + (v - rect[i]) / max(1, rect[i + 2] - rect[i]) * (now[i + 2] - now[i]) for i, v in ((0, x), (1, y)))
            names, secret, switch, kind = self.names(e), bool(self._now(e, PASSWORD)), bool(self._now(e, TOGGLE)), KINDS.get(self._now(e, KIND), "button")
            top, walker = self.a.get(7, POINT(round(x), round(y)), types=(POINT,)), self.a.get(14)
            names = names or self.within(e, walker, now, area)
            for _ in range(8):                                  # from what the mouse would meet there up to what takes the click
                if not top or self.place(top, area) == now:
                    break
                k, press = KINDS.get(self._now(top, KIND)), self._now(top, INVOKE) or self._now(top, TOGGLE)
                if press or k and k != "picture":
                    r = self.place(top, area)
                    both = max(0, min(r[2], now[2]) - max(r[0], now[0])) * max(0, min(r[3], now[3]) - max(r[1], now[1]))
                    size = lambda q: max(1, (q[2] - q[0]) * (q[3] - q[1]))
                    if both < .5 * min(size(r), size(now)):
                        return None                             # something else lies over it
                    names, secret, switch = names + self.names(top), secret or bool(self._now(top, PASSWORD)), switch or bool(self._now(top, TOGGLE))
                    break
                top = walker.get(3, top.p, types=(c_void_p,))
            return round(x), round(y), kind, names, secret, switch
        except OSError:
            return None

    def targets(self, window):
        """Everything clickable in one window. An empty list when it does not answer."""
        try:
            found = self.a.get(6, window, types=(HWND,)).get(8, 4 | 2 | 1, self.seen.p, self.cache.p, types=(c_int, c_void_p, c_void_p))
            n, out, them = c_int(), [], {}
            if not found:
                return []
            found(3, byref(n), types=(POINTER(c_int),))
            area = RECT()
            user.GetWindowRect(HWND(window), byref(area))
            for i in range(min(n.value, MOST)):
                e = found.get(4, i, types=(c_int,))
                kind = KINDS.get(self._value(e, KIND))
                if not kind and not (self._value(e, INVOKE) or self._value(e, TOGGLE)):
                    continue
                if kind == "picture" and not self._value(e, INVOKE):
                    continue
                x, y, w, h = self._value(e, RECTANGLE) or (0, 0, 0, 0)
                l, t, r, b = max(x, area.left), max(y, area.top), min(x + w, area.right), min(y + h, area.bottom)
                if r - l >= 6 and b - t >= 6:
                    out.append((round(l), round(t), round(r), round(b), kind or "button"))
                    them.setdefault((window, *out[-1][:4]), e)
            out = tidy(out, (area.right - area.left) * (area.bottom - area.top))
            old = {k: e for k, e in self.known.items() if k[0] != window}
            if len({k[0] for k in old}) > 3:                    # only the last few windows
                old = {}
            Desk.known = {**old, **{k: them[k] for k in ((window, *q[:4]) for q in out) if k in them}}
            return out
        except OSError:
            return []


def tidy(found, room):
    """Without doubles, without things that only hold others, small ones first."""
    found = sorted(dict.fromkeys(found), key=lambda r: (r[2] - r[0]) * (r[3] - r[1]))
    out = []
    size = lambda r: (r[2] - r[0]) * (r[3] - r[1])
    for r in found:
        if size(r) > .4 * room:
            continue
        inside = [o for o in out if o[0] >= r[0] - 2 and o[1] >= r[1] - 2 and o[2] <= r[2] + 2 and o[3] <= r[3] + 2]
        if any(size(o) > .8 * size(r) for o in inside) or len(inside) > 3:       # the same thing once more, or a box full of things
            continue
        out.append(r)
    return out


class Busy:
    """The mouse and the keys win: after a key, a click or a clear mouse move, pinches do not count for a moment."""
    KEYS, MOUSE = 1.0, 1.5
    FAR = 6                     # pixels: less is a table that shakes

    def __init__(self, clock=time.perf_counter, last=None, place=None):
        self.clock, self.last, self.place = clock, last or self._last, place or self._place
        self.was, self.at, self.until = self.last(), self.place(), -9.0
        self.lock, self.ours = threading.RLock(), -9.0          # until then new input is our own click or wheel

    @staticmethod
    def _last():
        """When Windows last had any input. Not which: no key is ever read."""
        x = (DWORD * 2)(8, 0)
        user.GetLastInputInfo(byref(x))
        return x[1]

    @staticmethod
    def _place():
        p, was = (c_long * 2)(), user.SetThreadDpiAwarenessContext(c_void_p(-4))         # real pixels in every thread, else the mouse seems to jump between them
        user.GetCursorPos(byref(p))
        user.SetThreadDpiAwarenessContext(c_void_p(was))
        return p[0], p[1]

    def own(self):
        """We just clicked, turned the wheel or moved the mouse ourselves: that is not the person's hand on the mouse."""
        with self.lock:
            self.was, self.at, self.ours = self.last(), self.place(), self.clock() + .06

    def __call__(self):
        """-> True while pinches must wait. Call it often."""
        with self.lock:
            return self._look()

    def _look(self):
        now, last, at = self.clock(), self.last(), self.place()
        if now < self.ours and at == self.at:                    # Windows counts our own input a moment later
            self.was = last
        moved = max(abs(at[0] - self.at[0]), abs(at[1] - self.at[1]))
        if moved > self.FAR:
            self.until, self.at = max(self.until, now + self.MOUSE), at
        elif last != self.was and moved == 0:                    # input without the mouse moving: a key, a click or the wheel
            self.until = max(self.until, now + self.KEYS)
        self.was = last
        return now < self.until
