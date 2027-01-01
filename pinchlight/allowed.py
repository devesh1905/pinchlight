"""Windows where nothing may light up: the block list, denylist.txt (payments, banks, sign-in codes, passwords, ID). In doubt: no.

Titles and addresses are compared in memory and forgotten: never kept, printed or sent.
"""
import ctypes
import re
from ctypes import POINTER, byref, c_int
from ctypes.wintypes import DWORD, HANDLE, HWND
from pathlib import Path

LIST = Path(__file__).parent / "denylist.txt"
BROWSERS = {"chrome", "msedge", "brave", "firefox", "opera", "vivaldi", "arc", "iexplore", "zen", "librewolf", "chromium", "browser", "thorium", "waterfox"}
ADDRESS = re.compile(r"^(?:https?://)?(?:[^/@\s]*@)?([a-z0-9-]+(?:\.[a-z0-9-]+)+)(?::\d+)?(/\S*)?$", re.I)
user, kernel = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
kernel.OpenProcess.restype, kernel.OpenProcess.argtypes = HANDLE, (DWORD, c_int, DWORD)
kernel.CloseHandle.argtypes = (HANDLE,)
kernel.QueryFullProcessImageNameW.argtypes = (HANDLE, DWORD, ctypes.c_wchar_p, POINTER(DWORD))


class Allowed:
    def __init__(self, lines=None):
        """Without a readable list nothing is allowed at all."""
        self.programs, self.titles, self.sites = set(), [], []
        lines = LIST.read_text(encoding="utf-8").splitlines() if lines is None else lines
        for x in (x.strip().lower() for x in lines):
            if not x or x.startswith("#"):
                continue
            if x.startswith("site:"):
                host, _, path = x[5:].strip().partition("/")
                self.sites.append((host, "/" + path if path else ""))
            elif "/" in x:
                name, _, words = x.partition("/")
                self.titles.append((name.strip(), words.strip()))
            else:
                self.programs.add(x)
        if not (self.programs and self.sites):
            raise RuntimeError("the block list is empty")

    def site(self, address):
        m = ADDRESS.match((address or "").strip().lower())
        if not m:
            return False
        host, path = m[1], m[2] or "/"
        return not any((host == h or host.endswith("." + h)) and path.startswith(p) for h, p in self.sites)

    def ok(self, program, title, address=lambda: None):
        """program: file name without .exe. address: asked for only when it is a browser."""
        program, title = (program or "").lower(), (title or "").lower()
        if not program or program in self.programs or any(p in title for p in self.programs if len(p) > 5):
            return False
        browser = program in BROWSERS
        if any(w in title and (n == "*" or n == program or (n == "browser" and browser)) for n, w in self.titles):
            return False
        return self.site(address()) if browser else True

    @staticmethod
    def program(h):
        """The file name of the window's program without .exe, or ""."""
        pid, size, name = DWORD(), DWORD(600), ctypes.create_unicode_buffer(600)
        user.GetWindowThreadProcessId(HWND(h), byref(pid))
        p = kernel.OpenProcess(0x1000, 0, pid.value)                # only its name
        if not p:                                                   # a program with more rights than ours
            return ""
        try:
            return Path(name.value).stem if kernel.QueryFullProcessImageNameW(p, 0, name, byref(size)) else ""
        finally:
            kernel.CloseHandle(p)

    def window(self, h, desk):
        program, title = self.program(h), ctypes.create_unicode_buffer(400)
        if not program:
            return False
        user.GetWindowTextW(HWND(h), title, 400)
        return self.ok(program, title.value, lambda: desk.address(h))
