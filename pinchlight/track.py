"""From a camera picture to numbers: face, iris and hand points. Pictures live in memory only and are dropped at once."""
import math

import numpy as np
import onnxruntime as ort
from PIL import Image

from . import calc
from .paths import MODELS

ort.disable_telemetry_events()          # Windows builds of onnxruntime carry usage events; off
FOCAL = 1000.0  # picture points per unit of distance at 1280 wide; a guess, the fit learns the rest

LOOK_POINTS = [0,1,4,5,6,7,8,10,13,14,17,21,33,37,39,40,46,52,53,54,55,58,61,63,65,66,67,70,78,80,81,82,84,87,88,91,93,95,103,105,107,109,127,132,133,136,144,145,146,148,149,150,152,153,154,155,157,158,159,160,161,162,163,168,172,173,176,178,181,185,191,195,197,234,246,249,251,263,267,269,270,276,282,283,284,285,288,291,293,295,296,297,300,308,310,311,312,314,317,318,321,323,324,332,334,336,338,356,361,362,365,373,374,375,377,378,379,380,381,382,384,385,386,387,388,389,390,397,398,400,402,405,409,415,454,466,468,469,470,471,472,473,474,475,476,477]
STIFF = [4,6,10,33,54,67,117,119,121,127,129,132,133,136,143,147,198,205,263,284,297,346,348,350,356,358,361,362,365,372,376,420,425]
PALM = [0, 1, 2, 3, 5, 6, 9, 10, 13, 14, 17, 18]


def session(name, threads=2):
    o = ort.SessionOptions()
    o.intra_op_num_threads, o.inter_op_num_threads = threads, 1
    o.add_session_config_entry("session.intra_op.allow_spinning", "0")
    o.log_severity_level = 3
    s = ort.InferenceSession(str(MODELS / f"{name}.onnx"), o, providers=["CPUExecutionProvider"])
    return lambda x: s.run(None, {"in": x})


def anchors(size, per):
    out = []
    for stride, n in per:
        g = size // stride
        y, x = np.mgrid[0:g, 0:g]
        out.append(np.repeat(np.stack([(x + .5) / g, (y + .5) / g], -1).reshape(-1, 2), n, 0))
    return np.concatenate(out).astype(np.float32)


def cut(img, middle, size, angle, out, scale, shift):
    """A turned square of the picture, as numbers for a model. Also the way back to picture places."""
    k = size / out
    c, s = math.cos(angle) * k, math.sin(angle) * k
    x0, y0 = middle[0] - (c - s) * out / 2, middle[1] - (s + c) * out / 2
    a = np.asarray(img.transform((out, out), Image.AFFINE, (c, -s, x0, s, c, y0), Image.BILINEAR), np.float32)
    back = np.array([[c, s], [-s, c]])
    return a[None] * scale + shift, lambda p: p @ back + (x0, y0)


def best(raw, score, grid, size, need):
    s = 1 / (1 + np.exp(-np.clip(score.reshape(-1), -60, 60)))
    k = int(s.argmax())
    if s[k] < need:
        return None
    near = s > max(need, s[k] * .6)                       # average the overlapping answers
    v = raw.reshape(len(grid), -1) / size
    xy = v.copy()
    xy[:, 0:2] += grid
    for j in range(4, v.shape[1], 2):
        xy[:, j:j + 2] += grid
    near &= np.hypot(*(xy[:, :2] - xy[k, :2]).T) < xy[k, 2] * .3
    return np.average(xy[near], axis=0, weights=s[near]), float(s[k])


def shape_points():
    """The average face (468 points, cm) stored with the model."""
    b = (MODELS / "face_shape.bin").read_bytes()
    k = b.index(b"\x1d")                                    # 2340 numbers, each behind a 0x1d byte
    raw = np.frombuffer(b[k:k + 11700], np.uint8).reshape(2340, 5)
    if not (raw[:, 0] == 0x1d).all():
        raise ValueError("face_shape.bin is not as expected")
    f = raw[:, 1:].copy().view("<f4").reshape(468, 5).astype(float)
    return f[:, :3]


