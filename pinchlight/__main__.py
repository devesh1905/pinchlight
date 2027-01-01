"""python -m pinchlight [hand|eyes|quit]"""
import sys


def main():
    if sys.platform != "win32":
        sys.exit("Pinchlight runs on Windows 10 and 11 only.")
    if set(sys.argv[1:]) - {"eyes", "hand", "quit"}:
        sys.exit("usage: python -m pinchlight [hand|eyes|quit]")
    from . import once
    if "quit" in sys.argv[1:]:
        sys.exit(0 if once.leave() else 1)
    one = once.Once()
    if not one.first:
        sys.exit("Pinchlight is running already: look at the top of the screen.")
    try:
        from .desktop import main as run
        run(next(iter(sys.argv[1:]), None), lambda: one.asked)
    except Exception as e:
        if sys.stderr is None:                               # started from the Start menu: nobody would see it
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, f"Pinchlight could not start.\n\n{type(e).__name__}: {e}", "Pinchlight", 0x10)
        raise
    finally:
        one.close()


if __name__ == "__main__":
    main()
