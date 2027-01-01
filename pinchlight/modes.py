"""The ways to control: what aims. The second hand is never needed; both hands pinching zoom in every way."""
import json
from dataclasses import dataclass
from pathlib import Path


TEACH = "Eyes are not learned yet. See \"Eyes and hand\" in the README"


@dataclass(frozen=True)
class Mode:
    way: str            # "hand": the hand aims and picks, eyes and face are left alone. "eyes": the look aims, the hand helps and picks
    name: str

    @property
    def eyes(self):
        return self.way == "eyes"


MODES = (Mode("hand", "One hand"), Mode("eyes", "Eyes + hand"))       # the single hand is the more exact one
GESTURES = (("pick", "Pinch", "pick"), ("scroll", "Pinch, move up or down", "scroll"), ("page", "Flick like a book", "or pinch, move sideways"),
            ("grab", "Open, then fist", "grab and move"), ("size", "Both hands pinch", "bigger, smaller"))


PINCHES = .20, .26, .32, .38, .45         # how far the fingers must be open before a pinch counts, in hand sizes
CURSORS = .6, .8, 1.0, 1.3, 1.6          # how big the glass circle is; 1.0: 1.25 cm, and 1.6 cm on a button
SPEEDS = .6, .8, 1.0, 1.25, 1.55, 1.9          # how far the pointer and lists go with the hand


class Feel:
    """What the user likes (speed, size of a pinch and of the circle, way, look of the bar), kept in a small file."""

    def __init__(self, folder=None):
        self.file, self.step, self.way, self.look, self.small, self.big, self.real = folder and Path(folder) / "feel.json", 2, "hand", "island", 1, 2, True
        self.bar = .5               # where the bar sits along the top edge: 0 left, .5 middle, 1 right
        try:
            kept = json.loads(self.file.read_text())
            self.step = min(len(SPEEDS) - 1, max(0, int(kept["step"])))
            self.way = kept.get("way") if kept.get("way") in [m.way for m in MODES] else self.way
            self.real = bool(kept.get("real", self.real))          # a pinch clicks; False: it only shows what it would do
            self.look = str(kept.get("look", self.look))
            self.bar = min(1.0, max(0.0, float(kept.get("bar", self.bar))))
            self.small = min(len(PINCHES) - 1, max(0, int(kept.get("pinch", self.small))))
            self.big = min(len(CURSORS) - 1, max(0, int(kept.get("cursor", self.big))))
        except (OSError, AttributeError, ValueError, KeyError, TypeError):
            pass

    @property
    def speed(self):
        return SPEEDS[self.step]

    @property
    def pinch(self):
        return PINCHES[self.small]

    @property
    def cursor(self):
        return CURSORS[self.big]

    def change(self, by):
        self.keep(step=min(len(SPEEDS) - 1, max(0, self.step + by)))

    def keep(self, **what):
        for name, v in what.items():
            setattr(self, name, v)
        if self.file:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            self.file.write_text(json.dumps(dict(step=self.step, way=self.way, look=self.look, pinch=self.small, cursor=self.big, real=self.real, bar=self.bar)))


def find(way):
    return next(m for m in MODES if m.way == way)


def key(now, k):
    """The mode after a key: 1 or H one hand, 2 or E eyes and hand, Tab the other one. None: not a mode key."""
    k = k.lower()
    return {"1": MODES[0], "2": MODES[1], "h": find("hand"), "e": find("eyes"), "tab": MODES[1 - MODES.index(now)]}.get(k)