def pose(points, shape):
    """Turn and size of the head: best match of the stiff face points to the average face. y and z run down and away."""
    a = shape[STIFF] * (1, -1, -1)
    b = points[STIFF]
    am, bm = a.mean(0), b.mean(0)
    A, B = a - am, b - bm
    U, S, Vt = np.linalg.svd(A.T @ B)
    d = np.array([1, 1, np.sign(np.linalg.det(U @ Vt))])
    R = (U * d) @ Vt                                       # row vectors: b = s * a @ R
    return R, float((S * d).sum() / (A ** 2).sum())


class Face:
    EYES = ((33, 133, 159, 145, 468), (362, 263, 386, 374, 473))   # corners left to right in the picture, lids, iris

    def __init__(self, look=True):
        self.find, self.points = session("face_find", 1), session("face_points")
        self.look = session("face_look", 1) if look else None
        self.grid = anchors(128, ((8, 2), (16, 6)))
        self.shape = shape_points()
        self.box = None
        self.last = None

    def __call__(self, img):
        """-> (numbers named in calc.NAMES, eye patch) or None. self.last keeps the points for drawing dots."""
        w, h = img.size
        if self.box is None:
            m = max(w, h)
            x, back = cut(img, (w / 2, h / 2), m, 0, 128, 1 / 127.5, -1)
            raw, score = self.find(x)
            got = best(raw, score, self.grid, 128, .5)
            if got is None:
                self.last = None
                return None
            p = back(got[0][[0, 1, 4, 5, 6, 7]].reshape(3, 2) * 128)
            d = p[2] - p[1]
            self.box = p[0], max(got[0][2:4]) * m * 1.5, math.atan2(d[1], d[0])
        mid, size, angle = self.box
        x, back = cut(img, mid, size, angle, 256, 1 / 255, 0)
        out = self.points(x)
        pts = next(o for o in out if o.size == 1434).reshape(478, 3)
        there = float(out[1].reshape(-1)[0])
        if there < 0:                                      # raw score: 0 is fifty-fifty
            self.box = self.last = None
            return None
        p = np.concatenate([back(pts[:, :2]), pts[:, 2:] * size / 256], 1).astype(float)
        self.last = p
        d = p[263, :2] - p[33, :2]
        ang = math.atan2(d[1], d[0])
        c, s = math.cos(ang), math.sin(ang)
        q = p[:468, :2] @ np.array([[c, -s], [s, c]])
        lo, hi = q.min(0), q.max(0)
        self.box = ((lo + hi) / 2) @ np.array([[c, s], [-s, c]]), float((hi - lo).max()) * 1.5, ang
        return self.measure(img, p, w, h)

    def measure(self, img, p, w, h):
        R, scale = pose(p, self.shape)
        if scale <= 0:
            return None
        fwd = np.array([0, 0, -1.0]) @ R                    # out of the face, towards the camera; z away from it
        if fwd[2] > -.3:
            return None
        eyes, more = [], [scale, *R.reshape(-1), *p[STIFF].mean(0)]
        for a, b, up, low, iris in self.EYES:
            A, B, M = p[a, :2], p[b, :2], p[iris, :2]
            wide = float(np.hypot(*(B - A)))
            x0, y0 = int(min(A[0], B[0]) - wide * .5), int(min(A[1], B[1]) - wide * .7)
            x1, y1 = int(max(A[0], B[0]) + wide * .5), int(max(A[1], B[1]) + wide * .7)
            g = np.asarray(img.crop((x0, y0, x1, y1)).convert("L"))
            dark = calc.dark_middle(g, M - (x0, y0), wide)
            dark = M if dark is None else dark + (x0, y0)
            t = math.atan2(*(B - A)[::-1])
            patch = cut(img, (A + B) / 2, wide * 1.2, t, 12, 1, 0)[0][0].mean(-1)[3:9]
            patch = (patch - patch.mean()) / (patch.std() + 4) / 8
            v = g[max(0, int(M[1] - y0 - wide * .2)):int(M[1] - y0 + wide * .2) + 1, max(0, int(M[0] - x0 - wide * .2)):int(M[0] - x0 + wide * .2) + 1]
            more += [*(M - A), *(dark - A), *(B - A), *(A + B) / 2 - (w / 2, h / 2), float(np.hypot(*(p[up, :2] - p[low, :2]))) / wide,
                     float(p[iris, 2] - (p[a, 2] + p[b, 2]) / 2), *(np.percentile(v, (2, 50, 98)) if v.size else (0, 0, 0)), float(g.mean())]
            eyes.append((*calc.in_eye(M, A, B), *calc.in_eye(dark, A, B), float(np.hypot(*(p[up, :2] - p[low, :2]))) / wide, patch.reshape(-1)))
        am, vm, ad, vd, op = np.mean([e[:5] for e in eyes], 0)
        lx = ly = 0.
        if self.look is not None:
            b = self.look(p[LOOK_POINTS, :2].astype(np.float32)[None])[0].reshape(-1)
            more += b[9:23].tolist()
            # 11/12 look down, 13/14 in, 15/16 out, 17/18 up; left then right eye. Plus = the user's right, and down.
            lx, ly = float(b[13] - b[15] + b[16] - b[14]) / 2, float(b[11] + b[12] - b[17] - b[18]) / 2
        mid = (p[33, :2] + p[133, :2] + p[362, :2] + p[263, :2]) / 4
        roll = math.atan2(p[263, 1] - p[33, 1], p[263, 0] - p[33, 0])
        # the picture is not mirrored: its left is the user's right
        f = np.array([-(mid[0] - w / 2) / scale, (mid[1] - h / 2) / scale, FOCAL * w / 1280 / scale,
                      fwd[0] / fwd[2], -fwd[1] / fwd[2], roll, -am, vm, -ad, vd, op, lx, ly])
        self.more = np.array(more, float)                    # per eye, for working on the method afterwards; numbers only
        return f, np.concatenate([e[5] for e in eyes]), self.more


