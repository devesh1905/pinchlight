"""Makes the pictures of the bar and the settings with the program's own drawing code. No camera, no window of yours.

  python tools/pictures.py
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))
from pinchlight import bar, panel

OUT = ROOT / "docs" / "img"
SKY = 159, 211, 230


def shown(b, back):
    im = Image.new("RGBA", (b.W, b.H), (*back, 255))
    im.alpha_composite(Image.fromarray(b.skin.picture(b.shown), "RGBA"))
    return im


def bars():
    """Every look of the bar in its states, twice as large as on a normal screen."""
    states = dict(off={}, on=dict(on=True, hand=True, pinch=.9), click=dict(on=True, hand=True, pinch=.1), scroll=dict(on=True, hand=True, pinch=.1),
                  page=dict(on=True, hand=True), mouse=dict(on=True, hand=True), open=dict(on=True, hand=True))
    for look in bar.LOOKS:
        for state, s in states.items():
            b = bar.Bar(look, scale=2, middle=0, quiet=True)
            b.left = 0
            b.skin.backdrop(1, (0, 0, b.W, b.H), np.full((b.H, b.W), SKY[0] << 16 | SKY[1] << 8 | SKY[2], np.uint32))
            b.judge(np.full((60, b.W), SKY[0] << 16 | SKY[1] << 8 | SKY[2], np.uint32))
            b.set(**s)
            b.failed, b.mouse = -99., lambda *q: None
            if state == "open":
                b.open = True
            if state in ("click", "scroll", "page", "mouse"):
                b.event(state, .0)
            for i in range(1, 50):
                b.tick(i / 60)
            im = Image.fromarray(b.skin.picture(b.shown), "RGBA")
            box = im.getchannel("A").point(lambda v: 255 * (v > 2)).getbbox()
            side = min(box[0], b.W - box[2])                 # the middle stays the middle
            im = im.crop((side, 0, b.W - side, box[3]))
            im.save(OUT / f"bar-{look}-{state}.png", optimize=True)
            b.close()


def settings():
    p, t = panel.Panel(scale=2, quiet=True), 0
    p.set(look="island")
    p.open((1700, 1150, 1730, 1190))
    for i in range(60):
        t = p.t + 1 / 60
        p.tick(t)
    im = Image.fromarray(p.skin.picture(p.look), "RGBA")
    im.crop(im.getchannel("A").point(lambda v: 255 * (v > 2)).getbbox()).save(OUT / "settings.png", optimize=True)
    p.close()


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    bars()
    settings()
