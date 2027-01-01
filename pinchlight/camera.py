"""The webcam's name and its own light controls (DirectShow, plain ctypes). Everything changed is put back afterwards."""
import ctypes as C
import os

ole, aut = C.OleDLL("ole32"), C.OleDLL("oleaut32")
EXPOSURE, KEEP_RATE = 4, 19             # 19: may the camera slow down in weak light? 0 no, 1 yes
AUTO, MANUAL = 1, 2


class GUID(C.Structure):
    _fields_ = [("a", C.c_uint32), ("b", C.c_uint16), ("c", C.c_uint16), ("d", C.c_ubyte * 8)]

    def __init__(self, s):
        super().__init__()
        ole.CLSIDFromString(C.c_wchar_p("{" + s + "}"), C.byref(self))


class VARIANT(C.Structure):
    _fields_ = [("vt", C.c_ushort), ("r", C.c_ushort * 3), ("p", C.c_void_p), ("q", C.c_void_p)]


def call(p, slot, *args, types=()):
    f = C.cast(C.cast(p, C.POINTER(C.c_void_p))[0], C.POINTER(C.c_void_p))[slot]
    return C.WINFUNCTYPE(C.c_long, C.c_void_p, *types)(f)(p, *args)


def release(p):
    if p:
        call(p, 2)


MADE_UP = "virtual", "obs", "droidcam", "snap camera", "ndi", "manycam"      # programs that pretend to be a camera


def choose(names, wanted=None):
    """The camera called `wanted` (or whose name holds it), else the first real one, else any."""
    if wanted:
        return next((n for n in names if n == wanted), next((n for n in names if wanted.lower() in n.lower()), None))
    return next((n for n in names if not any(m in n.lower() for m in MADE_UP)), names[0] if names else None)


def pick():
    """Name of the camera to use. PINCHLIGHT_CAMERA may hold (part of) a name."""
    c = Controls(None)
    c.close()
    wanted = os.environ.get("PINCHLIGHT_CAMERA")
    got = choose(c.names, wanted)
    if got is None:
        raise RuntimeError(f"no camera called {wanted!r}; there are: {c.names}" if wanted else "no camera found")
    return got


class Controls:
    """name None: only lists what there is, in `names`."""

    def __init__(self, name):
        self.names = []
        try:
            ole.CoInitializeEx(None, 0)
        except OSError:
            pass                                             # already set up in this thread
        P, G = C.POINTER(C.c_void_p), C.POINTER(GUID)
        self.p = None
        enum, cat, mon = C.c_void_p(), C.c_void_p(), C.c_void_p()
        ole.CoCreateInstance(C.byref(GUID("62BE5D10-60EB-11d0-BD3B-00A0C911CE86")), None, 1, C.byref(GUID("29840822-5B84-11D0-BD3B-00A0C911CE86")), C.byref(enum))
        call(enum, 3, C.byref(GUID("860BB310-5D01-11d0-BD3B-00A0C911CE86")), C.byref(cat), 0, types=(G, P, C.c_ulong))
        while cat and call(cat, 3, 1, C.byref(mon), None, types=(C.c_ulong, P, C.c_void_p)) == 0:
            bag, v = C.c_void_p(), VARIANT()
            call(mon, 9, None, None, C.byref(GUID("55272A00-42CB-11CE-8135-00AA004BB851")), C.byref(bag), types=(C.c_void_p, C.c_void_p, G, P))
            got = None
            if bag and call(bag, 3, "FriendlyName", C.byref(v), None, types=(C.c_wchar_p, C.POINTER(VARIANT), C.c_void_p)) == 0:
                got = C.wstring_at(v.p)
                aut.VariantClear(C.byref(v))
            release(bag)
            if got:
                self.names.append(got)
            if got and got == name:
                f = C.c_void_p()
                call(mon, 8, None, None, C.byref(GUID("56A86895-0AD4-11CE-B03A-0020AF0BA770")), C.byref(f), types=(C.c_void_p, C.c_void_p, G, P))
                if f:
                    c = C.c_void_p()
                    call(f, 0, C.byref(GUID("C6E13370-30AC-11d0-A18C-00A0C9118956")), C.byref(c), types=(G, P))
                    self.p = c if c else None
                    release(f)
            release(mon)
            mon = C.c_void_p()
            if self.p:
                break
        release(cat); release(enum)

    def range(self, prop):
        v = [C.c_long() for _ in range(5)]
        L = C.POINTER(C.c_long)
        hr = call(self.p, 3, prop, *[C.byref(x) for x in v], types=(C.c_long, L, L, L, L, L)) if self.p else -1
        return dict(zip(("least", "most", "step", "usual", "ways"), (x.value for x in v))) if hr == 0 else None

    def get(self, prop):
        a, b = C.c_long(), C.c_long()
        L = C.POINTER(C.c_long)
        hr = call(self.p, 5, prop, C.byref(a), C.byref(b), types=(C.c_long, L, L)) if self.p else -1
        return (a.value, b.value) if hr == 0 else None

    def set(self, prop, value, way):
        return bool(self.p) and call(self.p, 4, prop, value, way, types=(C.c_long, C.c_long, C.c_long)) == 0

    def close(self):
        release(self.p)
        self.p = None
