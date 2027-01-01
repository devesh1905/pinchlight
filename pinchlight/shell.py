"""Small windows of our own, drawn point by point with soft edges, and the icon beside the clock. Plain Windows calls, one thread.

Messages arrive through the running loop of that thread (tkinter's mainloop does it).
"""
import ctypes
import io
import sys
import traceback
from ctypes import byref, c_int, c_uint, c_void_p
from ctypes.wintypes import DWORD, HICON, HWND, LPARAM, POINT, RECT, SIZE, WCHAR, WPARAM

from . import glass
from . import over

P, I, U, L = c_void_p, c_int, c_uint, ctypes.c_ssize_t
PROC = ctypes.WINFUNCTYPE(L, HWND, U, WPARAM, LPARAM)


class Class(ctypes.Structure):
    _fields_ = [("size", U), ("style", U), ("proc", PROC), ("a", I), ("b", I), ("inst", P), ("icon", P), ("cursor", P), ("back", P),
                ("menu", ctypes.c_wchar_p), ("name", ctypes.c_wchar_p), ("small", P)]


class Notify(ctypes.Structure):
    _fields_ = [("size", DWORD), ("hwnd", HWND), ("id", U), ("flags", U), ("message", U), ("icon", HICON), ("tip", WCHAR * 128), ("state", DWORD),
                ("mask", DWORD), ("info", WCHAR * 256), ("version", U), ("title", WCHAR * 64), ("what", DWORD), ("guid", ctypes.c_byte * 16), ("balloon", HICON)]


class Adapter(ctypes.Structure):
    _fields_ = [("dc", P), ("adapter", U), ("luid", U * 2), ("source", U)]


class Beat(ctypes.Structure):
    _fields_ = [("adapter", U), ("device", U), ("source", U)]


_screen = None


class Spot(ctypes.Structure):
    _fields_ = [("size", DWORD), ("hwnd", HWND), ("id", U), ("guid", ctypes.c_byte * 16)]


user = glass._dll("user32", dict(
    DefWindowProcW=(L, HWND, U, WPARAM, LPARAM), RegisterClassExW=(ctypes.c_ushort, P), CreateWindowExW=(P, U, ctypes.c_wchar_p, ctypes.c_wchar_p, U, I, I, I, I, P, P, P, P),
    DestroyWindow=(I, P), ShowWindow=(I, P, I), SetWindowPos=(I, P, P, I, I, I, I, U), LoadCursorW=(P, P, P), SetCursor=(P, P), GetCursorPos=(I, P),
    GetWindowLongPtrW=(L, P, I), SetWindowLongPtrW=(L, P, I, L), SetWindowDisplayAffinity=(I, P, U), SetForegroundWindow=(I, P), SetCapture=(P, P), ReleaseCapture=(I,),
    UpdateLayeredWindow=(I, P, P, P, P, P, P, U, P, U), RegisterWindowMessageW=(U, ctypes.c_wchar_p), DestroyIcon=(I, P), GetDC=(P, P), ReleaseDC=(I, P, P), GetAsyncKeyState=(ctypes.c_short, I), GetDpiForSystem=(U,),
    CreateIconFromResourceEx=(P, P, DWORD, I, DWORD, I, I, U), SystemParametersInfoW=(I, U, U, P, U), SetWindowTextW=(I, P, ctypes.c_wchar_p), NotifyWinEvent=(None, DWORD, P, L, L)))
shell = glass._dll("shell32", dict(Shell_NotifyIconW=(I, DWORD, P), Shell_NotifyIconGetRect=(L, P, P)))
dwm, winmm = ctypes.WinDLL("dwmapi"), ctypes.WinDLL("winmm")
gdi = glass._dll("gdi32", dict(D3DKMTOpenAdapterFromHdc=(L, P), D3DKMTWaitForVerticalBlankEvent=(L, P)))
kernel = glass._dll("kernel32", dict(GetModuleHandleW=(P, P), GetCurrentThread=(P,), SetThreadPriority=(I, P, I)))
DOWN, UP, MOVE, CAPTURE, ACTIVE, MAY, TRAY = 0x201, 0x202, 0x200, 0x215, 0x6, 0x21, 0x8001
THROUGH = 0x20


