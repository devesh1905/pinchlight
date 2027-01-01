"""Where the eyes look, with BullsEye (Bigspin AI, MIT licence): from a picture and 478 face points to a direction, and from that
to a place on the screen. Its geometry is rewritten here from its JavaScript. Its model files are not part of this project: see
"Eyes and hand" in the README. Nothing is sent, no picture is kept.
"""
import json
import math
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from scipy.optimize import least_squares

from .paths import BULLSEYE

HEAD = np.array([[-46.50949859619140625, -38.32709503173828125, 36.41600418090820312], [-17.76072120666503906, -32.58519744873046875, 29.07615661621093750],
                 [18.04391098022460938, -30.95682334899902344, 29.06296730041503906], [44.73758697509765625, -34.10787200927734375, 36.73243713378906250],
                 [-10.61166477203369141, 12.95834922790527344, 21.62276458740234375], [11.28962993621826172, 13.86424446105957031, 21.83790016174316406]])   # mm
AT = [33, 133, 362, 263, 98, 327]
GEOM = [33, 133, 159, 145, 468, 362, 263, 386, 374, 473, 1, 4, 6, 168, 10, 152, 98, 327, 127, 356, 234, 454, 151]
BOX = [226, 446, 27, 257, 23, 253]


def turn(v):
    """Rotation matrix of a rotation vector."""
    th = math.sqrt(v[0] ** 2 + v[1] ** 2 + v[2] ** 2)
    if th < 1e-12:
        return np.eye(3)
    x, y, z = v[0] / th, v[1] / th, v[2] / th
    c, s = math.cos(th), math.sin(th)
    k = 1 - c
    return np.array([[c + x * x * k, x * y * k - z * s, x * z * k + y * s], [y * x * k + z * s, c + y * y * k, y * z * k - x * s],
                     [z * x * k - y * s, z * y * k + x * s, c + z * z * k]])


class Pose:
    """Where the head is (mm from the camera) and the turn that makes it look level."""

    def __init__(self):
        self.last = None

    def __call__(self, p, w, h):
        f, c = .88 * max(w, h), np.array([w / 2, h / 2])
        want = p[AT, :2]

        def off(v):
            q = HEAD @ turn(v).T + v[3:]
            z = np.maximum(q[:, 2:], 20)
            return (f * q[:, :2] / z + c - want).reshape(-1)
        d = want[3] - want[0]
        roll = math.atan2(d[1], d[0])
        z = min(1600, max(200, f * math.hypot(*(HEAD[3] - HEAD[0])[:2]) / max(math.hypot(*d), 20)))
        start = np.array([0, 0, roll, *((want.mean(0) - c) / f * z), z])
        r = None
        if self.last is not None:
            r = least_squares(off, self.last, method="lm", x_scale=[1, 1, 1, 100, 100, 100])
        if r is None or 2 * r.cost > 25 or r.x[5] < 80:
            s = least_squares(off, start, method="lm", x_scale=[1, 1, 1, 100, 100, 100])
            r = s if r is None or s.cost < r.cost else r
        v = r.x
        q = HEAD @ turn(v).T + v[3:]
        mid = (q[:4].mean(0) + q[4:].mean(0)) / 2
        z = mid / np.linalg.norm(mid)
        y = np.cross(z, turn(v)[:, 0])
        y /= np.linalg.norm(y)
        x = np.cross(y, z)
        self.last = v
        return mid, np.stack([x / np.linalg.norm(x), y, z]), f, c


