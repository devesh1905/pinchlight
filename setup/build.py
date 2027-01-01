"""Makes the setup program: everything Pinchlight needs in one file, nothing to install beforehand.

  python setup/build.py [folder to work in] [path of makensis.exe]

Run it with the Python that should travel along; numpy, Pillow, PyAV and ONNX Runtime are taken from it. Needs NSIS 3.
"""
import compileall
import shutil
import subprocess
import sys
from pathlib import Path
from py_compile import PycInvalidationMode

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from PIL import Image

from pinchlight import __version__, panel
from pinchlight.ink import Ink

PY = Path(sys.base_prefix)
NOT = {"test", "tests", "idlelib", "ensurepip", "venv", "lib2to3", "turtledemo", "pydoc_data", "site-packages", "__pycache__", "_pyrepl", "__phello__"}
NUMPY_NOT = {"tests", "f2py", "__pycache__", "distutils", "_pyinstaller", "include"}


def copy(a, b, without):
    shutil.copytree(a, b, ignore=lambda d, names: [n for n in names if n in without or n.endswith((".pyi", ".pdb", ".lib", ".pyc"))])


def icon(px):
    """The logo on a black tile."""
    i = Ink(px, px, 1)
    i.plate((0, 0, px, px), px * .23, (10, 10, 10))
    m = round(px * .68)
    i.im.alpha_composite(panel.mark(m, (255, 255, 255)), ((px - m) // 2, (px - m) // 2))
    return i.im


def pictures(to):
    sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    ims = [icon(s) for s in sizes]
    ims[-1].save(to / "pinchlight.ico", sizes=[(s, s) for s in sizes], append_images=ims[:-1], bitmap_format="bmp")
    for dpi in (96, 120, 144, 192):                         # larger than the side of the window, which shows the middle of it
        w, h, m = (round(x * dpi / 96) for x in (200, 400, 96))
        side = Image.new("RGBA", (w, h), (10, 10, 10, 255))
        side.alpha_composite(panel.mark(m, (255, 255, 255)), ((w - m) // 2, (h - m) // 2))
        side.convert("RGB").save(to / f"side-{dpi}.bmp")


def program(to):
    """A folder that runs by itself."""
    if to.exists():
        shutil.rmtree(to)
    to.mkdir(parents=True)
    for n in ("python313.dll", "python3.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
        shutil.copy2(PY / n, to / n)
    shutil.copy2(PY / "pythonw.exe", to / "Pinchlight.exe")
    (to / "python313._pth").write_text("Lib\nDLLs\nLib\\site-packages\n")         # only what is in this folder, whatever else is on the PC
    copy(PY / "Lib", to / "Lib", NOT)
    copy(PY / "DLLs", to / "DLLs", {"__pycache__"} | {p.name for p in (PY / "DLLs").glob("_test*")} | {"_ctypes_test.pyd", "xxlimited.pyd", "xxlimited_35.pyd", "py.ico", "pyc.ico", "pyd.ico"})
    (to / "tcl").mkdir()
    for p in (PY / "tcl").iterdir():
        if p.is_dir() and p.name.startswith(("tcl8", "tk8")) and p.name not in ("tcl8",):
            copy(p, to / "tcl" / p.name, {"demos", "msgs", "tzdata", "images"})
    site = Path(np.__file__).parents[1]
    packs = to / "Lib" / "site-packages"
    packs.mkdir()
    copy(site / "numpy", packs / "numpy", NUMPY_NOT)
    copy(site / "PIL", packs / "PIL", {"__pycache__"} | {p.name for p in (site / "PIL").glob("_avif*")} | {p.name for p in (site / "PIL").glob("_webp*")})
    copy(site / "av", packs / "av", {"__pycache__", "include"})
    copy(site / "onnxruntime", packs / "onnxruntime", {"__pycache__", "tools", "transformers", "quantization", "datasets", "backend"})
    for n in ("numpy.libs", "av.libs", "pillow.libs"):
        if (site / n).is_dir():
            copy(site / n, packs / n, set())
    copy(ROOT / "pinchlight", packs / "pinchlight", {"__pycache__"})
    words = to / "licences"
    shutil.copytree(ROOT / "licenses", words)
    for n in ("LICENSE", "THIRD_PARTY.md"):
        shutil.copy2(ROOT / n, words / n)
    shutil.copy2(PY / "LICENSE.txt", words / "Python.txt")
    for n in ("numpy", "pillow", "av", "onnxruntime"):
        for d in site.glob(f"{n}-*.dist-info"):
            for p in d.rglob("*"):
                if p.is_file() and p.suffix not in (".py", ".pyc") and any(w in p.name.upper() for w in ("LICEN", "COPYING", "AUTHORS")):
                    shutil.copy2(p, words / f"{n}-{p.name}")
    if (site / "onnxruntime" / "ThirdPartyNotices.txt").exists():
        shutil.copy2(site / "onnxruntime" / "ThirdPartyNotices.txt", words / "onnxruntime-ThirdPartyNotices.txt")
    compileall.compile_dir(to / "Lib", quiet=2, workers=4, stripdir=str(to), invalidation_mode=PycInvalidationMode.UNCHECKED_HASH)
    home = str(Path.home()).lower()
    told = [p for p in to.rglob("*") if p.is_file() and any(h.encode(e) in p.read_bytes().lower() for h in (home, home.replace("\\", "/")) for e in ("utf-8", "utf-16-le"))]
    if told:
        raise SystemExit(f"these name the home folder of this PC: {told}")


def main(work=ROOT / "build" / "setup", nsis="makensis"):
    work = Path(work).resolve()
    program(work / "Pinchlight")
    pictures(work)
    shutil.copy2(work / "pinchlight.ico", work / "Pinchlight" / "pinchlight.ico")
    size = sum(p.stat().st_size for p in (work / "Pinchlight").rglob("*") if p.is_file())
    print("program:", round(size / 1e6), "MB")
    out = work / "Pinchlight-Setup.exe"
    subprocess.run([nsis, "/V2", "/INPUTCHARSET", "UTF8", f"/DVERSION={__version__}", f"/DWORK={work}", f"/DSIZE={size // 1024}", f"/DOUT={out}", str(ROOT / "setup" / "pinchlight.nsi")], check=True)
    print("setup:", round(out.stat().st_size / 1e6, 1), "MB", out)


if __name__ == "__main__":
    main(*sys.argv[1:])
