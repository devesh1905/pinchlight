"""Words, icons and plates for the bar and its settings, drawn with Pillow. Sizes are in points of the design times `scale`."""
import functools
import math
import re

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFont

from .icons import PATHS

NEED = dict(M=2, L=2, H=1, V=1, C=6, S=4, Q=4, T=2, A=7, Z=0)
NUMBER = re.compile(r"[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?")


def steps(d):
    """An SVG path -> (letter, numbers), one for each step. The two flags of an arc may be glued to what follows."""
    for letter, rest in re.findall(r"([MLHVCSQTAZmlhvcsqtaz])([^MLHVCSQTAZmlhvcsqtaz]*)", d):
        need, v, i = NEED[letter.upper()], [], 0
        while True:
            while i < len(rest) and rest[i] in " ,\n\t":
                i += 1
            if i >= len(rest):
                break
            if need == 7 and len(v) % 7 in (3, 4):
                v.append(float(rest[i]))
                i += 1
            else:
                m = NUMBER.match(rest, i)
                v.append(float(m[0]))
                i = m.end()
        if not need:
            yield letter, []
        for k in range(0, len(v), need or 1):
            yield ({"M": "L", "m": "l"}.get(letter, letter) if k else letter), v[k:k + need]


def arc(a, rx, ry, turn, large, sweep, b, n=20):
    """Points of an SVG arc from a to b."""
    if a == b or not rx or not ry:
        return [b]
    c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    dx, dy = (a[0] - b[0]) / 2, (a[1] - b[1]) / 2
    x, y = c * dx + s * dy, c * dy - s * dx
    k = max(1, math.sqrt((x / rx) ** 2 + (y / ry) ** 2))
    rx, ry = rx * k, ry * k
    q = (rx * ry) ** 2 / max(1e-12, (rx * y) ** 2 + (ry * x) ** 2) - 1
    q = math.sqrt(max(0, q)) * (-1 if large == sweep else 1)
    u, v = q * rx * y / ry, -q * ry * x / rx
    mx, my = c * u - s * v + (a[0] + b[0]) / 2, s * u + c * v + (a[1] + b[1]) / 2
    t0, t1 = math.atan2((y - v) / ry, (x - u) / rx), math.atan2((-y - v) / ry, (-x - u) / rx)
    d = t1 - t0
    d += 2 * math.pi if sweep and d < 0 else -2 * math.pi if not sweep and d > 0 else 0
    n = max(2, math.ceil(n * abs(d) / math.pi))
    at = ((rx * math.cos(t0 + d * i / n), ry * math.sin(t0 + d * i / n)) for i in range(1, n + 1))
    return [(c * p - s * o + mx, s * p + c * o + my) for p, o in at]


def outline(d):
    """-> closed polygons of a path."""
    out, now, at, ctrl, was = [], [], (0.0, 0.0), None, ""
    for letter, v in steps(d):
        k, rel = letter.upper(), letter.islower()
        ox, oy = at if rel else (0.0, 0.0)
        if k == "Z":
            if now:
                at = now[0]
                out.append(now)
            now, was = [], k
            continue
        if k == "M" and now:
            out.append(now)
            now = []
        if not now and k != "M":
            now = [at]
        if k in "HV":
            p = (v[0] + ox, at[1]) if k == "H" else (at[0], v[0] + oy)
            now.append(p)
        elif k == "A":
            p = v[5] + ox, v[6] + oy
            now += arc(at, abs(v[0]), abs(v[1]), v[2], v[3], v[4], p)
        else:
            q = [(v[i] + ox, v[i + 1] + oy) for i in range(0, len(v), 2)]
            p = q[-1]
            if k in "ST":
                q.insert(0, (2 * at[0] - ctrl[0], 2 * at[1] - ctrl[1]) if was in ("CS" if k == "S" else "QT") else at)
            if k in "ML":
                now.append(p)
            else:
                ctrl, pts, n = q[-2], [at, *q], 16
                m = len(pts) - 1
                for i in range(1, n + 1):
                    t = i / n
                    w = [math.comb(m, j) * t ** j * (1 - t) ** (m - j) for j in range(m + 1)]
                    now.append(tuple(sum(a * c[x] for a, c in zip(w, pts)) for x in (0, 1)))
        at, was = p, k
    return out + ([now] if now else [])