def pointer():
    p = POINT()
    user.GetCursorPos(byref(p))
    return p.x, p.y


def next_picture():
    """Wait until the screen begins its next picture (every 7 ms at 144 Hz). DwmFlush alone skips every second one when two windows were drawn."""
    global _screen
    if _screen is None:
        a = Adapter(dc=user.GetDC(None))
        ok = gdi.D3DKMTOpenAdapterFromHdc(byref(a)) == 0
        user.ReleaseDC(None, a.dc)
        _screen = Beat(a.adapter, 0, a.source) if ok else False
    if _screen and gdi.D3DKMTWaitForVerticalBlankEvent(byref(_screen)) == 0:
        return
    _screen = False                                         # not possible here
    if dwm.DwmFlush():
        ctypes.windll.kernel32.Sleep(6)


class Fine:
    """Windows' clock in steps of 1 ms instead of 16, and this thread a little before others, only while something moves."""
    on = False

    def __call__(self, yes):
        if yes != self.on:
            (winmm.timeBeginPeriod if yes else winmm.timeEndPeriod)(1)
            kernel.SetThreadPriority(kernel.GetCurrentThread(), 2 if yes else 0)
            self.on = yes


def size():
    """Pixels of one design point: the display scale times the text size the person chose in Windows."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Accessibility") as k:
            text = min(225, max(100, int(winreg.QueryValueEx(k, "TextScaleFactor")[0]))) / 100
    except (OSError, ValueError, TypeError):
        text = 1.0
    return user.GetDpiForSystem() / 96 * text


def calm():
    """The person has switched animations off in Windows."""
    on = I(1)
    user.SystemParametersInfoW(0x1042, 0, byref(on), 0)
    return not on.value


class Window:
    """A clear window on top of the others. on(message, w, l) may answer with a number. active: it may take the keyboard."""
    made = None

    def __init__(self, title, on=None, active=False, layered=True):
        self.on, self.active = on, active
        if not Window.made:
            Window.made = PROC(Window._proc)                # must live as long as the program
            c = Class(size=ctypes.sizeof(Class), proc=Window.made, inst=kernel.GetModuleHandleW(None), name="LookAndPinch", cursor=user.LoadCursorW(None, P(32512)))
            if not user.RegisterClassExW(byref(c)):
                raise RuntimeError(f"Windows takes no window class (error {ctypes.get_last_error()})")
        style = 0x8 | 0x80 | (0x80000 | THROUGH if layered else 0) | (0 if active else 0x08000000)
        self.hwnd = user.CreateWindowExW(style, "LookAndPinch", title, 0x80000000, 0, 0, 1, 1, None, None, kernel.GetModuleHandleW(None), None)
        if not self.hwnd:
            raise RuntimeError(f"Windows gives no window (error {ctypes.get_last_error()})")
        Window.all[self.hwnd] = self
        self.pic, self.through, self.up, self.raised, self.words = over.Bitmap(), True, False, 0.0, title

    all = {}

    @staticmethod
    def _proc(h, m, w, l):
        me = Window.all.get(h)
        try:
            if me and me.on:
                r = me.on(m, w, l)
                if r is not None:
                    return r
        except Exception:                                   # never into Windows
            traceback.print_exc(file=sys.stderr)
        if m == MAY and me and not me.active:
            return 3                                        # a click here leaves the keyboard where it is
        return user.DefWindowProcW(h, m, w, l)

    def let_through(self, yes):
        """Clicks go to what lies below."""
        if yes != self.through:
            s = user.GetWindowLongPtrW(self.hwnd, -20)
            user.SetWindowLongPtrW(self.hwnd, -20, s | THROUGH if yes else s & ~THROUGH)
            self.through = yes

    def hide_from_captures(self, yes):
        return bool(user.SetWindowDisplayAffinity(self.hwnd, 0x11 if yes else 0))

    def put(self, x, y, w, h, alpha=1.0):
        """Show the lowest w by h points of `pic` at this place."""
        blend = U(0x01000000 | round(255 * alpha) << 16)
        if not user.UpdateLayeredWindow(self.hwnd, None, byref(POINT(x, y)), byref(SIZE(w, h)), self.pic.dc, byref(POINT(0, self.pic.h - h)), 0, byref(blend), 2):
            raise RuntimeError(f"Windows does not show the bar (error {ctypes.get_last_error()})")

    def glide(self, x, y, alpha=1.0):
        """Another place or strength for what is shown already; nothing is drawn."""
        blend = U(0x01000000 | round(255 * alpha) << 16)
        user.UpdateLayeredWindow(self.hwnd, None, byref(POINT(x, y)), None, None, None, 0, byref(blend), 2)

    def say(self, words, focus=False):
        """What a screen reader gets to hear, as all of this is only a picture to it."""
        if words != self.words:
            self.words = words
            user.SetWindowTextW(self.hwnd, words)
            user.NotifyWinEvent(0x800C, self.hwnd, -4, 0)
            if focus:
                user.NotifyWinEvent(0x8005, self.hwnd, -4, 0)

    def raise_(self, now):
        if not self.up or now - self.raised > 1:
            user.SetWindowPos(self.hwnd, P(-1), 0, 0, 0, 0, 0x1 | 0x2 | 0x10 | 0x40 | 0x200)
            self.up, self.raised = True, now

    def hide(self):
        if self.up:
            user.ShowWindow(self.hwnd, 0)
        self.up = False

    def hand(self, yes):
        user.SetCursor(user.LoadCursorW(None, P(32649 if yes else 32512)))

    def close(self):
        if self.hwnd:
            Window.all.pop(self.hwnd, None)
            user.DestroyWindow(self.hwnd)
            self.pic.close()
        self.hwnd = None


class Tray:
    """The icon beside the clock. click(): left or right."""

    def __init__(self, click):
        self.click, self.icon, self.now = click, None, None
        self.win = Window("Pinchlight", self._on, layered=False)
        self.again = user.RegisterWindowMessageW("TaskbarCreated")

    def _on(self, m, w, l):
        if m == TRAY and l & 0xffff in (0x202, 0x205):
            self.click()
            return 0
        if m == self.again and self.now:                    # the taskbar was started anew
            self._send(0)

    def _send(self, what):
        n = Notify(size=ctypes.sizeof(Notify), hwnd=self.win.hwnd, id=1, flags=1 | 2 | 4, message=TRAY, icon=self.icon, tip=self.now or "")
        return bool(shell.Shell_NotifyIconW(what, byref(n)))

    def show(self, im, tip):
        """im: a square picture."""
        b = io.BytesIO()
        im.save(b, "PNG")
        new, old, first = user.CreateIconFromResourceEx(b.getvalue(), len(b.getvalue()), 1, 0x30000, im.width, im.height, 0), self.icon, self.now is None
        self.icon, self.now = new, tip[:127]
        ok = self._send(0 if first else 1)
        if old:
            user.DestroyIcon(old)
        return ok

    def place(self):
        """-> left, top, right, bottom of the icon, or None."""
        r, s = RECT(), Spot(size=ctypes.sizeof(Spot), hwnd=self.win.hwnd, id=1)
        return (r.left, r.top, r.right, r.bottom) if shell.Shell_NotifyIconGetRect(byref(s), byref(r)) == 0 else None

    def close(self):
        if self.now is not None:
            self._send(2)
        if self.icon:
            user.DestroyIcon(self.icon)
        self.win.close()
        self.icon = self.now = None
