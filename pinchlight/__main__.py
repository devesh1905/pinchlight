"""python -m pinchlight [hand|eyes]"""
import sys


def main():
    if sys.platform != "win32":
        sys.exit("Pinchlight runs on Windows 10 and 11 only.")
    from .desktop import main as run
    if set(sys.argv[1:]) - {"eyes", "hand"}:
        sys.exit("usage: python -m pinchlight [hand|eyes]")
    run(next(iter(sys.argv[1:]), None))


if __name__ == "__main__":
    main()