class Hand:
    def __init__(self):
        self.find, self.points = session("hand_find"), session("hand_points")
        self.grid = anchors(192, ((8, 2), (16, 6)))
        self.box, self.last, self.wait, self.more = None, None, 0, None

    def __call__(self, img):
        """-> (ratio on the picture, ratio in space, hand size in picture widths) or None."""
        w, h = img.size
        if self.box is None:
            if self.wait > 0:                              # no hand: look for one every third picture only
                self.wait -= 1
                return None
            m = max(w, h)
            x, back = cut(img, (w / 2, h / 2), m, 0, 192, 1 / 255, 0)
            raw, score = self.find(x)
            got = best(raw, score, self.grid, 192, .5)
            if got is None:
                self.wait, self.last = 2, None
                return None
            p = back(got[0][[0, 1, 4, 5, 8, 9]].reshape(3, 2) * 192)
            d, size = p[2] - p[1], max(got[0][2:4]) * m
            ang = math.atan2(d[0], -d[1])
            self.box = p[0] + np.array([math.sin(ang), -math.cos(ang)]) * size * .5, size * 2.6, ang
        x, back = cut(img, *self.box, 224, 1 / 255, 0)
        out = self.points(x)
        size = self.box[1]
        flat = [o for o in out if o.size == 63]
        there = float(out[1].reshape(-1)[0])
        if there < .5:
            self.box = self.last = None
            return None
        q = flat[0].reshape(21, 3)
        p = np.concatenate([back(q[:, :2]), q[:, 2:] * size / 224], 1).astype(float)
        self.last = p
        d = (p[9, :2] + (p[5, :2] + p[13, :2]) / 2) / 2 - p[0, :2]
        ang = math.atan2(d[0], -d[1])
        c, s = math.cos(ang), math.sin(ang)
        t = p[PALM, :2] @ np.array([[c, -s], [s, c]])
        lo, hi = t.min(0), t.max(0)
        big = float((hi - lo).max())
        self.box = ((lo + hi) / 2 - (0, big * .1)) @ np.array([[c, s], [-s, c]]), big * 2, ang
        space = flat[1].reshape(21, 3)
        self.more = np.concatenate([p[:, :2].reshape(-1) / w, space.reshape(-1), [there, big / w, ang]])   # numbers only
        return calc.hand_ratio(p[:, :2]), calc.hand_ratio(space), big / w