def even(g, tiles=8, clip=2.0):
    """Local contrast evening of the eye strip, as BullsEye does it."""
    H, W = g.shape
    th, tw = math.ceil(H / tiles), math.ceil(W / tiles)
    pad = np.pad(g, ((0, th * tiles - H), (0, tw * tiles - W)), "edge")
    n = th * tw
    most = max(1, math.floor(clip * n / 256 + .5))
    lut = np.zeros((tiles, tiles, 256))
    for i in range(tiles):
        for j in range(tiles):
            c = np.bincount(pad[i * th:(i + 1) * th, j * tw:(j + 1) * tw].reshape(-1), minlength=256)
            over = int(np.maximum(c - most, 0).sum())
            c = np.minimum(c, most) + over // 256
            rest = over % 256
            if rest:
                c[np.arange(0, 256, max(1, 256 // rest))[:rest]] += 1
            lut[i, j] = np.clip(np.floor(np.cumsum(c) * 255 / n + .5), 0, 255)

    def ends(m, t):
        v = (np.arange(m) + .5) / t - .5
        a = np.clip(np.floor(v).astype(int), 0, tiles - 1)
        b = np.minimum(a + 1, tiles - 1)
        return a, b, np.where(a == b, 0, np.clip(v - a, 0, 1))
    (y0, y1, wy), (x0, x1, wx) = ends(H, th), ends(W, tw)
    at = lambda y, x: lut[y[:, None], x[None], g]
    a, b = at(y0, x0) + wx * (at(y0, x1) - at(y0, x0)), at(y1, x0) + wx * (at(y1, x1) - at(y1, x0))
    return np.clip(np.floor(a + wy[:, None] * (b - a) + .5), 0, 255).astype(np.uint8)


def flat(p, R, f, c):
    """Picture points seen by a camera turned level with the head."""
    r = np.concatenate([(p[:, :2] - c) / f, np.ones((len(p), 1))], 1)
    r /= np.linalg.norm(r, axis=1, keepdims=True)
    q = r @ R.T
    return q[:, :2] / np.maximum(q[:, 2:], .1)


def strip(img, p, R, f, c):
    b = flat(p[BOX], R, f, c)
    l, r, top, low = b[0, 0], b[1, 0], min(b[2, 1], b[3, 1]), max(b[4, 1], b[5, 1])
    sx = max(r - l, .05)
    sy = max(low - top, .2 * sx)
    x = l - .065 * sx + (np.arange(144) + .5) / 144 * (r - l + .13 * sx)
    y = (top + low) / 2 - .64 * sy + (np.arange(36) + .5) / 36 * 1.28 * sy
    X, Y = np.meshgrid(x, y)
    q = np.stack([X, Y, np.ones_like(X)], -1)
    q = q / np.linalg.norm(q, axis=-1, keepdims=True) @ R
    q = c + f * q[..., :2] / np.maximum(q[..., 2:], .05)
    x0, y0 = int(q[..., 0].min()) - 2, int(q[..., 1].min()) - 2
    a = np.asarray(img.crop((x0, y0, int(q[..., 0].max()) + 3, int(q[..., 1].max()) + 3)), float) @ (.299, .587, .114)
    q = q - (x0, y0)
    i = np.floor(q).astype(int)
    d = q - i
    at = lambda dx, dy: a[i[..., 1] + dy, i[..., 0] + dx]
    g = (at(0, 0) + d[..., 0] * (at(1, 0) - at(0, 0))) * (1 - d[..., 1]) + (at(0, 1) + d[..., 0] * (at(1, 1) - at(0, 1))) * d[..., 1]
    return even(np.clip(np.floor(g + .5), 0, 255).astype(np.uint8))


def shapes(p, R, f, c):
    """BullsEye's 56 numbers on face and iris places, and its 7 cues."""
    t, q = flat(p[GEOM], R, f, c), p[GEOM]
    dist = lambda a, b: math.hypot(*(a - b))
    z = q[:, 2] / max(10, dist((q[5, :2] + q[6, :2]) / 2, (q[0, :2] + q[1, :2]) / 2))
    mr, ml = (t[0] + t[1]) / 2, (t[5] + t[6]) / 2
    mid, ipd = (mr + ml) / 2, max(.04, dist(ml, mr))
    wr, wl = max(.01, dist(t[1], t[0])), max(.01, dist(t[6], t[5]))
    lr, ll = (t[2] + t[3]) / 2, (t[7] + t[8]) / 2
    a, b, A, B = (t[4] - mr) / ipd, (t[9] - ml) / ipd, (t[4] - lr) / ipd, (t[9] - ll) / ipd
    er, el = dist(t[2], t[3]) / ipd, dist(t[7], t[8]) / ipd
    k = wr / (wr + wl)
    own = [er, el, wr / ipd, wl / ipd, (wl - wr) / ipd]
    ear = (t[20] + t[21]) / 2
    g = np.concatenate([k * a + (1 - k) * b, k * A + (1 - k) * B, a, b, (t[4] - mr) / wr, (t[9] - ml) / wl, A, B, own, ((t[10:] - mid) / ipd).reshape(-1),
                        (t[11] - ear) / ipd, [(t[14, 1] - mid[1]) / (t[15, 1] - mid[1] + 1e-4), z[14] - z[15], z[11] - (z[20] + z[21]) / 2, z[21] - z[20],
                                              z[19] - z[18], z[22] - z[11], z[11] - (z[0] + z[5]) / 2]])
    th = math.atan2(R[0, 1], R[0, 0])
    return g.astype(np.float32), np.array([*own, math.sin(th), math.cos(th)], np.float32)


def fields(b):
    """The parts of a protobuf message: (number, value)."""
    i = 0

    def number():
        nonlocal i
        v = s = 0
        while True:
            c = b[i]
            i, v, s = i + 1, v | (c & 127) << s, s + 7
            if c < 128:
                return v
    while i < len(b):
        k = number()
        n = {0: 0, 1: 8, 5: 4}[k & 7] if k & 7 != 2 else number()
        if k & 7 == 0:
            yield k >> 3, number()
        else:
            yield k >> 3, b[i:i + n]
            i += n


def weights(path):
    """The numbers stored in an ONNX file (half precision, as BullsEye's), by name."""
    graph = next(v for n, v in fields(path.read_bytes()) if n == 7)
    out = {}
    for t in (list(fields(v)) for n, v in fields(graph) if n == 5):
        out[next(v for n, v in t if n == 8).decode()] = np.frombuffer(next(v for n, v in t if n == 9), "<f2").astype(np.float32)
    return out


class BullsEye:
    def __init__(self, device="cuda"):
        d = BULLSEYE / "models"
        first = {k.replace("onnx::", ""): torch.tensor(v, device=device) for k, v in weights(d / "cnn").items()}
        self.first = {k: v.reshape((128 if "stage2" in k else 64), -1, *((1, 1) if "_sk_" in k else (3, 3))) if k[:3] == "sac" else v for k, v in first.items()}
        raw = (d / "heads").read_bytes()
        self.dev = device
        self.w = {t["name"]: torch.tensor(np.frombuffer(raw, "<f4", t["length"], t["byteOffset"]).reshape(t["shape"]).copy(), device=device)
                  for t in json.loads((d / "layout").read_text())["tensors"]}
        col = torch.arange(72) % 18                             # both eyes, right, left
        self.sides = [v.nonzero()[:, 0].to(device) for v in (col >= 0, col < 9, col >= 9)]

    def early(self, x):
        """x: eye strips, 0 to 255."""
        w = self.first

        def conv(x, n, k, b=None):
            m = w[f"sac.{n}_w"]
            x = F.conv2d(x, m, padding=m.shape[-1] // 2).permute(0, 2, 3, 1)
            return F.layer_norm(x, x.shape[-1:], w[f"Mul_{k}"], w[f"Add_{b or k + 1}"], 1.0133e-6).permute(0, 3, 1, 2)
        x = F.relu(conv(x[:, None] / 255, "stem_conv", 307))
        x = F.relu(x + conv(F.relu(conv(x, "stage1_b0_c1", 309)), "stage1_b0_c2", 311))
        x = F.relu(x + conv(F.relu(conv(x, "stage1_b1_c1", 313)), "stage1_b1_c2", 315))
        x = F.max_pool2d(x, 2)
        x = F.relu(conv(x, "stage2_b0_sk", 317) + conv(F.relu(conv(x, "stage2_b0_c1", 319)), "stage2_b0_c2", 321, 318))    # 318 serves twice
        x = F.relu(x + conv(F.relu(conv(x, "stage2_b1_c1", 323)), "stage2_b1_c2", 325))
        return F.max_pool2d(x, 2)

    def encode(self, early):
        w = lambda n: self.w["sac." + n]
        norm = lambda x, n: F.layer_norm(x, x.shape[-1:], w(n + "_w"), w(n + "_b"), 1e-6)
        lin = lambda x, n: F.linear(x, w(n + "_w"), w(n + "_b"))

        def conv(x, n, k):                                      # weights: all channels, each with 3 x 3 places
            m = w(f"stage3_{n}_w")
            m = m[:, :, None, None] if n == "b0_sk" else m.reshape(256, -1, 3, 3)
            x = F.conv2d(x, m, padding=m.shape[-1] // 2)
            return norm(x.permute(0, 2, 3, 1), f"ln_{k}").permute(0, 3, 1, 2)
        x = early
        y = F.relu(conv(F.relu(conv(x, "b0_c1", 59)), "b0_c2", 66) + conv(x, "b0_sk", 62))
        y = F.relu(conv(F.relu(conv(y, "b1_c1", 72)), "b1_c2", 77) + y)
        x = F.max_pool2d(y, 2).flatten(2).transpose(1, 2) + w("pos_emb")
        many = lambda v: v.reshape(1, v.shape[1], -1, 8, 32).permute(2, 0, 3, 1, 4)
        for i in range(4):
            q, k, v = many(lin(norm(x, f"t{i}_ln1"), f"t{i}_qkv"))
            x = x + lin(F.scaled_dot_product_attention(q, k, v).transpose(1, 2).flatten(2), f"t{i}_out")
            x = x + lin(F.gelu(lin(norm(x, f"t{i}_ln2"), f"t{i}_fc1")), f"t{i}_fc2")
        k, v = many(lin(norm(x, "final_ln"), "pool_kv"))
        out = []
        for pick in self.sides:
            a = F.scaled_dot_product_attention(w("pool_q").reshape(1, 8, 1, 32), k[:, :, pick], v[:, :, pick]).reshape(1, 256)
            e = torch.tanh(lin(norm(lin(a, "pool_out"), "pool_ln"), "dense"))
            out.append((e, torch.sigmoid(lin(e, "cal_w"))))
        return out

    def head(self, seen, g, cues):
        w = lambda n: (self.w[f"h_lm.{n}.weight"], self.w[f"h_lm.{n}.bias"])
        norm = lambda x, n: F.layer_norm(x, x.shape[-1:], *w(n), 1e-5)
        lin = lambda x, n: F.linear(x, *w(n))
        hid = lambda x, a, b: F.silu(norm(lin(x, a), b))
        (eb, wb), (er, wr), (el, wl) = seen
        eb, er, el, g = norm(eb, "ln_both"), norm(er, "ln_R"), norm(el, "ln_L"), norm(g, "ln_g")
        sure = torch.log(torch.cat([wb, wr, wl], 1).clamp(min=1e-4))
        a = torch.softmax(lin(F.silu(lin(torch.cat([sure, cues], 1), "gate.0")), "gate.2"), 1)
        x = a[:, :1] * hid(eb, "p_both.0", "p_both.1") + a[:, 1:2] * hid(er, "p_R.0", "p_R.1") + a[:, 2:] * hid(el, "p_L.0", "p_L.1")
        x = hid(hid(torch.cat([x, g, sure, cues], 1), "res_mlp.0", "res_mlp.1"), "res_mlp.4", "res_mlp.5")
        return lin(torch.cat([eb, g], 1), "lin_skip") + .45 * torch.tanh(lin(x, "head_res"))

    @torch.inference_mode()
    def __call__(self, img, p, mid, R, f, c):
        # all numbers go to the graphics chip first: sending more later would wait for it, with the processor spinning
        s, g, cues = (torch.tensor(v[None], device=self.dev, dtype=torch.float32) for v in (strip(img, p, R, f, c), *shapes(p, R, f, c)))
        out = self.head(self.encode(self.early(s)), g, cues)[0]
        if out.is_cuda:
            done = torch.cuda.Event(blocking=True)              # sleep until it is ready
            done.record()
            done.synchronize()
        return out.cpu().numpy().astype(float)


# ---------- from a direction to a place on the screen ----------

class Screen:
    """Where the look meets the screen. 13 numbers learned from a few dots (BullsEye's way): how the camera sits, how the eyes
    differ from the average. `prior`: BullsEye's own, learned from 98 people; without it a wide guess."""
    WIDE = [.15, .12, .08, 55, 60, 60, .12, .12, .14, .10, .10, .25, .25]
    SCALE = np.array([.1, .1, .1, 50, 50, 50, .05, .05, .1, .05, .05, .15, .15])

    def __init__(self, cm, prior=False):
        self.start = np.zeros(13)
        self.start[[1, 4, 9, 10]] = math.pi, cm[1] * 5 + 10, 1, 1
        if prior:
            d = json.loads((BULLSEYE / "models" / "prior").read_text())
            self.mu, self.L = np.array(d["mu_delta"]), np.array(d["chol_prec"])
        else:
            self.mu, self.L = np.zeros(13), np.diag(1 / np.array(self.WIDE))
        self.p = self.start + self.mu

    @staticmethod
    def hit(v, look, R, mid):
        """look: pitch and yaw per picture, R: level turn, mid: head place. -> mm from the screen middle, right and down."""
        a = look[:, 0] * v[9] + v[6] + v[11] * look[:, 0] ** 3
        b = look[:, 1] * v[10] + v[7] + v[12] * look[:, 1] ** 3
        d = np.stack([-np.cos(a) * np.sin(b), -np.sin(a), -np.cos(a) * np.cos(b)], 1)
        S = turn(v[:3])
        d = np.einsum("nji,nj->ni", R, d) @ S
        o = (math.exp(v[8]) * mid - v[3:6]) @ S
        z = np.where(np.abs(d[:, 2]) < 1e-6, 1e-6, d[:, 2])
        return o[:, :2] - (o[:, 2] / z)[:, None] * d[:, :2]

    def learn(self, look, R, mid, at, dot):
        """at: true places in mm from the screen middle; each dot counts once."""
        look, R, mid, at, dot = (np.asarray(x) for x in (look, R, mid, at, dot))
        one = np.array([1 / (dot == d).sum() for d in dot])
        x, sure, tame = self.mu.copy(), np.ones(len(dot)), np.ones(13)
        for _ in range(5):
            k = np.sqrt(one * sure)[:, None] / 20

            def off(x):
                return np.concatenate([((self.hit(self.start + x, look, R, mid) - at) * k).reshape(-1), np.sqrt(tame) * (self.L @ (x - self.mu))])
            x = least_squares(off, x, method="lm", x_scale=self.SCALE).x
            e = np.hypot(*(self.hit(self.start + x, look, R, mid) - at).T)
            sure = 1 / np.sqrt(1 + (e / max(30, 2 * np.median(e))) ** 2)
            tame[:6] = 3 / (2 + (self.L @ (x - self.mu))[:6] ** 2)
        self.p = self.start + x
        return self

    def __call__(self, look, R, mid):
        return self.hit(self.p, np.asarray(look), np.asarray(R), np.asarray(mid))


class Sharp:
    """Stands in for known.Known, with BullsEye: starts from the dots of learn.py, learns on from every right pick.
    Features: our own numbers, then those of `Sharp.see`. Places in cm from the top left of the screen."""
    NUMBERS, KEEP, FAR = 14, 40, 15.0

    def __init__(self, screen, folder, keep=True, models=None):
        self.screen, self.file, self.keep = screen, Path(folder) / "picks-bullseye.json", keep
        self.pose, self.bull = models or (Pose(), BullsEye())
        rows = []
        for n, p in enumerate(sorted(Path(folder).glob("eyes-*.npz"))):
            with np.load(p) as z:
                x = np.concatenate([z["bullseye"], z["head"], z["turn"].reshape(-1, 9)], 1)
                for d in np.unique(z["dot"]):                          # the middle look of each dot
                    at = z["dot"] == d
                    rows.append((np.median(x[at], 0), z["at"][at][0], d + 100 * n))
        if not rows:
            raise RuntimeError("BullsEye does not know your eyes yet: run python -m pinchlight.learn once")
        self.rows, self.picks = rows, []
        try:
            self.picks = [p for p in json.loads(self.file.read_text()) if len(p["x"]) == self.NUMBERS]
        except (OSError, ValueError, KeyError, TypeError):
            pass
        self._learn()

    def see(self, img, points):
        """For watch.Watch: 14 numbers of one picture (direction, head place, head turn)."""
        w = self.pose(points, *img.size)
        x = np.concatenate([self.bull(img, points, *w), w[0], w[1].reshape(-1)])
        return x if np.isfinite(x).all() else None

    def _learn(self):
        mid = np.array(self.screen) / 2
        rows = self.rows + [(np.array(p["x"]), np.array(p["at"]) - mid, -1 - n) for n, p in enumerate(self.picks)]
        x, at, dot = (np.array(v) for v in zip(*rows))
        self.fit = Screen(self.screen, True).learn(x[:, :2], x[:, 5:].reshape(-1, 3, 3), x[:, 2:5], at * 10, dot)

    def __call__(self, features):
        x = np.asarray(features)[-self.NUMBERS:]
        return self.fit(x[None, :2], x[5:].reshape(1, 3, 3), x[None, 2:5])[0] / 10 + np.array(self.screen) / 2

    def picked(self, features, place):
        x = np.asarray(features, float)[-self.NUMBERS:]
        if not np.isfinite(x).all() or np.hypot(*(self(x) - place)) > self.FAR:
            return False
        self.picks = (self.picks + [dict(x=np.round(x, 6).tolist(), at=[round(float(v), 2) for v in place])])[-self.KEEP:]
        self._learn()
        if self.keep:
            new = self.file.with_suffix(".new")
            new.write_text(json.dumps(self.picks))
            new.replace(self.file)
        return True