@functools.lru_cache(256)
def mask(name, px):
    """An icon as a soft-edged mask of px by px."""
    n = 8
    im = Image.new("1", (px * n, px * n))
    for poly in outline(PATHS[name]):                       # a hole is a shape inside a shape
        one = Image.new("1", im.size)
        ImageDraw.Draw(one).polygon([(x / 256 * px * n, y / 256 * px * n) for x, y in poly], fill=1)
        im = ImageChops.logical_xor(im, one)
    return im.convert("L").resize((px, px), Image.BOX)


@functools.lru_cache(64)
def font(px, weight=600):
    try:
        f = ImageFont.truetype("SegUIVar.ttf", px)
        axes = [a["name"] for a in f.get_variation_axes()]
        f.set_variation_by_axes([weight if b"eight" in n else min(36, max(5, px * .75)) for n in axes])
        return f
    except (OSError, AttributeError):
        return ImageFont.truetype("seguisb.ttf" if weight >= 600 else "segoeui.ttf", px)


class Ink:
    """A clear picture to draw on. All numbers are design points."""

    def __init__(self, w, h, scale):
        self.k, self.w, self.h = scale, w, h
        self.im = Image.new("RGBA", (max(1, round(w * scale)), max(1, round(h * scale))))

    @staticmethod
    def width(s, size, scale, weight=600):
        return font(round(size * scale), weight).getlength(s) / scale

    def _lay(self, mask, x, y, color):
        a = color[3] if len(color) > 3 else 1.0
        top = Image.new("RGBA", mask.size, color[:3] + (0,))
        top.putalpha(mask.point(lambda v: round(v * a)))
        self.im.alpha_composite(top, (max(0, x), max(0, y)), (max(0, -x), max(0, -y)))

    def text(self, s, x, y, size, color, weight=600, anchor="l"):
        """y: the middle of the small letters' height, so that words and icons stand on one line. -> the width"""
        f, k = font(round(size * self.k), weight), self.k
        w = f.getlength(s)
        x = x * k - {"l": 0, "m": w / 2, "r": w}[anchor]
        cap, px = f.getbbox("H", anchor="ls"), f.size
        m = Image.new("L", (math.ceil(w) + 2 * px, 3 * px))
        ImageDraw.Draw(m).text((px, 2 * px), s, font=f, fill=255, anchor="ls")
        self._lay(m, round(x) - px, round(y * k - (cap[1] + cap[3]) / 2) - 2 * px, color)
        return w / k

    def icon(self, name, x, y, size, color):
        """x, y: its middle."""
        px = round(size * self.k)
        self._lay(mask(name, px), round(x * self.k - px / 2), round(y * self.k - px / 2), color)

    def plate(self, box, r, color, line=0.0):
        """A rounded plate; with line only its rim of that width."""
        l, t, rr, b = (round(v * self.k) for v in box)
        w, h = rr - l, b - t
        self._lay(rounded(w, h, min(r * self.k, w / 2, h / 2), line * self.k), l, t, color)


@functools.lru_cache(256)
def rounded(w, h, r, line=0.0):
    """A rounded rectangle with soft edges, from its distance field."""
    x, y = np.abs(np.arange(w) + .5 - w / 2) - w / 2 + r, np.abs(np.arange(h) + .5 - h / 2) - h / 2 + r
    d = np.hypot(np.maximum(x, 0)[None], np.maximum(y, 0)[:, None]) + np.minimum(np.maximum(x[None], y[:, None]), 0) - r
    a = np.clip(.5 - d, 0, 1)
    if line:
        a = a * np.clip(d + line + .5, 0, 1)
    return Image.fromarray((a * 255 + .5).astype(np.uint8), "L")
