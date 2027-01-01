"""Only one Pinchlight at a time, and a way to ask it to leave (the installer does, before it changes files)."""
import ctypes
import time

k = ctypes.WinDLL("kernel32", use_last_error=True)
k.CreateMutexW.restype = k.CreateEventW.restype = k.OpenMutexW.restype = ctypes.c_void_p
k.CloseHandle.argtypes = k.SetEvent.argtypes = [ctypes.c_void_p]
k.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
NAME = "Local\\pinchlight"


class Once:
    def __init__(self, name=NAME):
        self.mutex = k.CreateMutexW(None, False, name)
        self.first = ctypes.get_last_error() != 183         # 183: somebody made it before us
        self.leave = k.CreateEventW(None, True, False, name + "-leave")

    @property
    def asked(self):
        """Has somebody asked us to leave?"""
        return k.WaitForSingleObject(self.leave, 0) == 0

    def close(self):
        for h in (self.mutex, self.leave):
            k.CloseHandle(h)


def runs(name=NAME):
    h = k.OpenMutexW(0x100000, False, name)
    if h:
        k.CloseHandle(h)
    return bool(h)


def leave(name=NAME, wait=10.0):
    """Ask the running one to leave. -> is it gone?"""
    if not runs(name):
        return True
    e = k.CreateEventW(None, True, False, name + "-leave")
    k.SetEvent(e)
    end = time.monotonic() + wait
    while runs(name) and time.monotonic() < end:
        time.sleep(.05)
    k.CloseHandle(e)
    return not runs(name)
